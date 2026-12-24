"""Hard rule 5: polite crawling (ADR-012), proven with a fake clock and mocked HTTP.

robots.txt is obeyed on the exact URL that is sent, every request says who we are, at most one
request every 2 seconds per registrable domain for the whole app (every client, every thread;
robots.txt fetches, redirects and retries included), the cache is used and errors are backed off.
A not-read system (Workday, SmartRecruiters, Keka, Darwinbox) is never contacted: every hop and
every robots.txt hop is checked before it is requested (ADR-012 point 8).
No test here waits or touches the network.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import respx
import yaml
from pydantic import ValidationError

from jobhunter.api.jobs import get_client_factory
from jobhunter.config import Settings, get_settings
from jobhunter.main import _make_client as make_run_client
from jobhunter.pipeline.config import (
    MIN_GAP_SECONDS,
    PipelineConfigError,
    SourcesConfig,
    load_pipeline_config,
    load_sources_config,
)
from jobhunter.pipeline.feed_finder import FinderProbe, find_feeds, finder_http_config
from jobhunter.sources import ashby, greenhouse, lever, pinpoint, teamtailor, workable
from jobhunter.sources.base import CompanySpec, FetchError, HttpGetter, NotReadSystemError
from jobhunter.sources.http import PoliteClient, _key
from tests.sources.conftest import (
    SOURCES_YAML,
    Call,
    ClientFactory,
    FakeClock,
    FakeSite,
    MakeClient,
    http_config,
    public_resolve,
)

ACME = "https://careers.acme-analytics.example"
GAP = 2.0
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"


# The same fixtures as tests/sources/conftest.py, which pytest does not share with this folder.
@pytest.fixture(name="fake_clock")
def _fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(name="fake_site")
def _fake_site(fake_clock: FakeClock) -> FakeSite:
    return FakeSite(fake_clock)


@pytest.fixture(name="make_client")
def _make_client(
    fake_clock: FakeClock, fake_site: FakeSite, tmp_path: Path
) -> Iterator[MakeClient]:
    factory = ClientFactory(fake_clock, fake_site, tmp_path / "cache")
    yield factory
    factory.close_all()


def gaps(times: list[float]) -> list[float]:
    return [later - earlier for earlier, later in pairwise(times)]


def kind_of(client: PoliteClient, url: str) -> str:
    with pytest.raises(FetchError) as caught:
        client.get(url)
    return caught.value.kind


# ---------------------------------------------------------------- the gap per domain


def test_config_gap_is_at_least_two_seconds() -> None:
    cfg = http_config()
    assert cfg.min_gap_seconds >= MIN_GAP_SECONDS == GAP


def test_requests_to_one_domain_are_at_least_two_seconds_apart(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    client = make_client()
    for n in range(4):
        client.get(f"{ACME}/jobs/{n}")
    assert len(fake_site.calls) == 5  # robots.txt + 4 pages
    assert all(gap >= GAP for gap in gaps(fake_site.times()))
    assert sum(fake_clock.slept) >= 4 * GAP


def test_two_subdomains_share_one_gap(fake_site: FakeSite, make_client: MakeClient) -> None:
    client = make_client()
    client.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs")
    client.get("https://job-boards.greenhouse.io/acme/jobs/1")
    client.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs/2")
    assert len(fake_site.calls) == 5  # two robots.txt files and three pages
    assert all(gap >= GAP for gap in gaps(fake_site.times()))


def test_two_level_country_domains_share_one_gap(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    client = make_client()
    client.get("https://jobs.acme.co.in/a")
    client.get("https://careers.acme.co.in/b")
    assert all(gap >= GAP for gap in gaps(fake_site.times()))


def test_different_domains_do_not_wait_for_each_other(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    client = make_client()
    client.get(f"{ACME}/a")
    client.get("https://globex-hiring.example/b")
    times = fake_site.times()  # acme robots, acme page, globex robots, globex page
    assert times[2] == times[1]  # the first globex request did not wait for acme
    assert times[3] - times[2] >= GAP


def test_redirects_count_towards_the_gap(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/a", status_code=301, headers={"location": "/b"})
    fake_site.add(
        f"{ACME}/b", status_code=302, headers={"location": "https://jobs.acme-analytics.example/c"}
    )
    make_client().get(f"{ACME}/a")
    assert len(fake_site.calls) == 5
    assert all(gap >= GAP for gap in gaps(fake_site.times()))


def test_retries_count_towards_the_gap(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(
        f"{ACME}/jobs",
        httpx.Response(503),
        httpx.Response(429, headers={"retry-after": "0"}),
        httpx.Response(200, text="ok"),
    )
    make_client(backoff_seconds=0.5).get(f"{ACME}/jobs")
    assert len(fake_site.calls) == 4
    assert all(gap >= GAP for gap in gaps(fake_site.times()))


def test_a_larger_crawl_delay_is_honoured(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nCrawl-delay: 7\n")
    client = make_client()
    for n in range(3):
        client.get(f"{ACME}/jobs/{n}")
    page_gaps = gaps(fake_site.times())
    assert all(gap >= 7 for gap in page_gaps), page_gaps


def test_crawl_delay_of_one_host_holds_for_its_whole_domain(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nCrawl-delay: 5\n")
    client = make_client()
    client.get(f"{ACME}/a")
    client.get("https://jobs.acme-analytics.example/b")
    # acme robots, acme page, sister robots, sister page: the delay holds for all of them
    assert all(gap >= 5 for gap in gaps(fake_site.times()))


def test_a_run_and_manual_adds_in_other_threads_share_one_gap(
    settings: Settings,
    fake_clock: FakeClock,
    fake_site: FakeSite,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The app's own client factories and config/, on the fake clock, fake DNS and fake site.
    for module in ("jobhunter.api.jobs", "jobhunter.main"):
        monkeypatch.setattr(f"{module}.SystemClock", lambda: fake_clock)
    monkeypatch.setattr("jobhunter.sources.http.system_resolve", public_resolve)
    cfg = load_pipeline_config()
    assert cfg.sources.http.min_gap_seconds == GAP
    run_client = make_run_client(cfg)
    manual_clients = [get_client_factory()(cfg.sources) for _ in range(2)]  # one per manual add

    def read(client: HttpGetter, url: str) -> None:
        for n in range(3):
            client.get(f"{url}/{n}")

    work = [
        (run_client, f"{ACME}/jobs"),
        *((client, f"{ACME}/manual-{n}") for n, client in enumerate(manual_clients)),
    ]
    with respx.mock(assert_all_called=False) as router:
        router.route().mock(side_effect=fake_site.handler)
        with ThreadPoolExecutor(max_workers=3) as pool:
            done = [pool.submit(read, client, url) for client, url in work]
        for future in done:
            future.result()
    for client in (run_client, *manual_clients):
        assert isinstance(client, PoliteClient)
        client.close()
    assert len(fake_site.calls) >= 10  # robots.txt at least once (one cache dir) and nine pages
    assert all(gap >= GAP for gap in gaps(sorted(fake_site.times())))


def test_a_crawl_delay_above_the_limit_skips_the_host(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nCrawl-delay: 31\n")
    client = make_client()
    assert kind_of(client, f"{ACME}/jobs") == "crawl_delay_too_long"
    assert fake_site.urls() == [f"{ACME}/robots.txt"]


def test_a_crawl_delay_at_the_limit_is_accepted(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nCrawl-delay: 30\n")
    make_client().get(f"{ACME}/jobs")


# ---------------------------------------------------------------- robots.txt


def test_robots_rules_are_obeyed(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(
        f"{ACME}/robots.txt",
        text=(
            "User-agent: *\nDisallow: /\n\n"
            "User-agent: JobHunterBot\n"
            "Disallow: /jobs\n"
            "Allow: /jobs/open\n"  # longer than /jobs: wins
            "Disallow: /*.pdf$\n"  # wildcard and end anchor
            "Disallow: /search\n"
            "Allow: /search\n"  # tie: Allow wins
        ),
    )
    client = make_client()
    assert kind_of(client, f"{ACME}/jobs/closed/1") == "robots_disallowed"
    assert kind_of(client, f"{ACME}/files/role.pdf") == "robots_disallowed"
    client.get(f"{ACME}/jobs/open/1")
    client.get(f"{ACME}/files/role.pdf?v=2")
    client.get(f"{ACME}/search")
    client.get(f"{ACME}/about")  # our group overrides the "*" group's Disallow: /
    assert fake_site.urls() == [
        f"{ACME}/robots.txt",
        f"{ACME}/jobs/open/1",
        f"{ACME}/files/role.pdf?v=2",
        f"{ACME}/search",
        f"{ACME}/about",
    ]


@pytest.mark.parametrize(
    "path",
    [
        "/./jobs/2",
        "/x/../jobs/3",
        "/x/%2e%2e/jobs/4",
        "/x/%2E%2E/jobs/5",
        "/%6Aobs/6",
        "/jobs/./7",
        "/a/b/../../jobs/8",
    ],
)
def test_a_disallowed_path_in_another_spelling_is_not_requested(
    fake_site: FakeSite, make_client: MakeClient, path: str
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nDisallow: /jobs\n")
    assert kind_of(make_client(), f"{ACME}{path}") == "robots_disallowed"
    assert fake_site.urls() == [f"{ACME}/robots.txt"]


@pytest.mark.parametrize(
    "location",
    [
        f"{ACME}/./jobs/secret",
        f"{ACME}/x/../jobs/secret",
        f"{ACME}/x/%2e%2e/jobs/secret",
        "//careers.acme-analytics.example/x/../jobs/secret",
        "/x/%2e%2e/jobs/secret",
    ],
)
def test_a_redirect_to_a_disallowed_path_in_another_spelling_is_not_followed(
    fake_site: FakeSite, make_client: MakeClient, location: str
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nDisallow: /jobs\n")
    fake_site.add(f"{ACME}/open", status_code=302, headers={"location": location})
    assert kind_of(make_client(), f"{ACME}/open") == "robots_disallowed"
    assert fake_site.urls() == [f"{ACME}/robots.txt", f"{ACME}/open"]


@pytest.mark.parametrize("path", ["/jobs/%2e%2e/", "/jobs/%2e%2e/about", "/jobs/../about"])
def test_every_path_that_is_sent_is_one_robots_allows(
    fake_site: FakeSite, make_client: MakeClient, path: str
) -> None:
    fake_site.add(f"{ACME}/robots.txt", text="User-agent: *\nDisallow: /jobs\n")
    client = make_client()
    try:
        client.get(f"{ACME}{path}")
    except FetchError as exc:
        assert exc.kind == "robots_disallowed"
    sent = [call.request.url.raw_path for call in fake_site.calls[1:]]
    assert not any(raw.startswith(b"/jobs") for raw in sent), sent


def test_robots_txt_is_read_once_per_run(fake_site: FakeSite, make_client: MakeClient) -> None:
    client = make_client()
    for n in range(3):
        client.get(f"{ACME}/jobs/{n}")
    assert fake_site.urls().count(f"{ACME}/robots.txt") == 1


def test_robots_404_allows(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/robots.txt", status_code=404)
    assert make_client().get(f"{ACME}/jobs").status == 200


@pytest.mark.parametrize("status", [503, 500, 429])
def test_robots_error_denies_the_host(
    fake_site: FakeSite, make_client: MakeClient, status: int
) -> None:
    fake_site.add(f"{ACME}/robots.txt", status_code=status)
    client = make_client()
    assert kind_of(client, f"{ACME}/jobs") == "robots_unreachable"
    assert f"{ACME}/jobs" not in fake_site.urls()


def test_robots_no_answer_denies_the_host(fake_site: FakeSite, make_client: MakeClient) -> None:
    def no_answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    fake_site.add(f"{ACME}/robots.txt", no_answer)
    client = make_client()
    assert kind_of(client, f"{ACME}/jobs") == "robots_unreachable"
    assert f"{ACME}/jobs" not in fake_site.urls()


# ---------------------------------------------------------------- who we are


def test_every_request_carries_the_user_agent(fake_site: FakeSite, make_client: MakeClient) -> None:
    agent = http_config().user_agent
    assert agent.startswith("JobHunterBot/") and "@" not in agent
    fake_site.add(f"{ACME}/a", status_code=302, headers={"location": "/b"})
    fake_site.add(f"{ACME}/b", httpx.Response(500), httpx.Response(200, text="ok"))
    make_client().get(f"{ACME}/a")
    assert len(fake_site.calls) == 4  # robots.txt, a, b (500), b
    for call in fake_site.calls:
        assert call.request.headers["user-agent"] == agent
        assert "cookie" not in call.request.headers
        assert "authorization" not in call.request.headers


def test_user_agent_with_respx(tmp_path: Path) -> None:
    with respx.mock(assert_all_called=True) as router:
        robots = router.get(f"{ACME}/robots.txt").respond(404)
        page = router.get(f"{ACME}/jobs").respond(200, json={"jobs": []})
        client = PoliteClient(http_config(), tmp_path, FakeClock(), resolve=public_resolve)
        assert client.get(f"{ACME}/jobs").parse_json() == {"jobs": []}
        client.close()
    for route in (robots, page):
        assert route.calls.last.request.headers["user-agent"] == http_config().user_agent


# ---------------------------------------------------------------- every hop is checked first

NOT_READ = [
    ("https://acmeanalytics.wd5.myworkdayjobs.com/en-US/External", "workday"),
    ("https://acmeanalytics.wd103.myworkdaysite.com/recruiting/acme/Careers", "workday"),
    ("https://jobs.smartrecruiters.com/AcmeAnalytics/7439102-data-engineer", "smartrecruiters"),
    ("https://acmeanalytics.keka.com/careers/jobdetails/41", "keka"),
    ("https://acmeanalytics.darwinbox.in/ms/candidate/careers/a6f1", "darwinbox"),
]
NOT_READ_SUFFIXES = (
    ".myworkdayjobs.com",
    ".myworkdaysite.com",
    ".smartrecruiters.com",
    ".keka.com",
    ".darwinbox.in",
)


def not_read_requests(site: FakeSite) -> list[str]:
    return [call.url for call in site.calls if call.request.url.host.endswith(NOT_READ_SUFFIXES)]


def not_read(client: PoliteClient, url: str) -> NotReadSystemError:
    with pytest.raises(NotReadSystemError) as caught:
        client.get(url)
    assert caught.value.kind == "not_read_system"
    return caught.value


@pytest.mark.parametrize(("link", "system"), NOT_READ)
def test_a_not_read_system_is_never_requested_as_the_first_url(
    fake_site: FakeSite, make_client: MakeClient, link: str, system: str
) -> None:
    error = not_read(make_client(), link)
    assert (error.system, error.url) == (system, link)
    assert fake_site.calls == []


@pytest.mark.parametrize(("link", "system"), NOT_READ)
def test_a_redirect_onto_a_not_read_system_is_never_requested(
    fake_site: FakeSite, make_client: MakeClient, link: str, system: str
) -> None:
    fake_site.add(f"{ACME}/careers", status_code=302, headers={"location": link})
    error = not_read(make_client(), f"{ACME}/careers")
    assert (error.system, error.url) == (system, link)
    assert not_read_requests(fake_site) == []


@pytest.mark.parametrize(("link", "system"), NOT_READ)
def test_a_chain_of_redirects_ending_on_a_not_read_system_stops_before_it(
    fake_site: FakeSite, make_client: MakeClient, link: str, system: str
) -> None:
    fake_site.add(f"{ACME}/careers", status_code=301, headers={"location": "/careers/"})
    fake_site.add(
        f"{ACME}/careers/", status_code=302, headers={"location": "https://jobs.acme.example/"}
    )
    fake_site.add("https://jobs.acme.example/", status_code=303, headers={"location": link})
    error = not_read(make_client(), f"{ACME}/careers")
    assert (error.system, error.url) == (system, link)
    assert not_read_requests(fake_site) == []
    assert fake_site.urls()[-1] == "https://jobs.acme.example/"


@pytest.mark.parametrize(("link", "system"), NOT_READ)
def test_robots_txt_redirecting_onto_a_not_read_system_is_never_followed(
    fake_site: FakeSite, make_client: MakeClient, link: str, system: str
) -> None:
    fake_site.add(f"{ACME}/robots.txt", status_code=301, headers={"location": link})
    client = make_client()
    error = not_read(client, f"{ACME}/careers")
    assert (error.system, error.url) == (system, f"{ACME}/careers")
    not_read(client, f"{ACME}/careers/2")
    assert fake_site.urls() == [f"{ACME}/robots.txt"]  # once per run, and never the page


@pytest.mark.parametrize(("link", "system"), NOT_READ)
def test_a_redirect_hop_is_checked_even_when_robots_txt_for_it_is_cached(
    fake_site: FakeSite,
    fake_clock: FakeClock,
    make_client: MakeClient,
    tmp_path: Path,
    link: str,
    system: str,
) -> None:
    """A fresh robots.txt entry on disk for the not-read origin must not let a hop through.

    Without the entry the robots.txt step refuses the hop and hides a missing hop check.
    """
    parts = urlsplit(link)
    origin = f"{parts.scheme}://{parts.netloc}"
    robots_dir = tmp_path / "cache" / "robots"
    robots_dir.mkdir(parents=True)
    entry = {
        "origin": origin,
        "status": 404,
        "body": "",
        "fetched_at": fake_clock.now().isoformat(),
    }
    (robots_dir / f"{_key(origin)}.json").write_text(json.dumps(entry), encoding="utf-8")
    fake_site.add(f"{ACME}/careers", status_code=302, headers={"location": link})
    error = not_read(make_client(), f"{ACME}/careers")
    assert (error.system, error.url) == (system, link)
    assert not_read_requests(fake_site) == []
    assert fake_site.urls() == [f"{ACME}/robots.txt", f"{ACME}/careers"]


def test_the_app_run_client_never_contacts_workday(
    settings: Settings, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The client the app builds for a run, on respx: the Workday routes are never called."""
    monkeypatch.setattr("jobhunter.main.SystemClock", lambda: fake_clock)
    monkeypatch.setattr("jobhunter.sources.http.system_resolve", public_resolve)
    client = make_run_client(load_pipeline_config())
    workday = "https://acmeanalytics.wd5.myworkdayjobs.com/External"
    with respx.mock(assert_all_called=False) as router:
        on_workday = router.route(host="acmeanalytics.wd5.myworkdayjobs.com").respond(200)
        router.get(f"{ACME}/robots.txt").respond(404)
        router.get(f"{ACME}/careers").respond(302, headers={"location": workday})
        router.get("https://visa-like.example/robots.txt").respond(
            301, headers={"location": f"{workday}/robots.txt"}
        )
        assert isinstance(client, PoliteClient)
        assert not_read(client, f"{ACME}/careers").url == workday
        assert not_read(client, "https://visa-like.example/careers").system == "workday"
        assert not_read(client, workday).url == workday
        client.close()
    assert on_workday.call_count == 0


# ---------------------------------------------------------------- cache and back-off


def test_a_cached_url_makes_no_request(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    client = make_client()
    client.get(f"{ACME}/jobs")
    asked = len(fake_site.calls)
    fake_clock.advance(30 * 60)
    assert client.get(f"{ACME}/jobs").from_cache
    assert len(fake_site.calls) == asked


def test_304_serves_the_cache(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        f"{ACME}/jobs",
        httpx.Response(200, text="list v1", headers={"etag": '"abc"'}),
        httpx.Response(304),
    )
    client = make_client()
    client.get(f"{ACME}/jobs")
    fake_clock.advance(61 * 60)
    result = client.get(f"{ACME}/jobs")
    assert fake_site.calls[-1].request.headers["if-none-match"] == '"abc"'
    assert (result.status, result.body, result.from_cache) == (200, b"list v1", True)


def test_429_waits_for_retry_after(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        f"{ACME}/jobs",
        httpx.Response(429, headers={"retry-after": "9"}),
        httpx.Response(200, text="ok"),
    )
    make_client().get(f"{ACME}/jobs")
    assert 9 in fake_clock.slept
    times = fake_site.times()
    assert times[-1] - times[-2] >= 9


def test_retry_after_is_capped(
    fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        f"{ACME}/jobs",
        httpx.Response(429, headers={"retry-after": "86400"}),
        httpx.Response(200, text="ok"),
    )
    make_client(max_backoff_seconds=60).get(f"{ACME}/jobs")
    assert max(fake_clock.slept) == 60


def test_retries_stop_at_max_retries(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/jobs", status_code=503)
    assert kind_of(make_client(), f"{ACME}/jobs") == "http_5xx"
    assert fake_site.urls().count(f"{ACME}/jobs") == 1 + http_config().max_retries


def test_the_circuit_opens_after_host_failure_limit(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    fake_site.add(f"{ACME}/robots.txt", text="")
    for n in range(5):
        fake_site.add(f"{ACME}/jobs/{n}", down)
    client = make_client(max_retries=0)
    limit = http_config().host_failure_limit
    kinds = [kind_of(client, f"{ACME}/jobs/{n}") for n in range(limit + 2)]
    assert kinds == ["network"] * limit + ["host_circuit_open"] * 2
    assert len(fake_site.calls) == 1 + limit


def test_login_required_is_not_asked_again(fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(f"{ACME}/a", status_code=403)
    client = make_client()
    assert kind_of(client, f"{ACME}/a") == "login_required"
    assert kind_of(client, f"{ACME}/b") == "login_required"
    assert fake_site.urls() == [f"{ACME}/robots.txt", f"{ACME}/a"]


# ---------------------------------------------------------------- config loader


@pytest.mark.parametrize("gap", [0, 1, 1.99])
def test_http_config_rejects_a_gap_below_two_seconds(gap: float) -> None:
    with pytest.raises(ValidationError):
        http_config(min_gap_seconds=gap)


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    yield folder
    get_settings.cache_clear()


def test_loader_rejects_a_gap_below_two_seconds(config_dir: Path) -> None:
    text = SOURCES_YAML.read_text(encoding="utf-8")
    assert "min_gap_seconds: 2.0" in text
    (config_dir / "sources.yaml").write_text(text, encoding="utf-8")
    assert load_sources_config().http.min_gap_seconds >= GAP
    (config_dir / "sources.yaml").write_text(
        text.replace("min_gap_seconds: 2.0", "min_gap_seconds: 1.5"), encoding="utf-8"
    )
    with pytest.raises(PipelineConfigError, match="min_gap_seconds"):
        load_sources_config()


# ---------------------------------------------------------------- the three new feeds (H4-H12)
# Design 2026-12-23 section 7.2. Real adapters and the real finder on the fake site; every
# board, company and job here is made up. Each guard's mutant is recorded in the run's
# mutants.md.

SLUG = "kestrel-labs"
ROBOTS_ALL_DISALLOWED = "User-agent: *\nDisallow: /\n"
OFFICIAL_HOSTS = re.compile(
    r"^(?:boards-api\.greenhouse\.io|api\.lever\.co|api\.ashbyhq\.com"
    r"|[a-z0-9-]+\.pinpointhq\.com|[a-z0-9-]+\.teamtailor\.com"
    r"|www\.workable\.com|apply\.workable\.com)$"
)
FEED_INFOS = (
    greenhouse.INFO,
    lever.INFO,
    ashby.INFO,
    pinpoint.INFO,
    teamtailor.INFO,
    workable.INFO,
)


def real_sources() -> SourcesConfig:
    return SourcesConfig.model_validate(yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8")))


def finder_client(
    cfg: SourcesConfig, clock: FakeClock, site: FakeSite, cache_dir: Path
) -> PoliteClient:
    """The feed check's client exactly as the app and CLI build it (finder_http_config)."""
    return PoliteClient(
        finder_http_config(cfg),
        cache_dir,
        clock,
        transport=httpx.MockTransport(site.handler),
        resolve=public_resolve,
    )


def run_finder(
    clock: FakeClock, site: FakeSite, tmp_path: Path, *, hint: str | None = None
) -> list[FinderProbe]:
    cfg = real_sources()
    adapters = {info.kind: info.make(cfg, lambda _title: True) for info in FEED_INFOS}
    client = finder_client(cfg, clock, site, tmp_path / "finder-cache")
    try:
        return find_feeds(SLUG, FEED_INFOS, adapters, client, cfg.finder, clock=clock, hint=hint)
    finally:
        client.close()


def hosts_asked(site: FakeSite) -> set[str]:
    return {call.request.url.host for call in site.calls}


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (
            "https://kestrel.pinpointhq.com/postings.json",
            "https://lumen.pinpointhq.com/postings.json",
        ),
        ("https://kestrel.teamtailor.com/jobs.rss", "https://lumen.teamtailor.com/jobs.rss"),
        ("https://www.workable.com/api/accounts/kestrel", "https://apply.workable.com/kestrel/"),
    ],
)
def test_subdomains_of_a_new_feed_share_one_gap(
    fake_site: FakeSite, make_client: MakeClient, first: str, second: str
) -> None:
    """H4: two boards on one hiring system's domain are one domain for the 2 second gap."""
    client = make_client()
    client.get(first)
    client.get(second)
    assert len(fake_site.calls) == 4  # two robots.txt files and two feeds
    assert all(gap >= GAP for gap in gaps(fake_site.times()))


def test_the_finder_obeys_robots_txt_on_every_feed(
    fake_clock: FakeClock, fake_site: FakeSite, tmp_path: Path
) -> None:
    """H5: every official feed host forbids everything. Every probe is unsure with
    robots_disallowed (never not_found), and only robots.txt files are asked for."""
    for host in (
        "boards-api.greenhouse.io",
        "api.lever.co",
        "api.ashbyhq.com",
        f"{SLUG}.pinpointhq.com",
        "kestrellabs.pinpointhq.com",
        f"{SLUG}.teamtailor.com",
        "kestrellabs.teamtailor.com",
        "www.workable.com",
    ):
        fake_site.add(f"https://{host}/robots.txt", text=ROBOTS_ALL_DISALLOWED)
    probes = run_finder(fake_clock, fake_site, tmp_path)
    assert len(probes) == 12
    assert {(probe.status, probe.error_kind) for probe in probes} == {
        ("unsure", "robots_disallowed")
    }
    assert {urlsplit(url).path for url in fake_site.urls()} == {"/robots.txt"}


def test_a_finder_probe_never_requests_a_feed_path_robots_forbids(
    fake_clock: FakeClock, fake_site: FakeSite, tmp_path: Path
) -> None:
    """H5: robots.txt forbids only the Pinpoint feed path; that probe is unsure and the path
    is never asked for."""
    for name in (SLUG, "kestrellabs"):
        fake_site.add(
            f"https://{name}.pinpointhq.com/robots.txt",
            text="User-agent: *\nDisallow: /postings.json\n",
        )
    probes = run_finder(fake_clock, fake_site, tmp_path, hint="pinpoint")
    assert [(p.system, p.status, p.error_kind) for p in probes[:2]] == [
        ("pinpoint", "unsure", "robots_disallowed")
    ] * 2
    assert not [url for url in fake_site.urls() if url.endswith("/postings.json")]


def test_the_finder_asks_only_the_official_feed_hosts(
    fake_clock: FakeClock, fake_site: FakeSite, tmp_path: Path
) -> None:
    """H6: no board exists anywhere (every feed answers 404). All 12 probes run and every
    request goes to one of the six systems' official feed hosts, never the company's site."""

    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    site = _AnswerAll(fake_clock, not_found)
    probes = run_finder(fake_clock, site, tmp_path)
    assert len(probes) == 12
    assert all(probe.status == "not_found" for probe in probes)
    asked = hosts_asked(site)
    assert asked and all(OFFICIAL_HOSTS.match(host) for host in asked), sorted(asked)


class _AnswerAll(FakeSite):
    """A fake site that answers every URL but robots.txt with one responder."""

    def __init__(self, clock: FakeClock, answer: Callable[[httpx.Request], httpx.Response]):
        super().__init__(clock)
        self._answer = answer

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            self.calls.append(Call(self.clock.monotonic(), request))
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if str(request.url) in self.routes:
            return super().handler(request)
        self.calls.append(Call(self.clock.monotonic(), request))
        return self._answer(request)


def _workable_fixture() -> bytes:
    return (FIXTURES / "workable_account.json").read_bytes()


def test_workable_job_pages_are_never_requested(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """H8 (rule 3): the account's jobs link to apply.workable.com/j/...; a read asks only for
    the account feed (and robots.txt), never a job page."""
    data = json.loads(_workable_fixture())
    assert any("/j/" in job.get("url", "") for job in data["jobs"])
    fake_site.add(
        "https://www.workable.com/api/accounts/kestrel?details=true",
        content=_workable_fixture(),
        headers={"content-type": "application/json"},
    )
    spec = CompanySpec(slug="kestrel", name="Kestrel Labs", ats="workable", ats_token="kestrel")
    result = workable.WorkableSource(real_sources()).fetch(spec, make_client())
    assert result.jobs and result.error_kind is None
    assert any("/j/" in job.url for job in result.jobs)
    assert fake_site.urls() == [
        "https://www.workable.com/robots.txt",
        "https://www.workable.com/api/accounts/kestrel?details=true",
    ]


def test_teamtailor_internal_jobs_are_never_requested(
    fake_site: FakeSite, make_client: MakeClient
) -> None:
    """H8 (rule 3): the feed lists an item under /jobs/internal/; a read asks only for the
    feed (and robots.txt), never that page or any other job page."""
    body = (FIXTURES / "teamtailor_board.xml").read_bytes()
    assert b"/jobs/internal/" in body
    cfg = real_sources()
    host = "kestrel.teamtailor.com"
    fake_site.add(
        teamtailor.feed_url(host, cfg.lists.teamtailor_page_size, 0),
        content=body,
        headers={"content-type": "application/rss+xml"},
    )
    spec = CompanySpec(slug="kestrel", name="Kestrel Labs", ats="teamtailor", ats_token=host)
    result = teamtailor.TeamtailorSource(cfg).fetch(spec, make_client())
    assert result.jobs and result.error_kind is None
    assert {urlsplit(url).path for url in fake_site.urls()} == {"/robots.txt", "/jobs.rss"}
    assert not [url for url in fake_site.urls() if "/jobs/" in url]


def _feed_reads() -> list[Any]:
    """(adapter, spec, feed URL, refused hop) for H11: one or more refused hops per system."""
    cfg = real_sources()
    size = cfg.lists.teamtailor_page_size
    pin = CompanySpec(slug="kestrel", name="Kestrel Labs", ats="pinpoint", ats_token="kestrel")
    tt_host = "kestrel.teamtailor.com"
    tt = CompanySpec(slug="kestrel", name="Kestrel Labs", ats="teamtailor", ats_token=tt_host)
    wk = CompanySpec(slug="kestrel", name="Kestrel Labs", ats="workable", ats_token="kestrel")
    wk_feed = "https://www.workable.com/api/accounts/kestrel"
    reads = [
        ("pinpoint", pin, pinpoint.feed_url("kestrel"), "https://www.pinpointhq.com/"),
        (
            "teamtailor",
            tt,
            teamtailor.feed_url(tt_host, size, 0),
            "https://other.teamtailor.com/jobs.rss",
        ),
        (
            "teamtailor",
            tt,
            teamtailor.feed_url(tt_host, size, 0),
            "https://jobs.kestrel.example/jobs.rss",
        ),
        ("workable", wk, wk_feed, "https://apply.workable.com/kestrel/"),
        ("workable", wk, wk_feed, "https://apply.workable.com/api/v1/widget/accounts/other"),
    ]
    return [
        pytest.param(*read, id=f"{read[0]}->{urlsplit(read[3]).netloc}{urlsplit(read[3]).path}")
        for read in reads
    ]


def _adapter(kind: str) -> Any:
    cfg = real_sources()
    return {"pinpoint": pinpoint.INFO, "teamtailor": teamtailor.INFO, "workable": workable.INFO}[
        kind
    ].make(cfg, lambda _title: True)


def _redirect_every_feed_read(site: FakeSite, feed: str, hop: str) -> None:
    """The feed and its ?details=true twin answer 302 to the hop."""
    for url in (feed, f"{feed}?details=true"):
        site.add(url, status_code=302, headers={"location": hop})


@pytest.mark.parametrize(("kind", "spec", "feed", "hop"), _feed_reads())
def test_a_feed_read_never_requests_a_redirect_off_its_feed(
    fake_site: FakeSite, make_client: MakeClient, kind: str, spec: CompanySpec, feed: str, hop: str
) -> None:
    """H11 (rules 5 and 3), fetch: the feed answers 302 off its own address. The hop and its
    robots.txt are never asked for; the read is board_not_found, incomplete, with no jobs."""
    _redirect_every_feed_read(fake_site, feed, hop)
    result = _adapter(kind).fetch(spec, make_client())
    assert (result.error_kind, result.complete, result.jobs) == ("board_not_found", False, [])
    assert hop not in fake_site.urls()
    assert not _asked_on_hop_path(fake_site, feed, hop)


@pytest.mark.parametrize(("kind", "spec", "feed", "hop"), _feed_reads())
def test_a_feed_probe_never_requests_a_redirect_off_its_feed(
    fake_site: FakeSite, make_client: MakeClient, kind: str, spec: CompanySpec, feed: str, hop: str
) -> None:
    """H11 (rules 5 and 3), probe: the same redirect never gives found and is never followed."""
    _redirect_every_feed_read(fake_site, feed, hop)
    assert spec.ats_token is not None
    probe = _adapter(kind).probe(spec.ats_token, make_client())
    assert (probe.status, probe.job_count) == ("unsure", None)
    assert hop not in fake_site.urls()
    assert not _asked_on_hop_path(fake_site, feed, hop)


def _origin_and_path(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}", parts.path


def _asked_on_hop_path(site: FakeSite, feed: str, hop: str) -> list[str]:
    """Requests that only following the hop would make: any URL with the hop's origin and
    path, or the hop's own robots.txt when the hop is on another origin than the feed."""
    hop_origin, hop_path = _origin_and_path(hop)
    paths = {hop_path}
    if hop_origin != _origin_and_path(feed)[0]:
        paths.add("/robots.txt")
    return [url for url in site.urls() if _origin_and_path(url) in {(hop_origin, p) for p in paths}]


NEW_FEED_HOSTS = (".pinpointhq.com", ".teamtailor.com", "workable.com")


def _redirect_everything(clock: FakeClock) -> FakeSite:
    """Every feed request answers 302 onto its own address (allowed by the adapter's stay), so a
    probe spends as many requests as its client lets it."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": str(request.url)})

    return _AnswerAll(clock, answer)


class _AnswerEverything(FakeSite):
    """A fake site that records every request, robots.txt included, and answers it with one
    responder."""

    def __init__(self, clock: FakeClock, answer: Callable[[httpx.Request], httpx.Response]):
        super().__init__(clock)
        self._answer = answer

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(self.clock.monotonic(), request))
        return self._answer(request)


ROBOTS_PATH = re.compile(r"^/robots(?:-(\d+))?\.txt$")


def _costly_everywhere(
    clock: FakeClock, *, cheap: tuple[str, ...] = (), long_robots: tuple[str, ...] = ()
) -> FakeSite:
    """Every hop costs as much as the finder still allows (no probe hops off its feed
    host). Every origin's robots.txt redirects twice before it answers, so the first read of an
    origin costs 3 requests. Every feed redirects onto its own address, so each get spends all
    its hops; Workable first takes its allowed hop from www.workable.com to apply.workable.com
    (another origin, another robots.txt). Pinpoint and Teamtailor put each token on its own host.
    Hosts ending in one of `cheap` answer 404 at once. On hosts ending in one of `long_robots`,
    robots.txt redirects 5 times: the finder's client gives up after its own max_redirects
    (robots_unreachable), a client with the run's max_redirects would read it to the end."""

    def answer(request: httpx.Request) -> httpx.Response:
        url = request.url
        robots = ROBOTS_PATH.match(url.path)
        if robots is not None:
            hops = 5 if url.host.endswith(long_robots) else 2
            step = int(robots.group(1) or 0)
            if step == hops:
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(302, headers={"location": f"/robots-{step + 1}.txt"})
        if url.host.endswith(cheap):
            return httpx.Response(404)
        if url.host == "www.workable.com":
            account = url.path.rsplit("/", 1)[-1]
            target = f"https://apply.workable.com/api/v1/widget/accounts/{account}"
        else:  # its own feed address: every adapter's stay and the finder allow it
            target = str(url)
        return httpx.Response(302, headers={"location": target})

    return _AnswerEverything(clock, answer)


NEW_FEED_ROBOTS_LONG = (".pinpointhq.com", ".teamtailor.com")


@pytest.mark.parametrize(
    ("hint", "cheap", "long_robots"),
    [
        pytest.param(None, (), (), id="None-False"),
        pytest.param("workable", (), (), id="workable-False"),
        pytest.param("pinpoint", (), (), id="pinpoint-False"),
        # cheap probes first, then the costly ones near the cap
        pytest.param("pinpoint", NEW_FEED_HOSTS, (), id="pinpoint-True"),
        # a fresh origin with a long robots.txt chain is first met just below the cap
        pytest.param(
            None, ("api.lever.co", "api.ashbyhq.com"), NEW_FEED_ROBOTS_LONG, id="None-long_robots"
        ),
    ],
)
def test_one_press_never_passes_the_request_cap(
    fake_clock: FakeClock,
    tmp_path: Path,
    hint: str | None,
    cheap: tuple[str, ...],
    long_robots: tuple[str, ...],
) -> None:
    """H12 (rule 5): at most finder.max_requests requests in one press, robots.txt and every
    redirect hop included; the probes past the cap are listed as unsure "request limit"."""
    site = _costly_everywhere(fake_clock, cheap=cheap, long_robots=long_robots)
    probes = run_finder(fake_clock, site, tmp_path, hint=hint)
    cap = real_sources().finder.max_requests
    assert len(site.calls) <= cap, len(site.calls)
    assert len(probes) == 12
    assert all(probe.status != "found" for probe in probes)
    limited = [probe for probe in probes if probe.note == "request limit"]
    assert limited and probes[-len(limited) :] == limited
    assert all(probe.status == "unsure" for probe in limited)


def test_the_finder_client_follows_at_most_the_finder_hops(
    fake_clock: FakeClock, tmp_path: Path
) -> None:
    """H12: the finder's client stops after finder.max_redirects hops (not the run's
    max_redirects), so one probe of a looping feed costs at most 1 + max_redirects requests
    plus its robots.txt."""
    cfg = real_sources()
    assert cfg.finder.max_redirects < cfg.http.max_redirects
    site = _redirect_everything(fake_clock)
    client = finder_client(cfg, fake_clock, site, tmp_path / "finder-cache")
    probe = pinpoint.PinpointSource(cfg).probe("kestrel", client)
    client.close()
    assert (probe.status, probe.error_kind) == ("unsure", "too_many_redirects")
    feed = [url for url in site.urls() if url.endswith("/postings.json")]
    assert len(feed) == 1 + cfg.finder.max_redirects
