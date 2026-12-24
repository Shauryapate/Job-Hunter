"""Find the hiring system behind a careers page or a job link (ARCHITECTURE section 12.2).

A supported board (one of sources/adapters.py ADAPTERS) is found with its token, so its adapter
can read it. Other systems are found by host name only (no token). Of those, the careers reader
reads none of Workday, SmartRecruiters, Keka and Darwinbox (``not_read_system`` for one URL,
``not_read_link`` for a whole page, ADR-012 point 8); the others are named and read like any
careers page. The careers reader says a page of Phenom, Oracle Cloud, Eightfold or TurboHire
(``JS_ONLY``) with no jobs found needs a browser.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Final

from jobhunter.sources import adapters
from jobhunter.sources.base import AtsKind, DetectedBoard, Region
from jobhunter.sources.urls import JOB_ID_RE, split_url

_URL_RE: Final = re.compile(r"(?:https?:)?//[^\s\"'<>\\)(]+", re.IGNORECASE)
_MAX_HTML_CHARS: Final = 2_000_000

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
    ("pinpoint", ("pinpointhq.com",)),  # {sub}.pinpointhq.com is a board; reserved subs named only
    ("recruitee", ("recruitee.com",)),
    ("oraclecloud", ("oraclecloud.com",)),
    ("phenom", ("phenompeople.com", "phenom.com")),
    ("eightfold", ("eightfold.ai",)),
    ("turbohire", ("turbohire.co",)),
)
# Short-link hosts a system serves itself, with no subdomain: smrtr.io redirects to
# jobs.smartrecruiters.com, so asking it is already asking SmartRecruiters.
_SHORT_LINK_HOSTS: Final[dict[str, str]] = {"smrtr.io": "smartrecruiters"}
# Systems whose pages the careers reader never reads (ADR-012 point 8): no public feed we may
# use, or job lists that need JavaScript or a login.
_NOT_READ: Final = frozenset({"workday", "smartrecruiters", "keka", "darwinbox"})
# Systems whose job lists are loaded by JavaScript (ADR-005: no browser). Not in _NOT_READ: the
# company's own careers page is still read. A page of one with no jobs found needs a browser.
JS_ONLY: Final = frozenset({"phenom", "oraclecloud", "eightfold", "turbohire"})


def _board_from_url(url: str) -> DetectedBoard | None:
    """A supported board named by one URL (a board page, an embed script or an API link)."""
    parsed = split_url(url)
    if parsed is None:
        return None
    for info in adapters.ADAPTERS:
        board = info.board_from_url(parsed)
        if board is not None:
            return board
    return None


def name_only_system(url: str) -> str | None:
    """The system we only name (workday, keka, ...) whose host serves this URL, or None.

    Needs no request: the host name alone decides. The vendor's own home page is not a board.
    """
    parsed = split_url(url)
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

    A supported board with a token wins over a system known by name only. One board per page
    (design 2026-12-23 section 3.5): when the links name two or more different boards, the page
    may show a sister company or a client, so only the first one's system is named, without a
    token: nothing is delegated or saved. The same board in two spellings is one board. A page
    with ``gh_jid`` links but no board token cannot be read, so it gives None.
    """
    urls = list(_urls_in(page_url, html))
    boards: dict[tuple[str, str, Region], DetectedBoard] = {}
    for url in urls:
        board = _board_from_url(url)
        if board is not None and board.token:
            boards.setdefault((board.system, board.token.casefold(), board.region), board)
    if boards:
        first = next(iter(boards.values()))
        return first if len(boards) == 1 else DetectedBoard(system=first.system)
    for url in urls:
        system = name_only_system(url)
        if system is not None:
            return DetectedBoard(system=system)
    return None


def board_from_job_url(url: str) -> tuple[AtsKind, str, str, Region] | None:
    """(system, board token, job id, region) of a link to one job at a supported board."""
    parsed = split_url(url)
    if parsed is None:
        return None
    for info in adapters.ADAPTERS:
        found = info.job_from_url(parsed)
        if found is not None:
            token, job_id, region = found
            if not token or not JOB_ID_RE.match(job_id):
                return None
            return info.kind, token, job_id, region
    return None
