"""The feed finder service (design 4.2-4.5, T7): order, stop rule, skip, limits, status rules,
and the confirm step.

Fake adapters probe through a real PoliteClient on a fake site with a fake clock, so the request
cap counts real requests, robots.txt reads and redirect hops. Every company here is made up.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from jobhunter.db.models import Company, Job, JobSource
from jobhunter.pipeline.config import FinderConfig, SourcesConfig
from jobhunter.pipeline.feed_finder import (
    NOTE_REQUEST_LIMIT,
    NOTE_TIME_LIMIT,
    FeedNotConfirmable,
    FinderProbe,
    confirm_feed,
    confirm_http_config,
    feed_hint,
    find_feeds,
    finder_http_config,
    old_open_jobs,
)
from jobhunter.pipeline.store import READ_FOR
from jobhunter.sources import ashby, greenhouse, lever, pinpoint, teamtailor, workable
from jobhunter.sources.base import (
    ATS_KINDS,
    AdapterInfo,
    AtsKind,
    CompanySpec,
    FeedAdapter,
    FeedProbe,
    FetchError,
    HttpGetter,
    OffFeedRedirect,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
)
from jobhunter.sources.http import PoliteClient
from tests.pipeline.conftest import Ingest, add_company, make_raw
from tests.sources.conftest import Call, FakeClock, FakeSite, public_resolve

SLUG = "kestrel-labs"
TITLES = ["Senior Data Scientist at Kestrel", "ML Engineer at Kestrel", "Analyst", "Intern", "Lead"]

Script = Callable[[str, HttpGetter], FeedProbe]


def feed_url(kind: str, token: str) -> str:
    """One origin per (system, token): every probe pays its own robots.txt read."""
    return f"https://{token}.feeds-{kind}.example/feed"


@dataclass
class FakeFeed:
    """A feed adapter that maps answers the way design 3.0 asks a real one to.

    With `script`, probe gives that answer instead (to test the finder's own rules). With
    stay_on_feed=False it passes no stay of its own, as Greenhouse, Lever and Ashby (the finder
    then keeps it on its feed host); with stay_anywhere its own stay allows every hop.
    """

    system: AtsKind
    stay_on_feed: bool = True
    stay_anywhere: bool = False
    script: Script | None = None
    kind: SourceKind = field(init=False)

    def __post_init__(self) -> None:
        self.kind = self.system

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        raise AssertionError("the finder never reads a whole feed")

    def fetch_one(
        self,
        token: str,
        job_id: str,
        client: HttpGetter,
        *,
        region: Region = "global",
        company_name: str | None = None,
    ) -> RawJob | None:
        raise AssertionError("the finder never reads one job")

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        if self.script is not None:
            return self.script(token, client)
        url = feed_url(self.system, token)
        stay = _stay_rule(url, self.stay_on_feed, self.stay_anywhere)
        try:
            result = client.get(url, accept="application/json", stay=stay)
        except FetchError as exc:
            gone = exc.kind == "http_404" or isinstance(exc, OffFeedRedirect)
            if gone:
                return self._answer(token, "not_found", error_kind="board_not_found")
            return self._answer(token, "unsure", error_kind=exc.kind)
        if result.url != url:  # the final URL check of design 3.0
            return self._answer(token, "not_found", error_kind="board_not_found")
        try:
            data = result.parse_json()
            titles = [str(title) for title in data["jobs"]]
        except (FetchError, KeyError, TypeError):
            return self._answer(token, "unsure", error_kind="schema")
        return self._answer(
            token,
            "found" if titles else "empty",
            job_count=len(titles),
            sample_titles=titles,
            board_name=data.get("name"),
        )

    def _answer(self, token: str, status: str, **fields: Any) -> FeedProbe:
        return FeedProbe.model_validate(
            {"system": self.system, "token": token, "status": status} | fields
        )


def _stay_rule(url: str, on_feed: bool, anywhere: bool) -> Callable[[str], bool] | None:
    if anywhere:
        return lambda hop: True
    return (lambda hop: hop == url) if on_feed else None


def info_for(kind: AtsKind, candidates: Callable[[str], list[str]] | None = None) -> AdapterInfo:
    def make(cfg: SourcesConfig, matches: Callable[[str], bool]) -> FeedAdapter:
        raise AssertionError("the finder is given its adapters")

    return AdapterInfo(
        kind=kind,
        label=kind.title(),
        make=make,
        board_from_url=lambda parts: None,
        job_from_url=lambda parts: None,
        # like a real system's rule: its feed hosts are {token}.feeds-{kind}.example
        is_feed_url=lambda host, path: host.endswith(f".feeds-{kind}.example"),
        board_page_url=lambda token, region: f"https://boards-{kind}.example/{token}",
        candidates=candidates or (lambda slug: [slug, slug.replace("-", "")]),
    )


INFOS = [info_for(kind) for kind in ATS_KINDS]


def feeds(**overrides: FakeFeed) -> dict[AtsKind, FeedAdapter]:
    adapters: dict[AtsKind, FeedAdapter] = {kind: FakeFeed(kind) for kind in ATS_KINDS}
    adapters.update(overrides)  # type: ignore[arg-type]
    return adapters


def jobs(*titles: str, name: str | None = None) -> httpx.Response:
    return httpx.Response(200, json={"jobs": list(titles), "name": name})


def moved(to: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": to})


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def site(clock: FakeClock) -> FakeSite:
    """Every feed answers 404 unless a test adds it."""
    fake = FakeSite(clock)
    for kind in ATS_KINDS:
        for token in (SLUG, SLUG.replace("-", "")):
            fake.add(feed_url(kind, token), status_code=404)
    return fake


@pytest.fixture
def finder_cfg(sources_cfg: SourcesConfig) -> FinderConfig:
    return sources_cfg.finder


@pytest.fixture
def client(
    sources_cfg: SourcesConfig, clock: FakeClock, site: FakeSite, tmp_path: Path
) -> Iterator[PoliteClient]:
    """The finder's client as the route builds it: http settings from finder_http_config."""
    polite = PoliteClient(
        finder_http_config(sources_cfg),
        tmp_path / "cache",
        clock,
        transport=httpx.MockTransport(site.handler),
        resolve=public_resolve,
    )
    yield polite
    polite.close()


Find = Callable[..., list[FinderProbe]]


@pytest.fixture
def find(client: PoliteClient, finder_cfg: FinderConfig, clock: FakeClock) -> Find:
    def _find(**kwargs: Any) -> list[FinderProbe]:
        args: dict[str, Any] = {
            "infos": INFOS,
            "adapters": feeds(),
            "client": client,
            "cfg": finder_cfg,
            "clock": clock,
        }
        args.update(kwargs)
        slug = args.pop("slug", SLUG)
        return find_feeds(slug, **args)

    return _find


def pairs(probes: list[FinderProbe]) -> list[tuple[str, str]]:
    return [(probe.system, probe.token) for probe in probes]


def feed_requests(site: FakeSite) -> list[str]:
    return [url for url in site.urls() if not url.endswith("/robots.txt")]


# ---------------------------------------------------------------- order, stop rule, skip


def test_registry_order_slug_then_slug_without_hyphens(find: Find, site: FakeSite) -> None:
    probes = find()

    expected = [(kind, token) for kind in ATS_KINDS for token in (SLUG, "kestrellabs")]
    assert pairs(probes) == expected
    assert {probe.status for probe in probes} == {"not_found"}
    assert feed_requests(site) == [feed_url(kind, token) for kind, token in expected]


def test_the_hinted_system_goes_first(find: Find) -> None:
    probes = find(hint="workable")

    order = [probe.system for probe in probes]
    assert order[:2] == ["workable", "workable"]
    assert order[2:] == [kind for kind in ATS_KINDS if kind != "workable" for _ in range(2)]


def test_a_hint_that_is_not_a_feed_changes_nothing(find: Find) -> None:
    assert pairs(find(hint="workday")) == pairs(find(hint=None))


def test_the_search_stops_at_the_first_found(find: Find, site: FakeSite) -> None:
    site.add(feed_url("lever", SLUG), jobs(*TITLES, name="Kestrel Labs"))

    probes = find()

    assert pairs(probes) == [
        ("greenhouse", SLUG),
        ("greenhouse", "kestrellabs"),
        ("lever", SLUG),
    ]
    assert probes[-1].status == "found"
    assert feed_url("lever", "kestrellabs") not in site.urls()


def test_an_empty_board_does_not_stop_the_search(find: Find, site: FakeSite) -> None:
    site.add(feed_url("greenhouse", SLUG), jobs())
    site.add(feed_url("ashby", SLUG), jobs("Data Engineer"))

    probes = find()

    statuses = [probe.status for probe in probes]
    assert statuses == ["empty", "not_found", "not_found", "not_found", "found"]


def test_look_further_skips_what_was_shown(find: Find, site: FakeSite) -> None:
    site.add(feed_url("lever", SLUG), jobs("Data Engineer"))
    site.add(feed_url("pinpoint", "kestrellabs"), jobs("Data Engineer"))
    shown = pairs(find())
    calls_before = len(site.calls)

    probes = find(skip=shown)

    assert pairs(probes) == [
        ("lever", "kestrellabs"),
        ("ashby", SLUG),
        ("ashby", "kestrellabs"),
        ("pinpoint", SLUG),
        ("pinpoint", "kestrellabs"),
    ]
    assert probes[-1].status == "found"
    skipped = {feed_url(kind, token) for kind, token in shown}
    assert not skipped & set(site.urls()[calls_before:])


def test_a_slug_without_hyphens_is_tried_once_per_system(find: Find, site: FakeSite) -> None:
    for kind in ATS_KINDS:
        site.add(feed_url(kind, "kestrel"), status_code=404)

    probes = find(slug="kestrel")

    assert pairs(probes) == [(kind, "kestrel") for kind in ATS_KINDS]


def test_candidates_per_system_one_tries_only_the_slug(
    find: Find, finder_cfg: FinderConfig
) -> None:
    cfg = finder_cfg.model_copy(update={"candidates_per_system": 1})

    assert pairs(find(cfg=cfg)) == [(kind, SLUG) for kind in ATS_KINDS]


def test_never_more_than_twelve_probes(find: Find, finder_cfg: FinderConfig) -> None:
    many = [info_for(kind, lambda slug: [f"{slug}{n}" for n in range(5)]) for kind in ATS_KINDS]
    loose = finder_cfg.model_copy(update={"candidates_per_system": 5, "max_requests": 40})

    probes = find(infos=many, cfg=loose)

    assert len(probes) == loose.max_probes == 12


def test_max_probes_from_the_config_cuts_the_press(
    find: Find, site: FakeSite, finder_cfg: FinderConfig
) -> None:
    """finder.max_probes is the cap: with 3, only the first 3 planned probes run; the rest of
    the plan is neither probed nor listed."""
    cfg = finder_cfg.model_copy(update={"max_probes": 3})

    probes = find(cfg=cfg)

    expected = [("greenhouse", SLUG), ("greenhouse", "kestrellabs"), ("lever", SLUG)]
    assert pairs(probes) == expected
    assert feed_requests(site) == [feed_url(kind, token) for kind, token in expected]


def test_a_system_without_an_adapter_is_left_out(find: Find) -> None:
    adapters = feeds()
    del adapters["teamtailor"]

    assert "teamtailor" not in {probe.system for probe in find(adapters=adapters)}


def test_a_candidate_rule_that_fails_skips_only_its_system(find: Find) -> None:
    def broken(slug: str) -> list[str]:
        raise RuntimeError("bad rule")

    infos = [info_for(kind, broken if kind == "lever" else None) for kind in ATS_KINDS]

    probes = find(infos=infos)

    assert "lever" not in {probe.system for probe in probes}
    assert len(probes) == 10


# ---------------------------------------------------------------- request cap and deadline


def test_one_press_never_passes_the_request_cap(find: Find, site: FakeSite) -> None:
    """Every feed redirects (a hop the adapter's own stay allows) to a fresh origin with its
    own robots.txt: each probe costs 4 requests. 7 probes use 28; the 8th could pass 30, so it
    and the rest stop. (An adapter without a stay of its own may not take such a hop.)"""
    for n, (kind, token) in enumerate((k, t) for k in ATS_KINDS for t in (SLUG, "kestrellabs")):
        site.add(feed_url(kind, token), moved(f"https://hop{n}.elsewhere.example/feed"))
    adapters = feeds(**{kind: FakeFeed(kind, stay_anywhere=True) for kind in ATS_KINDS})

    probes = find(adapters=adapters)

    assert len(site.calls) == 28
    assert len(site.calls) <= 30
    assert len(probes) == 12
    assert [probe.note for probe in probes[7:]] == [NOTE_REQUEST_LIMIT] * 5
    assert {probe.status for probe in probes[7:]} == {"unsure"}


def test_a_probe_that_keeps_asking_is_cut_at_the_cap(
    find: Find, site: FakeSite, finder_cfg: FinderConfig
) -> None:
    """The guard inside a probe: a get is refused once one more hop could pass the cap.

    One hop of the finder's client can cost 4 requests (a robots.txt read that follows 2
    redirects, then the hop), so with a cap of 6 the third page (3 + 4 > 6) is never asked."""

    cfg = finder_cfg.model_copy(update={"max_requests": 6})

    probes = find(adapters=feeds(greenhouse=FakeFeed("greenhouse", script=greedy)), cfg=cfg)

    assert site.urls() == [f"{GREEDY}/robots.txt", f"{GREEDY}/page0", f"{GREEDY}/page1"]
    assert probes[0].status == "unsure" and probes[0].note == NOTE_REQUEST_LIMIT
    assert {probe.note for probe in probes} == {NOTE_REQUEST_LIMIT}


# A probe without a stay of its own that asks page after page on its own feed host (it may
# not leave that host).
GREEDY = feed_url("greenhouse", SLUG).removesuffix("/feed")


def greedy(token: str, client: HttpGetter) -> FeedProbe:
    for n in range(10):
        with contextlib.suppress(FetchError):
            client.get(f"{GREEDY}/page{n}")
    return FeedProbe(system="greenhouse", token=token, status="empty", job_count=0)


class EveryHopCostsMost(FakeSite):
    """The worst a get can cost: every robots.txt redirects twice before it answers, and every
    page redirects onto a new origin, until the client gives up after its last hop."""

    def __init__(self, clock: FakeClock) -> None:
        super().__init__(clock)
        self._hops = iter(range(10_000))

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(self.clock.monotonic(), request))
        host = request.url.host
        if request.url.path != "/robots.txt":
            return moved(f"https://next{next(self._hops)}.hops.example/feed")
        if host.startswith("r2."):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        step = "r2." + host[3:] if host.startswith("r1.") else "r1." + host
        return moved(f"https://{step}/robots.txt")


def test_no_hop_can_pass_the_cap_robots_redirects_included(
    sources_cfg: SourcesConfig, clock: FakeClock, find: Find, tmp_path: Path
) -> None:
    """H12 at its worst: one get costs 12 requests here (3 hops, each a robots.txt read of 3
    requests and the hop; the adapters' own stay allows every hop). Two probes use 24; the
    third gets one hop (28), its next hop could pass 30, so it is refused unsent and the probe
    and the rest are "request limit"."""
    site = EveryHopCostsMost(clock)
    adapters = feeds(**{kind: FakeFeed(kind, stay_anywhere=True) for kind in ATS_KINDS})
    with PoliteClient(
        finder_http_config(sources_cfg),
        tmp_path / "worst",
        clock,
        transport=httpx.MockTransport(site.handler),
        resolve=public_resolve,
    ) as polite:
        probes = find(adapters=adapters, client=polite)

    assert len(site.calls) == 28
    assert sources_cfg.finder.max_requests == 30
    assert [(p.status, p.error_kind) for p in probes[:2]] == [("unsure", "too_many_redirects")] * 2
    assert [probe.note for probe in probes[2:]] == [NOTE_REQUEST_LIMIT] * 10
    assert {probe.status for probe in probes[2:]} == {"unsure"}


class OfficialFeeds(FakeSite):
    """A realistic press with nothing cached: the real hiring-system hosts, a robots.txt on
    every origin, each Pinpoint and Teamtailor token on its own host, Workable's hop from www
    to apply.workable.com. Greenhouse has an empty board under the slug; every other feed 404s."""

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(self.clock.monotonic(), request))
        url = request.url
        if url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if url.host == "boards-api.greenhouse.io" and url.path == f"/v1/boards/{SLUG}":
            return httpx.Response(200, json={"name": "Kestrel Labs"})
        if url.host == "boards-api.greenhouse.io" and url.path == f"/v1/boards/{SLUG}/jobs":
            return httpx.Response(200, json={"jobs": []})
        if url.host == "www.workable.com":
            account = url.path.rsplit("/", 1)[-1]
            return moved(f"https://apply.workable.com/api/v1/widget/accounts/{account}")
        return httpx.Response(404)


def test_a_normal_press_runs_all_twelve_probes(
    sources_cfg: SourcesConfig, clock: FakeClock, finder_cfg: FinderConfig, tmp_path: Path
) -> None:
    """The cap must not cut a normal press: 6 systems x 2 tokens, 24 requests, no limit."""
    infos = [greenhouse.INFO, lever.INFO, ashby.INFO, pinpoint.INFO, teamtailor.INFO, workable.INFO]
    adapters = {info.kind: info.make(sources_cfg, lambda _title: True) for info in infos}
    site = OfficialFeeds(clock)
    with PoliteClient(
        finder_http_config(sources_cfg),
        tmp_path / "normal",
        clock,
        transport=httpx.MockTransport(site.handler),
        resolve=public_resolve,
    ) as polite:
        probes = find_feeds(SLUG, infos, adapters, polite, finder_cfg, clock=clock)

    assert len(probes) == 12
    assert NOTE_REQUEST_LIMIT not in {probe.note for probe in probes}
    assert probes[0].status == "empty"
    assert [probe.status for probe in probes[1:]] == ["not_found"] * 11
    assert len(site.calls) == 24  # 4 + 3 + 3 + 4 + 4 + 6: Workable pays its hop and 2 robots
    assert sum(url.endswith("/robots.txt") for url in site.urls()) == 9


def test_the_cap_counts_from_the_start_of_each_call(
    find: Find, site: FakeSite, client: PoliteClient
) -> None:
    """The CLI uses one client for several slugs: the cap holds per slug."""
    client.get("https://warmup.example/a")
    client.get("https://warmup.example/b")
    for n in range(20):
        client.get(f"https://warmup.example/{n}")

    probes = find()

    assert len(probes) == 12
    assert NOTE_REQUEST_LIMIT not in {probe.note for probe in probes}


@dataclass
class SlowSite(FakeSite):
    """A FakeSite whose every request takes `seconds` on the fake clock."""

    seconds: float = 0.0

    def __post_init__(self) -> None:
        for kind in ATS_KINDS:  # every feed 404s, as on the `site` fixture
            for token in (SLUG, SLUG.replace("-", "")):
                self.add(feed_url(kind, token), status_code=404)

    def handler(self, request: httpx.Request) -> httpx.Response:
        answer = super().handler(request)
        self.clock.advance(self.seconds)
        return answer


class SlowEveryHop(EveryHopCostsMost):
    """A slow worst case: every request takes 19 s, every robots.txt redirects twice
    and every page redirects onto a new origin."""

    seconds = 19.0

    def handler(self, request: httpx.Request) -> httpx.Response:
        answer = super().handler(request)
        self.clock.advance(self.seconds)
        return answer


def slow_press(
    site: FakeSite, sources_cfg: SourcesConfig, clock: FakeClock, folder: Path, **kwargs: Any
) -> tuple[list[FinderProbe], float]:
    """One press through the finder's real client on a slow site: the probes and how long the
    press took on the fake clock."""
    start = clock.monotonic()
    with PoliteClient(
        finder_http_config(sources_cfg),
        folder,
        clock,
        transport=httpx.MockTransport(site.handler),
        resolve=public_resolve,
    ) as polite:
        args: dict[str, Any] = {"adapters": feeds()} | kwargs
        probes = find_feeds(
            SLUG, INFOS, args.pop("adapters"), polite, sources_cfg.finder, clock=clock, **args
        )
    return probes, clock.monotonic() - start


def test_the_deadline_stops_the_rest(
    sources_cfg: SourcesConfig, clock: FakeClock, finder_cfg: FinderConfig, tmp_path: Path
) -> None:
    """Each request takes 25 s, and the 2-second gap of the domain comes between two
    requests. Each probe pays a robots.txt read and its feed. Probe 1 runs from 0 to 52 s;
    probe 2 starts at 52 s, before the 60 s deadline, and ends at 106 s. No hop starts after
    60 s: probe 3 and the rest are "time limit" and send nothing. So the press ends within
    max_seconds plus the one hop that was going (2 requests of 25 s, each after a 2 s gap)."""
    site = SlowSite(clock, seconds=25)
    assert finder_cfg.max_seconds == 60

    probes, took = slow_press(site, sources_cfg, clock, tmp_path / "slow")

    first, second = feed_url("greenhouse", SLUG), feed_url("greenhouse", "kestrellabs")
    robots = [url.replace("/feed", "/robots.txt") for url in (first, second)]
    assert site.urls() == [robots[0], first, robots[1], second]
    assert site.times() == [1000.0, 1027.0, 1054.0, 1081.0]
    assert [probe.status for probe in probes[:2]] == ["not_found"] * 2
    assert [probe.note for probe in probes[2:]] == [NOTE_TIME_LIMIT] * 10
    assert {probe.status for probe in probes[2:]} == {"unsure"}
    gap = sources_cfg.http.min_gap_seconds
    assert took == 106 <= finder_cfg.max_seconds + 2 * (gap + site.seconds)


def test_no_hop_starts_after_the_deadline_on_the_slowest_worst_site(
    sources_cfg: SourcesConfig, clock: FakeClock, finder_cfg: FinderConfig, tmp_path: Path
) -> None:
    """A very slow site (246 s when only probes, not hops, were checked against the deadline).
    The first hop, started at 0 s, costs 4 requests of
    19 s, 2 s apart (one domain): robots.txt and its two redirects, then the feed at 63 s,
    which moves on to a new origin at 82 s. That next hop would start after the 60 s deadline,
    so it is refused unsent: the probe is "time limit", and the other 11 probes are "time
    limit" with no request. The press ends at 82 s, within max_seconds plus one hop
    (4 requests of 19 s, each after a 2 s gap)."""
    site = SlowEveryHop(clock)
    adapters = feeds(**{kind: FakeFeed(kind, stay_anywhere=True) for kind in ATS_KINDS})

    probes, took = slow_press(site, sources_cfg, clock, tmp_path / "worst", adapters=adapters)

    one_hop = (finder_cfg.max_redirects + 2) * (finder_cfg.max_retries + 1)  # design 4.2
    assert one_hop == 4
    assert len(site.calls) == one_hop
    assert site.times() == [1000.0, 1021.0, 1042.0, 1063.0]  # all four from the hop at 0 s
    assert [probe.note for probe in probes] == [NOTE_TIME_LIMIT] * 12
    assert {probe.status for probe in probes} == {"unsure"}
    gap = sources_cfg.http.min_gap_seconds
    assert took == 82 <= finder_cfg.max_seconds + one_hop * (gap + site.seconds)


def test_a_probe_that_keeps_asking_is_cut_at_the_deadline(
    sources_cfg: SourcesConfig, clock: FakeClock, tmp_path: Path
) -> None:
    """The time check runs before every hop inside a probe, not only before each probe: a probe
    that asks page after page (10 s each, 2 s apart) gets page4 (its hop starts at 58 s) and
    no hop after 60 s."""

    site = SlowSite(clock, seconds=10)
    adapters = feeds(greenhouse=FakeFeed("greenhouse", script=greedy))

    probes, took = slow_press(site, sources_cfg, clock, tmp_path / "greedy", adapters=adapters)

    pages = [f"{GREEDY}/page{n}" for n in range(5)]
    assert site.urls() == [f"{GREEDY}/robots.txt", *pages]
    assert site.times() == [1000.0, 1012.0, 1024.0, 1036.0, 1048.0, 1060.0]
    assert probes[0].status == "unsure" and probes[0].note == NOTE_TIME_LIMIT
    assert {probe.note for probe in probes} == {NOTE_TIME_LIMIT}
    assert took == 70


def test_a_press_that_answers_in_time_is_not_cut(
    sources_cfg: SourcesConfig, clock: FakeClock, finder_cfg: FinderConfig, tmp_path: Path
) -> None:
    """Control: the same probes at half a second a request all run (12 probes, 24 requests,
    2-second gaps included); neither limit is met."""
    site = SlowSite(clock, seconds=0.5)

    probes, took = slow_press(site, sources_cfg, clock, tmp_path / "quick")

    assert len(probes) == 12 and len(site.calls) == 24
    assert {probe.status for probe in probes} == {"not_found"}
    assert {probe.note for probe in probes} == {None}
    assert took < finder_cfg.max_seconds


FROM_FINDER = {"max_redirects", "max_retries", "timeout_seconds"}


def test_the_finder_client_takes_redirects_retries_and_time_out_from_finder(
    sources_cfg: SourcesConfig,
) -> None:
    """The finder's own request time-out bounds the time of one hop; robots.txt, the gap
    and the cache stay exactly as for a run."""
    http = finder_http_config(sources_cfg)

    assert http.max_redirects == sources_cfg.finder.max_redirects == 2
    assert http.max_retries == sources_cfg.finder.max_retries == 0
    assert http.timeout_seconds == sources_cfg.finder.request_timeout_seconds == 10
    assert http.model_dump(exclude=FROM_FINDER) == sources_cfg.http.model_dump(exclude=FROM_FINDER)
    assert sources_cfg.http.max_retries > 0  # so the test above proves a change
    assert sources_cfg.http.timeout_seconds != http.timeout_seconds


def test_the_confirm_client_is_the_finder_client_without_the_page_cache(
    sources_cfg: SourcesConfig,
) -> None:
    """The confirm's second probe never takes a page from the cache. Nothing else differs:
    robots.txt (and its own cache), the gap, the redirects and the time-out are the finder's."""
    http = confirm_http_config(sources_cfg)

    assert http.cache_ttl_minutes == 0
    assert sources_cfg.http.cache_ttl_minutes > 0  # so the line above proves a change
    finder = finder_http_config(sources_cfg)
    assert http.model_dump(exclude={"cache_ttl_minutes"}) == finder.model_dump(
        exclude={"cache_ttl_minutes"}
    )


def test_the_finder_client_follows_at_most_two_hops(find: Find, site: FakeSite) -> None:
    """Hops on the feed's own host, which an adapter without a stay of its own may take."""
    host = feed_url("greenhouse", SLUG).removesuffix("/feed")
    site.add(feed_url("greenhouse", SLUG), moved(f"{host}/1"))
    site.add(f"{host}/1", moved(f"{host}/2"))
    site.add(f"{host}/2", moved(f"{host}/3"))
    adapters = feeds(greenhouse=FakeFeed("greenhouse", stay_on_feed=False))

    probe = find(adapters=adapters)[0]

    assert probe.status == "unsure" and probe.error_kind == "too_many_redirects"
    assert f"{host}/2" in site.urls() and f"{host}/3" not in site.urls()


def test_the_finder_client_does_not_retry(find: Find, site: FakeSite) -> None:
    site.add(feed_url("greenhouse", SLUG), httpx.Response(503), jobs("Data Engineer"))

    probe = find()[0]

    assert probe.status == "unsure" and probe.error_kind == "http_5xx"
    assert feed_requests(site).count(feed_url("greenhouse", SLUG)) == 1


# ---------------------------------------------------------------- status rules


def test_found_shows_the_board_name_the_count_and_three_titles(find: Find, site: FakeSite) -> None:
    site.add(feed_url("greenhouse", SLUG), jobs(*TITLES, name="Kestrel Labs"))

    probe = find()[0]

    assert probe.status == "found"
    assert probe.job_count == 5
    assert probe.board_name == "Kestrel Labs"
    assert probe.sample_titles == TITLES[:3]
    assert probe.board_url == f"https://boards-greenhouse.example/{SLUG}"
    assert probe.error_kind is None and probe.note is None


def test_sample_titles_follow_the_config(
    find: Find, site: FakeSite, finder_cfg: FinderConfig
) -> None:
    site.add(feed_url("greenhouse", SLUG), jobs(*TITLES))

    probe = find(cfg=finder_cfg.model_copy(update={"sample_titles": 1}))[0]

    assert probe.sample_titles == TITLES[:1]


def test_an_empty_board_is_empty_never_found(find: Find, site: FakeSite) -> None:
    site.add(feed_url("greenhouse", SLUG), jobs())

    probe = find()[0]

    assert probe.status == "empty" and probe.job_count == 0


def test_a_404_is_not_found(find: Find) -> None:
    probe = find()[0]

    assert probe.status == "not_found" and probe.error_kind == "board_not_found"


def test_a_redirect_off_the_feed_is_unsure_and_never_requested(find: Find, site: FakeSite) -> None:
    site.add(feed_url("pinpoint", SLUG), moved("https://www.feeds-pinpoint.example/"))

    probes = find(hint="pinpoint")

    assert probes[0].status == "unsure"
    assert probes[0].note == "moved to www.feeds-pinpoint.example"
    assert not [url for url in site.urls() if url.startswith("https://www.feeds-pinpoint")]


@pytest.mark.parametrize(
    "target",
    [
        "https://apply.other-account.example/feed",  # another host
        "https://eu.feeds-workable.example/feed",  # another feed host of the same system
    ],
)
def test_a_feed_without_its_own_stay_never_leaves_its_feed_host(
    find: Find, site: FakeSite, target: str
) -> None:
    """An adapter that passes no stay of its own may only hop on the host it asked
    for. Any other hop is refused before it is requested (no robots.txt read either): unsure,
    "moved to {host}", never not_found."""
    site.add(feed_url("workable", SLUG), moved(target))
    site.add(target, jobs("Data Engineer"))
    adapters = feeds(workable=FakeFeed("workable", stay_on_feed=False))

    probe = find(adapters=adapters, hint="workable")[0]

    host = target.split("/")[2]
    assert (probe.status, probe.error_kind) == ("unsure", "board_not_found")
    assert probe.note == f"moved to {host}"
    assert probe.job_count is None and probe.sample_titles == []
    assert not [url for url in site.urls() if url.split("/")[2] == host]


def test_a_feed_without_its_own_stay_may_not_ask_another_address_of_its_host(
    find: Find, site: FakeSite
) -> None:
    """The hop must also be one of the system's feed addresses (is_feed_url): a probe
    without a stay of its own that asks a page outside them is refused unsent."""

    def asks_elsewhere(token: str, client: HttpGetter) -> FeedProbe:
        client.get("https://www.kestrel.example/careers")
        return FeedProbe(system="greenhouse", token=token, status="found", job_count=1)

    probe = find(adapters=feeds(greenhouse=FakeFeed("greenhouse", script=asks_elsewhere)))[0]

    assert (probe.status, probe.note) == ("unsure", "moved to www.kestrel.example")
    assert "kestrel.example" not in " ".join(site.urls())


def test_a_same_host_redirect_of_a_feed_without_its_own_stay_is_followed(
    find: Find, site: FakeSite
) -> None:
    host = feed_url("greenhouse", SLUG).removesuffix("/feed")
    site.add(feed_url("greenhouse", SLUG), moved(f"{host}/feed/v2"))
    site.add(f"{host}/feed/v2", jobs("Data Engineer"))

    def lands(token: str, client: HttpGetter) -> FeedProbe:
        result = client.get(feed_url("greenhouse", token))
        count = len(result.parse_json()["jobs"])
        return FeedProbe(system="greenhouse", token=token, status="found", job_count=count)

    probe = find(adapters=feeds(greenhouse=FakeFeed("greenhouse", script=lands)))[0]

    assert (probe.status, probe.job_count, probe.note) == ("found", 1, None)
    assert f"{host}/feed/v2" in site.urls()


def lands_and_trusts(stay: Callable[[str], bool] | None) -> FakeFeed:
    """A buggy adapter: it follows the redirect its stay allows and says found, with no final
    URL check of its own."""

    def script(token: str, client: HttpGetter) -> FeedProbe:
        client.get(feed_url("workable", token), stay=stay)
        return FeedProbe(system="workable", token=token, status="found", job_count=2)

    return FakeFeed("workable", script=script)


def test_an_answer_from_another_host_is_never_found(find: Find, site: FakeSite) -> None:
    """Whatever the adapter says, an answer whose final host differs from the one asked
    (and is not one of its system's feed addresses) is unsure, "moved to {host}"; here the
    adapter's own stay let the hop through and the adapter forgot its final-URL check."""
    site.add(feed_url("workable", SLUG), moved("https://apply.other-account.example/feed"))
    site.add("https://apply.other-account.example/feed", jobs("Data Engineer"))

    probe = find(adapters=feeds(workable=lands_and_trusts(lambda hop: True)), hint="workable")[0]

    assert (probe.status, probe.error_kind) == ("unsure", "board_not_found")
    assert probe.note == "moved to apply.other-account.example"
    assert probe.job_count is None


def test_a_hop_the_adapters_own_stay_allows_onto_its_own_feed_host_is_kept(
    find: Find, site: FakeSite
) -> None:
    """Control for the test above: Workable's documented hop (www.workable.com to
    apply.workable.com)
    is a hop the adapter's own stay allows onto another of its system's feed addresses; such an
    answer is kept (the adapter's own final-URL check decides about the account)."""
    target = "https://apply.feeds-workable.example/feed"
    site.add(feed_url("workable", SLUG), moved(target))
    site.add(target, jobs("Data Engineer"))

    probe = find(adapters=feeds(workable=lands_and_trusts(lambda hop: True)), hint="workable")[0]

    assert (probe.status, probe.job_count, probe.note) == ("found", 2, None)


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (httpx.Response(403), "login_required"),
        (httpx.Response(429), "rate_limited"),
        (httpx.Response(500), "http_5xx"),
        (httpx.Response(200, text="<html>Careers</html>"), "schema"),
        (httpx.Response(200, json={"items": []}), "schema"),
    ],
)
def test_every_other_answer_is_unsure(
    find: Find, site: FakeSite, answer: httpx.Response, kind: str
) -> None:
    site.add(feed_url("greenhouse", SLUG), answer)

    probe = find()[0]

    assert probe.status == "unsure" and probe.error_kind == kind and probe.note is None


def test_robots_txt_that_says_no_is_unsure_and_the_feed_is_not_asked(
    find: Find, site: FakeSite
) -> None:
    origin = feed_url("greenhouse", SLUG).removesuffix("/feed")
    site.add(f"{origin}/robots.txt", text="User-agent: *\nDisallow: /\n")

    probe = find()[0]

    assert probe.status == "unsure" and probe.error_kind == "robots_disallowed"
    assert feed_url("greenhouse", SLUG) not in site.urls()


def scripted(kind: AtsKind, **answer: Any) -> FakeFeed:
    def script(token: str, client: HttpGetter) -> FeedProbe:
        fields = {"system": kind, "token": token} | answer
        return FeedProbe.model_validate(fields)

    return FakeFeed(kind, script=script)


@pytest.mark.parametrize(
    "answer",
    [
        {"status": "not_found", "error_kind": "board_not_found"},  # no 404 was seen
        {"status": "found", "job_count": None},  # found without a count
        {"status": "empty", "job_count": 3},  # empty with jobs
        {"status": "found", "job_count": 2, "error_kind": "schema"},  # found with an error
        {"status": "found", "job_count": 2, "token": "someone-else"},  # another board
        {"status": "found", "job_count": 2, "system": "lever"},  # another system
    ],
)
def test_an_answer_the_finder_cannot_trust_is_unsure(find: Find, answer: dict[str, Any]) -> None:
    probe = find(adapters=feeds(greenhouse=scripted("greenhouse", **answer)))[0]

    assert (probe.system, probe.token) == ("greenhouse", SLUG)
    assert probe.status == "unsure"


def test_an_adapter_that_found_zero_jobs_gives_empty(find: Find) -> None:
    probe = find(adapters=feeds(greenhouse=scripted("greenhouse", status="found", job_count=0)))

    assert probe[0].status == "empty"


def test_a_probe_that_raises_is_unsure_and_the_search_goes_on(find: Find) -> None:
    def boom(token: str, client: HttpGetter) -> FeedProbe:
        raise RuntimeError("adapter bug")

    probes = find(adapters=feeds(greenhouse=FakeFeed("greenhouse", script=boom)))

    assert probes[0].status == "unsure" and probes[0].error_kind == "internal"
    assert len(probes) == 12


def test_a_bad_board_link_only_loses_the_link(find: Find, site: FakeSite) -> None:
    site.add(feed_url("greenhouse", SLUG), jobs("Data Engineer"))
    info = info_for("greenhouse")
    bad = AdapterInfo(**{**info.__dict__, "board_page_url": lambda token, region: "not a link"})

    probe = find(infos=[bad, *INFOS[1:]])[0]

    assert probe.status == "found" and probe.board_url is None


def test_a_board_link_rule_that_raises_only_loses_the_link(find: Find, site: FakeSite) -> None:
    def broken(token: str, region: Region) -> str:
        raise RuntimeError("link rule bug")

    site.add(feed_url("greenhouse", SLUG), jobs("Data Engineer"))
    info = info_for("greenhouse")
    bad = AdapterInfo(**{**info.__dict__, "board_page_url": broken})

    probe = find(infos=[bad, *INFOS[1:]])[0]

    assert probe.status == "found" and probe.job_count == 1 and probe.board_url is None


def test_logs_hold_no_titles_and_no_links(
    find: Find, site: FakeSite, caplog: pytest.LogCaptureFixture
) -> None:
    site.add(feed_url("greenhouse", "kestrellabs"), httpx.Response(500))
    site.add(feed_url("lever", SLUG), moved("https://www.elsewhere.example/"))
    site.add(feed_url("ashby", SLUG), jobs(*TITLES, name="Kestrel Labs"))
    caplog.set_level(logging.DEBUG)

    find()

    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("jobhunter"))
    assert "feed probe" in ours
    assert "://" not in ours  # hosts only, never a link (error kinds such as http_404 are fine)
    assert not [title for title in TITLES if title in ours]


# ---------------------------------------------------------------- hint


@pytest.mark.parametrize(
    ("ats", "detected", "expected"),
    [
        ("workable", None, "workable"),
        (None, "pinpoint", "pinpoint"),
        ("workday", "teamtailor", "teamtailor"),
        ("lever", "ashby", "lever"),
        ("workday", "keka", None),
        (None, None, None),
    ],
)
def test_feed_hint(ats: str | None, detected: str | None, expected: str | None) -> None:
    assert feed_hint(ats, detected) == expected


# ---------------------------------------------------------------- confirm


def columns(company: Company) -> dict[str, Any]:
    return {attr.key: getattr(company, attr.key) for attr in inspect(company).mapper.column_attrs}


def counts(session: Session) -> tuple[int, int, list[tuple[Any, ...]]]:
    sources = session.execute(
        select(JobSource.id, JobSource.closed_at, JobSource.missing_count, JobSource.source_key)
    ).all()
    return (
        session.scalar(select(func.count()).select_from(Job)) or 0,
        len(sources),
        [tuple(row) for row in sources],
    )


@pytest.fixture
def company(store_db: Session) -> Company:
    company_id = add_company(store_db, "Kestrel Labs", SLUG)
    row = store_db.get(Company, company_id)
    assert row is not None
    row.careers_url = "https://kestrel.example/careers"
    row.ats = "workday"
    row.detected_system = "workable"
    row.check_status = "needs_manual_check"
    row.last_error_kind = "no_jobs_found"
    row.origin = "seed"
    store_db.flush()
    return row


def found(system: AtsKind = "greenhouse", **fields: Any) -> FeedProbe:
    data = {"system": system, "token": "kestrellabs", "status": "found", "job_count": 4}
    return FeedProbe.model_validate(data | fields)


def test_confirm_writes_exactly_the_five_fields(
    store_db: Session, company: Company, sources_cfg: SourcesConfig, ingest: Ingest
) -> None:
    ingest(
        make_raw(source_kind="careers_page", source_key="kestrel.example"), company_id=company.id
    )
    before, jobs_before = columns(company), counts(store_db)

    confirm_feed(store_db, company, found("lever", region="eu"), sources_cfg.feeds)

    after = columns(company)
    changed = {key for key in before if before[key] != after[key]} - {"updated_at"}
    assert changed == {"ats", "ats_token", "ats_region", "check_status", "last_error_kind"}
    assert (after["ats"], after["ats_token"], after["ats_region"]) == ("lever", "kestrellabs", "eu")
    assert after["check_status"] == "unverified" and after["last_error_kind"] is None
    assert after["detected_system"] == "workable" and after["careers_url"] == before["careers_url"]
    assert counts(store_db) == jobs_before


@pytest.mark.parametrize(
    "probe",
    [
        found(status="empty", job_count=0),
        found(job_count=0),
        found(job_count=None),
        found(status="unsure", error_kind="schema"),
        found(status="not_found", error_kind="board_not_found", job_count=None),
        found(error_kind="schema"),
    ],
)
def test_confirm_refuses_anything_but_a_board_with_jobs(
    store_db: Session, company: Company, sources_cfg: SourcesConfig, probe: FeedProbe
) -> None:
    before = columns(company)

    with pytest.raises(FeedNotConfirmable, match="lists no jobs"):
        confirm_feed(store_db, company, probe, sources_cfg.feeds)

    assert columns(company) == before


@pytest.mark.parametrize("system", ATS_KINDS)
def test_confirm_returns_the_new_systems_close_rule(
    store_db: Session, company: Company, sources_cfg: SourcesConfig, system: AtsKind
) -> None:
    result = confirm_feed(store_db, company, found(system), sources_cfg.feeds)

    assert result.may_close is sources_cfg.feeds[system].may_close
    assert result.may_close is (system in ("greenhouse", "lever", "ashby"))


def test_confirm_counts_the_old_open_jobs(
    store_db: Session, company: Company, sources_cfg: SourcesConfig, ingest: Ingest
) -> None:
    careers = {"source_kind": "careers_page", "source_key": "kestrel.example"}
    ingest(make_raw(**careers, external_id="a", title="Data Scientist"), company_id=company.id)
    ingest(make_raw(**careers, external_id="b", title="ML Engineer"), company_id=company.id)
    ingest(make_raw(**careers, external_id="c", title="Analyst"), company_id=company.id)
    on_new = {"source_kind": "greenhouse", "source_key": "kestrellabs"}
    ingest(make_raw(**on_new, external_id="d", title="Data Engineer"), company_id=company.id)
    pasted = {"source_kind": "manual", "source_key": "manual"}
    ingest(make_raw(**pasted, external_id="e", title="Data Lead"), company_id=company.id)
    other = add_company(store_db, "Lumen Ridge Analytics", "lumen-ridge")
    ingest(make_raw(**careers, external_id="f", title="Statistician"), company_id=other)
    ingest(make_raw(**careers, external_id="g", title="Data Architect"), company_id=company.id)
    unmarked = store_db.scalars(select(JobSource).where(JobSource.external_id == "g")).one()
    unmarked.meta = {key: value for key, value in unmarked.meta.items() if key != READ_FOR}
    closed = store_db.scalars(select(JobSource).where(JobSource.external_id == "c")).one()
    closed.closed_at = closed.first_seen_at
    closed.job.status = "closed"
    store_db.flush()

    result = confirm_feed(store_db, company, found(), sources_cfg.feeds)

    assert result.old_open_jobs == 2
    assert old_open_jobs(store_db, company, ("careers_page", "kestrel.example")) == 1


# ------------------------------------------------- board names in another letter case

ATS = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
TT_HOST = "kestrellabs.teamtailor.com"
# (real adapter info, the token in mixed case, the adapter's normal form, its feed, the body)
REAL: dict[str, tuple[AdapterInfo, str, str, str, bytes]] = {
    "pinpoint": (
        pinpoint.INFO,
        "KestrelLabs",
        "kestrellabs",
        "https://kestrellabs.pinpointhq.com/postings.json",
        b'{"data": [{"id": "1", "title": "Data Engineer", "path": "/postings/1-x"}]}',
    ),
    "teamtailor": (
        teamtailor.INFO,
        "KestrelLabs.Teamtailor.com",
        TT_HOST,
        f"https://{TT_HOST}/jobs.rss?per_page=100&offset=0",
        (ATS / "teamtailor_board.xml")
        .read_bytes()
        .replace(b"kestrel.teamtailor.com", TT_HOST.encode()),
    ),
    "workable": (
        workable.INFO,
        "KestrelLabs",
        "kestrellabs",
        "https://www.workable.com/api/accounts/kestrellabs",
        b'{"name": "Kestrel Labs", "jobs": [{"shortcode": "KLAAAA1111", "title": "Data"}]}',
    ),
}


def real_find(
    find: Find, site: FakeSite, sources_cfg: SourcesConfig, system: str, token: str
) -> list[FinderProbe]:
    """One probe of exactly this token with the real adapter, the way confirm-feed asks."""
    info, _mixed, _normal, url, body = REAL[system]
    site.add(url, httpx.Response(200, content=body))
    only = AdapterInfo(**{**info.__dict__, "candidates": lambda _slug: [token]})
    adapter = info.make(sources_cfg, lambda title: True)
    return find(infos=[only], adapters={info.kind: adapter})


@pytest.mark.parametrize("system", REAL)
def test_a_board_name_in_another_letter_case_is_found_as_the_same_board(
    find: Find, site: FakeSite, sources_cfg: SourcesConfig, system: str
) -> None:
    """The adapter lower-cases the token; the finder compares names without letter case and
    keeps the adapter's form, so "KestrelLabs" and "kestrellabs" give one and the same answer."""
    _info, mixed, normal, _url, _body = REAL[system]
    [upper] = real_find(find, site, sources_cfg, system, mixed)
    [lower] = real_find(find, site, sources_cfg, system, normal)

    assert (upper.status, upper.error_kind, upper.token) == ("found", None, normal)
    assert upper == lower


@pytest.mark.parametrize("system", REAL)
def test_a_board_found_in_another_letter_case_is_confirmed_in_the_adapters_form(
    find: Find,
    site: FakeSite,
    sources_cfg: SourcesConfig,
    store_db: Session,
    company: Company,
    system: str,
) -> None:
    _info, mixed, normal, _url, _body = REAL[system]
    [probe] = real_find(find, site, sources_cfg, system, mixed)

    confirm_feed(store_db, company, probe, sources_cfg.feeds)

    assert (company.ats, company.ats_token) == (system, normal)


def test_an_adapter_answering_its_own_letter_case_is_trusted_and_its_form_kept(find: Find) -> None:
    def lower(token: str, client: HttpGetter) -> FeedProbe:
        return FeedProbe(system="greenhouse", token=token.lower(), status="found", job_count=2)

    info = info_for("greenhouse", candidates=lambda slug: ["Kestrel-Labs"])
    [probe] = find(infos=[info], adapters=feeds(greenhouse=FakeFeed("greenhouse", script=lower)))

    assert (probe.status, probe.token, probe.error_kind) == ("found", "kestrel-labs", None)
    assert probe.board_url == "https://boards-greenhouse.example/kestrel-labs"


def test_look_further_skips_a_shown_board_in_any_letter_case(find: Find) -> None:
    shown = [("greenhouse", SLUG.upper()), ("greenhouse", "KestrelLabs")]
    probes = find(skip=shown)
    assert ("greenhouse", SLUG) not in pairs(probes)
    assert ("greenhouse", SLUG.replace("-", "")) not in pairs(probes)
    assert pairs(probes)[0] == ("lever", SLUG)


def test_one_name_in_two_letter_cases_is_probed_once(find: Find, site: FakeSite) -> None:
    info = info_for("greenhouse", candidates=lambda slug: ["Kestrel-Labs", SLUG])
    probes = find(infos=[info])
    assert pairs(probes) == [("greenhouse", "Kestrel-Labs")]


# ------------------------------- Greenhouse, Lever and Ashby off their feed host

GH = f"https://boards-api.greenhouse.io/v1/boards/{SLUG}"
LV = f"https://api.lever.co/v0/postings/{SLUG}?mode=json&skip=0&limit=100"
AB = f"https://api.ashbyhq.com/posting-api/job-board/{SLUG}?includeCompensation=false"
GH_LIST = {"jobs": [{"id": 1, "title": "Data Engineer"}]}
LV_LIST = [{"id": "x1", "text": "Data Engineer", "hostedUrl": "https://jobs.lever.co/k/x1"}]
AB_LIST = {"jobs": [{"id": "a1", "title": "Data Engineer", "isListed": True}]}
# system: (its info, {feed URL: the body the feed would give}); the board call of Greenhouse
# answers its name, its list call the jobs
OLD_FEEDS: dict[str, tuple[AdapterInfo, dict[str, Any]]] = {
    "greenhouse": (greenhouse.INFO, {GH: {"name": "Kestrel Labs"}, f"{GH}/jobs": GH_LIST}),
    "lever": (lever.INFO, {LV: LV_LIST}),
    "ashby": (ashby.INFO, {AB: AB_LIST}),
}
# (system, the feed URL that redirects, where it points)
OFF_HOST = [
    ("greenhouse", GH, "https://evil-mirror.example/v1/boards/kestrel-labs"),
    ("greenhouse", f"{GH}/jobs", "https://evil-mirror.example/v1/boards/kestrel-labs/jobs"),
    ("lever", LV, "https://evil-mirror.example/feed"),
    ("lever", LV, LV.replace("api.lever.co", "api.eu.lever.co")),  # its other region's host
    ("ashby", AB, "https://evil-mirror.example/feed"),
]


def old_feed_press(
    find: Find,
    site: FakeSite,
    sources_cfg: SourcesConfig,
    system: str,
    redirect: tuple[str, str] | None = None,
) -> FinderProbe:
    """One probe of the slug with the real adapter of an older system (it passes no stay).
    With redirect (feed, target), that feed URL answers 302 to target instead."""
    info, bodies = OLD_FEEDS[system]
    for url, body in bodies.items():
        site.add(url, json=body)
    if redirect is not None:
        feed, target = redirect
        site.add(target, json=bodies[feed])
        site.add(feed, moved(target))
    only = AdapterInfo(**{**info.__dict__, "candidates": lambda _slug: [SLUG]})
    adapter = info.make(sources_cfg, lambda title: True)
    [probe] = find(infos=[only], adapters={info.kind: adapter})
    return probe


@pytest.mark.parametrize(("system", "feed", "target"), OFF_HOST)
def test_an_older_feed_redirected_to_another_host_is_unsure_and_never_asked_there(
    find: Find,
    site: FakeSite,
    sources_cfg: SourcesConfig,
    store_db: Session,
    company: Company,
    system: str,
    feed: str,
    target: str,
) -> None:
    """Greenhouse, Lever and Ashby pass no stay, so the finder keeps their
    probe on their own feed host. A redirect elsewhere is refused before it is requested (no
    request, no robots.txt read, so no body of another host is read with the feed size
    limit): unsure, "moved to {host}", and the board cannot be confirmed. The jobs the other
    host would give are never counted."""
    host = target.split("/")[2]

    probe = old_feed_press(find, site, sources_cfg, system, redirect=(feed, target))

    assert (probe.system, probe.status, probe.error_kind) == (system, "unsure", "board_not_found")
    assert probe.note == f"moved to {host}"
    assert probe.job_count is None and probe.sample_titles == []
    assert not [url for url in site.urls() if url.split("/")[2] == host]
    with pytest.raises(FeedNotConfirmable):
        confirm_feed(store_db, company, probe, sources_cfg.feeds)
    assert company.ats != system


# (system, the feed URL that redirects, the same-host address it points to)
SAME_HOST = [
    ("greenhouse", GH, f"{GH}?v=2"),
    ("lever", LV, LV.replace("skip=0", "skip=0&v=2")),
    ("ashby", AB, f"{AB}&v=2"),
]


@pytest.mark.parametrize(("system", "feed", "target"), SAME_HOST)
def test_an_older_feed_redirected_on_its_own_host_is_still_followed(
    find: Find, site: FakeSite, sources_cfg: SourcesConfig, system: str, feed: str, target: str
) -> None:
    probe = old_feed_press(find, site, sources_cfg, system, redirect=(feed, target))

    assert (probe.status, probe.job_count, probe.note) == ("found", 1, None)
    assert target in site.urls()


@pytest.mark.parametrize("system", OLD_FEEDS)
def test_an_older_feed_on_its_own_address_is_found(
    find: Find, site: FakeSite, sources_cfg: SourcesConfig, system: str
) -> None:
    """Control: the same board without a redirect is found, so the tests above prove a change."""
    probe = old_feed_press(find, site, sources_cfg, system)

    assert (probe.status, probe.job_count, probe.note) == ("found", 1, None)
