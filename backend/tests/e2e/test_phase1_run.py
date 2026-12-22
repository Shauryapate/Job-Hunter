"""End to end: a whole run with the real PoliteClient, adapters, pipeline and database.

Only the web is faked: respx answers every request (robots.txt, feeds, pages) and the clock is
a fake one, so the 2 second gaps and the retry waits cost no real time. A socket to the real
network would fail the test (tests/conftest.py). Every company and person here is made up.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
import yaml
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from jobhunter.api.jobs import _store
from jobhunter.config import get_settings
from jobhunter.db.models import Company, Job, JobSource, PipelineRun
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.run import RunSummary, load_run_config, run_pipeline
from jobhunter.sources.domains import registrable_domain
from jobhunter.sources.http import PoliteClient
from jobhunter.sources.manual import raw_job_from_url
from jobhunter.sources.registry import build_sources
from tests.pipeline.conftest import CONFIG, USER_ID
from tests.pipeline.conftest import store_engine as store_engine
from tests.sources.conftest import FakeClock, http_config, public_resolve

pytestmark = pytest.mark.usefixtures("settings")

GH = "https://boards-api.greenhouse.io/v1/boards/{}/jobs"  # the short list (ADR-012 point 8)
GH_ONE = "https://boards-api.greenhouse.io/v1/boards/{}/jobs/{}?content=true"
LEVER = "https://api.lever.co/v0/postings/{}?mode=json&skip=0&limit=100"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=false"
UMBRELLA_PAGE = "https://umbrella.example/careers"
ZENITH_PAGE = "https://zenith.example/careers"
ROBOTS = "User-agent: *\nDisallow: /private/\n"
LONG_AGO = 3 * 3600  # more than cache_ttl_minutes, so a later run reads the feeds again

SEEDS: list[dict[str, Any]] = [
    {"name": "Acme Analytics", "slug": "acme-analytics", "ats": "greenhouse", "ats_token": "acme"},
    {"name": "Brightpath Health", "slug": "brightpath", "ats": "greenhouse", "ats_token": "bright"},
    {"name": "Globex Labs", "slug": "globex-labs", "ats": "lever", "ats_token": "globex"},
    {"name": "Initech Data", "slug": "initech-data", "ats": "ashby", "ats_token": "initech"},
    {"name": "Umbrella Insights", "slug": "umbrella", "careers_url": UMBRELLA_PAGE},
    {"name": "Zenith Retail", "slug": "zenith-retail", "careers_url": ZENITH_PAGE},
    {
        "name": "Linkworks",
        "slug": "linkworks",
        "careers_url": "https://www.linkedin.com/company/linkworks/jobs",
    },
    {"name": "Failco Systems", "slug": "failco", "ats": "greenhouse", "ats_token": "failco"},
]


# ---------------------------------------------------------------- made-up feeds


def gh_job(job_id: int, title: str, location: str, token: str) -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "location": {"name": location},
        "absolute_url": f"https://boards.greenhouse.io/{token}/jobs/{job_id}",
        "content": f"&lt;p&gt;Made-up role {job_id} at {token}.&lt;/p&gt;",
    }


def lever_job(job_id: str, title: str, location: str) -> dict[str, Any]:
    return {
        "id": job_id,
        "text": title,
        "hostedUrl": f"https://jobs.lever.co/globex/{job_id}",
        "categories": {"location": location},
        "descriptionPlain": f"Made-up role {job_id} at Globex.",
    }


def ashby_job(job_id: str, title: str, location: str) -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "location": location,
        "isListed": True,
        "jobUrl": f"https://jobs.ashbyhq.com/initech/{job_id}",
        "descriptionPlain": f"Made-up role {job_id} at Initech.",
    }


def posting(title: str, ident: str, city: str, path: str) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": title,
        "identifier": {"@type": "PropertyValue", "value": ident},
        "description": f"<p>Made-up role {ident} at Umbrella.</p>",
        "validThrough": "2099-01-01",
        "hiringOrganization": {"@type": "Organization", "name": "Umbrella Insights"},
        "jobLocation": {"@type": "Place", "address": {"addressLocality": city}},
        "url": path,
    }


def jsonld_page(*items: dict[str, Any]) -> str:
    scripts = "".join(
        f'<script type="application/ld+json">{json.dumps(item)}</script>' for item in items
    )
    return f"<!doctype html><html><head><title>Careers</title>{scripts}</head><body></body></html>"


EMBED_PAGE = (
    "<!doctype html><html><head><title>Careers</title></head><body>"
    '<div id="grnhse_app"></div>'
    '<script src="https://boards.greenhouse.io/embed/job_board/js?for=zenithretail"></script>'
    "</body></html>"
)


# ---------------------------------------------------------------- the fake web


@dataclass
class Web:
    """URL -> answers, all served by respx. Records every request with the fake time."""

    clock: FakeClock
    routes: dict[str, list[httpx.Response]] = field(default_factory=dict)
    seen: list[tuple[float, str]] = field(default_factory=list)

    def set(self, url: str, answer: httpx.Response) -> None:
        self.routes[url] = [answer]

    def json(self, url: str, data: Any) -> None:
        self.set(url, httpx.Response(200, json=data))

    def board(self, token: str, *jobs: dict[str, Any]) -> None:
        """A Greenhouse board: the short list without text, and each job in full at its URL."""
        short = [{k: v for k, v in job.items() if k != "content"} for job in jobs]
        self.json(GH.format(token), {"jobs": short})
        for job in jobs:
            self.json(GH_ONE.format(token, job["id"]), job)

    def html(self, url: str, text: str) -> None:
        self.set(url, httpx.Response(200, text=text, headers={"content-type": "text/html"}))

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.seen.append((self.clock.monotonic(), url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS, headers={"content-type": "text/plain"})
        return self.routes.get(url, [httpx.Response(404)])[0]

    def hosts(self) -> set[str]:
        return {str(httpx.URL(url).host) for _, url in self.seen}

    def count(self, text: str) -> int:
        return sum(1 for _, url in self.seen if text in url)

    def gaps_by_domain(self) -> dict[str, list[float]]:
        """Seconds between consecutive requests, per registrable domain."""
        last: dict[str, float] = {}
        gaps: dict[str, list[float]] = defaultdict(list)
        for at, url in self.seen:
            domain = registrable_domain(str(httpx.URL(url).host))
            if domain in last:
                gaps[domain].append(at - last[domain])
            last[domain] = at
        return gaps


def standard_web(clock: FakeClock) -> Web:
    web = Web(clock)
    web.board(
        "acme",
        gh_job(1, "Data Scientist", "Pune, India", "acme"),
        gh_job(2, "Data Analyst", "Bengaluru, India", "acme"),
        gh_job(3, "Sales Manager", "Pune, India", "acme"),
    )
    web.board("bright", gh_job(11, "ML Engineer", "Mumbai, India", "bright"))
    web.json(LEVER.format("globex"), [lever_job("g-1", "Data Analyst", "Bangalore")])
    web.json(ASHBY.format("initech"), {"jobs": [ashby_job("i-1", "Data Engineer", "Hyderabad")]})
    web.html(
        UMBRELLA_PAGE,
        jsonld_page(
            posting("Data Scientist", "U-1", "Ahmedabad", "https://umbrella.example/jobs/u-1"),
            posting("Research Scientist", "U-2", "Ahmedabad", "https://umbrella.example/jobs/u-2"),
        ),
    )
    web.html(ZENITH_PAGE, EMBED_PAGE)
    web.board("zenithretail", gh_job(21, "Data Analyst", "Chennai, India", "zenithretail"))
    web.set(GH.format("failco"), httpx.Response(503, text="down"))
    return web


# ---------------------------------------------------------------- fixtures


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "config"
    folder.mkdir()
    for name in ("sources", "roles", "locations", "llm"):
        (folder / f"{name}.yaml").write_bytes((CONFIG / f"{name}.yaml").read_bytes())
    text = yaml.safe_dump({"companies": SEEDS}, sort_keys=False)
    (folder / "companies.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def cfg(config_dir: Path) -> PipelineConfig:
    return load_run_config()


@pytest.fixture
def web(clock: FakeClock) -> Iterator[Web]:
    site = standard_web(clock)
    with respx.mock(assert_all_called=False) as router:
        router.route().mock(side_effect=site.handle)
        yield site


Go = Callable[..., RunSummary]


@pytest.fixture
def go(store_engine: Engine, cfg: PipelineConfig, clock: FakeClock, web: Web, tmp_path: Path) -> Go:
    """go(**options): one run with a new real PoliteClient; the clock moves on after it."""

    def _go(**options: Any) -> RunSummary:
        client = PoliteClient(http_config(), tmp_path / "cache", clock, resolve=public_resolve)
        try:
            summary = run_pipeline(
                lambda: SessionLocal(bind=store_engine),
                cfg,
                client,
                clock,
                user_id=USER_ID,
                **options,
            )
        finally:
            client.close()
        clock.advance(LONG_AGO)
        return summary

    return _go


# ---------------------------------------------------------------- helpers


def open_jobs(session: Session) -> list[Job]:
    session.expire_all()
    return list(session.scalars(select(Job).where(Job.status == "open").order_by(Job.id)))


def table_counts(session: Session) -> dict[str, int]:
    session.expire_all()
    return {
        model.__tablename__: int(session.scalar(select(func.count(model.id))) or 0)
        for model in (Company, Job, JobSource, PipelineRun)
    }


def line(summary: RunSummary, slug: str) -> dict[str, Any]:
    return next(item for item in summary.companies if item["slug"] == slug)


def job_of(session: Session, title: str, company_slug: str) -> Job:
    session.expire_all()
    found = session.scalar(
        select(Job)
        .join(Company, Company.id == Job.company_id)
        .where(Job.title == title, Company.slug == company_slug)
    )
    assert found is not None
    return found


# ---------------------------------------------------------------- the first run


def test_a_full_run_stores_every_source_kind_and_survives_failures(
    store_engine: Engine, go: Go, web: Web
) -> None:
    summary = go()

    # Run status: the denied portal needs a manual check (not a failure), the broken board is a
    # real failure, and the others went on.
    assert summary.status == "partial"
    assert line(summary, "linkworks")["status"] == "needs_check"
    assert line(summary, "linkworks")["error_kind"] == "denied_domain"
    assert line(summary, "failco")["status"] == "failed"
    assert line(summary, "failco")["error_kind"] == "http_5xx"
    assert {(e["slug"], e["kind"]) for e in summary.errors} == {("failco", "http_5xx")}
    assert summary.totals["companies"] == len(SEEDS)
    assert summary.totals["companies_failed"] == 1
    assert summary.totals["companies_needs_check"] == 1
    assert summary.totals["companies_ok"] == len(SEEDS) - 2
    assert line(summary, "zenith-retail")["detected"] == "greenhouse"

    # Jobs per source kind.
    by_kind = {kind: counts["new"] for kind, counts in summary.by_source.items()}
    assert by_kind["greenhouse"] == 4  # acme x2 (Sales Manager is skipped), bright, zenith embed
    assert by_kind["lever"] == 1
    assert by_kind["ashby"] == 1
    assert by_kind["careers_page"] == 1  # the posting "Research Scientist" is not a target role

    with SessionLocal(bind=store_engine) as session:
        jobs = open_jobs(session)
        kinds: dict[str, int] = defaultdict(int)
        for job in jobs:
            kinds[job.primary_source_kind] += 1
        assert dict(kinds) == {"greenhouse": 4, "lever": 1, "ashby": 1, "careers_page": 1}

        # No two open jobs share a canonical URL, and every job has one source here.
        canonical = [job.canonical_url for job in jobs]
        assert len(canonical) == len(set(canonical))
        assert all(len(job.sources) == 1 for job in jobs)

        # The embedded board was read as a greenhouse board and saved on the company.
        zenith = session.scalar(select(Company).where(Company.slug == "zenith-retail"))
        assert zenith is not None and zenith.check_status == "verified"
        # Failing and denied companies are marked, the row of the run exists and is finished.
        statuses = {
            row[0]: row[1] for row in session.execute(select(Company.slug, Company.check_status))
        }
        assert statuses["failco"] != "verified" and statuses["linkworks"] != "verified"
        row = session.get(PipelineRun, summary.run_id)
        assert row is not None and row.status == "partial" and row.finished_at is not None

    # Nothing was asked from the denied portal, and robots.txt came before the first page.
    assert not any("linkedin" in host for host in web.hosts())
    for host in ("boards-api.greenhouse.io", "api.lever.co", "umbrella.example"):
        first = next(url for _, url in web.seen if httpx.URL(url).host == host)
        assert first.endswith("/robots.txt")
    # The failing board was retried (max_retries 2) before giving up.
    assert web.count("boards/failco") == 3


def test_requests_to_one_domain_are_at_least_two_seconds_apart(go: Go, web: Web) -> None:
    go()
    gaps = web.gaps_by_domain()
    assert {"greenhouse.io", "lever.co", "ashbyhq.com"} <= set(gaps)
    assert gaps["greenhouse.io"], "greenhouse.io was asked more than once"
    for domain, values in gaps.items():
        assert min(values) >= 2.0, (domain, min(values))


# ---------------------------------------------------------------- later runs


def test_a_job_closes_after_the_third_run_and_reopens_when_it_comes_back(
    store_engine: Engine, go: Go, web: Web
) -> None:
    scientist = gh_job(1, "Data Scientist", "Pune, India", "acme")
    analyst = gh_job(2, "Data Analyst", "Bengaluru, India", "acme")

    go()  # run 1: both jobs seen
    web.board("acme", scientist)
    second = go()  # run 2: one complete read without it -> one miss
    with SessionLocal(bind=store_engine) as session:
        job = job_of(session, "Data Analyst", "acme-analytics")
        assert job.status == "open" and job.sources[0].missing_count == 1
    assert second.totals["closed"] == 0

    third = go()  # run 3: second miss -> closed
    assert third.totals["closed"] == 1
    with SessionLocal(bind=store_engine) as session:
        job = job_of(session, "Data Analyst", "acme-analytics")
        assert job.status == "closed" and job.closed_at is not None
        assert job_of(session, "Data Scientist", "acme-analytics").status == "open"

    web.board("acme", scientist, analyst)
    fourth = go()  # run 4: it is back
    assert fourth.totals["reopened"] == 1
    with SessionLocal(bind=store_engine) as session:
        job = job_of(session, "Data Analyst", "acme-analytics")
        assert job.status == "open" and job.closed_at is None
        assert job.sources[0].missing_count == 0
        assert len(open_jobs(session)) == 7


def test_a_failed_read_never_closes_a_job(store_engine: Engine, go: Go, web: Web) -> None:
    go()
    web.set(GH.format("acme"), httpx.Response(503))
    for _ in range(3):
        summary = go()
        assert summary.totals["closed"] == 0
    with SessionLocal(bind=store_engine) as session:
        assert job_of(session, "Data Analyst", "acme-analytics").status == "open"


def test_a_second_run_changes_nothing(store_engine: Engine, go: Go) -> None:
    go()
    with SessionLocal(bind=store_engine) as session:
        before = table_counts(session)
    second = go()
    assert second.totals["new"] == 0 and second.totals["unchanged"] == 7
    with SessionLocal(bind=store_engine) as session:
        after = table_counts(session)
    assert after == before | {"pipeline_runs": before["pipeline_runs"] + 1}


# ---------------------------------------------------------------- dry run


def test_a_dry_run_writes_nothing_but_the_run_row(store_engine: Engine, go: Go) -> None:
    summary = go(dry_run=True)
    assert summary.dry_run and summary.totals["new"] == 7
    with SessionLocal(bind=store_engine) as session:
        assert table_counts(session) == {
            "companies": 0,
            "jobs": 0,
            "job_sources": 0,
            "pipeline_runs": 1,
        }
        row = session.scalar(select(PipelineRun))
        assert row is not None and row.dry_run and row.finished_at is not None

    go()  # a real run after it stores the same seven jobs
    with SessionLocal(bind=store_engine) as session:
        assert len(open_jobs(session)) == 7
    with SessionLocal(bind=store_engine) as session:
        before = table_counts(session)
    go(dry_run=True)
    with SessionLocal(bind=store_engine) as session:
        assert table_counts(session) == before | {"pipeline_runs": before["pipeline_runs"] + 1}


# ---------------------------------------------------------------- the same opening twice


def test_the_same_opening_on_a_careers_page_and_a_board_is_one_job_with_two_sources(
    store_engine: Engine, go: Go, web: Web
) -> None:
    """Umbrella is first read from its careers page. Later the owner saves its Greenhouse board
    (as the PATCH route does) and the board lists the same opening: one job, two sources."""
    go(only=["umbrella"])
    with SessionLocal(bind=store_engine) as session:
        job = job_of(session, "Data Scientist", "umbrella")
        job_id = job.id
        assert [s.source_kind for s in job.sources] == ["careers_page"]
        company = session.scalar(select(Company).where(Company.slug == "umbrella"))
        assert company is not None
        company.ats, company.ats_token = "greenhouse", "umbrella"
        session.commit()

    web.board("umbrella", gh_job(31, "Data Scientist", "Ahmedabad, India", "umbrella"))
    summary = go(only=["umbrella"])
    assert summary.totals["merged"] == 1 and summary.totals["new"] == 0
    with SessionLocal(bind=store_engine) as session:
        jobs = [j for j in open_jobs(session) if j.title == "Data Scientist"]
        assert [j.id for j in jobs] == [job_id]
        assert sorted(s.source_kind for s in jobs[0].sources) == ["careers_page", "greenhouse"]
        canonical = [s.canonical_url for s in jobs[0].sources]
        assert len(canonical) == len(set(canonical))


# ---------------------------------------------------------------- a company moves to a board


def test_jobs_of_the_old_careers_page_close_after_the_company_moves_to_a_board(
    store_engine: Engine, go: Go, web: Web
) -> None:
    """B8: Umbrella is read from its careers page, then the owner saves its Greenhouse board,
    which lists only one of the two openings. A failed board read counts nothing; after two
    complete board reads the other opening is closed and the shared one stays open. The page
    source of the shared opening is not counted while the board lists it; when the board drops
    it, both of its sources close together."""
    web.html(
        UMBRELLA_PAGE,
        jsonld_page(
            posting("Data Scientist", "U-1", "Ahmedabad", "https://umbrella.example/jobs/u-1"),
            posting("Data Analyst", "U-3", "Ahmedabad", "https://umbrella.example/jobs/u-3"),
        ),
    )
    assert go(only=["umbrella"]).totals["new"] == 2
    with SessionLocal(bind=store_engine) as session:
        company = session.scalar(select(Company).where(Company.slug == "umbrella"))
        assert company is not None
        company.ats, company.ats_token = "greenhouse", "umbrella"
        session.commit()
    board = gh_job(31, "Data Scientist", "Ahmedabad, India", "umbrella")
    web.board("umbrella", board)

    first = go(only=["umbrella"])
    assert (first.totals["merged"], first.totals["closed"]) == (1, 0)
    web.set(GH.format("umbrella"), httpx.Response(503, text="down"))
    assert go(only=["umbrella"]).totals["closed"] == 0
    web.board("umbrella", board)
    assert go(only=["umbrella"]).totals["closed"] == 1

    with SessionLocal(bind=store_engine) as session:
        assert job_of(session, "Data Analyst", "umbrella").status == "closed"
        shared = job_of(session, "Data Scientist", "umbrella")
        assert shared.status == "open"
        states = {s.source_kind: (s.missing_count, s.closed_at is not None) for s in shared.sources}
        assert states == {"careers_page": (0, False), "greenhouse": (0, False)}

    web.board("umbrella")
    assert [go(only=["umbrella"]).totals["closed"] for _ in range(2)] == [0, 1]
    with SessionLocal(bind=store_engine) as session:
        shared = job_of(session, "Data Scientist", "umbrella")
        states = {s.source_kind: (s.missing_count, s.closed_at is not None) for s in shared.sources}
        assert shared.status == "closed"
        assert states == {"careers_page": (2, True), "greenhouse": (2, True)}


def test_an_owner_token_for_an_empty_board_closes_the_old_page_jobs_and_a_wrong_one_does_not(
    store_engine: Engine, go: Go, web: Web
) -> None:
    """B8 scenario B, end to end: a wrong token (404, board_not_found) closes nothing; the
    right token names a board that is complete but empty, which is a real answer, so the
    careers-page jobs close after two complete reads of it. A failed read in between counts
    nothing."""

    def set_token(token: str) -> None:
        with SessionLocal(bind=store_engine) as session:
            company = session.scalar(select(Company).where(Company.slug == "umbrella"))
            assert company is not None
            company.ats, company.ats_token = "greenhouse", token
            session.commit()

    def page_job_states() -> list[tuple[str, int, bool]]:
        with SessionLocal(bind=store_engine) as session:
            return [
                (job.status, source.missing_count, source.closed_at is not None)
                for job in session.scalars(select(Job).order_by(Job.id))
                for source in job.sources
            ]

    first = go(only=["umbrella"])
    assert first.totals["new"] >= 1
    stored = len(page_job_states())
    set_token("umbrela")  # a typo: the board does not exist
    for _ in range(2):
        wrong = go(only=["umbrella"])
        assert line(wrong, "umbrella")["error_kind"] == "board_not_found"
        assert wrong.totals["closed"] == 0
    assert page_job_states() == [("open", 0, False)] * stored

    set_token("umbrella")
    web.json(GH.format("umbrella"), {"jobs": []})
    assert go(only=["umbrella"]).totals["closed"] == 0
    web.set(GH.format("umbrella"), httpx.Response(503, text="down"))
    assert go(only=["umbrella"]).totals["closed"] == 0
    assert page_job_states() == [("open", 1, False)] * stored
    web.json(GH.format("umbrella"), {"jobs": []})
    assert go(only=["umbrella"]).totals["closed"] == stored
    assert page_job_states() == [("closed", 2, True)] * stored


# ---------------------------------------------------------------- big boards (ADR-012 point 8)


def test_a_board_over_the_page_limit_is_read_through_the_short_list(
    store_engine: Engine, go: Go, web: Web
) -> None:
    """The real run: a Greenhouse board with text was over 5 MB. The short list is small, the
    full jobs come one by one, each at least 2 seconds apart, and a job whose call fails is
    skipped without closing anything."""
    others = [gh_job(100 + i, "Account Executive", "Pune, India", "acme") for i in range(400)]
    targets = [gh_job(1, "Data Scientist", "Pune, India", "acme"),
               gh_job(2, "Data Analyst", "Bengaluru, India", "acme")]  # fmt: skip
    for job in others:
        job["content"] = "&lt;p&gt;" + "Made-up sales text. " * 800 + "&lt;/p&gt;"
    web.board("acme", *targets, *others)
    summary = go(only=["acme-analytics"])
    assert line(summary, "acme-analytics")["status"] == "ok"
    assert summary.totals["fetched"] == 402 and summary.totals["new"] == 2
    assert min(web.gaps_by_domain()["greenhouse.io"]) >= 2.0

    web.set(GH_ONE.format("acme", 2), httpx.Response(503, text="down"))
    web.board("acme", targets[0], *others)  # job 2 is gone, job 1's call works
    web.set(GH_ONE.format("acme", 1), httpx.Response(503, text="down"))
    failed = go(only=["acme-analytics"])
    assert line(failed, "acme-analytics")["status"] == "failed"
    assert failed.totals["closed"] == 0
    with SessionLocal(bind=store_engine) as session:
        assert job_of(session, "Data Analyst", "acme-analytics").sources[0].missing_count == 0


# ---------------------------------------------------------------- a re-pasted old-board job (B8-g)

LEVER_ONE = "https://api.lever.co/v0/postings/{}/{}?mode=json"


def paste(
    store_engine: Engine, cfg: PipelineConfig, clock: FakeClock, tmp_path: Path, url: str
) -> int:
    """POST /api/jobs/manual for one link, as the API does it: read the link with the real
    adapters and a real PoliteClient, then api.jobs._store. Returns the job id."""
    sources = build_sources(cfg.sources, lambda text: role_family(text, cfg.roles) is not None)
    adapters = {kind: sources[kind] for kind in ("greenhouse", "lever", "ashby")}
    client = PoliteClient(http_config(), tmp_path / "cache", clock, resolve=public_resolve)
    try:
        raw = raw_job_from_url(url, client, cfg.sources, adapters)
    finally:
        client.close()
    with SessionLocal(bind=store_engine) as session:
        job_id, _merged = _store(session, USER_ID, raw, cfg.sources, cfg.roles, cfg.locations)
    return job_id


def set_board(store_engine: Engine, slug: str, ats: str, token: str) -> None:
    """What PATCH /api/companies does when the owner saves another board."""
    with SessionLocal(bind=store_engine) as session:
        company = session.scalar(select(Company).where(Company.slug == slug))
        assert company is not None
        company.ats, company.ats_token = ats, token
        session.commit()


def source_state(store_engine: Engine, kind: str, external_id: str) -> tuple[str, int, bool, Any]:
    """(job status, missing_count, source closed, meta read_for) of one source."""
    with SessionLocal(bind=store_engine) as session:
        source = session.scalar(
            select(JobSource).where(
                JobSource.source_kind == kind, JobSource.external_id == external_id
            )
        )
        assert source is not None
        return (
            source.job.status,
            source.missing_count,
            source.closed_at is not None,
            source.meta.get("read_for"),
        )


@pytest.mark.parametrize("when", ["before_close", "after_close"])
def test_a_repasted_live_job_of_the_old_board_stays_open_after_a_board_switch(
    store_engine: Engine,
    go: Go,
    web: Web,
    cfg: PipelineConfig,
    clock: FakeClock,
    tmp_path: Path,
    when: str,
) -> None:
    """QC4 B8-g (variants4 v1): Acme moves from Greenhouse to Lever while the old board still
    lists one live job; the owner pastes that link. ADR-013 point 3: a job added by hand is
    never closed by a run, so the paste drops the run's read_for mark and the job stays open
    over 5 Lever reads, in both orders. The old board job nobody pasted still closes after 2."""
    named = {"company_name": "Acme Analytics"}  # the real Greenhouse API carries the name
    web.board(
        "acme",
        gh_job(1, "Data Scientist", "Pune, India", "acme") | named,
        gh_job(4, "Data Engineer", "Pune, India", "acme") | named,
    )
    go(only=["acme-analytics"])
    set_board(store_engine, "acme-analytics", "lever", "acmelv")
    lever = lever_job("lv-1", "Data Analyst", "Bangalore")
    web.json(LEVER.format("acmelv"), [lever | {"hostedUrl": "https://jobs.lever.co/acmelv/lv-1"}])
    closed = [go(only=["acme-analytics"]).totals["closed"]]
    if when == "after_close":
        closed.append(go(only=["acme-analytics"]).totals["closed"])
        assert closed == [0, 2]
        assert source_state(store_engine, "greenhouse", "1")[0] == "closed"

    paste(store_engine, cfg, clock, tmp_path, "https://boards.greenhouse.io/acme/jobs/1")
    assert source_state(store_engine, "greenhouse", "1")[:3] == ("open", 0, False)
    closed += [go(only=["acme-analytics"]).totals["closed"] for _ in range(5)]

    assert source_state(store_engine, "greenhouse", "1") == ("open", 0, False, None)
    assert source_state(store_engine, "greenhouse", "4")[:3] == ("closed", 2, True)
    assert sum(closed) == (2 if when == "after_close" else 1)  # only the jobs nobody pasted


def test_a_repasted_closed_job_of_an_old_lever_board_is_reopened_and_stays_open(
    store_engine: Engine,
    go: Go,
    web: Web,
    cfg: PipelineConfig,
    clock: FakeClock,
    tmp_path: Path,
) -> None:
    """QC4 B8-g (variants4 v13): Globex moves from Lever to Greenhouse; its old Lever job closes
    after 2 board reads; the job is still live and the owner pastes it. Lever has no company
    name, so the paste carries a guessed one; it is still the same posting, so the paste
    reopens that job (never a silent 201 with the job closed) and runs never close it."""
    web.json(LEVER_ONE.format("globex", "g-1"), lever_job("g-1", "Data Analyst", "Bangalore"))
    go(only=["globex-labs"])
    set_board(store_engine, "globex-labs", "greenhouse", "globexgh")
    web.board("globexgh", gh_job(51, "Data Engineer", "Pune, India", "globexgh"))
    assert [go(only=["globex-labs"]).totals["closed"] for _ in range(2)] == [0, 1]
    assert source_state(store_engine, "lever", "g-1")[0] == "closed"
    with SessionLocal(bind=store_engine) as session:
        old_id = job_of(session, "Data Analyst", "globex-labs").id

    job_id = paste(store_engine, cfg, clock, tmp_path, "https://jobs.lever.co/globex/g-1")
    assert job_id == old_id
    assert source_state(store_engine, "lever", "g-1")[:3] == ("open", 0, False)
    assert [go(only=["globex-labs"]).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert source_state(store_engine, "lever", "g-1") == ("open", 0, False, None)
