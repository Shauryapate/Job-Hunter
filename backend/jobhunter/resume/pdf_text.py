"""Read the text and the link targets of a resume PDF with pypdf."""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.generic import DictionaryObject

# pypdf log lines can quote bytes of the file (for example "invalid pdf header: b'...'"),
# and those bytes may be resume text. Broken files surface as exceptions, so mute them.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)

# Limits for a resume PDF. A resume is one or two pages; a large or tricky file could
# otherwise keep the parser busy for minutes (a 50-page file took 94 s in the Phase 0 QC).
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 5
MAX_TEXT_CHARS = 200_000


class PdfTooLarge(ValueError):
    """The PDF is over a page or text limit. The message is plain and safe to show."""


def extract_pdf_text(path: Path) -> str:
    """Return the text of every page, one physical line per line, trailing spaces removed.

    Wrapped lines are kept as they are; the parser joins them. Raises pypdf errors
    for files that are not readable PDFs.
    """
    return _text(PdfReader(path))


def extract_pdf_links(path: Path) -> list[str]:
    """Return the URI targets of all link annotations (including mailto:), in order, no repeats."""
    return _links(PdfReader(path))


def read_pdf_bytes(
    content: bytes, *, max_pages: int = MAX_PDF_PAGES, max_chars: int = MAX_TEXT_CHARS
) -> tuple[str, list[str]]:
    """Text and links of one in-memory PDF, so both always come from the same bytes.

    Raises PdfTooLarge when the file has more than max_pages pages (checked before any text
    is extracted) or more than max_chars characters of text.
    """
    reader = PdfReader(BytesIO(content))
    pages = len(reader.pages)
    if pages > max_pages:
        raise PdfTooLarge(
            f"The PDF has {pages} pages. A resume can have at most {max_pages} pages."
        )
    return _text(reader, max_chars), _links(reader)


def _text(reader: PdfReader, max_chars: int | None = None) -> str:
    lines: list[str] = []
    size = 0
    for page in reader.pages:
        page_text = page.extract_text() or ""
        size += len(page_text)
        if max_chars is not None and size > max_chars:
            raise PdfTooLarge(
                f"The PDF holds too much text. A resume can have at most {max_chars:,} characters."
            )
        lines.extend(line.rstrip() for line in page_text.splitlines())
    return "\n".join(lines)


def _links(reader: PdfReader) -> list[str]:
    links: list[str] = []
    for page in reader.pages:
        for annot_ref in page.get("/Annots") or []:
            uri = _annotation_uri(annot_ref.get_object())
            if uri and uri not in links:
                links.append(uri)
    return links


def _annotation_uri(annot: object) -> str:
    """Return the URI of a link annotation, or "" when it has none."""
    if not isinstance(annot, DictionaryObject) or annot.get("/Subtype") != "/Link":
        return ""
    action = annot.get("/A")
    if action is None:
        return ""
    action = action.get_object()
    if not isinstance(action, DictionaryObject) or action.get("/S") != "/URI":
        return ""
    return str(action.get("/URI", "")).strip()
