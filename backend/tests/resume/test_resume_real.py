"""Local-only acceptance test on the owner's real resume. Asserts structure only, never text."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobhunter.resume import extract_pdf_links, extract_pdf_text, parse_resume, verify_grounding

REAL_RESUME = Path(__file__).resolve().parents[3] / "data" / "resume" / "master_resume.pdf"

pytestmark = pytest.mark.skipif(not REAL_RESUME.exists(), reason="real resume not present")


def test_real_resume_structure() -> None:
    text = extract_pdf_text(REAL_RESUME)
    links = extract_pdf_links(REAL_RESUME)
    result = parse_resume(text, links)
    bank = result.facts

    assert result.warnings == []
    assert all((bank.contact.name, bank.contact.email, bank.contact.phone, bank.contact.location))
    assert len(bank.education) == 2
    assert all(e.institution and e.degree and e.end and e.cgpa for e in bank.education)
    assert [len(e.bullets) for e in bank.experience] == [2]
    assert [len(p.bullets) for p in bank.projects] == [4, 3, 2]
    assert all(len(p.tools) >= 5 for p in bank.projects)
    assert len(bank.skills) == 8
    assert len(bank.contact.languages) == 3
    link_texts = [f.text for f in bank.contact.links]
    assert sum(t.startswith("mailto:") for t in link_texts) == 1
    assert sum(not t.startswith("mailto:") for t in link_texts) >= 2
    assert verify_grounding(bank.iter_facts(), text, links) == []
