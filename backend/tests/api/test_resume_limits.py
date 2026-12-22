"""Resume PDF limits (QC 4): too many pages or too much text is refused with a plain message."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PageObject
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from jobhunter.api import resume as resume_api
from jobhunter.config import Settings
from jobhunter.resume import pdf_text, service
from jobhunter.resume.pdf_text import (
    MAX_PDF_PAGES,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    PdfTooLarge,
    read_pdf_bytes,
)

PDF = "application/pdf"


def _pdf(pages: int, lines_per_page: int = 3, line: str = "Asha Mehta, Data Analyst") -> bytes:
    """A made-up PDF built at run time."""
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    for number in range(pages):
        text = canvas.beginText(20, 800)
        text.setFont("Helvetica", 4)
        for row in range(lines_per_page):
            text.textLine(f"{line} {number}.{row}")
        canvas.drawText(text)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def _upload(client: TestClient, content: bytes) -> tuple[int, str]:
    response = client.post("/api/resume/parse", files={"file": ("cv.pdf", content, PDF)})
    return response.status_code, response.text


def test_limits_sit_next_to_the_upload_limit() -> None:
    assert (MAX_UPLOAD_BYTES, MAX_PDF_PAGES, MAX_TEXT_CHARS) == (5 * 1024 * 1024, 5, 200_000)
    assert resume_api.MAX_UPLOAD_BYTES is MAX_UPLOAD_BYTES


def test_many_pages_are_refused_before_any_text_is_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    calls: list[int] = []
    original = PageObject.extract_text

    def counting(self: PageObject, *args: object, **kwargs: object) -> str:
        calls.append(1)
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(PageObject, "extract_text", counting)
    status, text = _upload(client, _pdf(40))
    assert status == 422
    assert "The PDF has 40 pages. A resume can have at most 5 pages." in text
    assert "Asha" not in text
    assert calls == []
    assert not (settings.data_dir / "resume" / "uploaded_resume.pdf").exists()
    assert client.get("/api/resume").status_code == 404


def test_six_pages_on_disk_are_refused(client: TestClient, settings: Settings) -> None:
    folder = settings.data_dir / "resume"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "master_resume.pdf").write_bytes(_pdf(MAX_PDF_PAGES + 1))
    response = client.post("/api/resume/parse")
    assert response.status_code == 422
    assert response.json() == {"detail": "The PDF has 6 pages. A resume can have at most 5 pages."}


def test_five_pages_are_accepted(client: TestClient) -> None:
    status, text = _upload(client, _pdf(MAX_PDF_PAGES))
    assert status == 200, text


def test_too_much_text_is_refused(client: TestClient) -> None:
    long_line = "Built dashboards and data pipelines for Acme Analytics teams " * 8
    content = _pdf(MAX_PDF_PAGES, lines_per_page=90, line=long_line)
    text, _links = read_pdf_bytes(content, max_chars=10**9)
    assert len(text) > MAX_TEXT_CHARS  # the fixture really is over the limit
    status, body = _upload(client, content)
    assert status == 422
    assert "The PDF holds too much text. A resume can have at most 200,000 characters." in body
    assert "Acme" not in body


def test_text_limit_stops_at_the_page_that_passes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def big_page(self: PageObject, *args: object, **kwargs: object) -> str:
        calls.append(1)
        return "x" * 60_000

    monkeypatch.setattr(PageObject, "extract_text", big_page)
    with pytest.raises(PdfTooLarge):
        read_pdf_bytes(_pdf(5))
    assert len(calls) == 4  # 240 000 characters after page 4: page 5 is never read


def test_read_pdf_bytes_takes_other_limits() -> None:
    content = _pdf(3)
    with pytest.raises(PdfTooLarge, match="at most 2 pages"):
        read_pdf_bytes(content, max_pages=2)
    with pytest.raises(PdfTooLarge, match="at most 10 characters"):
        read_pdf_bytes(content, max_chars=10)
    text, links = read_pdf_bytes(content)
    assert "Asha Mehta" in text and links == []


def test_service_turns_the_limit_into_resume_unreadable(tmp_path: Path) -> None:
    pdf = tmp_path / "long.pdf"
    pdf.write_bytes(_pdf(9))
    with pytest.raises(service.ResumeUnreadable, match="has 9 pages"):
        service._parse_bytes(pdf.read_bytes())
    assert pdf_text.MAX_PDF_PAGES == 5
