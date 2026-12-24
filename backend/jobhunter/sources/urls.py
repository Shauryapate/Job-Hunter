"""Pure URL helpers shared by detect.py and the feed adapters (no request, no other module).

Adapter modules may import this file but never detect.py (design 2.2 D: no import cycles).
"""

from __future__ import annotations

import contextlib
import re
from typing import Final
from urllib.parse import parse_qs, unquote, urlsplit

from jobhunter.sources.base import UrlParts

TOKEN_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
JOB_ID_RE: Final = re.compile(r"^[A-Za-z0-9-]{1,100}$")
# First path segments that are a system's own pages, never a board name.
RESERVED_FIRST_SEGMENTS: Final = frozenset(
    {"embed", "v1", "api", "posting-api", "static", "assets"}
)


def split_url(url: str) -> UrlParts | None:
    """(host, path segments, query) of an http(s) URL, or None."""
    text = url.strip()
    if text.startswith("//"):
        text = "https:" + text
    try:
        parts = urlsplit(text)
        host = ascii_host(parts.hostname or "")
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    segments = [unquote(part) for part in parts.path.split("/") if part]
    return host, segments, parse_qs(parts.query)


def ascii_host(host: str) -> str:
    """The host as it is sent: IDNA maps full-width letters and the dots 。．｡ to ASCII.

    A host IDNA cannot encode (an empty or too long label) is only lower-cased.
    """
    with contextlib.suppress(UnicodeError):
        host = host.encode("idna").decode("ascii")
    return host.lower().rstrip(".")


def first_segment(segments: list[str]) -> str | None:
    """The first path segment when it can be a board name (not reserved, a valid token)."""
    if segments and segments[0].lower() not in RESERVED_FIRST_SEGMENTS:
        return segments[0] if TOKEN_RE.match(segments[0]) else None
    return None
