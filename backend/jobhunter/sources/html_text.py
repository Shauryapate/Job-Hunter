"""HTML to plain text for job descriptions (ARCHITECTURE section 12.2).

Blocks become lines, list items start with "• ", and page furniture (script, style, nav, header,
footer, form) is dropped. The text is cleaned (sources/base.clean_text, ADR-012 point 8) before it
is parsed, and the result again (NFC across tags), then cut to ``max_chars``.
"""

from __future__ import annotations

import re
from typing import Final

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString

from jobhunter.sources.base import CONTROL_SPACE, clean_text

_DROPPED: Final[tuple[str, ...]] = (
    "script",
    "style",
    "noscript",
    "template",
    "nav",
    "header",
    "footer",
    "form",
    "head",
)
_BLOCKS: Final[tuple[str, ...]] = (
    "p",
    "div",
    "section",
    "article",
    "main",
    "aside",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "tr",
    "table",
    "blockquote",
    "pre",
    "dl",
    "dt",
    "dd",
    "hr",
    "br",
)
_SPACES = re.compile(r"\s+")


def _clean_soup(html: str) -> BeautifulSoup:
    """The parsed page, cleaned first (clean_text): lxml cannot read a lone surrogate."""
    soup = BeautifulSoup(clean_text(html, keep=CONTROL_SPACE), "lxml")
    for tag in soup.find_all(_DROPPED):
        tag.decompose()
    return soup


def _render(root: Tag, max_chars: int) -> str:
    """Mark the block boundaries inside root, then read its text line by line."""
    for node in list(root.find_all(string=True)):
        if type(node) is not NavigableString:  # comments, CDATA, doctype
            node.extract()
        else:
            node.replace_with(NavigableString(_SPACES.sub(" ", node)))
    for tag in list(root.find_all(_BLOCKS)):
        if tag.name == "li":
            tag.insert(0, NavigableString("\n• "))
        tag.insert(0, NavigableString("\n"))
        tag.append(NavigableString("\n"))
    lines = (" ".join(line.split()) for line in root.get_text().split("\n"))
    kept = [line for line in lines if line and line != "•"]
    return clean_text("\n".join(kept), keep="\n")[: max(max_chars, 0)].rstrip()


def html_to_text(html: str, max_chars: int) -> str:
    """Plain text of an HTML fragment or page, at most ``max_chars`` characters."""
    if not html.strip():
        return ""
    soup = _clean_soup(html)
    return _render(soup, max_chars)


def main_text(html: str, max_chars: int) -> str:
    """Plain text of the first <main> or <article> element, else of the whole body."""
    if not html.strip():
        return ""
    soup = _clean_soup(html)
    root = soup.find("main") or soup.find("article") or soup.body or soup
    return _render(root, max_chars)
