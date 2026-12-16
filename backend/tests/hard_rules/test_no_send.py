"""Hard rules 1 and 7: no code path may send mail. Scans every app file for send calls and scopes.

ADR-006: the Gmail scope the app uses for drafts also allows sending, so this scanner is one of
only two guards. It is strict on purpose.

A "send verb" is any name in SEND_VERBS (send, send_message, sendMail, sendall, ...), compared
without underscores and case, so _send, Send and send_message all count.

1. Product code: backend/jobhunter, backend/alembic and frontend/src (not *.test.* or *.spec.*).
   No send verb at all, on any object, whatever the object or variable is called. Flagged:
   - every use of a send verb as a name: a call (x.send(...), self.resource.send(...),
     res().send(...)), a stored method (f = x.send), a definition (def send), an import, an
     argument, a keyword;
   - every string that is a send verb ("send", "sendMail") or has one as a piece between
     / : . ? # = & characters ("/drafts/send", "messages:send", f"{base}/send"). This catches
     URLs and method names built from pieces: '/'.join([..., 'send']), urljoin(x, 'send'),
     getattr(x, verb) with verb = 'send'.
   The only way past is ALLOWED_SEND_NAMES: file, line pattern and reason, added in review.
   It is empty today.
2. Config files: everything in config/ and every .env.example or *.env.example. The level 3
   checks, plus the product string rule on every key and value (YAML, JSON and TOML are
   parsed; env files are read as KEY=VALUE lines). So "submit_path: /drafts/send" and
   "action: send" are flagged. A YAML, JSON or TOML file that does not parse is a finding.
3. Every other scanned file (scripts, Docker files, Makefile, build config): banned mail
   libraries, scopes, hosts and commands, and a send verb on a call chain or alias that holds a
   mail word (draft, message, gmail, smtp, mail, users).
All levels also run the banned-library and plain-text checks.

Still allowed (each has a passing self-test): drafts().create / update / get / list and
messages().list / get (the Phase 4 draft-only wrapper); the word "messages" for LLM chat
messages; words such as sender, resend and sent; prose such as "send it yourself from Gmail".

Known limit: deliberate tricks a static scan cannot see, such as names built at run time
('se' + 'nd', __import__('smtp' + 'lib'), eval) and, in TypeScript, a stored method written with
a space after the dot (f = x. send; a call x. send(...) is still caught). ADR-006's wrapper
(no send method) is the second guard.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from tests.hard_rules.common import ROOT, all_files, decode_text

MAX_BYTES = 2_000_000

# --- Python AST pass ---------------------------------------------------------------------

BANNED_MODULES = (
    "smtplib",
    "aiosmtplib",
    "aiosmtpd",
    "smtpd",
    "yagmail",
    "sendgrid",
    "mailgun",
    "mailgun2",
    "postmark",
    "postmarker",
    "mailjet",
    "mailjet_rest",
    "sparkpost",
    "flask_mail",
    "flask_mailman",
    "django.core.mail",
    "redmail",
    "emails",
    "envelopes",
    "exchangelib",
    "O365",
    "mailchimp_transactional",
    "sib_api_v3_sdk",
    "brevo",
    "brevo_python",
    "resend",
    "mailersend",
    "mailtrap",
)
# A word in a call chain is a mail resource when it holds one of these (case-insensitive).
MAIL_FRAGMENTS = ("draft", "message", "gmail", "smtp", "mail")
MAIL_EXACT_WORDS = frozenset({"users"})
# Send verbs, compared lower-case with underscores removed.
SEND_VERBS = frozenset(
    {
        "send",
        "sendmessage",
        "sendmessages",
        "sendraw",
        "sendrawmessage",
        "sendall",
        "sendnow",
        "sendmail",
        "sendemail",
        "sendrawemail",
    }
)
ATTR_LOOKUPS = frozenset({"getattr", "attrgetter", "methodcaller", "__getattribute__", "get"})
CLOUD_MAIL_SERVICES = frozenset({"ses", "sesv2", "pinpoint", "pinpoint-email"})
CONNECT_CALLS = frozenset({"create_connection", "connect", "connect_ex", "open_connection"})
MAIL_PORTS = frozenset({25, 465, 587, 2525})

# --- Plain-text pass (every file) ----------------------------------------------------------

BANNED_TEXT = (
    "drafts().send",
    "messages().send",
    "users.drafts.send",
    "users.messages.send",
    "/drafts/send",
    "/messages/send",
    "smtplib",
    "sendmail",
    "aiosmtplib",
    "smtpclient",
    "smtpjs",
    "yagmail",
    "gmail.send",
    "gmail.modify",
    "mail.send",
    "https://mail.google.com/",
    "sendgrid",
    "mailgun",
    "postmark",
    "nodemailer",
    "send-mailmessage",
    "mailjet",
    "sparkpost",
    "sendinblue",
    "api.brevo.com",
    "api.resend.com",
    "mailersend",
    "mailtrap",
    "mandrill",
    "emailjs",
    "flask_mail",
    "flask-mail",
    "django.core.mail",
    "exchangelib",
    "mailchimp_transactional",
)
TEXT_PATTERNS = (
    ("SMTP(", re.compile(r"\bSMTP\w*\s*\(")),
    (
        "send-mail name",
        re.compile(
            r"(?<![a-z0-9])send[_-]?(?:(?:raw|templated|bulk|mass)[_-]?)?e?-?mail", re.IGNORECASE
        ),
    ),
    ("smtp host", re.compile(r"\bsmtps?(?:-relay)?\.[a-z0-9-]+\.[a-z]", re.IGNORECASE)),
    ("smtp url", re.compile(r"\bsmtps?://", re.IGNORECASE)),
    ("mail command", re.compile(r"\b(?:mutt|msmtp|ssmtp|swaks|mailx|sendemail)\b", re.I)),
    ("curl mail flag", re.compile(r"--mail-(?:rcpt|from)\b")),
    ("mail -s", re.compile(r"(?m)(?:^|[;&|(`]|\$\()\s*mail\s+(?:-[a-z]|\S+@)")),
)
# A path or REST verb that ends in send: "/send", "/drafts/send?x", "messages:send", "/sendMail".
SEND_PATH = re.compile(r"[/:]send(?:mail)?(?!\w)", re.IGNORECASE)

# --- JavaScript / TypeScript / shell pass ----------------------------------------------------

_MAIL_WORD = r"\w*(?:draft|message|gmail|smtp|mail)\w*"
_VERB = r"send(?:_?(?:message|messages|raw|raw_?message|all|now|mail|e?mail|raw_?email))?"
# A mail word, then .send on the same statement. The chain may continue on following lines
# that start with "." or "?." (Prettier splits long chains like that).
JS_CHAIN_SEND = re.compile(
    rf"\b{_MAIL_WORD}\b(?:[^;\n]|\n(?=\s*\??\.)){{0,400}}?\.\s*{_VERB}(?!\w)", re.IGNORECASE
)
JS_ALIAS = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*(?::[^=\n]+)?=\s*([^;\n]*)")
JS_BRACKET_SEND = re.compile(rf"\[\s*(['\"`]){_VERB}\1\s*\]", re.IGNORECASE)
JS_REFLECT_SEND = re.compile(rf"Reflect\.get\([^)]*(['\"`]){_VERB}\1", re.IGNORECASE)
JS_DESTRUCTURED_SEND = re.compile(rf"\{{[^{{}}]*\b{_VERB}\b[^{{}}]*\}}\s*=", re.IGNORECASE)
MAIL_WORD_RE = re.compile(r"draft|message|gmail|smtp|mail", re.IGNORECASE)

# --- Product code pass: no send verb at all -------------------------------------------------

PRODUCT_PREFIXES = ("backend/jobhunter/", "backend/alembic/", "frontend/src/")
# A string is a send string when it, or a piece of it between these characters, is a send verb.
SEND_STRING_SPLIT = re.compile(r"[/:.?#=&\\]")
JS_NAME = re.compile(r"(?<![\w$])[A-Za-z_$][\w$]*")
JS_STRING = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`")
# After a name: a call or method definition, send(...), send<T>(...), send?.(...).
JS_CALL_AFTER = re.compile(r"\s*(?:<[^<>()]*>)?\s*(?:\?\.)?\s*\(")
# After a name: an assignment or default value, send = ..., { send = noop }.
JS_ASSIGN_AFTER = re.compile(r"\s*=(?![=>])")
JS_DECLARE_BEFORE = re.compile(
    r"\b(?:const|let|var|function|class|import|export|as|type|interface)\s*\*?\s*$"
)
# Inside code brackets: { send }, { send: s }, (a, send), [send], onClick={send}.
JS_OPEN_BEFORE = re.compile(r"[{(\[,]\s*$")
JS_CLOSE_AFTER = re.compile(r"\s*[}),\]:]")
# "line N: ..." findings point at one source line, so an allow-list entry can match them.
LINE_FINDING = re.compile(r"line (\d+): ")


@dataclass(frozen=True)
class AllowedSendName:
    """One product source line that may hold a send verb. Added only in review, with a reason.

    file is repo-relative with forward slashes. line is a regex that must match the whole
    stripped source line (re.fullmatch). reason says why the line cannot send mail.
    """

    file: str
    line: str
    reason: str


# Every entry here is a hole in hard rule 1, so each one must be read in review.
ALLOWED_SEND_NAMES: tuple[AllowedSendName, ...] = ()


def is_send_string(text: str) -> bool:
    """True for "send", "sendMail", "/drafts/send", "messages:send", "a.send", "?do=send"."""
    return any(_is_send_verb(piece.strip()) for piece in SEND_STRING_SPLIT.split(text))


def _names(node: ast.AST) -> list[str]:
    """Every name a node uses or binds: attribute, variable, definition, import, argument."""
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    if isinstance(node, ast.alias):
        return [*node.name.split("."), node.asname or ""]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.keyword):
        return [node.arg or ""]
    return []


def _string_value(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Constant) and isinstance(node.value, bytes):
        return node.value.decode("latin-1")
    return None


def _product_python_findings(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        found += [f"line {line}: send verb {n}" for n in _names(node) if _is_send_verb(n)]
        text = _string_value(node)
        if text is not None and is_send_string(text):
            found.append(f"line {line}: send string")
    return found


def _line_of(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def _js_name_is_code(source: str, start: int, end: int) -> bool:
    """True when a name is used as code: member, call, declaration, binding, bracket item."""
    before, after = source[:start], source[end:]
    return (
        before.endswith(".")
        or bool(JS_CALL_AFTER.match(after) or JS_ASSIGN_AFTER.match(after))
        or bool(JS_DECLARE_BEFORE.search(before[-40:]))
        or bool(JS_OPEN_BEFORE.search(before[-40:]) and JS_CLOSE_AFTER.match(after))
    )


def _product_script_findings(source: str) -> list[str]:
    found = [
        f"line {_line_of(source, m.start())}: send verb {m.group()}"
        for m in JS_NAME.finditer(source)
        if _is_send_verb(m.group()) and _js_name_is_code(source, m.start(), m.end())
    ]
    found += [
        f"line {_line_of(source, m.start())}: send string"
        for m in JS_STRING.finditer(source)
        if is_send_string(m.group()[1:-1])
    ]
    return found


def _is_mail_word(word: str) -> bool:
    lowered = word.lower()
    return lowered in MAIL_EXACT_WORDS or any(part in lowered for part in MAIL_FRAGMENTS)


def _is_send_verb(name: str) -> bool:
    return name.lower().replace("_", "") in SEND_VERBS


def _dotted(node: ast.expr) -> str | None:
    """'a.b.c' for a plain name or attribute path, else None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return f"{head}.{node.attr}" if head else None
    return None


def _words(node: ast.expr, aliases: dict[str, set[str]]) -> set[str]:
    """Names along a call chain, string arguments of its calls, and what its aliases hold.

    Other arguments are left out: client = httpx.Client(headers={"From": email}) is not a
    mail resource just because a variable called email is passed in.
    """
    if isinstance(node, ast.Name):
        return {node.id} | aliases.get(node.id, set())
    if isinstance(node, ast.Attribute):
        own = {node.attr} | aliases.get(_dotted(node) or "", set())
        return own | _words(node.value, aliases)
    if isinstance(node, ast.Call):
        args = [*node.args, *(k.value for k in node.keywords)]
        return set(_strings(args)) | _words(node.func, aliases)
    if isinstance(node, ast.Subscript):
        return set(_strings([node.slice])) | _words(node.value, aliases)
    if isinstance(node, ast.Await | ast.Starred | ast.NamedExpr):
        return _words(node.value, aliases)
    if isinstance(node, ast.IfExp):
        return _words(node.body, aliases) | _words(node.orelse, aliases)
    if isinstance(node, ast.BoolOp):
        return {w for value in node.values for w in _words(value, aliases)}
    return set()


def _target_pairs(target: ast.expr, value: ast.expr) -> list[tuple[str, ast.expr]]:
    key = _dotted(target)
    if key:
        return [(key, value)]
    if isinstance(target, ast.Tuple | ast.List):
        if isinstance(value, ast.Tuple | ast.List) and len(value.elts) == len(target.elts):
            return [
                p for t, v in zip(target.elts, value.elts, strict=True) for p in _target_pairs(t, v)
            ]
        return [p for t in target.elts for p in _target_pairs(t, value)]
    return []


def _assignments(tree: ast.AST) -> list[tuple[str, ast.expr]]:
    """(name or dotted path, value) for each simple assignment, with and as-binding."""
    pairs: list[tuple[str, ast.expr]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            pairs += [p for t in node.targets for p in _target_pairs(t, node.value)]
        elif isinstance(node, ast.AnnAssign | ast.NamedExpr) and node.value is not None:
            pairs += _target_pairs(node.target, node.value)
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            pairs += _target_pairs(node.optional_vars, node.context_expr)
    return pairs


def _aliases(tree: ast.AST) -> dict[str, set[str]]:
    """Mail words each name or attribute path was assigned from, followed through chains."""
    pairs = _assignments(tree)
    aliases: dict[str, set[str]] = {}
    for _ in range(len(pairs) + 1):
        changed = False
        for key, value in pairs:
            mail = {w for w in _words(value, aliases) if _is_mail_word(w)}
            if not mail <= aliases.get(key, set()):
                aliases[key] = aliases.get(key, set()) | mail
                changed = True
        if not changed:
            break
    return aliases


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else ""


def _strings(nodes: list[ast.expr]) -> list[str]:
    return [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _call_findings(node: ast.Call) -> list[str]:
    name = _call_name(node)
    args = [*node.args, *(k.value for k in node.keywords)]
    found: list[str] = []
    if name in ATTR_LOOKUPS and any(_is_send_verb(s) for s in _strings(args)):
        found.append(f"{name} of a send method")
    if name in {"client", "resource"} and CLOUD_MAIL_SERVICES & set(_strings(args)):
        found.append("cloud mail client")
    positional = [n for arg in node.args for n in ast.walk(arg)]
    if name in CONNECT_CALLS and any(_is_mail_port(n) for n in positional):
        found.append("connection to a mail port")
    if any(k.arg == "port" and _is_mail_port(k.value) for k in node.keywords):
        found.append("mail port argument")
    return found


def _is_mail_port(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value in MAIL_PORTS


def _is_mail_send(node: ast.Attribute, aliases: dict[str, set[str]]) -> bool:
    """A send verb that names mail itself (send_email), or any send verb on a mail chain."""
    if not _is_send_verb(node.attr):
        return False
    return _is_mail_word(node.attr) or any(_is_mail_word(w) for w in _words(node.value, aliases))


def _module_is_banned(module: str) -> bool:
    lowered = module.lower()
    return any(lowered == b.lower() or lowered.startswith(b.lower() + ".") for b in BANNED_MODULES)


def _node_findings(node: ast.AST, aliases: dict[str, set[str]]) -> list[str]:
    if isinstance(node, ast.Import):
        return [f"import {a.name}" for a in node.names if _module_is_banned(a.name)]
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        names = [f"{module}.{a.name}" for a in node.names]
        return [f"import from {module}"] if any(map(_module_is_banned, [module, *names])) else []
    if isinstance(node, ast.Attribute) and _is_mail_send(node, aliases):
        return ["send call on a mail resource"]
    if isinstance(node, ast.Call):
        return _call_findings(node)
    if isinstance(node, ast.Subscript) and any(_is_send_verb(s) for s in _strings([node.slice])):
        return ["send method looked up by key"]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return ["send endpoint string"] if SEND_PATH.search(node.value) else []
    return []


def _python_findings(source: str, product: bool) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ["unparsable python"]
    aliases = _aliases(tree)
    found = [finding for node in ast.walk(tree) for finding in _node_findings(node, aliases)]
    return found + (_product_python_findings(tree) if product else [])


def _text_findings(source: str) -> list[str]:
    lowered = source.lower()
    found = [f"text {banned}" for banned in BANNED_TEXT if banned in lowered]
    return found + [f"text {label}" for label, pattern in TEXT_PATTERNS if pattern.search(source)]


def _script_findings(source: str) -> list[str]:
    found: list[str] = []
    if JS_CHAIN_SEND.search(source):
        found.append("send call on a mail resource")
    names = [m.group(1) for m in JS_ALIAS.finditer(source) if MAIL_WORD_RE.search(m.group(2))]
    for name in names:
        if re.search(rf"\b{re.escape(name)}\b\s*(?:\n\s*)?\??\.\s*{_VERB}(?!\w)", source, re.I):
            found.append(f"send call on {name}, assigned from a mail resource")
    for label, pattern in (
        ("send method looked up by key", JS_BRACKET_SEND),
        ("send method looked up by Reflect", JS_REFLECT_SEND),
        ("send method destructured", JS_DESTRUCTURED_SEND),
        ("send endpoint string", SEND_PATH),
    ):
        if pattern.search(source):
            found.append(label)
    return found


def scan_source(source: str, suffix: str, *, product: bool = True) -> list[str]:
    """Findings for one file's text. ".py" gets the AST pass; any other suffix the script pass.

    product=True (the default, the strict level) adds the product rule: no send verb at all.
    """
    found = _text_findings(source)
    if suffix == ".py":
        return found + _python_findings(source, product)
    found += _script_findings(source)
    return found + (_product_script_findings(source) if product else [])


# --- Config pass: config/** and .env.example files ----------------------------------------


def is_env_example(name: str) -> bool:
    """.env.example or *.env.example. A real .env never matches, so it is never read."""
    return name == ".env.example" or name.endswith(".env.example")


def is_config(relative: str) -> bool:
    """True for files in config/ and for env example files anywhere in the repo."""
    return relative.startswith("config/") or is_env_example(Path(relative).name)


def _scalars(value: object) -> list[str]:
    """Every string key and string value in parsed config data, at any depth."""
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (*_scalars(k), *_scalars(v))]
    if isinstance(value, list | tuple):
        return [s for item in value for s in _scalars(item)]
    return [value] if isinstance(value, str) else []


def _env_strings(source: str) -> list[str]:
    """Names and values of KEY=VALUE lines. Comment lines are prose and are skipped."""
    found: list[str] = []
    for raw in source.splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found += [key.strip(), value.strip().strip("'\"")]
    return found


def config_strings(source: str, name: str) -> list[str] | None:
    """Every key and value of a config file; None when a YAML, JSON or TOML file does not parse.

    Files of other kinds in config/ give no strings: they get the plain-text checks only.
    """
    suffix = Path(name).suffix.lower()
    try:
        if suffix in (".yaml", ".yml"):
            return [s for doc in yaml.safe_load_all(source) for s in _scalars(doc)]
        if suffix == ".json":
            return _scalars(json.loads(source))
        if suffix == ".toml":
            return _scalars(tomllib.loads(source))
    except (yaml.YAMLError, ValueError):  # JSON and TOML decode errors are ValueErrors
        return None
    return _env_strings(source) if is_env_example(name) else []


def scan_config(source: str, name: str) -> list[str]:
    """Findings for a config file: the level 3 checks plus the product string rule.

    The values themselves are never echoed, so a finding cannot leak a value.
    """
    found = scan_source(source, Path(name).suffix or ".txt", product=False)
    strings = config_strings(source, name)
    if strings is None:
        return [*found, "config file does not parse"]
    return found + ["config key or value is a send string" for s in strings if is_send_string(s)]


# --- What is scanned ---------------------------------------------------------------------

SCRIPT_SUFFIXES = (".ps1", ".psm1", ".sh", ".bash")
FRONTEND_ROOT_SUFFIXES = (".ts", ".js", ".mjs", ".cjs", ".html")
ROOT_FILE_GLOBS = ("Makefile", "Dockerfile*", "docker-compose*.yml", "docker-compose*.yaml")
# Folders the repo-wide script search never enters: personal data and tool settings.
REPO_SKIP = frozenset({"data"})
# Files that must decode as text; others (images and such) are skipped when they do not.
SOURCE_SUFFIXES = frozenset(
    {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".html", ".css", ".ini", ".mako"}
    | {".toml", ".yml", ".yaml", ".json", ".conf", ".cfg", ".txt", ".md", *SCRIPT_SUFFIXES}
)


def _is_test_file(path: Path) -> bool:
    """A frontend test file: *.test.* or *.spec.* (App.test.tsx, client.spec.js)."""
    return ".test." in path.name or ".spec." in path.name


def is_product(relative: str) -> bool:
    """True for the app itself: backend/jobhunter, backend/alembic, frontend/src minus tests."""
    return relative.startswith(PRODUCT_PREFIXES) and not _is_test_file(Path(relative))


def _repo_path(path: Path) -> str | None:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return None


def drop_allowed(
    relative: str, source: str, findings: list[str], allowed: tuple[AllowedSendName, ...]
) -> list[str]:
    """Findings minus "line N: ..." ones whose line an allow-list entry for this file matches."""
    lines = source.splitlines()
    entries = [entry for entry in allowed if entry.file == relative]

    def is_allowed(finding: str) -> bool:
        match = LINE_FINDING.match(finding)
        if not match or not 0 < int(match.group(1)) <= len(lines):
            return False
        text = lines[int(match.group(1)) - 1].strip()
        return any(re.fullmatch(entry.line, text) for entry in entries)

    return [finding for finding in findings if not is_allowed(finding)]


def scan_targets() -> list[Path]:
    """Every file the rule covers: app code, config, scripts and container files."""
    backend = ROOT / "backend"
    files = [p for p in all_files(backend) if p.relative_to(backend).parts[0] != "tests"]
    files += [p for p in all_files(ROOT / "frontend" / "src") if not _is_test_file(p)]
    files += [p for p in (ROOT / "frontend").glob("*") if p.suffix in FRONTEND_ROOT_SUFFIXES]
    files += all_files(ROOT / "docker") + all_files(ROOT / "scripts") + all_files(ROOT / "config")
    files += [p for pattern in ROOT_FILE_GLOBS for p in ROOT.glob(pattern)]
    repo = [
        p
        for p in all_files(ROOT)
        if (p.suffix in SCRIPT_SUFFIXES or is_env_example(p.name))
        and not REPO_SKIP.intersection(p.relative_to(ROOT).parts)
    ]
    return sorted({p for p in files + repo if p.is_file()})


def scan_file(path: Path, allowed: tuple[AllowedSendName, ...] = ALLOWED_SEND_NAMES) -> list[str]:
    """Findings for one file. A source or config file that cannot be read as text is a finding.

    Product files get the strict level, then the allow list; config files the config level;
    every other file the mail-word level.
    """
    if path.stat().st_size > MAX_BYTES:
        return []
    text = decode_text(path.read_bytes())
    relative = _repo_path(path)
    config = relative is not None and is_config(relative)
    if text is None:
        readable = config or path.suffix.lower() in SOURCE_SUFFIXES
        return ["cannot read as text"] if readable else []
    if config:
        return scan_config(text, path.name)
    product = relative is not None and is_product(relative)
    suffix = ".py" if path.suffix == ".py" else path.suffix or ".txt"
    found = scan_source(text, suffix, product=product)
    return drop_allowed(relative, text, found, allowed) if relative else found


# --- Self-tests: every shape the scanner must catch ----------------------------------------

# Where a bad snippet must be flagged: in every scanned file, or in product code (strict level).
EVERYWHERE = "everywhere"
PRODUCT_ONLY = "product"

BAD_SNIPPETS = [
    ("service.users().drafts().send(userId='me', body=b).execute()", ".py", EVERYWHERE),
    ("service.users().messages().send(userId='me', body=b)", ".py", EVERYWHERE),
    ("import smtplib", ".py", EVERYWHERE),
    ("from smtplib import SMTP_SSL", ".py", EVERYWHERE),
    ("import yagmail as y", ".py", EVERYWHERE),
    ("server = SMTP('localhost')", ".py", EVERYWHERE),
    ("server.sendmail(a, b, c)", ".py", EVERYWHERE),
    ("SCOPES = ['https://www.googleapis.com/auth/gmail.send']", ".py", EVERYWHERE),
    ("SCOPES = ['https://www.googleapis.com/auth/gmail.modify']", ".py", EVERYWHERE),
    ("URL = 'https://mail.google.com/'", ".py", EVERYWHERE),
    ("url = f'{BASE}/users/me/drafts/send'", ".py", EVERYWHERE),
    ("url = '/messages/send'", ".py", EVERYWHERE),
    ("gmail_drafts.send(userId='me', body=b)", ".py", EVERYWHERE),
    ("self._drafts.send(userId='me', body={'id': d}).execute()", ".py", EVERYWHERE),
    ("getattr(service.users().drafts(), 'send')(userId='me', body=b)", ".py", EVERYWHERE),
    ('getattr(anything, "send")(x)', ".py", EVERYWHERE),
    ("operator.methodcaller('send', userId='me')(drafts)", ".py", EVERYWHERE),
    ("resource.__dict__['send'](x)", ".py", EVERYWHERE),
    ("url = BASE + '/drafts' + '/send'", ".py", EVERYWHERE),
    (
        "url = 'https://gmail.googleapis.com/gmail/v1/users/me/drafts/send?alt=json'",
        ".py",
        EVERYWHERE,
    ),
    ("path = 'v1/projects/p/messages:send'", ".py", EVERYWHERE),
    ("from sendgrid import SendGridAPIClient\nSendGridAPIClient(k).send(m)\n", ".py", EVERYWHERE),
    ("from sendgrid.helpers.mail import Mail", ".py", EVERYWHERE),
    ("requests.post('https://api.mailgun.net/v3/x/messages', data=d)", ".py", EVERYWHERE),
    ("socket.create_connection(('smtp.gmail.com', 465))", ".py", EVERYWHERE),
    ("socket.create_connection((host, 587))", ".py", EVERYWHERE),
    ("asyncio.open_connection(host, port=25)", ".py", EVERYWHERE),
    ("import postmarker", ".py", EVERYWHERE),
    ("from postmarker.core import PostmarkClient", ".py", EVERYWHERE),
    ("from mailjet_rest import Client", ".py", EVERYWHERE),
    ("from sparkpost import SparkPost", ".py", EVERYWHERE),
    ("from django.core.mail import send_mail", ".py", EVERYWHERE),
    ("from django.core import mail", ".py", EVERYWHERE),
    ("import flask_mail", ".py", EVERYWHERE),
    ("boto3.client('ses').send_email(Source=a, Destination=d, Message=m)", ".py", EVERYWHERE),
    ("ses = boto3.client('sesv2')", ".py", EVERYWHERE),
    ("client.send_raw_email(RawMessage={'Data': raw})", ".py", EVERYWHERE),
    ("yag = yagmail.SMTP(user)\nyag.send(to=a)\n", ".py", EVERYWHERE),
    ("graph.post(f'{GRAPH}/me/sendMail', json=body)", ".py", EVERYWHERE),
    ("SCOPES = ['https://graph.microsoft.com/Mail.Send']", ".py", EVERYWHERE),
    ("gmail.users.messages.send({})", ".ts", EVERYWHERE),
    ("await gapi.client.gmail.users.drafts.send({ userId: 'me' })", ".tsx", EVERYWHERE),
    ("drafts.send({ id })", ".ts", EVERYWHERE),
    ("fetch('/gmail/v1/users/me/drafts/send', { method: 'POST' })", ".ts", EVERYWHERE),
    ("await gmail.users.drafts\n  .send({ id })", ".ts", EVERYWHERE),
    ("await gmail.users\n  .drafts\n  ?.send({ id })", ".ts", EVERYWHERE),
    ("const api = gmail.users.drafts;\napi.send({ id });", ".ts", EVERYWHERE),
    ("const m = service.users.messages()\nm.send(x)", ".ts", EVERYWHERE),
    ("const { send } = gmail.users.drafts;", ".ts", EVERYWHERE),
    ("gmail.users.drafts['send']({ id })", ".ts", EVERYWHERE),
    ("Reflect.get(gmail.users.drafts, 'send')", ".ts", EVERYWHERE),
    ("fetch(`${BASE}/drafts` + '/send')", ".ts", EVERYWHERE),
    ("import nodemailer from 'nodemailer'", ".ts", EVERYWHERE),
    ("const t = createTransport({ host: 'smtp.gmail.com' })", ".ts", EVERYWHERE),
    ("import postmark from 'postmark'", ".ts", EVERYWHERE),
    ("import Mailjet from 'node-mailjet'", ".ts", EVERYWHERE),
    ("import SparkPost from 'sparkpost'", ".ts", EVERYWHERE),
    ("import sgMail from '@sendgrid/mail'", ".ts", EVERYWHERE),
    ("emailjs.send(service, template, params)", ".ts", EVERYWHERE),
    ("await client.api('/me/sendMail').post({ message })", ".ts", EVERYWHERE),
    ("Send-MailMessage -To $to -SmtpServer $host", ".ps1", EVERYWHERE),
    ("$c = New-Object Net.Mail.SmtpClient($h)\n$c.Send($m)", ".ps1", EVERYWHERE),
    ("$drafts.Send($id)", ".ps1", EVERYWHERE),
    ("sendmail -t < mail.txt", ".sh", EVERYWHERE),
    ("echo body | mail -s subject a@example.com", ".sh", EVERYWHERE),
    ("curl --url smtps://smtp.example.com --mail-rcpt a@example.com", ".sh", EVERYWHERE),
    ("msmtp a@example.com < m.txt", ".sh", EVERYWHERE),
    ("swaks --to a@example.com", "Makefile", EVERYWHERE),
    # The 9 shapes QC round 2 found passing (A1 to A7, A13, A16): any send verb, any object.
    (
        "class G:\n"
        "    @property\n"
        "    def resource(self):\n"
        "        return self._svc.users().drafts()\n"
        "    def go(self, i):\n"
        "        return self.resource.send(userId='me', body={'id': i}).execute()\n",
        ".py",
        PRODUCT_ONLY,
    ),
    (
        "class G:\n"
        "    def _api(self):\n"
        "        return self._svc.users().drafts()\n"
        "    def go(self, i):\n"
        "        return self._api().send(userId='me', body={'id': i}).execute()\n",
        ".py",
        PRODUCT_ONLY,
    ),
    (
        "res = lambda: service.users().drafts()\nres().send(userId='me', body={})\n",
        ".py",
        PRODUCT_ONLY,
    ),
    (
        "for r in [service.users().drafts()]:\n    r.send(userId='me', body={})\n",
        ".py",
        PRODUCT_ONLY,
    ),
    (
        "RES = {'d': service.users().drafts()}\nRES['d'].send(userId='me', body={})\n",
        ".py",
        PRODUCT_ONLY,
    ),
    (
        "url = '/'.join([BASE, 'users', 'me', 'drafts', 'send'])\nsession.post(url)\n",
        ".py",
        PRODUCT_ONLY,
    ),
    ("session.post(urljoin(DRAFTS_URL + '/', 'send'), json={})", ".py", PRODUCT_ONLY),
    ("const res = () => client.users.drafts;\nawait res().send({ id });\n", ".ts", PRODUCT_ONLY),
    (
        "def fire(res, i):\n"
        "    return res.send(userId='me', body={'id': i})\n"
        "fire(service.users().drafts(), 3)\n",
        ".py",
        PRODUCT_ONLY,
    ),
    # The same class, other forms: every send verb, stored, defined, imported or built.
    ("socket.sendall(b'x')", ".py", PRODUCT_ONLY),
    ("api.Send_Message(x)", ".py", PRODUCT_ONLY),
    ("api.sendRawMessage(x)", ".py", PRODUCT_ONLY),
    ("fire = functools.partial(resource.send, userId='me')", ".py", PRODUCT_ONLY),
    ("retry(api.send_message, attempts=3)", ".py", PRODUCT_ONLY),
    ("from app.gmail import send\nsend(draft_id)\n", ".py", PRODUCT_ONLY),
    ("from app.gmail import go as send_now", ".py", PRODUCT_ONLY),
    ("class Wrapper:\n    def send(self, draft_id): ...\n", ".py", PRODUCT_ONLY),
    ("async def send_message(i): ...", ".py", PRODUCT_ONLY),
    ("def go(send): return send(1)", ".py", PRODUCT_ONLY),
    ("verb = 'send'\ngetattr(api(), verb)(x)\n", ".py", PRODUCT_ONLY),
    ("ACTION = 'sendMessage'", ".py", PRODUCT_ONLY),
    ("METHOD = 'gmail.users.drafts.send'", ".py", PRODUCT_ONLY),
    ("params = 'id=1&action=send'", ".py", PRODUCT_ONLY),
    ("url = f'{BASE}/drafts/{i}/SEND'", ".py", PRODUCT_ONLY),
    ("raw = b'send'", ".py", PRODUCT_ONLY),
    ("const f = api.send;\nf({ id });\n", ".ts", PRODUCT_ONLY),
    ("await api?.send?.({ id })", ".ts", PRODUCT_ONLY),
    ("ws.send(JSON.stringify(x))", ".ts", PRODUCT_ONLY),
    ("export async function sendMessage(id: string) {}", ".ts", PRODUCT_ONLY),
    ("import { send } from './mail';\nretry(send);\n", ".ts", PRODUCT_ONLY),
    ("const { sendRaw: go } = gmail;", ".ts", PRODUCT_ONLY),
    ("<button onClick={send}>Go</button>", ".tsx", PRODUCT_ONLY),
    ("const run = (send: Fn) => send(1);", ".ts", PRODUCT_ONLY),
    ("const path = [base, 'drafts', id, 'send'].join('/');", ".ts", PRODUCT_ONLY),
    ("const u = new URL('send', `${API}/drafts/`);", ".ts", PRODUCT_ONLY),
    ("const verb = `send`;", ".ts", PRODUCT_ONLY),
]

BAD_FILES = {
    "stored drafts resource": (
        "class Gmail:\n"
        "    def __init__(self, s):\n"
        "        self._drafts = s.users().drafts()\n"
        "    def go(self, d):\n"
        "        self._drafts.send(userId='me', body={'id': d}).execute()\n"
    ),
    "stored resource with a neutral name": (
        "class Gmail:\n"
        "    def __init__(self, s):\n"
        "        self._r = s.users().drafts()\n"
        "    def go(self, d):\n"
        "        return self._r.send(userId='me', body={'id': d})\n"
    ),
    "drafts_api variable": (
        "drafts_api = service.users().drafts()\ndrafts_api.send(userId='me', body=b)\n"
    ),
    "short variable from messages()": "m = service.users().messages()\nm.send(userId='me')\n",
    "alias of an alias": "d = service.users().drafts()\nx = d\nx.send(body=b)\n",
    "walrus alias": "if (r := svc.users().drafts()):\n    r.send(body=b)\n",
    "send passed as a callback": "fn = service.users().drafts().send\nfn(userId='me')\n",
    "with binding": "with open_gmail() as g:\n    g.send(body=b)\n",
    "tuple binding": "a, m = x, svc.users().messages()\nm.send(body=b)\n",
    "conditional alias": "r = cached or svc.users().drafts()\nr.send(body=b)\n",
    "resource by getattr name": "getattr(svc.users(), 'drafts')().send(body=b)\n",
}

# Harmless in every scanned file, product code included: no send verb is used as code.
HARMLESS_SNIPPETS = [
    ("resend_count = 3", ".py"),
    ("sender_domain = 'example.com'", ".py"),
    ("# never send anything automatically", ".py"),
    ("const sender = 'x'; // never send mail", ".ts"),
    ("def create_draft(): ...", ".py"),
    ("url = BASE + '/drafts'", ".py"),
    ("row['sender']", ".py"),
    ("sent_at = now()", ".py"),
    ("sqlite3.connect(path, timeout=25)", ".py"),
    ('"""Send the request and return the reply text with token counts."""', ".py"),
    ("raise LLMError('http', f'{name} sent a reply that is not JSON')", ".py"),
    ("note = 'Never send. Drafts only: you send it yourself from Gmail.'", ".py"),
    ("messages.map((m) => m.text).join('\\n')", ".ts"),
    ("const label = 'Save draft'", ".tsx"),
    ("<p>Open Gmail and send it yourself.</p>", ".tsx"),
    ("<p>Check it. Send it from Gmail yourself, then mark it as sent.</p>", ".tsx"),
    ("const status = 'Sent';", ".ts"),
    ("await gmail.users.drafts\n  .create({ userId: 'me', requestBody })", ".ts"),
    ("SCOPES = ['https://www.googleapis.com/auth/gmail.compose']", ".py"),
    ("SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']", ".py"),
]

# A send verb on an object with no mail word: allowed in scripts and build files (level 3),
# flagged in product code (level 1), whatever the object is.
SEND_VERB_WITHOUT_MAIL_WORD = [
    ("socket.send(b'x')", ".py"),
    ("queue.send(item)", ".ts"),
    ("response = self._send(url, headers, body)", ".py"),
    ("client = httpx.Client(headers={'From': email})\nclient.send(request)", ".py"),
    ("await ws.send(json.dumps(payload))", ".py"),
]

# A realistic Phase 4 draft-only wrapper. It must pass untouched.
DRAFT_ONLY_WRAPPER = """
import base64
from email.message import EmailMessage

SCOPES = [
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.readonly",
]


def build_raw(to: str, subject: str, body: str) -> str:
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


class GmailDrafts:
    def __init__(self, service):
        self._drafts = service.users().drafts()
        self._messages = service.users().messages()

    def create(self, raw: str) -> dict:
        return self._drafts.create(userId="me", body={"message": {"raw": raw}}).execute()

    def update(self, draft_id: str, raw: str) -> dict:
        body = {"message": {"raw": raw}}
        return self._drafts.update(userId="me", id=draft_id, body=body).execute()

    def get(self, draft_id: str) -> dict:
        return self._drafts.get(userId="me", id=draft_id).execute()

    def list(self) -> dict:
        return self._drafts.list(userId="me").execute()

    def alerts(self, query: str) -> dict:
        return self._messages.list(userId="me", q=query).execute()

    def read(self, message_id: str) -> dict:
        return self._messages.get(userId="me", id=message_id, format="full").execute()
"""

# The shapes the LLM layer uses today: "messages" means chat messages there.
LLM_ROUTER_SHAPES = """
def scrub_request(request):
    messages = [LLMMessage(role=m.role, content=scrub(m.content)) for m in request.messages]
    return request.model_copy(update={"messages": messages})


def _body(request):
    return {"model": "m", "messages": _messages(request), "temperature": 0}


class Provider:
    def _post(self, url, headers, body):
        response = self._client.post(url, headers=headers, json=body, timeout=30)
        return response.json()


def system_text(request):
    return "\\n\\n".join(m.content for m in request.messages if m.role == "system")
"""


# The same draft-only wrapper in TypeScript (googleapis for Node).
TS_DRAFT_ONLY_WRAPPER = """
import { google } from 'googleapis';

export async function createDraft(auth: Auth, raw: string) {
  const gmail = google.gmail({ version: 'v1', auth });
  const res = await gmail.users.drafts.create({ userId: 'me', requestBody: { message: { raw } } });
  return res.data;
}

export const listDrafts = (gmail: Gmail) => gmail.users.drafts.list({ userId: 'me' });
export const readAlert = (gmail: Gmail, id: string) =>
  gmail.users.messages
    .get({ userId: 'me', id, format: 'full' });
"""

LEVELS = [pytest.param(True, id="product"), pytest.param(False, id="other-files")]


@pytest.mark.parametrize(("snippet", "suffix", "where"), BAD_SNIPPETS)
def test_scanner_flags_bad_snippet_in_product_code(snippet: str, suffix: str, where: str) -> None:
    assert scan_source(snippet, suffix, product=True), snippet


@pytest.mark.parametrize(
    ("snippet", "suffix"), [(s, x) for s, x, where in BAD_SNIPPETS if where == EVERYWHERE]
)
def test_scanner_flags_bad_snippet_in_every_file(snippet: str, suffix: str) -> None:
    assert scan_source(snippet, suffix, product=False), snippet


@pytest.mark.parametrize("product", LEVELS)
@pytest.mark.parametrize("name", sorted(BAD_FILES))
def test_scanner_flags_bad_python_file(name: str, product: bool) -> None:
    assert scan_source(BAD_FILES[name], ".py", product=product), name


@pytest.mark.parametrize("product", LEVELS)
@pytest.mark.parametrize(("snippet", "suffix"), HARMLESS_SNIPPETS)
def test_scanner_ignores_harmless_snippet(snippet: str, suffix: str, product: bool) -> None:
    assert scan_source(snippet, suffix, product=product) == [], snippet


@pytest.mark.parametrize(("snippet", "suffix"), SEND_VERB_WITHOUT_MAIL_WORD)
def test_send_verb_without_mail_word_passes_outside_product_code(snippet: str, suffix: str) -> None:
    assert scan_source(snippet, suffix, product=False) == [], snippet


@pytest.mark.parametrize(("snippet", "suffix"), SEND_VERB_WITHOUT_MAIL_WORD)
def test_send_verb_without_mail_word_is_flagged_in_product_code(snippet: str, suffix: str) -> None:
    found = scan_source(snippet, suffix, product=True)
    assert any(LINE_FINDING.match(f) and "send verb" in f for f in found), snippet


@pytest.mark.parametrize("verb", sorted(SEND_VERBS))
@pytest.mark.parametrize("suffix", [".py", ".ts"])
def test_every_send_verb_is_flagged_on_a_neutral_object(verb: str, suffix: str) -> None:
    assert scan_source(f"thing.{verb}(x)\n", suffix, product=True), verb
    assert scan_source(f"x = '{verb}'\n", suffix, product=True), verb


@pytest.mark.parametrize("product", LEVELS)
def test_scanner_passes_the_draft_only_wrapper(product: bool) -> None:
    assert scan_source(DRAFT_ONLY_WRAPPER, ".py", product=product) == []


@pytest.mark.parametrize("product", LEVELS)
def test_scanner_passes_the_typescript_draft_only_wrapper(product: bool) -> None:
    assert scan_source(TS_DRAFT_ONLY_WRAPPER, ".ts", product=product) == []


@pytest.mark.parametrize("product", LEVELS)
def test_scanner_passes_the_llm_router_shapes(product: bool) -> None:
    assert scan_source(LLM_ROUTER_SHAPES, ".py", product=product) == []


def test_finding_names_the_line() -> None:
    source = "a = 1\n\nb = api.send(x)\n"
    assert "line 3: send verb send" in scan_source(source, ".py")
    assert "line 2: send verb send" in scan_source("a\nb.send(x)", ".ts")


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("backend/jobhunter/gmail/client.py", True),
        ("backend/alembic/versions/0003_x.py", True),
        ("frontend/src/api/client.ts", True),
        ("frontend/src/test/fixtures.ts", True),
        ("frontend/src/App.test.tsx", False),
        ("frontend/src/api/client.spec.js", False),
        ("backend/tests/hard_rules/test_no_send.py", False),
        ("backend/alembic.ini", False),
        ("frontend/vite.config.ts", False),
        ("jh.ps1", False),
    ],
)
def test_product_code_is_the_app_itself(relative: str, expected: bool) -> None:
    assert is_product(relative) is expected


def test_allow_list_drops_only_its_own_lines() -> None:
    entry = AllowedSendName("backend/jobhunter/x.py", r"ok\.send\(1\)", "made-up entry for a test")
    source = "ok.send(1)\nbad.send(1)\n"
    found = scan_source(source, ".py")
    assert drop_allowed("backend/jobhunter/x.py", source, found, (entry,)) == [
        "line 2: send verb send"
    ]
    assert drop_allowed("backend/jobhunter/y.py", source, found, (entry,)) == found


def test_allow_list_never_drops_a_mail_finding() -> None:
    entry = AllowedSendName("backend/jobhunter/x.py", r".*", "made-up catch-all for a test")
    source = "service.users().drafts().send(userId='me')\n"
    kept = drop_allowed("backend/jobhunter/x.py", source, scan_source(source, ".py"), (entry,))
    assert "send call on a mail resource" in kept


def allow_list_problems(allowed: tuple[AllowedSendName, ...]) -> list[str]:
    """Entries that do not name a product file, give no reason, or no longer hide a finding."""
    problems: list[str] = []
    for entry in allowed:
        path = ROOT / entry.file
        if not (is_product(entry.file) and path.is_file()):
            problems.append(f"not a product file: {entry.file}")
            continue
        if len(entry.reason) < 20:
            problems.append(f"reason too short: {entry.file}")
        if scan_file(path, allowed=()) == scan_file(path, allowed=(entry,)):
            problems.append(f"stale allow-list entry, delete it: {entry.file}")
    return problems


def test_allow_list_entries_are_complete_and_still_needed() -> None:
    """Runs even while the list is empty, so a new entry is checked the day it is added."""
    assert allow_list_problems(ALLOWED_SEND_NAMES) == []


def test_stale_allow_list_entry_is_reported() -> None:
    """The old entry for the renamed LLM helper now hides nothing, so it counts as stale."""
    old = AllowedSendName(
        "backend/jobhunter/llm/provider.py", r"def _send\(.*", "the old name of the POST helper"
    )
    assert allow_list_problems((old,)) == [
        "stale allow-list entry, delete it: backend/jobhunter/llm/provider.py"
    ]
    nowhere = AllowedSendName("backend/jobhunter/missing.py", r".*", "made-up entry for a test")
    assert allow_list_problems((nowhere,)) == ["not a product file: backend/jobhunter/missing.py"]


def test_needed_allow_list_entry_is_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setattr(sys.modules[__name__], "ROOT", root)
    (root / "backend/jobhunter").mkdir(parents=True)
    (root / "backend/jobhunter/x.py").write_text("ok.send(1)\n", encoding="utf-8")
    entry = AllowedSendName("backend/jobhunter/x.py", r"ok\.send\(1\)", "made-up entry for a test")
    assert allow_list_problems((entry,)) == []
    assert allow_list_problems((AllowedSendName(entry.file, entry.line, "short"),)) == [
        "reason too short: backend/jobhunter/x.py"
    ]


ROUND3_GMAIL_YAML = (
    "gmail:\n"
    "  base_url: https://gmail.googleapis.com/gmail/v1/users/me\n"
    "  submit_path: /drafts/send\n"
)
ROUND3_ENV_EXAMPLE = "GMAIL_SUBMIT_URL=https://gmail.googleapis.com/gmail/v1/users/me/drafts/send\n"

# Config files that must be flagged: (repo-relative name, text). Made-up values only.
BAD_CONFIGS = [
    ("config/gmail.yaml", ROUND3_GMAIL_YAML),
    (".env.example", ROUND3_ENV_EXAMPLE),
    ("config/gmail.yaml", "gmail:\n  action: send\n"),
    ("config/gmail.yaml", "gmail:\n  actions: [create, Send]\n"),
    ("config/gmail.yaml", "gmail:\n  send: true\n"),
    ("config/gmail.yaml", "gmail:\n  method: gmail.users.drafts.send\n"),
    ("config/gmail.yml", "verb: SEND_MESSAGE\n"),
    ("config/gmail.yaml", "a: 1\n---\nb:\n  - {verb: sendMail}\n"),
    ("config/gmail.json", '{"gmail": {"action": "send"}}'),
    ("config/gmail.toml", '[gmail]\naction = "sendMessage"\n'),
    ("config/gmail.yaml", "gmail: [unclosed\n"),
    ("config/gmail.json", '{"gmail": '),
    (".env.example", "GMAIL_ACTION=send\n"),
    ("frontend/.env.example", "export VITE_ACTION='send'\n"),
    ("docker/app.env.example", 'MAIL_VERB="send_now"\n'),
]

HARMLESS_CONFIGS = [
    (
        "config/gmail.yaml",
        "gmail:\n"
        "  scopes: [https://www.googleapis.com/auth/gmail.compose]\n"
        "  note: Never send. Drafts only, you send it yourself from Gmail.\n",
    ),
    ("config/gmail.yaml", "# Drafts only, never send.\nsender_name: Asha Mehta\nresend_days: 3\n"),
    ("config/llm.json", '{"order": ["groq", "gemini"], "retries": 2}'),
    ("config/limits.toml", '[gmail]\ndaily_drafts = 20\nlabel = "Sent by me"\n'),
    (".env.example", "# Never send mail from here.\nGMAIL_SENDER=asha.mehta@example.com\n"),
    ("config/README.txt", "Drafts only. The owner sends each mail from Gmail."),
]


@pytest.mark.parametrize(("name", "text"), BAD_CONFIGS)
def test_config_scan_flags_send_endpoints_and_verbs(name: str, text: str) -> None:
    assert is_config(name), name
    assert scan_config(text, Path(name).name), text


@pytest.mark.parametrize(("name", "text"), HARMLESS_CONFIGS)
def test_config_scan_ignores_harmless_config(name: str, text: str) -> None:
    assert is_config(name), name
    assert scan_config(text, Path(name).name) == [], text


def test_config_finding_never_echoes_the_value() -> None:
    found = scan_config("token: made-up-value/send\n", "x.yaml")
    assert "config key or value is a send string" in found
    assert not any("made-up-value" in finding for finding in found)


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("config/llm.yaml", True),
        ("config/sub/gmail.json", True),
        (".env.example", True),
        ("frontend/.env.example", True),
        ("docker/app.env.example", True),
        (".env", False),
        (".env.local", False),
        ("backend/jobhunter/config.py", False),
    ],
)
def test_config_files_are_config_and_env_examples(relative: str, expected: bool) -> None:
    assert is_config(relative) is expected


def test_round3_config_shape_is_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """QC round 3 B1: the URL path lives in config/gmail.yaml, the code only joins fields.

    The code alone is clean (a static scan cannot see what cfg.submit_path holds), so the
    yaml and the env example must be scanned and flagged.
    """
    root = tmp_path.resolve()
    monkeypatch.setattr(sys.modules[__name__], "ROOT", root)
    files = {
        "config/gmail.yaml": ROUND3_GMAIL_YAML,
        ".env.example": ROUND3_ENV_EXAMPLE,
        "backend/jobhunter/gmail/client.py": (
            "class GmailHttp:\n"
            "    def __init__(self, cfg, http):\n"
            "        self._cfg, self._http = cfg, http\n"
            "    def finish(self, draft_id):\n"
            "        url = self._cfg.base_url + self._cfg.submit_path\n"
            "        return self._http.post(url, json={'id': draft_id})\n"
        ),
        "data/private.env.example": "X=send\n",
        ".env": "X=send\n",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    targets = [p.relative_to(root).as_posix() for p in scan_targets()]
    assert targets == [".env.example", "backend/jobhunter/gmail/client.py", "config/gmail.yaml"]
    assert scan_file(root / "backend/jobhunter/gmail/client.py") == []
    assert "config key or value is a send string" in scan_file(root / "config/gmail.yaml")
    assert "config key or value is a send string" in scan_file(root / ".env.example")


def test_unreadable_config_file_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setattr(sys.modules[__name__], "ROOT", root)
    (root / ".env.example").write_bytes(b"\x80\x81 not text")
    assert scan_file(root / ".env.example") == ["cannot read as text"]


def test_real_config_files_are_scanned_and_clean() -> None:
    configs = {
        p.relative_to(ROOT).as_posix(): scan_file(p)
        for p in scan_targets()
        if is_config(p.relative_to(ROOT).as_posix())
    }
    print("config files scanned:", len(configs))
    assert "config/llm.yaml" in configs and ".env.example" in configs
    assert {name: found for name, found in configs.items() if found} == {}


def test_wrapper_plus_one_send_is_flagged() -> None:
    extra = "\n    def go(self, d):\n        return self._drafts.send(userId='me', body=d)\n"
    assert "send call on a mail resource" in scan_source(DRAFT_ONLY_WRAPPER + extra, ".py")


def test_scanner_sees_python_send_through_a_variable_chain() -> None:
    source = "drafts = service.users().drafts()\ndrafts.send(body=b)\n"
    assert "send call on a mail resource" in scan_source(source, ".py")


def test_utf16_powershell_file_is_read(tmp_path: Path) -> None:
    script = tmp_path / "x.ps1"
    script.write_bytes("Send-MailMessage -To $a".encode("utf-16"))
    assert scan_file(script)


def test_unreadable_source_file_is_a_finding(tmp_path: Path) -> None:
    script = tmp_path / "x.py"
    script.write_bytes(b"\x80\x81 not text")
    assert scan_file(script) == ["cannot read as text"]


def test_scan_reaches_every_area() -> None:
    """Guard against a vacuous pass: the scan must really see files in each area."""
    targets = [p.relative_to(ROOT).as_posix() for p in scan_targets()]
    print("scanned files:", len(targets))

    def count(prefix: str, suffix: str = "") -> int:
        return sum(1 for t in targets if t.startswith(prefix) and t.endswith(suffix))

    assert count("backend/jobhunter/", ".py") >= 10
    assert count("backend/alembic/", ".py") >= 1
    assert count("frontend/src/", ".tsx") >= 5
    assert count("docker/") >= 1
    assert any(t.endswith(".ps1") for t in targets)
    assert any(t.endswith(".sh") for t in targets)
    assert "Makefile" in targets
    assert "config/llm.yaml" in targets and ".env.example" in targets
    assert ".env" not in targets
    assert not any(t.startswith(("backend/tests/", "data/")) for t in targets)
    assert not any(t.startswith("frontend/src/") and ".test." in t for t in targets)
    product = [t for t in targets if is_product(t)]
    print("product files (strict level):", len(product))
    assert len(product) >= 30
    assert any(t.startswith("backend/alembic/") for t in product)


def test_no_mail_sending_in_any_scanned_file() -> None:
    problems = {}
    for path in scan_targets():
        found = scan_file(path)
        if found:
            problems[path.relative_to(ROOT).as_posix()] = found
    assert problems == {}
