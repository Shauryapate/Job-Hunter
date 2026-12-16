"""Hard rule 6: the name, email and phone of the owner never appear in a committable file.

The values are read from the real resume at test time. They are never written into this file,
and failure messages name only the file and the kind of data, never the value.
"""

from __future__ import annotations

import re

import pytest

from jobhunter.resume.pdf_text import extract_pdf_text
from tests.hard_rules.common import ROOT, committable_files, read_text_or_none

REAL_PDF = ROOT / "data" / "resume" / "master_resume.pdf"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE_RUN = re.compile(r"\+?\d[\d\s().-]{7,}\d")
MIN_NAME_LENGTH = 5


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def personal_markers(text: str) -> dict[str, list[str]]:
    """Name (first line), emails and phone digits found in resume text."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    name = lines[0] if lines and len(lines[0]) >= MIN_NAME_LENGTH else ""
    phones = [
        d[-10:] for d in (_digits(m.group(0)) for m in PHONE_RUN.finditer(text)) if len(d) >= 10
    ]
    return {
        "name": [name.casefold()] if name else [],
        "email": sorted({m.group(0).casefold() for m in EMAIL.finditer(text)}),
        "phone": sorted(set(phones)),
    }


def kinds_in_file(content: str, markers: dict[str, list[str]]) -> list[str]:
    """Which kinds of personal data a file's text contains."""
    lowered = content.casefold()
    hits = [k for k in ("name", "email") if any(v in lowered for v in markers[k])]
    runs = [_digits(m.group(0)) for m in PHONE_RUN.finditer(content)]
    if any(v in run for v in markers["phone"] for run in runs):
        hits.append("phone")
    return hits


def test_marker_finder_self_test() -> None:
    sample = "Asha Mehta\nasha.mehta@example.com | +91 90000 00000\nSkills"
    markers = personal_markers(sample)
    assert markers == {
        "name": ["asha mehta"],
        "email": ["asha.mehta@example.com"],
        "phone": ["9000000000"],
    }
    assert kinds_in_file("hello ASHA MEHTA, mail asha.mehta@example.com", markers) == [
        "name",
        "email",
    ]
    assert kinds_in_file("call 90000-00000 now", markers) == ["phone"]
    assert kinds_in_file("nothing here, id 123456", markers) == []


@pytest.mark.skipif(not REAL_PDF.is_file(), reason="no real resume on this machine")
def test_owner_name_email_phone_not_in_any_committable_file() -> None:
    files = committable_files()
    if files is None:
        pytest.skip("git is not available here")
    assert files is not None
    markers = personal_markers(extract_pdf_text(REAL_PDF))
    assert markers["email"], "the resume check found no email, so the check would be vacuous"
    leaks = []
    for relative in files:
        if relative.startswith("data/"):
            continue
        content = read_text_or_none(ROOT / relative)
        if content is None:
            continue
        hits = kinds_in_file(content, markers)
        if hits:
            leaks.append(f"{relative}: {', '.join(hits)}")
    assert leaks == []
