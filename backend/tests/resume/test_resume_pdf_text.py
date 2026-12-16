"""PDF text and link extraction on a fixture resume built with reportlab at test time."""

from __future__ import annotations

from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas

from jobhunter.resume import extract_pdf_links, extract_pdf_text, parse_resume, verify_grounding

from .pdf_builder import FIXTURE_LINKS, build_fixture_pdf, fixture_text


@pytest.fixture(scope="module")
def fixture_pdf(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture_pdf(tmp_path_factory.mktemp("resume") / "asha_mehta.pdf")


def test_pdf_text_matches_the_plain_text_fixture(fixture_pdf: Path) -> None:
    assert extract_pdf_text(fixture_pdf) == fixture_text().rstrip("\n")


def test_pdf_links_come_from_annotations(fixture_pdf: Path) -> None:
    assert extract_pdf_links(fixture_pdf) == FIXTURE_LINKS


def test_pdf_parses_like_the_text_fixture(fixture_pdf: Path) -> None:
    text = extract_pdf_text(fixture_pdf)
    links = extract_pdf_links(fixture_pdf)
    from_pdf = parse_resume(text, links)
    assert from_pdf == parse_resume(fixture_text(), FIXTURE_LINKS)
    assert from_pdf.warnings == []
    assert verify_grounding(from_pdf.facts.iter_facts(), text, links) == []


def test_links_ignore_other_annotations_and_repeats(tmp_path: Path) -> None:
    path = tmp_path / "annotations.pdf"
    canvas = Canvas(str(path))
    canvas.drawString(72, 720, "Asha Mehta")
    canvas.bookmarkPage("top")
    canvas.linkAbsolute("internal jump", "top", (72, 700, 200, 712))  # GoTo action, no URI
    canvas.textAnnotation("a sticky note", Rect=(72, 600, 90, 618))  # not a link
    canvas.linkURL("https://example.com/asha", (72, 680, 200, 692), relative=0)
    canvas.linkURL("https://example.com/asha", (72, 660, 200, 672), relative=0)
    canvas.showPage()
    canvas.drawString(72, 720, "page two")
    canvas.save()
    assert extract_pdf_links(path) == ["https://example.com/asha"]
    assert extract_pdf_text(path) == "Asha Mehta\npage two"
