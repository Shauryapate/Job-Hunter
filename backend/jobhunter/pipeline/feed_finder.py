"""Find a company's feed: try its slug on each official hiring-system feed (design 4).

ADR-012 point 8 "Finding a company's feed". This is the one implementation of "try a slug on
the official feeds"; the app route, the CLI and later builds call it.

A hit is only a suggestion. A token is just a name: `acme` on a feed may be another company,
an old board or a test board. So find_feeds writes nothing and stores nothing; it shows what
each feed answered, and the owner confirms one board by eye (confirm_feed), or not at all.

Lesson 3: a probe that is not sure is `unsure`, never `not_found`. Only a real 404 is
"not there". A redirect off the feed address, a final URL elsewhere, robots.txt, a block, a
time-out, a bad shape, the request limit or the time limit all give `unsure`. An empty board is
never confirmable (design 4.7).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol
from urllib.parse import urlsplit

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models import Company, Job, JobSource
from jobhunter.pipeline.config import (
    FeedRule,
    FinderConfig,
    HttpConfig,
    SourcesConfig,
    finder_hop_requests,
)
from jobhunter.pipeline.store import MANUAL, OPEN, READ_FOR
from jobhunter.sources.base import (
    ATS_KINDS,
    AdapterInfo,
    AtsKind,
    Clock,
    ErrorKind,
    FeedAdapter,
    FeedProbe,
    FetchError,
    FetchResult,
    HttpGetter,
    OffFeedRedirect,
)
from jobhunter.sources.urls import split_url

logger = logging.getLogger(__name__)

NOTE_REQUEST_LIMIT: Final = "request limit"
NOTE_TIME_LIMIT: Final = "time limit"
_NOTE_CHARS: Final = 300


class CountingGetter(HttpGetter, Protocol):
    """The finder's client: an HttpGetter that also counts its requests (PoliteClient)."""

    def stats(self) -> Mapping[str, int]:
        """Counts so far; the cap reads "requests" (every request sent, robots.txt included)."""
        ...


class FinderProbe(FeedProbe):
    """A FeedProbe as the finder settled it, with a short reason the owner can read.

    note is "moved to {host}" (host only), "request limit" or "time limit"; None otherwise.
    """

    note: str | None = Field(default=None, max_length=_NOTE_CHARS)


class FeedNotConfirmable(ValueError):
    """The probe did not find a board that lists jobs, so it cannot be confirmed (design 4.7)."""


@dataclass(frozen=True)
class ConfirmResult:
    """What the page needs after a confirm (design 4.5 step 7)."""

    old_open_jobs: int  # open jobs of this company from other sources a run may close later
    may_close: bool  # the new system's rule: may its reads close jobs at all


def finder_http_config(cfg: SourcesConfig) -> HttpConfig:
    """The http settings of the finder's client: max_redirects, max_retries and the request
    time-out from `finder`; everything else (robots.txt, the gap, the cache) as for a run.

    The request cap counts on the first two (design 4.2): the most one hop can cost is worked
    out from them (finder_hop_requests). The time-out bounds how long one hop can take, so a
    press ends soon after max_seconds (see _Budget).
    """
    finder = cfg.finder
    return cfg.http.model_copy(
        update={
            "max_redirects": finder.max_redirects,
            "max_retries": finder.max_retries,
            "timeout_seconds": finder.request_timeout_seconds,
        }
    )


def confirm_http_config(cfg: SourcesConfig) -> HttpConfig:
    """The finder's client settings for the confirm's second probe: no page is served from the
    page cache (cache_ttl_minutes 0), so the board is read as it is now.

    Every read sends a request, through the same robots.txt rules, 2-second gap, request cap
    and lock. When the cache holds an ETag or date for the page, the request is conditional: a
    304 means the server itself says the board has not changed since. robots.txt answers stay
    cached as for every read (robots_cache_hours). The answer is cached as usual, so a find
    press after it sees the board as the confirm saw it.
    """
    return finder_http_config(cfg).model_copy(update={"cache_ttl_minutes": 0})


def feed_hint(ats: str | None, detected_system: str | None) -> AtsKind | None:
    """The feed kind a company row already hints at (its ats note, else the detected system)."""
    for value in (ats, detected_system):
        for kind in ATS_KINDS:
            if value == kind:
                return kind
    return None


def find_feeds(
    slug: str,
    infos: Sequence[AdapterInfo],
    adapters: Mapping[AtsKind, FeedAdapter],
    client: CountingGetter,
    cfg: FinderConfig,
    *,
    clock: Clock,
    hint: str | None = None,
    skip: Collection[tuple[str, str]] = (),
) -> list[FinderProbe]:
    """Probe the slug on each feed, the hinted system first, then the order of `infos`.

    Stops at the first `found`. `skip` holds the (system, token) boards already tried (never a
    line that hit the request or time limit), so "Look further" continues after them. At most
    cfg.max_probes probes and cfg.max_requests requests (robots.txt and redirects included) per
    call, and no hop starts after cfg.max_seconds; what is left after the request or time limit
    is listed as `unsure` with that note. Never raises. Stores nothing.
    """
    plan = _plan(slug, infos, adapters, cfg, hint, skip)
    budget = _Budget(client, cfg, clock)
    probes: list[FinderProbe] = []
    for index, (info, token) in enumerate(plan):
        limit = budget.limit()
        if limit is not None:
            probes.extend(_unsure(rest, rest_token, limit) for rest, rest_token in plan[index:])
            break
        probe = _probe_one(info, adapters[info.kind], token, budget, cfg.sample_titles)
        probes.append(probe)
        if probe.status == "found":
            break
    return probes


def confirm_feed(
    session: Session,
    company: Company,
    probe: FeedProbe,
    feeds: Mapping[AtsKind, FeedRule],
) -> ConfirmResult:
    """Save the board the owner confirmed. Only after the owner pressed "Use this board".

    Refuses (FeedNotConfirmable) unless the probe is `found` with at least one job. Writes only
    ats, ats_token, ats_region, check_status = "unverified" and last_error_kind = None (and
    updated_at, as any write); never jobs or job sources, never closes anything. Flushes; the
    caller commits. Returns the open jobs of other sources and the new system's may_close.
    """
    if probe.status != "found" or probe.error_kind is not None or (probe.job_count or 0) < 1:
        raise FeedNotConfirmable("This board lists no jobs, so it cannot be confirmed.")
    company.ats = probe.system
    company.ats_token = probe.token
    company.ats_region = probe.region
    company.check_status = "unverified"
    company.last_error_kind = None
    session.flush()
    logger.info("feed confirmed: slug=%s system=%s", company.slug, probe.system)
    old = old_open_jobs(session, company, (probe.system, probe.token))
    return ConfirmResult(old_open_jobs=old, may_close=feeds[probe.system].may_close)


def old_open_jobs(session: Session, company: Company, current: tuple[str, str]) -> int:
    """Open jobs of this company with an open source a run may count as old (ADR-013 point 3).

    The same sources count_old_source_misses looks at: read by a run for this company, not
    pasted, and of another (kind, key) than `current`. Reads only.
    """
    statement = (
        select(JobSource)
        .join(Job, JobSource.job_id == Job.id)
        .where(
            JobSource.user_id == company.user_id,
            Job.company_id == company.id,
            Job.status == OPEN,
            JobSource.closed_at.is_(None),
            JobSource.source_kind != MANUAL,
        )
    )
    jobs = {
        source.job_id
        for source in session.scalars(statement)
        if (source.source_kind, source.source_key) != current
        and source.meta.get(READ_FOR) == company.id
    }
    return len(jobs)


# ---------------------------------------------------------------- planning


def _plan(
    slug: str,
    infos: Sequence[AdapterInfo],
    adapters: Mapping[AtsKind, FeedAdapter],
    cfg: FinderConfig,
    hint: str | None,
    skip: Collection[tuple[str, str]],
) -> list[tuple[AdapterInfo, str]]:
    """(system, token) pairs in probe order, without skipped or repeated pairs, at most
    cfg.max_probes."""
    skipped = {(system, _token_key(token)) for system, token in skip}
    ordered = sorted(infos, key=lambda info: info.kind != hint)  # stable: registry order stays
    plan: list[tuple[AdapterInfo, str]] = []
    for info in ordered:
        if info.kind not in adapters:
            continue
        for token in _tokens(info, slug, cfg.candidates_per_system):
            pair = (info.kind, _token_key(token))
            if pair not in skipped and all((i.kind, _token_key(t)) != pair for i, t in plan):
                plan.append((info, token))
    return plan[: cfg.max_probes]


def _token_key(token: str) -> str:
    """How board names are compared: without letter case, as run.py does. Pinpoint,
    Teamtailor and Workable lower-case them, so "KestrelLabs" and "kestrellabs" are one board."""
    return token.lower()


def _tokens(info: AdapterInfo, slug: str, per_system: int) -> list[str]:
    """The first per_system distinct, non-empty candidates; none when the rule fails."""
    try:
        candidates = info.candidates(slug)
    except Exception as exc:  # one bad rule never stops the other systems
        logger.warning("feed candidates failed: system=%s error=%s", info.kind, type(exc).__name__)
        return []
    tokens: list[str] = []
    for token in candidates:
        if isinstance(token, str) and token and token not in tokens:
            tokens.append(token)
    return tokens[:per_system]


# ---------------------------------------------------------------- limits


class _Budget:
    """The request cap and the deadline of one call of find_feeds.

    The same check runs before each probe and before every hop inside one (_ProbeClient): no
    hop starts once one more hop could pass max_requests, and none starts after max_seconds.
    So a press ends within max_seconds plus the time of the one hop that was already going.

    The time of one hop is bounded by config: pipeline/config.py worst_press_seconds works out
    the longest press (500 s with the shipped config), and the config loader refuses settings
    whose press could outlive its lock (run.stale_minutes). A usual hop (no crawl delay, a
    server that answers at once) takes a few seconds.
    """

    def __init__(self, client: CountingGetter, cfg: FinderConfig, clock: Clock) -> None:
        self.client = client
        self._max_requests = cfg.max_requests
        self._hop_requests = finder_hop_requests(cfg)
        self._start_used = self._total()
        self._clock = clock
        self._deadline = clock.monotonic() + cfg.max_seconds

    def used(self) -> int:
        """Requests made since this call started, robots.txt reads and redirect hops included."""
        return self._total() - self._start_used

    def limit(self) -> str | None:
        """The note when the next probe or hop may not start: it could pass the request cap, or
        the time is up. None when it may start."""
        if self.used() + self._hop_requests > self._max_requests:
            return NOTE_REQUEST_LIMIT
        if self._clock.monotonic() >= self._deadline:
            return NOTE_TIME_LIMIT
        return None

    def _total(self) -> int:
        # PoliteClient counts every request it sends in "requests": robots.txt reads, redirect
        # hops and retries included ("robots_fetches" is a subset, so it is not added again).
        return self.client.stats().get("requests", 0)


class _ProbeClient:
    """The client one probe uses: it watches what the probe met and refuses any hop that could
    pass the cap or would start after the deadline, or that leaves the feed host of a system
    whose adapter passes no stay of its own. It changes no other answer and no other error.

    Off the feed: an adapter without its own stay (Greenhouse, Lever, Ashby)
    may only hop on the host it asked for, and only to an address its system calls its feed
    (AdapterInfo.is_feed_url). Any other hop is refused before its DNS, robots.txt read and
    request, like an off-feed redirect of an adapter with its own stay (OffFeedRedirect: the
    probe is unsure, "moved to {host}"). So a finder probe never reads a body from another
    host. An adapter that passes its own stay decides for itself.

    The limits are checked before every hop of every get, the first URL too: get hands the
    client a stay that asks the budget. The client asks stay before each hop's DNS, robots.txt
    read and request (HttpGetter.get), and between two asks it sends at most one hop's worth of
    requests (finder_hop_requests). So a press never passes max_requests, with or without the
    adapter's own stay, and no hop starts after max_seconds. A refused hop is not requested; the
    adapter gets FetchError "run_page_cap", and the probe is settled as "request limit" or
    "time limit".
    """

    def __init__(self, budget: _Budget, info: AdapterInfo) -> None:
        self._budget = budget
        self._info = info
        self.limit: str | None = None  # the note of a hop the budget refused
        self.saw_404 = False
        self.moved_to: str | None = None  # the refused hop's host (OffFeedRedirect)
        self.final_host: str | None = None  # a final host other than the requested one
        # such a final host that no rule of this system vouches for (_vouched): never found
        self.elsewhere: str | None = None

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        try:
            result = self._budget.client.get(url, accept=accept, stay=self._guard(url, stay))
        except FetchError as exc:
            if self.limit is not None:  # the guard refused a hop (OffFeedRedirect): none sent
                raise FetchError("run_page_cap") from None
            if isinstance(exc, OffFeedRedirect):
                self.moved_to = exc.host
            self.saw_404 = self.saw_404 or exc.kind == "http_404"
            raise
        final = _host(result.url)
        if final is not None and final != _host(url):
            self.final_host = final
            if not self._vouched(result.url, stay):
                self.elsewhere = final
        return result

    def _vouched(self, final_url: str, stay: Callable[[str], bool] | None) -> bool:
        """Whether an answer from another host than the one asked may still be this board's:
        only when the adapter's own stay let every hop through and the final address is one of
        this system's feed addresses (Workable's documented hop from www.workable.com to
        apply.workable.com). The adapter's own final-URL check then decides about the token."""
        return stay is not None and _is_feed_address(self._info, final_url)

    def _guard(self, url: str, stay: Callable[[str], bool] | None) -> Callable[[str], bool]:
        """The adapter's stay, or without one the feed-host rule; then the limits. A
        cached page's final URL is asked too; near a limit that may refuse a read that costs
        nothing, which only errs on the safe side."""
        requested = _host(url)

        def allowed(hop: str) -> bool:
            if stay is not None:
                if not stay(hop):
                    return False  # off the feed: the client raises OffFeedRedirect, sends nothing
            elif _host(hop) != requested or not _is_feed_address(self._info, hop):
                return False  # no stay of its own: only its feed host (OffFeedRedirect, unsent)
            limit = self._budget.limit()
            if limit is not None:
                self.limit = limit
                return False
            return True

        return allowed


def _host(url: str) -> str | None:
    parts = split_url(url)
    return parts[0] if parts is not None else None


def _is_feed_address(info: AdapterInfo, url: str) -> bool:
    """True when this system's own rule (AdapterInfo.is_feed_url, the one adapter list) says
    url is its feed address. A URL split_url refuses is none (urlsplit is only asked after it
    split the same URL, so it cannot fail here)."""
    host = _host(url)
    return host is not None and info.is_feed_url(host, urlsplit(url).path)


# ---------------------------------------------------------------- one probe


def _probe_one(
    info: AdapterInfo, adapter: FeedAdapter, token: str, budget: _Budget, sample_titles: int
) -> FinderProbe:
    """One probe through the watching client, settled by the finder's own status rules."""
    seen = _ProbeClient(budget, info)
    raw: FeedProbe | None
    try:
        raw = adapter.probe(token, seen, region="global")
    except Exception as exc:  # a probe never raises; if one does, it is not sure
        logger.warning("feed probe failed: system=%s error=%s", info.kind, type(exc).__name__)
        raw = None
    probe = _settle(info, token, raw, seen, sample_titles)
    logger.info(
        "feed probe: system=%s status=%s kind=%s", info.kind, probe.status, probe.error_kind
    )
    return probe


def _settle(
    info: AdapterInfo, token: str, raw: FeedProbe | None, seen: _ProbeClient, sample_titles: int
) -> FinderProbe:
    """The finder's status rules (design 4.2) on top of what the adapter said."""
    if seen.limit is not None:
        return _unsure(info, token, seen.limit)
    if seen.moved_to is not None:
        return _unsure(info, token, _moved(seen.moved_to), "board_not_found")
    if seen.elsewhere is not None:  # the answer came from another host: never found
        return _unsure(info, token, _moved(seen.elsewhere), "board_not_found")
    if raw is None or raw.system != info.kind or _token_key(raw.token) != _token_key(token):
        return _unsure(info, token, None, "internal")
    token = raw.token  # the adapter's own form (lower case for the new systems) is what is kept
    if raw.error_kind is None and raw.status in ("found", "empty"):
        return _answered(info, token, raw, sample_titles)
    said_not_there = raw.status == "not_found" or raw.error_kind == "board_not_found"
    if said_not_there and seen.saw_404 and seen.final_host is None:  # a real 404 only
        return _probe(info, token, status="not_found", error_kind="board_not_found")
    # "not there" after landing on another host: the feed moved (or is another company's)
    host = seen.final_host if said_not_there else None
    note = _moved(host) if host is not None else None
    return _unsure(info, token, note, raw.error_kind or "internal")


def _answered(info: AdapterInfo, token: str, raw: FeedProbe, sample_titles: int) -> FinderProbe:
    """A feed that answered in shape: found with at least one job, else empty."""
    count = raw.job_count
    if raw.status == "found" and count is None:  # "found" without a count proves nothing
        return _unsure(info, token, None, "schema")
    if raw.status == "empty" and count:  # "empty" with jobs: the adapter contradicts itself
        return _unsure(info, token, None, "schema")
    if not count:
        return _probe(info, token, status="empty", job_count=0, board_name=raw.board_name)
    return _probe(
        info,
        token,
        status="found",
        job_count=count,
        more=raw.more,
        board_name=raw.board_name,
        sample_titles=raw.sample_titles[:sample_titles],
    )


def _unsure(
    info: AdapterInfo, token: str, note: str | None, error_kind: ErrorKind | None = None
) -> FinderProbe:
    return _probe(info, token, status="unsure", note=note, error_kind=error_kind)


def _moved(host: str) -> str:
    return f"moved to {host}"[:_NOTE_CHARS]


def _probe(info: AdapterInfo, token: str, **fields: object) -> FinderProbe:
    """A FinderProbe for this system and token, with the public board link when it is valid."""
    return FinderProbe.model_validate(
        {"system": info.kind, "token": token, "board_url": _board_url(info, token)} | fields
    )


def _board_url(info: AdapterInfo, token: str) -> str | None:
    try:
        url = info.board_page_url(token, "global")
    except Exception:  # a bad link only loses the link
        return None
    return url if split_url(url) is not None and len(url) <= 1000 else None
