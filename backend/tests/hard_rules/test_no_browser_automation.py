"""Hard rules 3 and 4: no browser automation packages, no imports of them."""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from typing import Any

import pytest

from tests.hard_rules.common import BACKEND_SRC, ROOT, read_text_or_none, source_files

BANNED = (
    "playwright",
    "selenium",
    "puppeteer",
    "pyppeteer",
    "mechanize",
    "undetected_chromedriver",
    "undetected-chromedriver",
    "robobrowser",
    "splinter",
    "webdriver",
    "webdriverio",
    "chromedriver",
    "geckodriver",
    "cypress",
    "testcafe",
    "nightmare",
    "nodriver",
    "zendriver",
    "mechanicalsoup",
    "pydoll",
    "drissionpage",
    "botasaurus",
    "chrome-remote-interface",
    "chrome_remote_interface",
    "taiko",
    "nightwatch",
    "@wdio",
    "helium",
    "seleniumbase",
    "requests-html",
    "requests_html",
    "camoufox",
    "patchright",
    "browser-use",
    "browser_use",
    "pyautogui",
    "pywinauto",
    "phantomjs",
)
BANNED_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(name) for name in BANNED) + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
TEXT_SCANNED_FILES = ("pyproject.toml", "uv.lock", "frontend/package.json")
LOCK_FILE = "frontend/package-lock.json"
PEER_SECTIONS = ("peerDependencies", "peerDependenciesMeta")


def banned_names_in_text(text: str) -> list[str]:
    """Banned package names that appear as whole words in text."""
    return sorted({match.group(0).lower() for match in BANNED_PATTERN.finditer(text)})


def _walk(node: Any, path: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], str, bool]]:
    """Yield (json path, text, is_key) for every string key and string value."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield (*path, key), key, True
            yield from _walk(value, (*path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, (*path, str(index)))
    elif isinstance(node, str):
        yield path, node, False


def _is_installed(packages: dict[str, Any], name: str) -> bool:
    suffix = f"node_modules/{name}"
    return any(key == suffix or key.endswith(f"/{suffix}") for key in packages)


def _is_optional_peer(entry: dict[str, Any], name: str) -> bool:
    meta = entry.get("peerDependenciesMeta")
    if not isinstance(meta, dict) or not isinstance(meta.get(name), dict):
        return False
    return bool(meta[name].get("optional") is True)


def _allowed_peer_mention(doc: dict[str, Any], path: tuple[str, ...], is_key: bool) -> bool:
    """True only for the name of an optional peer that is not installed anywhere."""
    if not (is_key and len(path) == 4 and path[0] == "packages" and path[2] in PEER_SECTIONS):
        return False
    packages = doc["packages"]
    entry = packages.get(path[1])
    if not path[1] or not isinstance(entry, dict):
        return False
    return _is_optional_peer(entry, path[3]) and not _is_installed(packages, path[3])


def lock_file_mentions(text: str) -> tuple[list[str], list[str]]:
    """Return (flagged, allowed) JSON paths of banned words in an npm lock file.

    Raises ValueError when the text is not a lock file this scanner understands.
    """
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"lock file is not valid JSON: {error}") from error
    if not isinstance(doc, dict) or not isinstance(doc.get("packages"), dict):
        raise ValueError("lock file has no packages map")
    flagged: list[str] = []
    allowed: list[str] = []
    for path, content, is_key in _walk(doc, ()):
        if banned_names_in_text(content):
            target = allowed if _allowed_peer_mention(doc, path, is_key) else flagged
            target.append(("key " if is_key else "value ") + " / ".join(path))
    return flagged, allowed


def lock_file_problems(text: str) -> list[str]:
    """Banned mentions in a lock file, or one message when the file cannot be read."""
    try:
        return lock_file_mentions(text)[0]
    except ValueError as error:
        return [str(error)]


def banned_imports(source: str) -> list[str]:
    """Banned modules imported by python source."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return [name for name in found if banned_names_in_text(name.split(".")[0])]


@pytest.mark.parametrize(
    "text",
    [
        'dependencies = ["playwright>=1.40"]',
        'name = "selenium"',
        '"puppeteer": "^22.0.0"',
        '"puppeteer-core": "1.0.0"',
        "pyppeteer",
        "undetected_chromedriver",
        "robobrowser==0.5",
        "splinter",
        "mechanize",
    ],
)
def test_text_scanner_flags_bad_dependency(text: str) -> None:
    assert banned_names_in_text(text)


@pytest.mark.parametrize("name", [n for n in BANNED if n.isalpha()])
def test_text_scanner_flags_every_banned_name(name: str) -> None:
    assert banned_names_in_text(f'"{name}": "1"') == [name]


@pytest.mark.parametrize("name", BANNED)
@pytest.mark.parametrize(
    "shape",
    ['"{}": "^1.0.0"', "{}>=1.0", 'name = "{}"', '"node_modules/{}/cli"', "import {}"],
)
def test_text_scanner_flags_every_name_in_every_shape(name: str, shape: str) -> None:
    assert name.lower() in banned_names_in_text(shape.format(name.upper())), shape.format(name)


@pytest.mark.parametrize(
    "text",
    [
        'name = "httpx"',
        "spliting",
        "seleniumish-not",
        "react",
        "heliumx",
        "taikoo",
        "nodrivers",
        "pydolly",
        "@wdiox",
        "requests-htmlx",
        "browser-user",
    ],
)
def test_text_scanner_ignores_other_names(text: str) -> None:
    # Letters glued to a name make it another word, so it is not the package.
    assert banned_names_in_text(text) == []


@pytest.mark.parametrize("relative", (*TEXT_SCANNED_FILES, LOCK_FILE))
def test_banned_name_hits_per_dependency_file(relative: str) -> None:
    """Print raw hit counts, so a reviewer sees the new names cause no false hit."""
    text = read_text_or_none(ROOT / relative, max_bytes=20_000_000)
    assert text is not None
    hits = [match.group(0).lower() for match in BANNED_PATTERN.finditer(text)]
    print(f"{relative}: {len(hits)} raw hits {sorted(set(hits))}")
    if relative != LOCK_FILE:
        assert hits == []


@pytest.mark.parametrize(
    "source",
    [
        "import playwright",
        "from playwright.sync_api import sync_playwright",
        "import selenium.webdriver as wd",
        "from pyppeteer import launch",
        "import mechanize",
        "import nodriver as uc",
        "import zendriver",
        "import mechanicalsoup",
        "from pydoll.browser import Chrome",
        "from DrissionPage import ChromiumPage",
        "from botasaurus.browser import browser",
        "import chrome_remote_interface",
        "from helium import start_chrome",
        "from seleniumbase import SB",
        "from requests_html import HTMLSession",
        "from camoufox.sync_api import Camoufox",
        "from patchright.sync_api import sync_playwright",
        "from browser_use import Agent",
        "import pyautogui",
        "from pywinauto import Application",
        "import splinter",
        "import undetected_chromedriver as uc",
    ],
)
def test_import_scanner_flags_bad_import(source: str) -> None:
    assert banned_imports(source)


def test_import_scanner_ignores_good_import() -> None:
    assert banned_imports("import httpx\nfrom pathlib import Path\n") == []


@pytest.mark.parametrize("relative", TEXT_SCANNED_FILES)
def test_dependency_files_are_clean(relative: str) -> None:
    text = read_text_or_none(ROOT / relative, max_bytes=20_000_000)
    assert text is not None, f"{relative} must exist"
    assert banned_names_in_text(text) == []


def test_npm_lock_file_is_clean() -> None:
    text = read_text_or_none(ROOT / LOCK_FILE, max_bytes=20_000_000)
    assert text is not None, f"{LOCK_FILE} must exist"
    assert lock_file_problems(text) == []


def test_real_lock_file_allows_only_optional_peer_mentions_under_vitest() -> None:
    text = read_text_or_none(ROOT / LOCK_FILE, max_bytes=20_000_000)
    assert text is not None
    flagged, allowed = lock_file_mentions(text)
    print("allowed lock paths:", allowed)
    assert flagged == []
    assert allowed
    prefix = "key packages / node_modules/vitest / peer"
    assert all(line.startswith(prefix) for line in allowed)


def _lock(packages: dict[str, Any] | None = None, root: dict[str, Any] | None = None) -> str:
    base: dict[str, Any] = {"": root or {"name": "app"}}
    base.update(packages or {})
    return json.dumps({"lockfileVersion": 3, "packages": base})


def _vitest(optional: bool | None = True) -> dict[str, Any]:
    peer = "selenium-webdriver"
    entry: dict[str, Any] = {"version": "1.0.0", "peerDependencies": {peer: "*"}}
    if optional is not None:
        entry["peerDependenciesMeta"] = {peer: {"optional": optional}}
    return {"node_modules/vitest": entry}


def test_lock_scanner_flags_installed_playwright() -> None:
    assert lock_file_problems(_lock({"node_modules/playwright": {"version": "1.0.0"}}))


def test_lock_scanner_flags_dev_dependency_on_puppeteer() -> None:
    root = {"name": "app", "devDependencies": {"puppeteer": "^1"}}
    assert lock_file_problems(_lock(root=root))


@pytest.mark.parametrize("section", ["dependencies", "optionalDependencies"])
def test_lock_scanner_flags_dependency_of_installed_entry(section: str) -> None:
    assert lock_file_problems(_lock({"node_modules/tool": {section: {"cypress": "1"}}}))


def test_lock_scanner_flags_required_peer() -> None:
    assert lock_file_problems(_lock(_vitest(optional=False)))
    assert lock_file_problems(_lock(_vitest(optional=None)))


def test_lock_scanner_flags_optional_peer_that_is_installed() -> None:
    top = _vitest() | {"node_modules/selenium-webdriver": {"version": "1"}}
    assert lock_file_problems(_lock(top))
    nested = _vitest() | {"node_modules/x/node_modules/selenium-webdriver": {"version": "1"}}
    assert lock_file_problems(_lock(nested))


def test_lock_scanner_allows_optional_peer_that_is_not_installed() -> None:
    flagged, allowed = lock_file_mentions(_lock(_vitest()))
    assert flagged == []
    assert len(allowed) == 2


def test_lock_scanner_flags_banned_word_in_unexpected_places() -> None:
    url = {"node_modules/a": {"resolved": "https://example.com/playwright/a.tgz"}}
    assert lock_file_problems(_lock(url))
    binary = {"node_modules/a": {"version": "1", "bin": {"chromedriver": "bin.js"}}}
    assert lock_file_problems(_lock(binary))
    assert lock_file_problems(json.dumps({"packages": {"": {}}, "note": "uses nightmare"}))


def test_lock_scanner_never_allows_peer_mention_in_root_entry() -> None:
    root = {"name": "a", "peerDependencies": {"playwright": "*"}}
    assert lock_file_problems(_lock(root=root))


@pytest.mark.parametrize("text", ["{not json", "[]", json.dumps({"lockfileVersion": 3})])
def test_lock_scanner_fails_clearly_on_bad_file(text: str) -> None:
    problems = lock_file_problems(text)
    assert len(problems) == 1
    assert "lock file" in problems[0]


def test_backend_source_never_imports_browser_automation() -> None:
    files = source_files(BACKEND_SRC, (".py",))
    assert files
    problems = {
        str(path.relative_to(BACKEND_SRC)): banned_imports(path.read_text(encoding="utf-8"))
        for path in files
        if banned_imports(path.read_text(encoding="utf-8"))
    }
    assert problems == {}
