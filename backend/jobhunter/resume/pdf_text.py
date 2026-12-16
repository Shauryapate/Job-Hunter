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


def extract_pdf_text(path: Path) -> str:
    """Return the text of every page, one physical line per line, trailing spaces removed.

    Wrapped lines are kept as they are; the parser joins them. Raises pypdf errors
    for files that are not readable PDFs.
    """
    return _text(PdfReader(path))


def extract_pdf_links(path: Path) -> list[str]:
    """Return the URI targets of all link annotations (including mailto:), in order, no repeats."""
    return _links(PdfReader(path))


def read_pdf_bytes(content: bytes) -> tuple[str, list[str]]:
    """Text and links of one in-memory PDF, so both always come from the same bytes."""
    reader = PdfReader(BytesIO(content))
    return _text(reader), _links(reader)


def _text(reader: PdfReader) -> str:
    lines: list[str] = []
    for page in reader.pages:
        lines.extend(line.rstrip() for line in (page.extract_text() or "").splitlines())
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
