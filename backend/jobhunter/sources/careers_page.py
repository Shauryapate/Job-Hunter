"""Company career pages (source B, ARCHITECTURE section 12.2, ADR-005: no browser).

Order: fetch the careers page; the one supported board found on it (sources/adapters.py, one
board per page: detect.detect_board) goes to that adapter. Else both steps always run: step 3
reads the JSON-LD job postings of the page, step 4 opens the relevant job links that no posting
of step 3 already covers. The read is complete only
when both steps finished without an error and within the page limit.

Systems we do not read (Workday, SmartRecruiters, Keka, Darwinbox, ADR-012 point 8): one rule,
in ``_get`` and ``_fetch``. A careers URL, a redirect hop, a final page or a job page on such a
system is never read, and a careers page that links to one or embeds one names it. The result
then has the error kind ``not_read_system`` (a person must check), the system and the link, and
is never complete, so nothing closes. Jobs read from the company's own pages are still returned.

A page with no jobs found on a system that loads its job list by JavaScript (Phenom, Oracle
Cloud, Eightfold, TurboHire: detect.JS_ONLY) is ``needs_browser`` with that system named,
whatever its text length. Nothing more is fetched for it and it is never complete.

This module never imports httpx or pipeline/ (except its config).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.base import (
    AtsKind,
    CompanySpec,
    DetectedBoard,
    FeedAdapter,
    FetchError,
    FetchResult,
    HttpGetter,
    NotReadSystemError,
    RawJob,
    Source,
    SourceKind,
    SourceResult,
    is_http_url,
)
from jobhunter.sources.detect import JS_ONLY, detect_board, not_read_link, not_read_system
from jobhunter.sources.domains import canonical_url, registrable_domain, url_host
from jobhunter.sources.html_text import main_text
from jobhunter.sources.jsonld import (
    Listing,
    is_expired,
    job_postings,
    own_url,
    posting_id,
    posting_to_raw,
    stable_id,
)

logger = logging.getLogger(__name__)

_VISIBLE_CHARS: Final = 100_000


@dataclass(frozen=True)
class _Link:
    url: str
    title: str  # the link text that matches the owner's roles


@dataclass
class _Run:
    """State of one careers-page read."""

    spec: CompanySpec
    source_key: str
    listing: Listing
    now: datetime
    result: SourceResult = field(default_factory=SourceResult)
    first_error: FetchError | None = None
    postings_found: int = 0
    links_found: int = 0
    job_ids: set[str] = field(default_factory=set)
    covered: set[str] = field(default_factory=set)  # own link keys of the postings read
    not_read: DetectedBoard | None = None  # a system we do not read, met during this read


class _NotRead(Exception):
    """A page of this read is on a system we do not read. ``fetched``: requests made (0 or 1)."""

    def __init__(self, board: DetectedBoard, fetched: int) -> None:
        super().__init__("not_read_system")
        self.board = board
        self.fetched = fetched


def _is_html(result: FetchResult) -> bool:
    kind = result.content_type.lower()
    return not kind or "html" in kind


def careers_source_key(spec: CompanySpec) -> str:
    """The source key of a careers page: host and company slug, such as ``jobs.acme.test/acme``.

    Two watchlist companies on one host never share a key, because the slug is unique per user.
    Raises FetchError("bad_url") when there is no usable careers URL.
    """
    if not spec.careers_url:
        raise FetchError("bad_url")
    return f"{url_host(spec.careers_url)[:79]}/{spec.slug[:120]}"


def _board(system: str, link: str) -> DetectedBoard:
    """A system we do not read and the link that leads there, for the owner (ADR-012 point 8)."""
    return DetectedBoard(system=system, url=link[:1000] if is_http_url(link) else None)


def _refused(exc: FetchError, url: str) -> DetectedBoard:
    """The board named by the client's ``not_read_system`` error: PoliteClient refuses a hop onto
    such a system before any request and puts the system and the hop's link on the error."""
    if isinstance(exc, NotReadSystemError):
        return _board(exc.system, exc.url)
    return _board("unknown", url)


def _check_not_read(url: str, fetched: int) -> None:
    system = not_read_system(url)
    if system is not None:
        raise _NotRead(_board(system, url), fetched)


def _get(url: str, client: HttpGetter) -> FetchResult:
    """GET one page of this read. Raises _NotRead when the URL, a redirect hop or the final page
    is on a system we do not read, and FetchError for any other failure."""
    _check_not_read(url, fetched=0)
    try:
        page = client.get(url, accept="text/html")
    except FetchError as exc:
        if exc.kind == "not_read_system":
            raise _NotRead(_refused(exc, url), fetched=1) from None
        raise
    _check_not_read(page.url, fetched=1)
    return page


class CareersPageSource:
    """Reads one company career page. Implements Source."""

    kind: SourceKind = "careers_page"

    def __init__(
        self,
        cfg: SourcesConfig,
        adapters: Mapping[AtsKind, FeedAdapter],
        title_matches: Callable[[str], bool],
    ) -> None:
        self._cfg = cfg
        # Keyed by str, so a detected board's system name looks its adapter up directly.
        self._adapters: dict[str, Source] = {kind: item for kind, item in adapters.items()}
        self._title_matches = title_matches
        self._patterns = [re.compile(p, re.IGNORECASE) for p in cfg.careers_page.job_link_patterns]

    # ------------------------------------------------------------------ public

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        """Jobs of one careers page. Never raises: a problem becomes ``error_kind``."""
        try:
            return self._fetch(spec, client)
        except FetchError as exc:
            return SourceResult(error_kind=exc.kind)
        except Exception as exc:
            logger.warning("careers page fetch failed: %s", type(exc).__name__)
            return SourceResult(error_kind="internal")

    # ----------------------------------------------------------------- private

    def _fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        source_key = careers_source_key(spec)
        careers_url = spec.careers_url or ""
        try:
            page = _get(careers_url, client)
        except _NotRead as stop:
            return SourceResult(
                error_kind="not_read_system", detected=stop.board, pages_fetched=stop.fetched
            )
        if not _is_html(page):
            return SourceResult(pages_fetched=1, error_kind="bad_content_type")
        html = page.text()
        run = _Run(spec, source_key, Listing.of(careers_url, page.url), datetime.now(UTC))
        run.result.pages_fetched = 1

        board = detect_board(page.url, html)
        adapter = self._adapter_for(board)
        if board is not None and adapter is not None:
            return self._via_adapter(adapter, board, spec, client, run)
        run.result.detected = board
        found = not_read_link(page.url, html)  # the page links to or embeds such a system
        run.not_read = _board(*found) if found is not None else None

        run.result.complete = True  # until a step fails or stops at the page limit
        self._add_postings(run, html, page.url, page.url)  # step 3
        self._read_links(run, html, page.url, client)  # step 4
        return self._finish(run, html)

    def _finish(self, run: _Run, html: str) -> SourceResult:
        """The error kind of a read whose page was fetched (steps 3 and 4 done)."""
        result = run.result
        if run.not_read is not None:  # a person must check the jobs on that system
            result.error_kind = "not_read_system"
            result.detected = run.not_read
            result.complete = False
        elif not run.postings_found and not run.links_found:
            result.error_kind = (
                "needs_browser" if self._needs_browser(run, html) else "no_jobs_found"
            )
            result.complete = False
        elif run.first_error is not None and not result.jobs:
            result.error_kind = run.first_error.kind
        return result

    def _needs_browser(self, run: _Run, html: str) -> bool:
        """A page with no jobs found needs a browser when its system loads jobs by JavaScript
        (detect.JS_ONLY, design 2026-12-23 section 6) or its visible text is short."""
        detected = run.result.detected
        if detected is not None and detected.system in JS_ONLY:
            return True
        text = main_text(html, _VISIBLE_CHARS)
        return len(text) < self._cfg.careers_page.min_text_chars

    def _adapter_for(self, board: DetectedBoard | None) -> Source | None:
        """The adapter for a detected supported board with a token."""
        if board is None or not board.token:
            return None
        return self._adapters.get(board.system)

    @staticmethod
    def _via_adapter(
        adapter: Source,
        board: DetectedBoard,
        spec: CompanySpec,
        client: HttpGetter,
        run: _Run,
    ) -> SourceResult:
        sub_spec = spec.model_copy(
            update={"ats": board.system, "ats_token": board.token, "ats_region": board.region}
        )
        result = adapter.fetch(sub_spec, client)
        result.detected = board
        result.pages_fetched += run.result.pages_fetched  # the careers page itself
        return result

    # ------------------------------------------------------------ JSON-LD

    def _add_postings(self, run: _Run, html: str, base_url: str, page_url: str) -> None:
        """Step 3: every JobPosting of one page. ``base_url`` makes relative links absolute;
        ``page_url`` is the page the posting is on (the listing, or the job link followed)."""
        for posting in job_postings(html, base_url):
            run.postings_found += 1
            self._add_posting(run, posting, page_url)

    def _add_posting(self, run: _Run, posting: dict[str, Any], page_url: str) -> None:
        """One posting. An expired or invalid one still counts as seen (not closed by a miss).
        A posting whose id cannot be made costs only that posting (``skipped_invalid``)."""
        try:
            ident = posting_id(posting, page_url=page_url, listing=run.listing)
            link = own_url(posting, page_url=page_url, listing=run.listing)
        except ValueError:  # UnicodeError too
            run.result.skipped_invalid += 1
            return
        run.result.seen_external_ids.add(ident)
        if link is not None:  # step 4 never opens this link again: one job, not two
            run.covered.add(run.listing.own_key(link))
        if is_expired(posting, run.now):
            run.result.skipped_expired += 1
            return
        raw = self._raw_from_posting(run, posting, page_url, ident)
        if raw is None:
            run.result.skipped_invalid += 1
        else:
            self._add_job(run, raw)

    def _raw_from_posting(
        self, run: _Run, posting: dict[str, Any], page_url: str, ident: str
    ) -> RawJob | None:
        try:
            return posting_to_raw(
                posting,
                page_url=page_url,
                company_name=run.spec.name,
                source_kind="careers_page",
                source_key=run.source_key,
                external_id=ident,
                listing=run.listing,
                max_chars=self._cfg.jobs.max_description_chars,
            )
        except ValueError:  # UnicodeError too
            return None

    @staticmethod
    def _add_job(run: _Run, raw: RawJob) -> None:
        """Add one job. An id already in the result is the same posting again (ids come from
        the posting alone, ADR-013 point 3): it is counted in ``skipped_invalid``, not stored,
        and the read stays complete."""
        if raw.external_id in run.job_ids:
            run.result.skipped_invalid += 1
            return
        run.job_ids.add(raw.external_id)
        run.result.seen_external_ids.add(raw.external_id)
        run.result.jobs.append(raw)

    # ------------------------------------------------------------ job links

    def _read_links(self, run: _Run, html: str, page_url: str, client: HttpGetter) -> None:
        """Step 4: open the job links no posting covers, at most ``max_job_pages_per_company``.
        More links than that make the read incomplete."""
        links = self._job_links(html, page_url, run.listing.home)
        to_open = [link for link in links if not self._covered(run, link.url)]
        run.links_found += len(to_open)
        limit = self._cfg.careers_page.max_job_pages_per_company
        if len(to_open) > limit:
            run.result.complete = False
        for link in to_open[:limit]:
            self._read_job_page(run, link, client)

    @staticmethod
    def _covered(run: _Run, url: str) -> bool:
        return run.listing.own_key(url) in run.covered

    def _job_links(self, html: str, page_url: str, home: frozenset[str]) -> list[_Link]:
        """The job links to open, one per link key: a link one of whose texts matches the owner's
        roles (that text is its title). Any other link ("Apply", "Learn more", a job outside the
        owner's roles) is never opened and never counted, so a page with only such links still
        needs a manual check and closes nothing."""
        texts: dict[str, tuple[str, list[str]]] = {}
        for url, text in self._anchors(html, page_url, home):
            texts.setdefault(canonical_url(url), (url, []))[1].append(text)
        links: list[_Link] = []
        for url, found in texts.values():
            title = next((text for text in found if self._title_matches(text)), None)
            if title is not None:
                links.append(_Link(url, title))
        return links

    def _anchors(self, html: str, page_url: str, home: frozenset[str]) -> Iterator[tuple[str, str]]:
        """(url, text) of every link with a text on the company's own domains (``home``: of the
        careers URL and of the page after redirects) whose path looks like a job."""
        soup = BeautifulSoup(html, "lxml")
        page_key = canonical_url(page_url)
        for anchor in soup.find_all("a", href=True):
            href = str(anchor.get("href", "")).strip()
            if not href or href.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
                continue
            try:
                url = urldefrag(urljoin(page_url, href))[0]
            except ValueError:  # for example an unclosed IPv6 bracket
                continue
            if canonical_url(url) == page_key or not self._is_job_link(url, home):
                continue
            text = " ".join(anchor.get_text(" ").split())
            text = text or " ".join(str(anchor.get("aria-label") or "").split())
            if text:
                yield url, text

    def _is_job_link(self, url: str, home: frozenset[str]) -> bool:
        """A link on the company's own domain whose path looks like a job. A link RawJob would
        refuse (a control character, a bad port) is never one, so it is never fetched."""
        if not is_http_url(url):
            return False
        parts = urlsplit(url)
        if registrable_domain(parts.hostname or "") not in home:
            return False
        return any(pattern.search(parts.path) for pattern in self._patterns)

    def _read_job_page(self, run: _Run, link: _Link, client: HttpGetter) -> None:
        """One job page. A page that landed on a system we do not read is not read: the read is
        incomplete (nothing closes) and the owner is told (``_finish``)."""
        try:
            page = _get(link.url, client)
        except _NotRead as stop:
            run.result.pages_fetched += stop.fetched
            run.not_read = run.not_read or stop.board
            run.result.complete = False
            return
        except FetchError as exc:
            run.result.pages_fetched += 1
            self._fail(run, exc)
            return
        run.result.pages_fetched += 1
        if not _is_html(page):
            self._fail(run, FetchError("bad_content_type"))
            return
        html = page.text()
        before = run.postings_found
        self._add_postings(run, html, page.url, link.url)
        if run.postings_found > before:
            return
        raw = self._job_from_text(run, link, html)
        if raw is None:
            run.result.skipped_invalid += 1
        else:
            self._add_job(run, raw)

    def _job_from_text(self, run: _Run, link: _Link, html: str) -> RawJob | None:
        """No JSON-LD: the link text is the title, the main text of the page is the description.
        The id is ``stable_id`` of the link key and the title (ADR-013 point 3). None when the
        job is invalid."""
        title = link.title
        try:
            return RawJob(
                source_kind="careers_page",
                source_key=run.source_key,
                external_id=stable_id(run.listing.own_key(link.url), title, ""),
                title=title[:300],
                company_name=run.spec.name,
                url=link.url[:1000],
                description_text=main_text(html, self._cfg.jobs.max_description_chars),
            )
        except ValueError:  # UnicodeError and a pydantic ValidationError too
            return None

    @staticmethod
    def _fail(run: _Run, exc: FetchError) -> None:
        run.result.complete = False
        if run.first_error is None:
            run.first_error = exc
