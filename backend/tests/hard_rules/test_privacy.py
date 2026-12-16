"""Hard rule 6: personal data and secrets stay out of the repository and out of logs."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import PurePosixPath

import pytest

from jobhunter.logging_setup import setup_logging
from tests.hard_rules.common import ROOT, committable_files, read_text_or_none, tracked_files

REQUIRED_IGNORES = ("data/", ".env", "credentials.json", "token.json")
KEY_VARIABLES = ("GROQ_API_KEY", "GEMINI_API_KEY")

# Built from pieces so this file does not contain a key-looking literal itself.
SECRET_PATTERNS = {
    "groq key": re.compile(r"(?<![A-Za-z0-9_])gsk_[A-Za-z0-9]{20,}"),
    "google key": re.compile(r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{30,}"),
    "private key": re.compile("-----BEGIN " + r"(?:[A-Z]+ )?PRIVATE KEY"),
}


def secret_kinds(text: str) -> list[str]:
    """Names of the secret patterns found in text."""
    return [name for name, pattern in SECRET_PATTERNS.items() if pattern.search(text)]


# A name ending in API_KEY, _TOKEN or _SECRET assigned a long literal (= or :, optional quotes).
ASSIGNMENT = re.compile(
    r"""(?:API_KEY|_TOKEN|_SECRET)\w*["']?\s*[:=]\s*["']?(?P<value>[A-Za-z0-9._-]{24,})(?![A-Za-z0-9._-])""",
    re.IGNORECASE,
)
# Obvious fakes used in tests: a value containing one of these words is not a real secret.
FAKE_MARKERS = ("fake", "test", "example", "dummy", "leakcheck", "xxx")


def assigned_secret_values(text: str) -> list[str]:
    """Long literals (letters and digits) assigned to API_KEY, _TOKEN or _SECRET names."""
    found = []
    for match in ASSIGNMENT.finditer(text):
        value = match.group("value")
        lowered = value.lower()
        has_both = any(c.isalpha() for c in value) and any(c.isdigit() for c in value)
        if has_both and not any(marker in lowered for marker in FAKE_MARKERS):
            found.append(value)
    return found


def _require(files: list[str] | None) -> list[str]:
    if files is None:
        pytest.skip("git is not available here")
    assert files is not None
    return files


def test_gitignore_lists_private_paths() -> None:
    lines = {
        line.strip()
        for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    missing = [entry for entry in REQUIRED_IGNORES if entry not in lines]
    assert missing == []


def test_git_tracks_no_private_files() -> None:
    files = _require(tracked_files())
    assert files, "git reports no tracked files"
    bad = [path for path in files if path.startswith("data/")]
    bad += [
        path
        for path in files
        if PurePosixPath(path).name.startswith(".env") and path != ".env.example"
    ]
    bad += [
        path for path in files if PurePosixPath(path).name in ("credentials.json", "token.json")
    ]
    assert bad == []


def test_git_would_not_commit_private_files() -> None:
    """Same check on untracked files that are not ignored: a missing ignore rule shows here."""
    files = _require(committable_files())
    bad = [path for path in files if path.startswith("data/") or path in (".env", "token.json")]
    bad += [path for path in files if PurePosixPath(path).name == "credentials.json"]
    assert bad == []


def test_pdfs_only_in_fixture_folder() -> None:
    files = _require(committable_files())
    bad = [
        path
        for path in files
        if path.lower().endswith(".pdf") and not path.startswith("backend/tests/fixtures/")
    ]
    assert bad == []


def test_secret_scanner_self_test() -> None:
    assert secret_kinds("key=gsk_" + "a1" * 12) == ["groq key"]
    assert secret_kinds("AIza" + "Sy" * 20) == ["google key"]
    assert secret_kinds("-----BEGIN " + "PRIVATE KEY-----") == ["private key"]
    assert secret_kinds("-----BEGIN " + "RSA PRIVATE KEY-----") == ["private key"]
    assert secret_kinds("gsk_short and AIzaShort and BEGIN PUBLIC KEY") == []
    assert secret_kinds("GROQ_API_KEY=") == []


def test_assignment_scanner_self_test() -> None:
    long_value = "a1b2c3d4" * 4
    assert assigned_secret_values(f"MY_API_KEY={long_value}") == [long_value]
    assert assigned_secret_values(f'"service_token": "{long_value}"') == [long_value]
    assert assigned_secret_values(f"CLIENT_SECRET = '{long_value}'") == [long_value]
    assert assigned_secret_values("MY_API_KEY=" + "abcdefgh" * 4) == []  # no digits
    assert assigned_secret_values("MY_API_KEY=a1b2c3") == []  # too short
    assert assigned_secret_values("MY_API_KEY=" + "0123456789" * 3) == []  # no letters
    assert assigned_secret_values("OTHER_NAME=" + long_value) == []
    for fake in ("fake", "test", "example", "dummy", "LEAKCHECK", "xxx"):
        assert assigned_secret_values(f"MY_API_KEY={fake}-{long_value}") == []


def test_no_committable_file_assigns_a_long_secret_literal() -> None:
    files = _require(committable_files())
    leaks = []
    for relative in files:
        text = read_text_or_none(ROOT / relative)
        if text is not None and assigned_secret_values(text):
            leaks.append(relative)
    assert leaks == []


def test_no_tracked_file_holds_an_api_key() -> None:
    files = _require(committable_files())
    leaks = []
    for relative in files:
        text = read_text_or_none(ROOT / relative)
        if text is not None and secret_kinds(text):
            leaks.append(f"{relative}: {secret_kinds(text)}")
    assert leaks == []


def test_env_example_has_no_key_values() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name, _, value = stripped.partition("=")
            values[name.strip()] = value.strip()
    for name in KEY_VARIABLES:
        assert name in values, f"{name} should be listed in .env.example"
        assert values[name] == "", f"{name} must have no value in .env.example"
    secret_like = [n for n, v in values.items() if v and re.search(r"KEY|SECRET|TOKEN", n)]
    assert secret_like == []


@pytest.fixture
def log_root() -> Iterator[logging.Logger]:
    """Root logger with its handlers and level restored afterwards."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield root
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
    root.setLevel(level)


def test_log_stream_never_shows_email_or_phone(
    log_root: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_logging("INFO")
    logger = logging.getLogger("jobhunter.privacy_test")
    logger.info("contact asha.mehta@example.com or +91 90000 00000")
    logger.info("args %s and %s", "asha.mehta@example.com", "90000 00000")
    try:
        raise ValueError("failed for asha.mehta@example.com")
    except ValueError:
        logger.exception("boom for %s", "+91 90000 00000")
    out = capsys.readouterr().out
    lines = [json.loads(line) for line in out.splitlines() if line.strip()]
    assert len(lines) == 3
    assert "asha.mehta" not in out
    assert "example.com" not in out
    assert "90000" not in out
    assert "[email]" in lines[0]["message"]
    assert "[phone]" in lines[0]["message"]
