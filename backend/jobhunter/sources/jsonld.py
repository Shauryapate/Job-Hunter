"""JSON-LD ``JobPosting`` objects on a web page (schema.org), and their conversion to RawJob."""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from jobhunter.sources.base import CONTROL_SPACE, RawJob, SourceKind, Workplace, clean_text
from jobhunter.sources.domains import canonical_url, registrable_domain
from jobhunter.sources.html_text import html_to_text

_MAX_DEPTH: Final = 6
_MAX_CLEAN_DEPTH: Final = 3 * _MAX_DEPTH  # deeper than any field this module reads
_MAX_SCRIPTS: Final = 200
_LD_TYPE: Final = re.compile(r"ld\+json", re.IGNORECASE)


def job_postings(html: str, page_url: str) -> list[dict[str, Any]]:
    """Every JobPosting object on the page, also inside lists and ``@graph``. Bad JSON is skipped.

    Every text value of a posting is cleaned here, before any other code reads it (``_cleaned``,
    ADR-012 point 8). A relative ``url`` is made absolute with ``page_url`` (``_absolute_url``).
    """
    if not html.strip():
        return []
    soup = BeautifulSoup(clean_text(html, keep=CONTROL_SPACE), "lxml")
    found: list[dict[str, Any]] = []
    for script in soup.find_all("script", type=_LD_TYPE, limit=_MAX_SCRIPTS):
        try:
            data = json.loads(script.get_text(), strict=False)
        except (ValueError, RecursionError):  # RecursionError: JSON nested too deep
            continue
        for posting in _walk(data, 0):
            found.append(_absolute_url(_cleaned(posting, 0), page_url))
    return found


def _cleaned(node: Any, depth: int) -> Any:
    """node with every string cleaned (clean_text). White space stays white space, so it
    collapses into spaces as before. Values deeper than _MAX_CLEAN_DEPTH are dropped: no field
    is read there."""
    if depth > _MAX_CLEAN_DEPTH:
        return None
    if isinstance(node, str):
        return clean_text(node, keep=CONTROL_SPACE)
    if isinstance(node, list):
        return [_cleaned(item, depth + 1) for item in node]
    if isinstance(node, dict):
        return {key: _cleaned(value, depth + 1) for key, value in node.items()}
    return node


def _walk(node: Any, depth: int) -> list[dict[str, Any]]:
    if depth > _MAX_DEPTH:
        return []
    if isinstance(node, list):
        return [item for child in node for item in _walk(child, depth + 1)]
    if not isinstance(node, dict):
        return []
    if _is_job_posting(node.get("@type")):
        return [node]
    return _walk(node.get("@graph"), depth + 1)


def _is_job_posting(kind: Any) -> bool:
    if isinstance(kind, str):
        return kind.rsplit("/", 1)[-1].lower() == "jobposting"
    return isinstance(kind, list) and any(_is_job_posting(item) for item in kind)


def _absolute_url(posting: dict[str, Any], page_url: str) -> dict[str, Any]:
    """The posting with its ``url`` joined to ``page_url``. A url that urljoin cannot read (a bad
    IPv6 bracket) is kept as written, so RawJob refuses it."""
    url = _url_field(posting)
    if not url:
        return posting
    with contextlib.suppress(ValueError):
        url = urljoin(page_url, url)
    return {**posting, "url": url}


def _url_field(posting: dict[str, Any]) -> str:
    """The posting's ``url``, cleaned (clean_text: no control character, also no tab or line
    break) and without outer white space, or ""."""
    value = posting.get("url")
    return clean_text(value).strip() if isinstance(value, str) else ""


# ------------------------------------------------------------------ reading fields


def _text(value: Any, depth: int = 0) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, dict) and depth < _MAX_DEPTH:
        return _text(value.get("name") or value.get("value"), depth + 1)
    return ""


def _parse_time(value: Any) -> datetime | None:
    """An ISO date or time in UTC. A date counts as midnight UTC, a time without zone as UTC.

    None for anything else, also for a time that has no UTC form (year 1 at +05:00).
    """
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(text[:10]), datetime.min.time())
        except ValueError:
            return None
    try:
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except OverflowError:
        return None


def is_expired(posting: dict[str, Any], now: datetime | None = None) -> bool:
    """True when ``validThrough`` is in the past. A plain date is valid through that whole day."""
    raw = posting.get("validThrough")
    until = _parse_time(raw)
    if until is None:
        return False
    current = now or datetime.now(UTC)
    if isinstance(raw, str) and len(raw.strip()) <= 10:
        return current.date() > until.date()
    return current > until


def _location_lines(posting: dict[str, Any]) -> list[str]:
    places = posting.get("jobLocation")
    if isinstance(places, dict):
        places = [places]
    lines: list[str] = []
    for place in places if isinstance(places, list) else []:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, str):
            line = _text(address)
        elif isinstance(address, dict):
            parts = ("addressLocality", "addressRegion", "addressCountry")
            line = ", ".join(filter(None, (_text(address.get(part)) for part in parts)))
        else:
            line = ""
        if line and line not in lines:
            lines.append(line)
    return lines


def identifier_of(posting: dict[str, Any]) -> str:
    """``identifier`` as text: the ``value`` of a PropertyValue, or the plain string or number."""
    raw = posting.get("identifier")
    return _text(raw.get("value") if isinstance(raw, dict) else raw)


def _title(posting: dict[str, Any]) -> str:
    return _text(posting.get("title")) or _text(posting.get("name"))


def _employment(posting: dict[str, Any]) -> str | None:
    raw = posting.get("employmentType")
    items = raw if isinstance(raw, list) else [raw]
    text = ", ".join(filter(None, (_text(item) for item in items)))
    return text[:100] or None


def _workplace(posting: dict[str, Any]) -> Workplace:
    kind = _text(posting.get("jobLocationType")).upper()
    return "remote" if kind == "TELECOMMUTE" else "unknown"


# ------------------------------------------------------------------ links and ids


@dataclass(frozen=True)
class Listing:
    """The page that lists many postings, in every spelling this read reached it by.

    ``of(careers_url, final_url)``: the careers URL as configured and the URL after redirects.
    """

    home: frozenset[str]  # registrable domains of the listing URLs
    keys: frozenset[str]  # link keys of the listing URLs

    @classmethod
    def of(cls, *urls: str) -> Listing:
        home = frozenset(registrable_domain(_host(url)) for url in urls) - {""}
        return cls(home, frozenset(_link_key(url, home) for url in urls))

    def own_key(self, url: str) -> str:
        """The key of a link that names one posting, or "" for no link or a listing page."""
        key = _link_key(url, self.home) if url else ""
        return "" if key in self.keys else key


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _link_key(url: str, home: Collection[str]) -> str:
    """A link in a spelling that does not depend on how the site was reached.

    canonical_url without the scheme; on the company's own domain also without the host, so
    "www.", another sub-host or a redirect to http(s) never changes it.
    """
    key = canonical_url(url)
    try:
        parts = urlsplit(key)
        host = parts.hostname or ""
    except ValueError:
        return key
    if not host:
        return key
    where = "" if registrable_domain(host) in home else parts.netloc.removeprefix("www.")
    return where + urlunsplit(("", "", parts.path, parts.query, ""))


def own_url(posting: dict[str, Any], *, page_url: str, listing: Listing) -> str | None:
    """The link of this one posting: its ``url``, else the job page it is on.

    A link to the listing page, in any of its spellings, is nobody's own link.
    """
    for url in (_url_field(posting), page_url):
        if listing.own_key(url):
            return url
    return None


def _fold(text: str) -> str:
    cleaned = clean_text(text, keep=CONTROL_SPACE)
    return " ".join(unicodedata.normalize("NFKC", cleaned).split()).casefold()


def stable_id(anchor: str, title: str, location: str) -> str:
    """sha256 (64 hex characters) of an anchor (identifier or link key), title and location.

    Each part is cleaned (clean_text, so it always encodes), NFKC-normalised, case-folded and
    has its white space collapsed. Text without lone surrogates or control characters gives the
    same id as before cleaning existed.
    """
    text = "\n".join((_fold(anchor), _fold(title), _fold(location)))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def posting_id(posting: dict[str, Any], *, page_url: str, listing: Listing) -> str:
    """The id of one careers-page posting (ADR-013 point 3), made from this posting alone.

    ``stable_id`` of its ``identifier``, else the key of its own link (``own_url``), else
    nothing; its title; and its places in sorted order. Other postings on the page never change
    it, and nor does the spelling of the listing URL (scheme, "www.", the careers URL before a
    redirect). So two postings with one id are the same posting. Editing the title or the places
    gives a new id: the old one is then missed like a closed posting, and the new one is new.
    """
    link = own_url(posting, page_url=page_url, listing=listing)
    anchor = identifier_of(posting) or (listing.own_key(link) if link else "")
    places = "; ".join(sorted(_fold(line) for line in _location_lines(posting)))
    return stable_id(anchor, _title(posting), places)


def posting_to_raw(
    posting: dict[str, Any],
    *,
    page_url: str,
    company_name: str,
    source_kind: SourceKind,
    source_key: str,
    external_id: str,
    listing: Listing | None = None,
    max_chars: int,
) -> RawJob | None:
    """One RawJob from a JobPosting, or None when it has no usable title or fails validation.

    ``listing`` is the page that lists many postings (default: ``page_url``). The job's URL is
    its own URL when it has one, else its ``url`` as written, else ``page_url``.
    """
    title = _title(posting)
    if not title:
        return None
    url = own_url(posting, page_url=page_url, listing=listing or Listing.of(page_url))
    url = url or _url_field(posting) or page_url
    description = posting.get("description")
    text = html_to_text(description, max_chars) if isinstance(description, str) else ""
    try:
        return RawJob(
            source_kind=source_kind,
            source_key=source_key[:200],
            external_id=external_id[:500],
            title=title[:300],
            company_name=(_text(posting.get("hiringOrganization")) or company_name)[:200],
            location_raw="; ".join(_location_lines(posting))[:500],
            workplace_hint=_workplace(posting),
            url=url[:1000],
            description_text=text,
            posted_at=_parse_time(posting.get("datePosted")),
            employment_type=_employment(posting),
        )
    except ValueError:
        return None
