"""Build the made-up fixture resume as a real PDF (with link annotations) at test time."""

from __future__ import annotations

from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "resume"
FIXTURE_TEXT = FIXTURE_DIR / "asha_mehta.txt"
FIXTURE_LINKS = [
    "mailto:asha.mehta@example.com",
    "https://www.linkedin.com/in/asha-mehta-example",
    "https://github.com/asha-mehta-example",
]

_FONT = "FixtureVera"
_SYMBOL = "Symbol"  # standard PDF font; carries the arrow glyph that Vera lacks
_ARROW = "→"
_SIZE = 8
_LEFT = 36
_TOP = 800
_LEADING = 13


def fixture_text() -> str:
    """The expected pypdf extraction of the fixture resume."""
    return FIXTURE_TEXT.read_text(encoding="utf-8")


def _register_font() -> None:
    if _FONT not in pdfmetrics.getRegisteredFontNames():
        vera = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
        pdfmetrics.registerFont(TTFont(_FONT, str(vera)))


def _draw_line(canvas: Canvas, line: str, y: float) -> None:
    """Draw one line; the arrow is drawn in the Symbol font, the rest in Vera."""
    text = canvas.beginText(_LEFT, y)
    for n, part in enumerate(line.split(_ARROW)):
        if n:
            text.setFont(_SYMBOL, _SIZE)
            text.textOut(_ARROW)
        text.setFont(_FONT, _SIZE)
        text.textOut(part)
    canvas.drawText(text)


def _link_box(canvas: Canvas, line: str, label: str, y: float) -> tuple[float, float, float, float]:
    """Rectangle around the first occurrence of label in the line."""
    before = line.split(label, 1)[0]
    x1 = _LEFT + canvas.stringWidth(before, _FONT, _SIZE)
    x2 = x1 + canvas.stringWidth(label, _FONT, _SIZE)
    return (x1, y - 2, x2, y + _SIZE)


def build_fixture_pdf(path: Path) -> Path:
    """Write the fixture resume to path: one PDF line per text line, plus three link annotations."""
    _register_font()
    canvas = Canvas(str(path), pagesize=A4)
    # Each label is linked where it first appears: the email, "Linkedin", "Projects GitHub".
    pending = dict(
        zip(("asha.mehta@example.com", "Linkedin", "GitHub"), FIXTURE_LINKS, strict=True)
    )
    for n, line in enumerate(fixture_text().splitlines()):
        y = _TOP - n * _LEADING
        _draw_line(canvas, line, y)
        for label in [label for label in pending if label in line]:
            canvas.linkURL(pending.pop(label), _link_box(canvas, line, label, y), relative=0)
    canvas.save()
    return path
