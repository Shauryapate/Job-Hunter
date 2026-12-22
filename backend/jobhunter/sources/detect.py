"""Find the hiring system behind a careers page or a job link (ARCHITECTURE section 12.2).

Greenhouse, Lever and Ashby are found with their board token, so an adapter can read them.
Other systems are found by host name only (no token). Of those, the careers reader reads none of
Workday, SmartRecruiters, Keka and Darwinbox (``not_read_system`` for one URL, ``not_read_link``
for a whole page, ADR-012 point 8); the others are named and read like any careers page.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from typing import Final
from urllib.parse import parse_qs, unquote, urlsplit

from jobhunter.sources.base import AtsKind, DetectedBoard, Region

_URL_RE: Final = re.compile(r"(?:https?:)?//[^\s\"'<>\\)(]+", re.IGNORECASE)
_TOKEN_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_JOB_ID_RE: Final = re.compile(r"^[A-Za-z0-9-]{1,100}$")
_MAX_HTML_CHARS: Final = 2_000_000

_GREENHOUSE_HOSTS: Final = frozenset(
    {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
        "job-boards.eu.greenhouse.io",
        "boards.eu.greenhouse.io",
    }
)
_GREENHOUSE_API_HOST: Final = "boards-api.greenhouse.io"
_LEVER_HOSTS: Final[dict[str, Region]] = {"jobs.lever.co": "global", "jobs.eu.lever.co": "eu"}
_ASHBY_HOSTS: Final = frozenset({"jobs.ashbyhq.com", "api.ashbyhq.com"})
_RESERVED_FIRST_SEGMENTS: Final = frozenset(
    {"embed", "v1", "api", "posting-api", "static", "assets"}
)

# Systems we only name. A host must be a subdomain of one of these suffixes.
_NAME_ONLY: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("workday", ("myworkdayjobs.com", "myworkdaysite.com", "myworkday.com")),
    ("smartrecruiters", ("smartrecruiters.com",)),
    ("successfactors", ("successfactors.com", "successfactors.eu", "sapsf.com")),
    ("taleo", ("taleo.net",)),
    ("icims", ("icims.com",)),
    ("darwinbox", ("darwinbox.in", "darwinbox.com")),
    ("keka", ("keka.com",)),
    ("zohorecruit", ("zohorecruit.com", "zohorecruit.in", "zohorecruit.eu")),
    ("freshteam", ("freshteam.com",)),
    ("workable", ("workable.com",)),
    ("teamtailor", ("teamtailor.com",)),
    ("recruitee", ("recruitee.com",)),
    ("oraclecloud", ("oraclecloud.com",)),
    ("phenom", ("phenompeople.com", "phenom.com")),
    ("eightfold", ("eightfold.ai",)),
)
# Short-link hosts a system serves itself, with no subdomain: smrtr.io redirects to
# jobs.smartrecruiters.com, so asking it is already asking SmartRecruiters.
_SHORT_LINK_HOSTS: Final[dict[str, str]] = {"smrtr.io": "smartrecruiters"}
# Systems whose pages the careers reader never reads (ADR-012 point 8): no public feed we may
# use, or job lists that need JavaScript or a login.
_NOT_READ: Final = frozenset({"workday", "smartrecruiters", "keka", "darwinbox"})


def _split(url: str) -> tuple[str, list[str], dict[str, list[str]]] | None:
    """(host, path segments, query) of an http(s) URL, or None."""
    text = url.strip()
    if text.startswith("//"):
        text = "https:" + text
    try:
        parts = urlsplit(text)
        host = _ascii_host(parts.hostname or "")
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    segments = [unquote(part) for part in parts.path.split("/") if part]
    return host, segments, parse_qs(parts.query)


def _ascii_host(host: str) -> str:
    """The host as it is sent: IDNA maps full-width letters and the dots 。．｡ to ASCII.

    A host IDNA cannot encode (an empty or too long label) is only lower-cased.
    """
    with contextlib.suppress(UnicodeError):
        host = host.encode("idna").decode("ascii")
    return host.lower().rstrip(".")


def _board_from_url(url: str) -> DetectedBoard | None:
    """A supported board named by one URL (a board page, an embed script or an API link)."""
    parsed = _split(url)
    if parsed is None:
        return None
    host, segments, query = parsed
    if host in _GREENHOUSE_HOSTS:
        token = _greenhouse_token(segments, query)
        return DetectedBoard(system="greenhouse", token=token) if token else None
    if host == _GREENHOUSE_API_HOST:
        wanted = segments[2] if len(segments) > 2 and segments[:2] == ["v1", "boards"] else None
        if wanted and _TOKEN_RE.match(wanted):
            return DetectedBoard(system="greenhouse", token=wanted)
        return None
    if host in _LEVER_HOSTS:
        token = _first_segment(segments)
        if token:
            return DetectedBoard(system="lever", token=token, region=_LEVER_HOSTS[host])
        return None
    if host in _ASHBY_HOSTS:
        token = _ashby_name(segments)
        return DetectedBoard(system="ashby", token=token) if token else None
    return None


def _first_segment(segments: list[str]) -> str | None:
    if segments and segments[0].lower() not in _RESERVED_FIRST_SEGMENTS:
        return segments[0] if _TOKEN_RE.match(segments[0]) else None
    return None


def _greenhouse_token(segments: list[str], query: dict[str, list[str]]) -> str | None:
    if segments and segments[0].lower() == "embed":
        wanted = (query.get("for") or [""])[0]
        return wanted if _TOKEN_RE.match(wanted) else None
    return _first_segment(segments)


def _ashby_name(segments: list[str]) -> str | None:
    if len(segments) >= 3 and segments[:2] == ["posting-api", "job-board"]:
        return segments[2] if _TOKEN_RE.match(segments[2]) else None
    return _first_segment(segments)


def name_only_system(url: str) -> str | None:
    """The system we only name (workday, keka, ...) whose host serves this URL, or None.

    Needs no request: the host name alone decides. The vendor's own home page is not a board.
    """
    parsed = _split(url)
    if parsed is None:
        return None
    host = parsed[0]
    if host in _SHORT_LINK_HOSTS:
        return _SHORT_LINK_HOSTS[host]
    for system, suffixes in _NAME_ONLY:
        if any(host.endswith("." + suffix) for suffix in suffixes):
            return system
    return None


def not_read_system(url: str) -> str | None:
    """workday, smartrecruiters, keka or darwinbox when that system serves this URL, else None.

    The careers reader never reads such a page (ADR-012 point 8). The host alone decides.
    """
    system = name_only_system(url)
    return system if system in _NOT_READ else None


def not_read_link(page_url: str, html: str) -> tuple[str, str] | None:
    """(system, link) of the first URL of the page served by a system we do not read, or None.

    The page URL counts, and so does every URL written in the HTML: a link, a frame, an embed
    script. A link written as ``//host/path`` is given the https scheme.
    """
    for url in _urls_in(page_url, html):
        system = not_read_system(url)
        if system is not None:
            return system, (f"https:{url}" if url.startswith("//") else url)
    return None


def _urls_in(page_url: str, html: str) -> Iterator[str]:
    """The page URL first, then every URL written in the HTML (links, frames, scripts)."""
    yield page_url
    text = html[:_MAX_HTML_CHARS].replace("\\/", "/").replace("&amp;", "&")
    for match in _URL_RE.finditer(text):
        yield match.group(0).rstrip(".,;")


def detect_board(page_url: str, html: str) -> DetectedBoard | None:
    """The hiring system of a careers page, or None.

    A Greenhouse, Lever or Ashby board with a token wins over a system known by name only. A
    page with ``gh_jid`` links but no board token cannot be read, so it gives None.
    """
    urls = list(_urls_in(page_url, html))
    for url in urls:
        board = _board_from_url(url)
        if board is not None:
            return board
    for url in urls:
        system = name_only_system(url)
        if system is not None:
            return DetectedBoard(system=system)
    return None


def board_from_job_url(url: str) -> tuple[AtsKind, str, str, Region] | None:
    """(system, board token, job id, region) of a link to one job at a supported system."""
    parsed = _split(url)
    if parsed is None:
        return None
    host, segments, query = parsed
    found: tuple[AtsKind, str | None, str | None, Region] | None = None
    if host in _GREENHOUSE_HOSTS:
        found = ("greenhouse", *_greenhouse_job(segments, query), "global")
    elif host in _LEVER_HOSTS:
        found = ("lever", *_two_segments(segments), _LEVER_HOSTS[host])
    elif host == "jobs.ashbyhq.com":
        found = ("ashby", *_two_segments(segments), "global")
    if found is None:
        return None
    kind, token, job_id, region = found
    if not token or not job_id or not _JOB_ID_RE.match(job_id):
        return None
    return kind, token, job_id, region


def _greenhouse_job(
    segments: list[str], query: dict[str, list[str]]
) -> tuple[str | None, str | None]:
    if segments and segments[0].lower() == "embed":  # /embed/job_app?for=acme&token=123
        token = (query.get("for") or [""])[0]
        return (token if _TOKEN_RE.match(token) else None), (query.get("token") or [""])[0] or None
    if len(segments) >= 3 and segments[1] == "jobs":
        return _first_segment(segments), segments[2]
    return None, None


def _two_segments(segments: list[str]) -> tuple[str | None, str | None]:
    if len(segments) >= 2:
        return _first_segment(segments), segments[1]
    return None, None
