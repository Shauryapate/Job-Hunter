"""Every code the API can answer has plain words in the frontend (owner's rule: never a raw code).

Two kinds of check, both on the frontend files as text:

- The word tables: every kind of pipeline/codes.py every_kind() is a key of the table its place
  needs in components/reasons.ts (a run error, a skipped line, a failed line, a line that needs a
  check), every system code has a name, and each label table of components/labels.ts has exactly
  the codes of its backend Literal. A key in another table does not count.
- The code lists of src/test/codes.ts equal the backend's. The rendered-text scan
  (src/pages/rawCodes.test.tsx) fills every page from those lists.

The last test reads the backend's own code: a kind is never written as a string that is not in
the list, and run.py writes its kinds only through the names of pipeline/codes.py.
"""

import ast
import re
from pathlib import Path
from typing import get_args

import pytest
import yaml

import jobhunter
from jobhunter.api import schemas, schemas_jobs
from jobhunter.pipeline import codes, feed_finder, run
from jobhunter.pipeline.config import Category
from jobhunter.sources import detect
from jobhunter.sources.adapters import ADAPTERS
from jobhunter.sources.base import (
    ATS_KINDS,
    ERROR_KINDS,
    MANUAL_CHECK_KINDS,
    SOURCE_KINDS,
    ProbeStatus,
    Region,
)
from jobhunter.tracker.decisions import Decision, TrackerStatus

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "frontend" / "src"
REASONS_TS = SRC / "components" / "reasons.ts"
LABELS_TS = SRC / "components" / "labels.ts"
CODES_TS = SRC / "test" / "codes.ts"


def table(source: str, name: str) -> dict[str, str]:
    """key -> value text of `const NAME... = {...};`, one entry per line. Fails without it."""
    match = re.search(rf"const {name}\b[^\n]*= \{{\n(.*?)\n\}};", source, re.DOTALL)
    assert match is not None, f"no table {name}"
    rows = re.findall(r"^\s*[\"']?(\w+)[\"']?: (.+),$", match.group(1), re.MULTILINE)
    return dict(rows)


def missing(source: str, name: str, wanted: set[str]) -> set[str]:
    """The codes the named table has no words for."""
    return wanted - {key for key, words in table(source, name).items() if words != '""'}


# ---------------------------------------------------------------- reasons.ts

SKIPPED = set(codes.SKIP_KINDS)
NEEDS_CHECK = set(MANUAL_CHECK_KINDS)
FAILED = set(ERROR_KINDS) - NEEDS_CHECK - SKIPPED
RIGHT_TABLE = {
    "NEEDS_CHECK": NEEDS_CHECK,
    "FAILED": FAILED,
    "SKIPPED": SKIPPED,
    "RUN_LEVEL": set(codes.RUN_ERROR_KINDS),
}


def test_the_tables_together_cover_every_kind() -> None:
    assert set().union(*RIGHT_TABLE.values()) == set(codes.every_kind())
    assert {"abandoned", "stopped", "worker_busy", "no_source"} <= set(codes.every_kind())


@pytest.mark.parametrize("name", RIGHT_TABLE)
def test_every_kind_has_words_in_the_table_its_place_needs(name: str) -> None:
    source = REASONS_TS.read_text(encoding="utf-8")
    assert missing(source, name, RIGHT_TABLE[name]) == set()
    assert set(table(source, name)) <= RIGHT_TABLE[name]  # no words for a kind that is gone


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("FAILED", "schema"),
        ("NEEDS_CHECK", "too_large"),
        ("SKIPPED", "no_source"),
        ("RUN_LEVEL", "abandoned"),
        ("RUN_LEVEL", "worker_busy"),
        ("RUN_LEVEL", "run_time_limit"),  # still a key of SKIPPED: that does not count
    ],
)
def test_a_removed_kind_is_reported(name: str, kind: str) -> None:
    source = REASONS_TS.read_text(encoding="utf-8")
    start = source.index(f"const {name}")
    cut = re.sub(rf"\n\s*{kind}: [^\n]+", "", source[start:], count=1)
    assert missing(source[:start] + cut, name, RIGHT_TABLE[name]) == {kind}


# ---------------------------------------------------------------- system names

CONFIG = ROOT / "config"


def system_codes() -> set[str]:
    """Every system code the backend can put in front of the owner, other than the six feed
    systems (their labels come from GET /api/meta): the systems detection only names, the ones
    it does not read or that need JavaScript, and the `ats` notes of the seed file, old
    spellings (seed fixes) included. "unknown" shows no chip, so it needs no name."""
    seeds = yaml.safe_load((CONFIG / "companies.yaml").read_text(encoding="utf-8"))["companies"]
    fixes = yaml.safe_load((CONFIG / "seed_fixes.yaml").read_text(encoding="utf-8"))["fixes"]
    found = {system for system, _hosts in detect._NAME_ONLY}
    found |= set(detect._NOT_READ) | set(detect.JS_ONLY)
    found |= {seed["ats"] for seed in seeds if seed.get("ats")}
    found |= {
        fix[key] for fix in fixes if fix["field"] == "ats" for key in ("was", "now") if fix[key]
    }
    return found - set(ATS_KINDS) - {"unknown"}


def test_every_system_code_has_a_name() -> None:
    assert {"own_site", "oracle", "zoho", "freshteam", "successfactors"} <= system_codes()
    source = REASONS_TS.read_text(encoding="utf-8")
    assert missing(source, "SYSTEM_NAMES", system_codes()) == set()


@pytest.mark.parametrize("code", ["freshteam", "own_site", "oracle"])
def test_a_removed_system_name_is_reported(code: str) -> None:
    source = REASONS_TS.read_text(encoding="utf-8")
    without = "\n".join(
        row for row in source.splitlines() if not row.strip().startswith(f"{code}:")
    )
    assert missing(without, "SYSTEM_NAMES", system_codes()) == {code}


# ---------------------------------------------------------------- labels and test lists

FIELDS = {
    "job_status": schemas_jobs.JobOut.model_fields["status"].annotation,
    "line_status": schemas_jobs.RunCompanyLine.model_fields["status"].annotation,
    "origin": schemas_jobs.CompanyOut.model_fields["origin"].annotation,
    "resume_status": schemas.ResumeOut.model_fields["status"].annotation,
}
LABEL_TABLES = [
    (LABELS_TS, "SOURCE_LABEL", SOURCE_KINDS),
    (LABELS_TS, "RUN_STATUS_LABEL", get_args(schemas_jobs.RunStatusOut)),
    (LABELS_TS, "TRIGGER_LABEL", get_args(schemas_jobs.TriggerOut)),
    (LABELS_TS, "CHECK_LABEL", get_args(schemas_jobs.CheckStatus)),
    (LABELS_TS, "WATCH_LABEL", get_args(schemas_jobs.Watch)),
    (LABELS_TS, "JOB_STATUS_LABEL", get_args(FIELDS["job_status"])),
    (LABELS_TS, "WORKPLACE_LABEL", get_args(schemas_jobs.WorkplaceOut)),
    (LABELS_TS, "TRACKER_LABEL", get_args(TrackerStatus)),
    (REASONS_TS, "PREFIX", get_args(FIELDS["line_status"])),
    (REASONS_TS, "PROBE_LABEL", get_args(ProbeStatus)),
]


@pytest.mark.parametrize(
    ("path", "name", "backend"), LABEL_TABLES, ids=[t[1] for t in LABEL_TABLES]
)
def test_each_label_table_has_exactly_the_backend_codes(
    path: Path, name: str, backend: tuple[str, ...]
) -> None:
    source = path.read_text(encoding="utf-8")
    assert backend and set(table(source, name)) == set(backend)
    assert missing(source, name, set(backend)) == set()


def test_the_source_labels_are_the_names_the_api_gives() -> None:
    labels = table(LABELS_TS.read_text(encoding="utf-8"), "SOURCE_LABEL")
    assert {info.kind: f'"{info.label}"' for info in ADAPTERS}.items() <= labels.items()


CODE_LISTS = {
    "SOURCE_KINDS": SOURCE_KINDS,
    "RUN_STATUSES": get_args(schemas_jobs.RunStatusOut),
    "TRIGGERS": get_args(schemas_jobs.TriggerOut),
    "LINE_STATUSES": get_args(FIELDS["line_status"]),
    "CHECK_STATUSES": get_args(schemas_jobs.CheckStatus),
    "WATCHES": get_args(schemas_jobs.Watch),
    "JOB_STATUSES": get_args(FIELDS["job_status"]),
    "WORKPLACES": get_args(schemas_jobs.WorkplaceOut),
    "COUNTRIES": get_args(schemas_jobs.Country),
    "DECISIONS": get_args(Decision),
    "TRACKER_STATUSES": get_args(TrackerStatus),
    "PROBE_STATUSES": get_args(ProbeStatus),
    "PROBE_NOTES": (feed_finder.NOTE_REQUEST_LIMIT, feed_finder.NOTE_TIME_LIMIT),
    "RESUME_STATUSES": get_args(FIELDS["resume_status"]),
    "REGIONS": get_args(Region),
    "ORIGINS": get_args(FIELDS["origin"]),
    "CATEGORIES": get_args(Category),
    "NEEDS_CHECK_KINDS": tuple(NEEDS_CHECK),
    "FAILED_KINDS": tuple(FAILED),
    "SKIPPED_KINDS": codes.SKIP_KINDS,
    "RUN_LEVEL_KINDS": codes.RUN_ERROR_KINDS,
    "SYSTEM_CODES": tuple(system_codes()),
}


@pytest.mark.parametrize("name", CODE_LISTS)
def test_each_code_list_of_the_frontend_tests_equals_the_backend(name: str) -> None:
    source = CODES_TS.read_text(encoding="utf-8")
    match = re.search(rf"export const {name} = \[(.*?)\]", source, re.DOTALL)
    assert match is not None, f"codes.ts has no list {name}"
    listed = re.findall(r'"([^"]+)"', match.group(1))
    assert len(listed) == len(set(listed)) and CODE_LISTS[name]
    assert set(listed) == set(CODE_LISTS[name])


def test_the_run_types_and_the_api_types_hold_the_same_codes() -> None:
    assert get_args(run.RunStatus) == get_args(schemas_jobs.RunStatusOut)
    assert get_args(run.Trigger) == get_args(schemas_jobs.TriggerOut)
    assert get_args(run.LineStatus) == get_args(FIELDS["line_status"])
    assert set(get_args(run.LockStatus)) <= set(get_args(run.RunStatus))


# ---------------------------------------------------------------- the backend writes only these


def _strings(node: ast.expr) -> list[str]:
    """The string literals an expression can give (`a or b` and `a if b else c` give two)."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.BoolOp):
        return [text for value in node.values for text in _strings(value)]
    if isinstance(node, ast.IfExp):
        return _strings(node.body) + _strings(node.orelse)
    return []


def written_kinds(source: str) -> list[str]:
    """Every string literal written as a kind: error_kind=..., x.error_kind = ..., add_error(...),
    FetchError(...), {"error_kind": ...}, and the "kind" of a run error ({"slug", "kind"})."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            found += [s for k in node.keywords if k.arg == "error_kind" for s in _strings(k.value)]
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in ("add_error", "FetchError") and node.args:
                found += _strings(node.args[0])
        elif isinstance(node, ast.Assign):
            if any(getattr(target, "attr", "") == "error_kind" for target in node.targets):
                found += _strings(node.value)
        elif isinstance(node, ast.Dict):
            keys = [key.value if isinstance(key, ast.Constant) else None for key in node.keys]
            for key, value in zip(keys, node.values, strict=True):
                if key == "error_kind" or (key == "kind" and "slug" in keys):
                    found += _strings(value)
    return found


PACKAGE = Path(jobhunter.__file__).resolve().parent
WRITERS = sorted(
    path
    for part in ("sources", "pipeline", "api", "tracker")
    for path in (PACKAGE / part).glob("*.py")
)


def test_no_module_writes_a_kind_that_is_not_in_the_list() -> None:
    written = {path.name: written_kinds(path.read_text(encoding="utf-8")) for path in WRITERS}
    assert sum(len(kinds) for kinds in written.values()) > 30  # the reader finds them
    known = set(codes.every_kind())
    assert {name: set(k) - known for name, k in written.items() if set(k) - known} == {}


def test_run_py_writes_its_kinds_only_by_name() -> None:
    """A bare string in run.py could be a new code nobody gave words to."""
    assert written_kinds((PACKAGE / "pipeline" / "run.py").read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "line",
    [
        'tally.add_error("brand_new")',
        '_Line("a", None, "skipped", error_kind="brand_new")',
        'run.errors = [{"slug": None, "kind": "brand_new"}]',
        'x = {"slug": line.slug, "kind": line.error_kind or "brand_new"}',
        'result.error_kind = "brand_new" if gone else None',
        'result.model_copy(update={"error_kind": "brand_new"})',
        'raise FetchError("brand_new", 404)',
    ],
)
def test_a_bare_kind_is_found(line: str) -> None:
    assert written_kinds(line) == ["brand_new"]
