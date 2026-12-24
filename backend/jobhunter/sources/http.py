"""The polite HTTP client: the one network door of sources/ and pipeline/ (hard rules 3 and 5).

ADR-012 and ARCHITECTURE section 12.2 "Polite client rules". One client lives for one run:
the robots.txt answers, the login blocks and the circuit breaker are kept in memory for that run.
The gap and the crawl delay per registrable domain are kept for the whole process in one
DomainGate, shared by every client (runs, the CLI and manual adds, from any thread). Pages and
robots.txt answers are also kept on disk under cache_dir.

Every URL, also every redirect hop and every robots.txt URL and its redirects, is first turned
into the exact URL httpx sends (dot segments removed, unreserved escapes decoded, the rest
percent-encoded, the host read back as a valid IDNA name). That one spelling is checked in this
order before any request: http(s) only and no user info, denylist and not-read system (both also
on the spelling given), public host after DNS, circuit breaker, login block, robots.txt (fetched
once per scheme and host), crawl delay. Only then the page cache or the network is used, both with
that same spelling. All waiting goes through the Clock, so tests never wait.

A URL on a system the careers reader never reads (Workday, SmartRecruiters, Keka, Darwinbox;
ADR-012 point 8 "Every hop is checked first") is never requested, and neither is its robots.txt:
the read stops with NotReadSystemError, which keeps the system and the link. When robots.txt of a
host redirects onto such a system, the link kept is the page whose robots.txt it was.

A feed read passes ``stay`` (ADR-012 point 8 "A feed never leaves its own address"): each hop,
the first URL too, must pass it right after the denylist and not-read checks and before DNS,
robots.txt and the request. A hop that does not is never requested: OffFeedRedirect.

The official feeds (adapters.is_feed_url: by host and path) and, for a feed read, every hop that
passes its ``stay`` may answer up to http.max_feed_mb; every other answer, robots.txt included, up
to http.max_response_mb (ADR-012 point 8 "Feed size"). The limit is decided per hop.

Logs hold the host, the status and the error kind only: never a body, never a query string.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
import threading
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Final
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from jobhunter.pipeline.config import HttpConfig
from jobhunter.sources import adapters
from jobhunter.sources.base import (
    Clock,
    ErrorKind,
    FetchError,
    FetchResult,
    NotReadSystemError,
    OffFeedRedirect,
    SystemClock,
)
from jobhunter.sources.denylist import is_denied
from jobhunter.sources.detect import not_read_system
from jobhunter.sources.domains import (
    check_public_url,
    registrable_domain,
    system_resolve,
    url_host,
)
from jobhunter.sources.robots import MAX_ROBOTS_BYTES, RobotsPolicy, policy_from_response

logger = logging.getLogger(__name__)

REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
_RETRY_KINDS: Final[frozenset[ErrorKind]] = frozenset({"timeout", "network"})
_KEPT_HEADERS: Final[tuple[str, ...]] = (
    "content-type",
    "etag",
    "last-modified",
    "location",
    "retry-after",
)
_ROBOTS_ACCEPT: Final[str] = "text/plain, */*;q=0.5"
_CHUNK_BYTES: Final[int] = 64 * 1024
_BODY_DEADLINE_FACTOR: Final[float] = 3.0  # the whole body must arrive within 3 x timeout
_BASE_STATS: Final[tuple[str, ...]] = (
    "requests",
    "cache_hits",
    "retries",
    "not_modified",
    "robots_fetches",
)
# RFC 3986 2.3 unreserved characters, percent-encoded: they mean the same as the plain character.
_UNRESERVED_ESCAPE: Final = re.compile(r"%(2[DEde]|3[0-9]|[46][1-9A-Fa-f]|[57][0-9Aa]|5[Ff]|7[Ee])")
_MB: Final[int] = 1024 * 1024
# A host as httpx sends it: IDNA-encoded labels, or an IP address (IPv6 without brackets).
_SENT_HOST: Final = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.?|[0-9a-f:.]+", re.IGNORECASE)


@dataclass(frozen=True)
class _LeadsOnto:
    """robots.txt of an origin redirects onto a not-read system, so nothing there is read."""

    system: str


@dataclass
class _Turn:
    """The gap state of one registrable domain. lock is held for a whole request."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    timeline: object = None
    last: float | None = None  # the clock's monotonic time when the last request ended
    crawl_delay: float = 0.0  # the largest crawl delay its robots.txt files asked for

    def use(self, clock: Clock) -> None:
        """Forget times measured on another clock: they cannot be compared (a test's fake)."""
        timeline = _timeline(clock)
        if self.timeline is not timeline:
            self.timeline, self.last, self.crawl_delay = timeline, None, 0.0


class DomainGate:
    """At most one request at a time per registrable domain, with the gap between them.

    One gate serves the whole process, so every PoliteClient in every thread waits its turn on
    it. Waiting goes through the asking client's Clock.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._turns: dict[str, _Turn] = {}

    @contextmanager
    def turn(self, domain: str, clock: Clock, min_gap: float) -> Iterator[None]:
        """Wait for the gap, hold the domain for one request, then note when it ended."""
        turn = self._turn(domain)
        with turn.lock:
            turn.use(clock)
            if turn.last is not None:
                wait = turn.last + max(min_gap, turn.crawl_delay) - clock.monotonic()
                if wait > 0:
                    clock.sleep(wait)
            try:
                yield
            finally:
                turn.last = clock.monotonic()

    def note_crawl_delay(self, domain: str, clock: Clock, delay: float) -> None:
        """Keep the largest crawl delay seen for the domain."""
        turn = self._turn(domain)
        with turn.lock:
            turn.use(clock)
            turn.crawl_delay = max(turn.crawl_delay, delay)

    def _turn(self, domain: str) -> _Turn:
        with self._lock:
            return self._turns.setdefault(domain, _Turn())


_GATE: Final = DomainGate()


@dataclass(frozen=True)
class _Answer:
    """One HTTP answer, read in full (within the size limit). Only a few headers are kept."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class _PageEntry(BaseModel):
    """What the page cache keeps per requested URL, next to the body file. Never cookies."""

    url: str
    final_url: str
    status: int
    content_type: str
    etag: str | None = None
    last_modified: str | None = None
    fetched_at: datetime


class _RobotsEntry(BaseModel):
    """What the robots cache keeps per scheme and host. Only 2xx and 4xx answers are kept."""

    origin: str
    status: int
    body: str
    fetched_at: datetime


class PoliteClient:
    """GET pages politely. Implements HttpGetter. Raises FetchError, never anything from httpx.

    One client per run and per thread: its own state is not locked. The gap per domain is
    kept in the process-wide DomainGate, which is.
    """

    def __init__(
        self,
        cfg: HttpConfig,
        cache_dir: Path,
        clock: Clock,
        transport: httpx.BaseTransport | None = None,
        resolve: Callable[[str], list[str]] | None = None,
    ) -> None:
        self._cfg = cfg
        self._pages_dir = cache_dir / "pages"
        self._robots_dir = cache_dir / "robots"
        self._clock = clock
        self._resolve = resolve if resolve is not None else system_resolve
        self._max_page_bytes = int(cfg.max_response_mb * _MB)
        self._max_feed_bytes = int(cfg.max_feed_mb * _MB)
        self._client = httpx.Client(
            transport=transport,
            follow_redirects=False,  # every hop is checked by _get
            timeout=cfg.timeout_seconds,
            trust_env=False,  # no proxy settings and no .netrc credentials from the environment
            headers={"User-Agent": cfg.user_agent},
        )
        self._robots: dict[str, RobotsPolicy | _LeadsOnto] = {}  # scheme://host[:port] -> policy
        self._failures: dict[str, int] = {}  # registrable domain -> failures in a row
        self._circuit_open: set[str] = set()
        self._login_blocked: set[str] = set()
        self._stats: Counter[str] = Counter()

    # ------------------------------------------------------------------ public

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        """GET one URL politely. Raises FetchError.

        With stay (a feed read), every hop must pass it before DNS, robots.txt or the request;
        a hop that does not raises OffFeedRedirect and is never requested (HttpGetter.get).
        """
        try:
            return self._get(url, accept, stay)
        except FetchError as exc:
            self._stats[exc.kind] += 1
            logger.info(
                "fetch failed: host=%s kind=%s status=%s", _safe_host(url), exc.kind, exc.status
            )
            raise

    def stats(self) -> Mapping[str, int]:
        """Counts for the run log: requests, cache_hits, retries, not_modified, robots_fetches,
        and one entry per error kind that happened."""
        counts = dict.fromkeys(_BASE_STATS, 0)
        counts.update(self._stats)
        return counts

    def close(self) -> None:
        """Close the connection pool."""
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------ one get

    def _get(self, url: str, accept: str, stay: Callable[[str], bool] | None) -> FetchResult:
        requested, domain = self._admit(self._stay_on(url, stay))
        cached = self._read_page(requested)
        current = requested
        for hop in range(self._cfg.max_redirects + 1):
            if hop > 0:
                current, domain = self._admit(self._stay_on(current, stay))
            self._obey_robots(current, domain)
            headers = {"Accept": accept}
            if hop == 0 and cached is not None:
                entry, body = cached
                if self._is_fresh(entry.fetched_at, timedelta(minutes=self._cfg.cache_ttl_minutes)):
                    return self._cache_hit(entry, body, stay)
                if entry.final_url == requested:
                    headers.update(_conditional_headers(entry))
            answer = self._exchange(domain, current, headers, feed_read=stay is not None)
            if answer.status in REDIRECT_STATUSES:
                location = answer.headers.get("location", "").strip()
                if not location:
                    raise FetchError("http_4xx", answer.status)
                current = urljoin(current, location)
                continue
            conditional = "If-None-Match" in headers or "If-Modified-Since" in headers
            return self._finish(requested, current, domain, answer, cached if conditional else None)
        raise FetchError("too_many_redirects")

    def _stay_on(self, url: str, stay: Callable[[str], bool] | None) -> str:
        """url when this read may request it; else OffFeedRedirect. No DNS, robots or request.

        The denylist and the not-read systems are checked first (they need no request), so a
        hop onto Workday still gives not_read_system with the system named.
        """
        if stay is not None:
            self._allowed_host(url)
            if not stay(url):
                raise OffFeedRedirect(_safe_host(url))
        return url

    def _admit(self, url: str) -> tuple[str, str]:
        """Checks that need no request. Returns the URL as httpx sends it and its domain.

        The denylist and the not-read systems are checked on the spelling given and on the one
        sent (before DNS and before any request); everything after, robots.txt included, uses
        only the one sent.
        """
        self._allowed_host(url)  # bad_url, denied_domain, not_read_system
        sent = _as_sent(url)  # bad_url
        host = self._allowed_host(sent)
        check_public_url(sent, self._resolve)  # not_public_host, network
        domain = registrable_domain(host)
        if domain in self._circuit_open:
            raise FetchError("host_circuit_open")
        if domain in self._login_blocked:
            raise FetchError("login_required")
        return sent, domain

    def _allowed_host(self, url: str) -> str:
        host = url_host(url)  # bad_url
        if is_denied(host, self._cfg.extra_denied_domains):
            raise FetchError("denied_domain")
        system = not_read_system(url)
        if system is not None:
            raise NotReadSystemError(system, url)
        return host

    def _obey_robots(self, url: str, domain: str) -> None:
        policy = self._robots_policy(url)
        if isinstance(policy, _LeadsOnto):
            raise NotReadSystemError(policy.system, url)
        if policy.unreachable:
            raise FetchError("robots_unreachable")
        delay = policy.crawl_delay()
        if delay is not None:
            if delay > self._cfg.max_crawl_delay_seconds:
                raise FetchError("crawl_delay_too_long")
            _GATE.note_crawl_delay(domain, self._clock, delay)
        if not policy.allows(url):
            raise FetchError("robots_disallowed")

    def _finish(
        self,
        requested: str,
        final: str,
        domain: str,
        answer: _Answer,
        cached: tuple[_PageEntry, bytes] | None,
    ) -> FetchResult:
        status = answer.status
        logger.debug("fetched: host=%s status=%s", _safe_host(final), status)
        if status == 304 and cached is not None:
            entry, body = cached
            self._stats["not_modified"] += 1
            refreshed = entry.model_copy(
                update={
                    "fetched_at": self._clock.now(),
                    "etag": answer.headers.get("etag", entry.etag),
                    "last_modified": answer.headers.get("last-modified", entry.last_modified),
                }
            )
            self._write_page(refreshed, body)
            return FetchResult(
                url=entry.final_url,
                status=200,
                content_type=entry.content_type,
                body=body,
                from_cache=True,
            )
        if 200 <= status < 300:
            content_type = answer.headers.get("content-type", "")
            if status == 200:
                entry = _PageEntry(
                    url=requested,
                    final_url=final,
                    status=status,
                    content_type=content_type,
                    etag=answer.headers.get("etag"),
                    last_modified=answer.headers.get("last-modified"),
                    fetched_at=self._clock.now(),
                )
                self._write_page(entry, answer.body)
            return FetchResult(
                url=final, status=status, content_type=content_type, body=answer.body
            )
        raise FetchError(self._error_kind(status, domain), status)

    def _error_kind(self, status: int, domain: str) -> ErrorKind:
        if status in (401, 403):
            self._login_blocked.add(domain)
            return "login_required"
        if status == 404:
            return "http_404"
        if status == 429:
            return "rate_limited"
        if status >= 500:
            return "http_5xx"
        return "http_4xx"

    def _cache_hit(
        self, entry: _PageEntry, body: bytes, stay: Callable[[str], bool] | None
    ) -> FetchResult:
        # The config may have denied it since, and an older version may have saved a page it
        # reached through a redirect onto a not-read system. Another read (without stay) may
        # have saved a page it reached through a redirect off this feed.
        self._stay_on(entry.final_url, stay)
        self._allowed_host(entry.final_url)
        self._stats["cache_hits"] += 1
        return FetchResult(
            url=entry.final_url,
            status=entry.status,
            content_type=entry.content_type,
            body=body,
            from_cache=True,
        )

    # ------------------------------------------------------------------ network

    def _exchange(
        self,
        domain: str,
        url: str,
        headers: Mapping[str, str],
        *,
        feed_read: bool = False,
    ) -> _Answer:
        """One request with the gap and the retries. Counts failures for the circuit.

        feed_read: this hop belongs to a read with stay and has passed it (False for pages and
        for robots.txt). See _body_limit.
        """
        attempt = 0
        while True:
            try:
                answer = self._request_in_turn(domain, url, headers, feed_read)
            except FetchError as exc:
                if exc.kind in _RETRY_KINDS and attempt < self._cfg.max_retries:
                    self._back_off(attempt, None)
                    attempt += 1
                    continue
                if exc.kind in _RETRY_KINDS:
                    self._record_failure(domain)
                raise
            if answer.status == 429 or answer.status >= 500:
                if attempt < self._cfg.max_retries:
                    self._back_off(attempt, answer.headers.get("retry-after"))
                    attempt += 1
                    continue
                self._record_failure(domain)
            else:
                self._failures[domain] = 0
            return answer

    def _request_in_turn(
        self,
        domain: str,
        url: str,
        headers: Mapping[str, str],
        feed_read: bool,
    ) -> _Answer:
        """One request, after the domain's gap on the process-wide gate."""
        with _GATE.turn(domain, self._clock, self._cfg.min_gap_seconds):
            self._stats["requests"] += 1
            try:
                return self._request_once(url, headers, feed_read)
            finally:
                self._client.cookies.clear()  # never keep or send cookies

    def _request_once(self, url: str, headers: Mapping[str, str], feed_read: bool) -> _Answer:
        try:
            with self._client.stream("GET", url, headers=dict(headers)) as response:
                body = self._read_body(response, self._body_limit(url, feed_read))
                kept = {k: response.headers[k] for k in _KEPT_HEADERS if k in response.headers}
                return _Answer(status=response.status_code, headers=kept, body=body)
        except httpx.TimeoutException:
            raise FetchError("timeout") from None
        except httpx.InvalidURL:
            raise FetchError("bad_url") from None
        except httpx.HTTPError:
            raise FetchError("network") from None
        except ValueError:  # httpx reading a host or URL it cannot encode (IDNAError and the like)
            raise FetchError("bad_url") from None

    def _body_limit(self, url: str, feed_read: bool) -> int:
        """The size limit for the answer of this hop: larger for an official feed address, or
        for a hop of a read with stay (a Teamtailor custom domain). Such a hop has already
        passed stay in _stay_on, so stay is never asked again here (it may have side effects,
        such as the feed finder's request cap). A careers page's hop to some site's /jobs.rss
        has no stay, so it keeps the page limit."""
        feed = feed_read or adapters.is_feed_url(url)
        return self._max_feed_bytes if feed else self._max_page_bytes

    def _read_body(self, response: httpx.Response, max_bytes: int) -> bytes:
        """The body, decoded from gzip and the like, stopped above the size limit.

        The httpx timeout holds for each read; a server that drips bytes slowly is also cut off
        when the whole body takes longer than _BODY_DEADLINE_FACTOR times the timeout.
        """
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise FetchError("too_large", response.status_code)
        deadline = self._clock.monotonic() + self._cfg.timeout_seconds * _BODY_DEADLINE_FACTOR
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_bytes(_CHUNK_BYTES):
            size += len(chunk)
            if size > max_bytes:
                raise FetchError("too_large", response.status_code)
            if self._clock.monotonic() > deadline:
                raise FetchError("timeout")
            chunks.append(chunk)
        return b"".join(chunks)

    def _back_off(self, attempt: int, retry_after: str | None) -> None:
        self._stats["retries"] += 1
        wait = self._retry_after_seconds(retry_after)
        if wait is None:
            wait = self._cfg.backoff_seconds * 2**attempt
        self._clock.sleep(min(max(wait, 0.0), self._cfg.max_backoff_seconds))

    def _retry_after_seconds(self, value: str | None) -> float | None:
        if value is None:
            return None
        text = value.strip()
        if text.isdigit():
            return float(text)
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if when.tzinfo is None:
            return None
        return (when - self._clock.now()).total_seconds()

    def _record_failure(self, domain: str) -> None:
        self._failures[domain] = self._failures.get(domain, 0) + 1
        if self._failures[domain] >= self._cfg.host_failure_limit:
            self._circuit_open.add(domain)
            logger.info("host circuit open: domain=%s", domain)

    # ------------------------------------------------------------------ robots.txt

    def _robots_policy(self, url: str) -> RobotsPolicy | _LeadsOnto:
        origin = _origin(url)
        policy = self._robots.get(origin)
        if policy is None:
            policy = self._read_robots(origin)
            if policy is None:
                policy = self._fetch_robots(origin)
            self._robots[origin] = policy
        return policy

    def _fetch_robots(self, origin: str) -> RobotsPolicy | _LeadsOnto:
        """GET robots.txt through the same gap and checks. Redirects are followed (RFC 9309),
        each hop admitted first: a hop onto a not-read system is not requested."""
        self._stats["robots_fetches"] += 1
        current = f"{origin}/robots.txt"
        try:
            for _ in range(self._cfg.max_redirects + 1):
                current, domain = self._admit(current)
                answer = self._exchange(domain, current, {"Accept": _ROBOTS_ACCEPT})
                location = answer.headers.get("location", "").strip()
                if answer.status in REDIRECT_STATUSES and location:
                    current = urljoin(current, location)
                    continue
                break
            else:
                return policy_from_response(None, b"", self._cfg.robots_agent)
        except NotReadSystemError as exc:
            logger.info("robots.txt not read: host=%s kind=%s", _safe_host(origin), exc.kind)
            return _LeadsOnto(exc.system)
        except FetchError as exc:
            logger.info("robots.txt not read: host=%s kind=%s", _safe_host(origin), exc.kind)
            return policy_from_response(None, b"", self._cfg.robots_agent)
        logger.debug("robots.txt: host=%s status=%s", _safe_host(origin), answer.status)
        policy = policy_from_response(answer.status, answer.body, self._cfg.robots_agent)
        if not policy.unreachable:
            self._write_robots(origin, answer.status, answer.body)
        return policy

    def _read_robots(self, origin: str) -> RobotsPolicy | None:
        path = self._robots_dir / f"{_key(origin)}.json"
        try:
            entry = _RobotsEntry.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError, ValueError) as exc:
            logger.warning("robots cache unreadable (%s)", type(exc).__name__)
            return None
        max_age = timedelta(hours=self._cfg.robots_cache_hours)
        if entry.origin != origin or not self._is_fresh(entry.fetched_at, max_age):
            return None
        return policy_from_response(
            entry.status, entry.body.encode("utf-8"), self._cfg.robots_agent
        )

    def _write_robots(self, origin: str, status: int, body: bytes) -> None:
        entry = _RobotsEntry(
            origin=origin,
            status=status,
            body=body[:MAX_ROBOTS_BYTES].decode("utf-8", errors="replace"),
            fetched_at=self._clock.now(),
        )
        _write_atomic(self._robots_dir / f"{_key(origin)}.json", entry.model_dump_json().encode())

    # ------------------------------------------------------------------ page cache

    def _read_page(self, url: str) -> tuple[_PageEntry, bytes] | None:
        key = _key(url)
        try:
            entry = _PageEntry.model_validate_json((self._pages_dir / f"{key}.json").read_bytes())
            body = (self._pages_dir / f"{key}.body").read_bytes()
        except FileNotFoundError:
            return None
        except (OSError, ValidationError, ValueError) as exc:
            logger.warning("http cache unreadable (%s)", type(exc).__name__)
            return None
        if entry.url != url:
            return None
        return entry, body

    def _write_page(self, entry: _PageEntry, body: bytes) -> None:
        key = _key(entry.url)
        # Body first: a meta file never points at a missing or older body of another answer.
        if _write_atomic(self._pages_dir / f"{key}.body", body):
            _write_atomic(self._pages_dir / f"{key}.json", entry.model_dump_json().encode())

    def _is_fresh(self, fetched_at: datetime, max_age: timedelta) -> bool:
        if fetched_at.tzinfo is None:  # a hand-edited cache file: treat as stale
            return False
        age = self._clock.now() - fetched_at
        return timedelta(0) <= age < max_age


# ---------------------------------------------------------------------- helpers


def _conditional_headers(entry: _PageEntry) -> dict[str, str]:
    headers: dict[str, str] = {}
    if entry.etag:
        headers["If-None-Match"] = entry.etag
    if entry.last_modified:
        headers["If-Modified-Since"] = entry.last_modified
    return headers


def _as_sent(url: str) -> str:
    """The URL exactly as httpx sends it. Raises FetchError("bad_url").

    httpx removes dot segments and percent-encodes; escaped unreserved characters ("%2e",
    "%6A") are decoded first (RFC 3986 6.2.2.2), so "/x/%2e%2e/jobs" is sent, and checked, as
    "/jobs". The result reads back to itself.

    A host that is not a valid name as sent (see _valid_host) is bad_url before any check.
    """
    try:
        parsed = httpx.URL(url.strip())
        if not _valid_host(parsed):
            raise FetchError("bad_url")
        path, mark, query = parsed.raw_path.decode("ascii").partition("?")
        plain = _UNRESERVED_ESCAPE.sub(lambda match: chr(int(match[1], 16)), path)
        if plain != path:
            parsed = parsed.copy_with(raw_path=f"{plain}{mark}{query}".encode("ascii"))
    except (httpx.InvalidURL, UnicodeError):
        raise FetchError("bad_url") from None
    return str(parsed)


def _valid_host(parsed: httpx.URL) -> bool:
    """True for an IP address or a name of letters, digits, "-" and "_" that IDNA reads back.

    Raises UnicodeError where httpx would raise it when it sends: it reads a leading "xn--" label
    with IDNA 2008 (URL.host). The standard codec then decodes every label, so "xn--a-.example"
    and "jobs.xn--zz.example" never reach a check or a request; nor does "myworkdayjobs%2ecom".
    """
    parsed.host  # noqa: B018  (raises idna.IDNAError, a UnicodeError, as a send would)
    parsed.raw_host.decode("idna")
    return _SENT_HOST.fullmatch(parsed.raw_host.decode("ascii")) is not None


def _timeline(clock: Clock) -> object:
    """What a clock's monotonic times can be compared with: every SystemClock shares one."""
    return SystemClock if isinstance(clock, SystemClock) else clock


def _origin(url: str) -> str:
    """scheme://host[:port] of an already admitted URL."""
    parts = urlsplit(url)
    host = url_host(url)
    if ":" in host:
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port is not None else ""
    return f"{parts.scheme.lower()}://{host}{port}"


def _key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _safe_host(url: str) -> str:
    """The host for a log line, never the path or query."""
    try:
        return url_host(url)
    except FetchError:
        return "-"


def _write_atomic(path: Path, data: bytes) -> bool:
    """Write a cache file through a temporary file. A failed write is logged and ignored."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(temp_name, path)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise
    except OSError as exc:
        logger.warning("http cache write failed (%s)", type(exc).__name__)
        return False
    return True
