"""Teamtailor public RSS feed adapter (design 3.2, ADR-012 point 8).

Reads only the public feed: GET https://{host}/jobs.rss?per_page={n}&offset={m}
The token is the careers host (``acme.teamtailor.com`` or a custom domain such as
``jobs.acme.com``). Never the REST API. Every request passes ``stay``: a redirect off this exact
host and path is never requested.

XML safety: a body with a DOCTYPE or ENTITY declaration, NUL bytes or an encoding that could hide
one is refused on the raw bytes before any parsing. The parser itself never resolves entities,
never loads a DTD and never uses the network. Any XML error refuses the whole read (``schema``).

Shape (a real sample read on 2026-12-23): ``<rss>`` with one ``<channel>``; items have ``title``,
``description`` (escaped HTML), ``pubDate``, ``link`` (``/jobs/{digits}-{slug}``),
``remoteStatus`` (no namespace), ``guid`` (a UUID, not the job number) and, in the namespace
``https://teamtailor.com/locations``, ``locations/location`` (``name``, ``city``, ``country``),
``department``, ``role`` and ``division``. Teamtailor-only fields are read by local name and are
optional: a missing one only loses that field, never the job.
"""

from __future__ import annotations

import email.utils
import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import parse_qs, urlsplit

from lxml import etree

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AdapterInfo,
    CompanySpec,
    DetectedBoard,
    ErrorKind,
    FeedProbe,
    FetchError,
    HttpGetter,
    NotReadSystemError,
    ProbeStatus,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
    UrlParts,
    Workplace,
    is_http_url,
    one_line,
)
from jobhunter.sources.html_text import html_to_text
from jobhunter.sources.urls import ascii_host

logger = logging.getLogger(__name__)

Element = Any  # lxml ships no type information

_DOMAIN: Final = "teamtailor.com"
_FEED_PATH: Final = "/jobs.rss"
_INTERNAL_PATH: Final = "/jobs/internal/"
_ACCEPT: Final = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8"
_RESERVED: Final = frozenset({"www", "app", "api", "support", "status", "help", "docs", "partners"})
_LABEL: Final = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SUB_RE: Final = re.compile(rf"^{_LABEL}$")
# Two or more labels; the last starts with a letter, so an IP address is never a token.
_HOST_RE: Final = re.compile(rf"^(?:{_LABEL}\.)+[a-z](?:[a-z0-9-]{{0,61}}[a-z0-9])?$")
_MAX_HOST: Final = 200  # RawJob.source_key
_DIGITS_RE: Final = re.compile(r"^\d{1,20}$")
_LINK_ID_RE: Final = re.compile(r"/jobs/(?:internal/)?(\d{1,20})(?:-[^/]*)?/?$")
_TITLE_CHARS: Final = 300
_LOCATION_CHARS: Final = 500
_WORKPLACE: Final[dict[str, Workplace]] = {
    "fully": "remote",
    "remote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "on-site": "onsite",
    "on_site": "onsite",
    # "none" is unknown, not onsite: the real feed also sends "onsite" (a real sample read on
    # 2026-12-23), so "none" means "not set". "temporary" is unknown too. Never guess onsite.
}

# Raw-bytes refusal. A declaration anywhere refuses the read: escaped HTML (the real form) never
# matches, and a DOCTYPE can only hide in a CDATA description, which costs that one read.
_DECLARATION_RE: Final = re.compile(rb"<!\s*(?:doctype|entity)", re.IGNORECASE)
_ENCODING_RE: Final = re.compile(rb"^<\?xml[^>]*?\sencoding\s*=\s*[\"']([^\"']*)[\"']")
# ASCII-compatible only, so a DOCTYPE cannot hide from the byte search (UTF-7, UTF-16, EBCDIC).
_SAFE_ENCODINGS: Final = frozenset(
    {"utf-8", "utf8", "us-ascii", "ascii", "iso-8859-1", "latin1", "windows-1252"}
)
_UTF8_BOM: Final = b"\xef\xbb\xbf"


# ------------------------------------------------------------------ token and addresses


def _subdomain(host: str) -> str | None:
    """The one-label subdomain of a teamtailor.com host when it can be a board, else None."""
    suffix = "." + _DOMAIN
    if not host.endswith(suffix):
        return None
    sub = host[: -len(suffix)]
    return sub if _SUB_RE.match(sub) and sub not in _RESERVED else None


def _checked_host(token: str | None) -> str:
    """The careers host in lower case. Missing: board_not_found; bad or reserved: bad_url."""
    if not token:
        raise FetchError("board_not_found")
    host = token.lower()
    good = (
        len(host) <= _MAX_HOST
        and _HOST_RE.match(host) is not None
        and is_http_url(f"https://{host}/")
    )
    vendor = host == _DOMAIN or host.endswith("." + _DOMAIN)
    if not good or (vendor and _subdomain(host) is None):
        raise FetchError("bad_url")
    return host


def feed_url(host: str, per_page: int, offset: int) -> str:
    return f"https://{host}{_FEED_PATH}?per_page={per_page}&offset={offset}"


def _on_feed(host: str) -> Callable[[str], bool]:
    """stay and the final-URL check: https, exactly this host, exactly /jobs.rss, no port and
    no user. Any query for a hop; the final URL must also keep the paging asked for
    (_same_paging). Another *.teamtailor.com host is another company."""

    def check(url: str) -> bool:
        try:
            parts = urlsplit(url)
            found = ascii_host(parts.hostname or "")
            port = parts.port
        except ValueError:
            return False
        return (
            parts.scheme.lower() == "https"
            and found == host
            and port is None
            and "@" not in parts.netloc
            and parts.path == _FEED_PATH
        )

    return check


def _same_paging(final: str, asked: str) -> bool:
    """The final URL keeps exactly the paging query asked for (per_page and offset, each once,
    nothing else). A same-host hop to ``?per_page=1`` would otherwise look like a whole list on
    one page, a complete read."""
    return _query(final) == _query(asked)


def _query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query, keep_blank_values=True)


# ------------------------------------------------------------------ safe XML


def _refuse_unsafe(body: bytes) -> None:
    """Raises FetchError("schema") before parsing for a body that could hold a DTD."""
    text = body.removeprefix(_UTF8_BOM)
    if b"\x00" in text or not text.lstrip(b" \t\r\n").startswith(b"<"):
        raise FetchError("schema")
    declared = _ENCODING_RE.match(text.lstrip(b" \t\r\n"))
    if declared and declared.group(1).decode("ascii", "replace").lower() not in _SAFE_ENCODINGS:
        raise FetchError("schema")
    if _DECLARATION_RE.search(text):
        raise FetchError("schema")


def _parser() -> Any:
    """A parser that never resolves an entity, loads a DTD or uses the network."""
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )


def _root(body: bytes) -> Element:
    """The parsed document. Raises etree.XMLSyntaxError or ValueError."""
    return etree.fromstring(body, _parser())


def _channel(body: bytes) -> Element:
    """The one <channel> of an RSS body. Raises FetchError("schema") for anything else."""
    _refuse_unsafe(body)
    try:
        root = _root(body)
    except (etree.XMLSyntaxError, ValueError):
        raise FetchError("schema") from None
    docinfo = root.getroottree().docinfo
    if docinfo.doctype or docinfo.internalDTD is not None or root.tag != "rss":
        raise FetchError("schema")
    channels = root.findall("channel")
    if len(channels) != 1:
        raise FetchError("schema")
    return channels[0]


def _local(element: Element) -> str:
    tag = element.tag
    return etree.QName(tag).localname.lower() if isinstance(tag, str) else ""


def _text(element: Element | None) -> str:
    return "".join(element.itertext()) if element is not None else ""


def _child(item: Element, local: str) -> Element | None:
    """The first child with this local name, in any namespace."""
    return next((child for child in item if _local(child) == local), None)


def _plain(item: Element, name: str) -> str:
    """The text of a standard RSS child (no namespace)."""
    return _text(item.find(name))


# ------------------------------------------------------------------ item fields


def item_id(item: Element) -> str | None:
    """The numeric job id, from ``link`` (``/jobs/{digits}-{slug}``), else from ``guid`` when it
    is a job link or only digits. Never the raw guid: it is a UUID on the real feed (a real sample
    read on 2026-12-23), and a link changes its slug when the title is edited."""
    for name in ("link", "guid"):
        value = _plain(item, name).strip()
        if _DIGITS_RE.match(value) and name == "guid":
            return value
        try:
            found = _LINK_ID_RE.search(urlsplit(value).path)
        except ValueError:
            continue
        if found:
            return found.group(1)
    return None


def _job_url(item: Element, host: str) -> str:
    """The public job link on this host, not under /jobs/internal/. Raises ValueError."""
    link = _plain(item, "link").strip()
    if not is_http_url(link):
        raise ValueError("bad link")
    parts = urlsplit(link)
    if ascii_host(parts.hostname or "") != host or parts.path.lower().startswith(_INTERNAL_PATH):
        raise ValueError("link off the board")
    return link


def _location(element: Element) -> str:
    name = one_line(_text(_child(element, "name")))
    if name:
        return name
    parts = (one_line(_text(_child(element, field))) for field in ("city", "country"))
    joined = ", ".join(part for part in parts if part)
    return joined or (one_line(element.text or "") if len(element) == 0 else "")


def _locations(item: Element) -> str:
    places = (_location(el) for el in item.iter() if el is not item and _local(el) == "location")
    return "; ".join(dict.fromkeys(place for place in places if place))[:_LOCATION_CHARS]


def _departments(item: Element) -> list[str]:
    names = (one_line(_text(_child(item, local))) for local in ("department", "division"))
    return list(dict.fromkeys(name for name in names if name))


def _workplace(item: Element) -> Workplace:
    return _WORKPLACE.get(one_line(_text(_child(item, "remotestatus"))).lower(), "unknown")


def _posted(value: str) -> datetime | None:
    """An RFC 822 date with a zone, in UTC. Naive or unreadable gives None."""
    try:
        parsed = email.utils.parsedate_to_datetime(value.strip())
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(UTC)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def _guess_company(host: str) -> str:
    return host.split(".", 1)[0].capitalize() or host


# ------------------------------------------------------------------ the adapter


@dataclass(frozen=True)
class _Page:
    title: str  # the channel title ("" when none)
    items: list[Element]


class TeamtailorSource:
    """Reads one Teamtailor careers host through its public RSS feed."""

    kind: SourceKind = "teamtailor"

    def __init__(self, cfg: SourcesConfig) -> None:
        self._cfg = cfg
        self._size = cfg.lists.teamtailor_page_size

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """All listed jobs. Complete only when the whole list came in one page. Never raises."""
        result = SourceResult()
        try:
            self._fetch(spec, client, result)
        except NotReadSystemError as exc:
            result.complete = False
            result.error_kind = "not_read_system"
            result.detected = DetectedBoard(system=exc.system, url=exc.url)
        except FetchError as exc:
            result.complete = False  # jobs of earlier pages stay: they were on this board
            result.error_kind = "board_not_found" if exc.kind == "http_404" else exc.kind
        except Exception as exc:
            logger.warning("teamtailor fetch failed: %s", type(exc).__name__)
            result.complete = False
            result.error_kind = "internal"
        return result

    def fetch_one(
        self,
        token: str,
        job_id: str,
        client: HttpGetter,
        *,
        region: Region = "global",
        company_name: str | None = None,
    ) -> RawJob | None:
        """One job for a pasted link, found in the feed pages. None when the feed does not list
        it. Raises FetchError when the feed cannot be read."""
        host = _checked_host(token)
        if not _DIGITS_RE.match(job_id):
            return None
        try:
            for page in self._pages(host, client):
                company = company_name or one_line(page.title) or _guess_company(host)
                for item in page.items:
                    if item_id(item) == job_id:
                        return self._to_raw_or_none(item, job_id, host, company)
        except FetchError as exc:
            if exc.kind == "http_404":
                return None
            raise
        return None

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        """The first page only: found (jobs listed), empty, not_found (404 only), unsure."""
        base: dict[str, Any] = {"system": "teamtailor", "token": token, "region": region}
        try:
            host = _checked_host(token)
            base |= {"token": host, "board_url": board_page_url(host, region)}
            page = self._page(host, 0, client)
        except FetchError as exc:
            status: ProbeStatus = "not_found" if exc.kind == "http_404" else "unsure"
            kind: ErrorKind = "board_not_found" if exc.kind == "http_404" else exc.kind
            return FeedProbe(**base, status=status, error_kind=kind)
        except Exception as exc:
            logger.warning("teamtailor probe failed: %s", type(exc).__name__)
            return FeedProbe(**base, status="unsure", error_kind="internal")
        listed = [item for item in page.items if item_id(item) is not None]
        titles = [one_line(_plain(item, "title")) for item in listed]
        return FeedProbe(
            **base,
            status="found" if listed else "empty",
            job_count=len(listed),
            more=len(page.items) >= self._size,
            board_name=page.title or None,
            sample_titles=[t for t in titles if t][: self._cfg.finder.sample_titles],
        )

    # ----------------------------------------------------------------- private

    def _page(self, host: str, offset: int, client: HttpGetter) -> _Page:
        """One feed page. The one read used by fetch, fetch_one and probe.

        Raises FetchError: OffFeedRedirect for a hop off the feed (never requested),
        board_not_found for a final URL that is not this feed, schema for a body that is not a
        safe, well-formed RSS document.
        """
        on_feed = _on_feed(host)
        asked = feed_url(host, self._size, offset)
        answer = client.get(asked, accept=_ACCEPT, stay=on_feed)
        # second guard: the jobs may be another company's, or another page than the one asked
        if not on_feed(answer.url) or not _same_paging(answer.url, asked):
            raise FetchError("board_not_found")
        channel = _channel(answer.body)
        return _Page(_plain(channel, "title"), channel.findall("item"))

    def _pages(self, host: str, client: HttpGetter) -> Iterator[_Page]:
        """Pages until a short page, a page that repeats an earlier id, or the page limit."""
        earlier: set[str] = set()
        for number in range(self._cfg.lists.max_list_pages):
            page = self._page(host, number * self._size, client)
            yield page
            ids = {found for found in map(item_id, page.items) if found}
            if len(page.items) < self._size or ids & earlier:
                return
            earlier |= ids

    def _fetch(self, spec: CompanySpec, client: HttpGetter, result: SourceResult) -> None:
        host = _checked_host(spec.ats_token)
        size, limit = self._size, self._cfg.lists.max_list_pages
        whole = True
        for number in range(limit):
            page = self._page(host, number * size, client)
            result.pages_fetched += 1
            company = spec.name or one_line(page.title) or _guess_company(host)
            earlier = set(result.seen_external_ids)
            repeated = False
            for item in page.items:
                found = item_id(item)
                repeated = repeated or (found is not None and found in earlier)
                whole = self._add_item(item, found, host, company, result) and whole
            if len(page.items) < size:
                # Two or more pages are never complete: no stable order across pages (3.2).
                result.complete = whole and number == 0
                return
            if repeated:
                return  # a host that ignores offset: stop, not complete
        # Every allowed page was full: there may be more, so the list is not complete.

    def _add_item(
        self, item: Element, found: str | None, host: str, company: str, result: SourceResult
    ) -> bool:
        """Adds one item. False when the read can no longer be complete (no id, repeated id)."""
        if found is None:
            result.skipped_invalid += 1
            return False  # an entry we cannot match could hide a stored job
        if found in result.seen_external_ids:
            return False
        result.seen_external_ids.add(found)
        try:
            result.jobs.append(self._to_raw(item, found, host, company))
        except ValueError:
            result.skipped_invalid += 1
        return True

    def _to_raw_or_none(self, item: Element, job_id: str, host: str, company: str) -> RawJob | None:
        try:
            return self._to_raw(item, job_id, host, company)
        except ValueError:
            return None

    def _to_raw(self, item: Element, job_id: str, host: str, company: str) -> RawJob:
        """Raises ValueError (pydantic's ValidationError too) for an unusable item."""
        max_chars = self._cfg.jobs.max_description_chars
        return RawJob.model_validate(
            {
                "source_kind": "teamtailor",
                "source_key": host,
                "external_id": job_id,
                "title": one_line(_plain(item, "title"))[:_TITLE_CHARS],
                "company_name": company,
                "location_raw": _locations(item),
                "workplace_hint": _workplace(item),
                "url": _job_url(item, host),
                "apply_url": None,
                "description_text": html_to_text(_plain(item, "description"), max_chars),
                "posted_at": _posted(_plain(item, "pubDate")),
                "departments": _departments(item),
                "employment_type": None,
            }
        )


# ------------------------------------------------------------------ registry info


def board_from_url(parts: UrlParts) -> DetectedBoard | None:
    """``{sub}.teamtailor.com`` with any path is a board; the token is the host. Custom domains
    are not detected (no confirmed marker): the owner sets them by hand."""
    host = parts[0]
    return DetectedBoard(system="teamtailor", token=host) if _subdomain(host) else None


def job_from_url(parts: UrlParts) -> tuple[str, str, Region] | None:
    """``{sub}.teamtailor.com/[{locale}/]jobs/{digits}[-{slug}]`` -> (host, digits, "global")."""
    host, segments, _query = parts
    if _subdomain(host) is None:
        return None
    if len(segments) == 3:
        segments = segments[1:]
    if len(segments) == 2 and segments[0] == "jobs":
        found = re.fullmatch(r"(\d{1,20})(?:-.*)?", segments[1])
        if found:
            return host, found.group(1), "global"
    return None


def is_feed_url(host: str, path: str) -> bool:
    return host.endswith("." + _DOMAIN) and path == _FEED_PATH


def board_page_url(token: str, region: Region = "global") -> str:
    return f"https://{token}/jobs"


def candidates(slug: str) -> list[str]:
    """{slug}.teamtailor.com, then without hyphens, in lower case (the token rule's form)."""
    name = slug.lower()
    return list(dict.fromkeys(f"{sub}.{_DOMAIN}" for sub in (name, name.replace("-", ""))))


def _make(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> TeamtailorSource:
    return TeamtailorSource(cfg)


INFO: Final = AdapterInfo(
    kind="teamtailor",
    label="Teamtailor",
    make=_make,
    board_from_url=board_from_url,
    job_from_url=job_from_url,
    is_feed_url=is_feed_url,
    board_page_url=board_page_url,
    candidates=candidates,
)
