"""pipeline/run.py: one run end to end (ARCHITECTURE 12.9 "Pipeline").

The real adapters and careers page reader read made-up feeds through FakeGetter (no network).
A few tests swap in fake sources to make a source crash or take long. Every company, person and
posting here is made up.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from jobhunter.db.models import Company, Job, JobSource, PipelineRun
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline import run as run_module
from jobhunter.pipeline.companies import company_spec
from jobhunter.pipeline.config import (
    CompaniesFile,
    LocationsConfig,
    PipelineConfig,
    RolesConfig,
    SourcesConfig,
)
from jobhunter.pipeline.run import (
    NEEDS_CHECK_KINDS,
    RunConfigError,
    RunInProgress,
    RunSummary,
    RunWorker,
    abandon_stale_runs,
    execute_run,
    execute_with_client,
    last_run_started,
    launch_run,
    line_status,
    load_run_config,
    run_pipeline,
    start_run,
)
from jobhunter.sources.base import (
    ERROR_KINDS,
    MANUAL_CHECK_KINDS,
    CompanySpec,
    DetectedBoard,
    FetchError,
    FetchResult,
    HttpGetter,
    SourceKind,
    SourceResult,
)
from jobhunter.sources.careers_page import careers_source_key
from jobhunter.sources.manual import raw_job_from_text
from tests.pipeline.conftest import CONFIG, USER_ID, Ingest, add_company, make_raw
from tests.sources.conftest import FakeClock

T0 = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)
SECRET_TEXT = "Zebra-quartz made-up role text"  # must never reach a log line or the CLI output

GH = "https://boards-api.greenhouse.io/v1/boards/{}/jobs"  # the short list (ADR-012 point 8)
GH_ONE = "https://boards-api.greenhouse.io/v1/boards/{}/jobs/{}?content=true"  # one job in full
LEVER = "https://api.lever.co/v0/postings/{}?mode=json&skip={}&limit={}"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=false"

ACME = {
    "name": "Acme Analytics",
    "slug": "acme-analytics",
    "ats": "greenhouse",
    "ats_token": "acme",
}
GLOBEX = {"name": "Globex Labs", "slug": "globex-labs", "ats": "lever", "ats_token": "globex"}
INITECH = {"name": "Initech Data", "slug": "initech-data", "ats": "ashby", "ats_token": "initech"}
UMBRELLA = {
    "name": "Umbrella Insights",
    "slug": "umbrella-insights",
    "careers_url": "https://umbrella.example/careers",
}
ZENITH = {
    "name": "Zenith Retail",
    "slug": "zenith-retail",
    "careers_url": "https://zenith.example/careers",
}


# ---------------------------------------------------------------- helpers (also used by API tests)


def _yaml(name: str) -> Any:
    return yaml.safe_load((CONFIG / f"{name}.yaml").read_text(encoding="utf-8"))


def make_cfg(companies: list[dict[str, Any]], **sections: dict[str, Any]) -> PipelineConfig:
    """The real sources, roles and locations config, made-up companies, section overrides."""
    sources = _yaml("sources")
    for section, values in sections.items():
        sources[section].update(values)
    return PipelineConfig(
        sources=SourcesConfig.model_validate(sources),
        roles=RolesConfig.model_validate(_yaml("roles")),
        locations=LocationsConfig.model_validate(_yaml("locations")),
        companies=CompaniesFile.model_validate({"companies": companies}),
    )


def write_config_dir(folder: Path, companies: list[dict[str, Any]] | None) -> Path:
    """config/ with the real sources, roles and locations files and made-up companies.
    companies=None leaves companies.yaml out."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("sources", "roles", "locations", "llm"):
        (folder / f"{name}.yaml").write_text(
            (CONFIG / f"{name}.yaml").read_text(encoding="utf-8"), encoding="utf-8"
        )
    if companies is not None:
        text = yaml.safe_dump({"companies": companies}, sort_keys=False)
        (folder / "companies.yaml").write_text(text, encoding="utf-8")
    return folder


class FakeGetter:
    """URL -> FetchResult or FetchError. An unknown URL raises http_404. Records every URL."""

    def __init__(self) -> None:
        self.routes: dict[str, FetchResult | FetchError] = {}
        self.calls: list[str] = []
        self.closed = False
        self.on_get: Callable[[str], None] | None = None

    def json(self, url: str, data: Any) -> None:
        """Answer url with data. A Greenhouse short list also serves each of its jobs in full at
        its own URL, as the real API does (the list itself goes out without the text)."""
        token = _gh_token(url)
        if token is not None and isinstance(data, dict) and isinstance(data.get("jobs"), list):
            for job in data["jobs"]:
                self._answer(GH_ONE.format(token, job["id"]), job)
            data = {**data, "jobs": [_short(job) for job in data["jobs"]]}
        self._answer(url, data)

    def _answer(self, url: str, data: Any) -> None:
        body = json.dumps(data).encode()
        self.routes[url] = FetchResult(
            url=url, status=200, content_type="application/json", body=body
        )

    def html(self, url: str, text: str) -> None:
        self.routes[url] = FetchResult(
            url=url, status=200, content_type="text/html; charset=utf-8", body=text.encode()
        )

    def fail(self, url: str, kind: Any) -> None:
        self.routes[url] = FetchError(kind)

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        self.calls.append(url)
        if self.on_get is not None:
            self.on_get(url)
        answer = self.routes.get(url)
        if answer is None:
            raise FetchError("http_404")
        if isinstance(answer, FetchError):
            raise answer
        return answer

    def close(self) -> None:
        self.closed = True


def _gh_token(url: str) -> str | None:
    prefix, suffix = GH.split("{}")
    if url.startswith(prefix) and url.endswith(suffix):
        return url[len(prefix) : -len(suffix)]
    return None


def _short(job: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in job.items() if key not in ("content", "departments")}


def gh_job(job_id: int, title: str, location: str = "Pune, India", token: str = "acme") -> dict:
    return {
        "id": job_id,
        "title": title,
        "location": {"name": location},
        "absolute_url": f"https://boards.greenhouse.io/{token}/jobs/{job_id}",
        "content": f"&lt;p&gt;{SECRET_TEXT} {job_id}.&lt;/p&gt;",
    }


def gh_board(getter: FakeGetter, token: str, *jobs: dict[str, Any]) -> None:
    getter.json(GH.format(token), {"jobs": list(jobs)})


def lever_job(job_id: str, title: str, location: str = "Bangalore") -> dict:
    return {
        "id": job_id,
        "text": title,
        "hostedUrl": f"https://jobs.lever.co/globex/{job_id}",
        "categories": {"location": location},
        "descriptionPlain": f"{SECRET_TEXT} {job_id}.",
    }


def ashby_job(job_id: str, title: str, location: str = "Hyderabad") -> dict:
    return {
        "id": job_id,
        "title": title,
        "location": location,
        "isListed": True,
        "jobUrl": f"https://jobs.ashbyhq.com/initech/{job_id}",
        "descriptionPlain": f"{SECRET_TEXT} {job_id}.",
    }


def posting(title: str, ident: str, path: str, valid: str = "2099-01-01") -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": title,
        "identifier": {"@type": "PropertyValue", "value": ident},
        "description": f"<p>{SECRET_TEXT} {ident}.</p>",
        "validThrough": valid,
        "hiringOrganization": {"@type": "Organization", "name": "Umbrella Insights"},
        "jobLocation": {"@type": "Place", "address": {"addressLocality": "Ahmedabad"}},
        "url": path,
    }


def jsonld_page(*postings: dict[str, Any]) -> str:
    scripts = "".join(
        f'<script type="application/ld+json">{json.dumps(item)}</script>' for item in postings
    )
    return f"<!doctype html><html><head><title>Careers</title>{scripts}</head><body></body></html>"


def factory(engine: Engine) -> Callable[[], Session]:
    def make() -> Session:
        return SessionLocal(bind=engine)

    return make


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(T0)


@pytest.fixture
def getter() -> FakeGetter:
    return FakeGetter()


Run = Callable[..., RunSummary]


@pytest.fixture
def run(store_engine: Engine, getter: FakeGetter, clock: FakeClock) -> Run:
    """run(cfg, dry_run=False, only=None): one CLI-style run; the clock moves 1 hour after it."""

    def _run(cfg: PipelineConfig, **options: Any) -> RunSummary:
        summary = run_pipeline(
            factory(store_engine), cfg, getter, clock, user_id=USER_ID, **options
        )
        clock.advance(3600)
        return summary

    return _run


def count(session: Session, model: type[Any], *where: Any) -> int:
    session.expire_all()
    return int(session.scalar(select(func.count(model.id)).where(*where)) or 0)


def job_of(session: Session, ref: str) -> Job:
    """The job with a source of this source id, else the one job with this title.

    Careers-page jobs are found by title: the page reader makes their ids, and tests must not
    depend on its id format.
    """
    session.expire_all()
    source = session.scalar(select(JobSource).where(JobSource.external_id == ref))
    if source is not None:
        return source.job
    (job,) = session.scalars(select(Job).where(Job.title == ref)).all()
    return job


def run_row(session: Session, run_id: int) -> PipelineRun:
    session.expire_all()
    row = session.get(PipelineRun, run_id)
    assert row is not None
    return row


def line(summary: RunSummary, slug: str) -> dict[str, Any]:
    return next(item for item in summary.companies if item["slug"] == slug)


# ---------------------------------------------------------------- the main flow


def test_a_run_stores_kept_jobs_and_finishes_the_row(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    gh_board(
        getter,
        "acme",
        gh_job(1, "Data Scientist"),
        gh_job(2, "Sales Manager"),
        gh_job(3, "ML Engineer", "London, United Kingdom"),
    )
    summary = run(make_cfg([ACME]))
    assert summary.status == "ok"
    totals = summary.totals
    assert (totals["fetched"], totals["kept"], totals["new"]) == (3, 1, 1)
    assert (totals["skipped_role"], totals["skipped_location"]) == (1, 1)
    assert summary.by_source["greenhouse"]["new"] == 1
    assert line(summary, "acme-analytics") == {
        "slug": "acme-analytics",
        "kind": "greenhouse",
        "status": "ok",
        "fetched": 3,
        "kept": 1,
        "new": 1,
        "closed": 0,
        "error_kind": None,
        "detected": None,
        "link": None,
    }
    row = run_row(store_db, summary.run_id)
    assert row.status == "ok" and row.trigger == "cli" and row.finished_at is not None
    assert row.duration_ms is not None and row.totals == summary.totals
    assert row.companies == summary.companies and row.errors == []
    company = store_db.scalar(select(Company))
    assert company is not None and company.check_status == "verified"
    assert company.last_checked_at is not None and company.origin == "seed"
    job = job_of(store_db, "1")
    assert job.company_id == company.id and job.role_family == "data_scientist"


def test_one_failing_company_does_not_stop_the_others(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    getter.fail(GH.format("acme"), "http_5xx")
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    summary = run(make_cfg([ACME, GLOBEX]))
    assert summary.status == "partial"
    assert line(summary, "acme-analytics")["status"] == "failed"
    assert line(summary, "acme-analytics")["error_kind"] == "http_5xx"
    assert line(summary, "globex-labs")["new"] == 1
    assert summary.errors == [{"slug": "acme-analytics", "kind": "http_5xx"}]
    assert summary.totals["companies_ok"] == 1 and summary.totals["companies_failed"] == 1
    statuses = dict(store_db.execute(select(Company.slug, Company.check_status)).tuples().all())
    assert statuses == {"acme-analytics": "failed", "globex-labs": "verified"}


def test_a_source_that_raises_or_a_store_crash_is_one_internal_line(
    run: Run, getter: FakeGetter, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    getter.json(ASHBY.format("initech"), {"jobs": [ashby_job("i-1", "Data Engineer")]})
    real_build = run_module.build_sources

    class Exploding:
        kind: SourceKind = "greenhouse"

        def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
            raise RuntimeError(SECRET_TEXT)

    def build(cfg: SourcesConfig, matches: Callable[[str], bool]) -> dict[SourceKind, Any]:
        sources = real_build(cfg, matches)
        sources["greenhouse"] = Exploding()
        return sources

    real_upsert = run_module.upsert_job

    def upsert(*args: Any, **kwargs: Any) -> Any:
        if args[2].source_kind == "lever":
            raise ValueError("bug")
        return real_upsert(*args, **kwargs)

    monkeypatch.setattr(run_module, "build_sources", build)
    monkeypatch.setattr(run_module, "upsert_job", upsert)
    summary = run(make_cfg([ACME, GLOBEX, INITECH]))
    assert [item["status"] for item in summary.companies] == ["failed", "failed", "ok"]
    assert line(summary, "acme-analytics")["error_kind"] == "internal"
    assert line(summary, "globex-labs")["error_kind"] == "internal"
    assert summary.status == "partial" and summary.totals["new"] == 1


def test_no_company_succeeding_fails_the_run(run: Run, getter: FakeGetter) -> None:
    getter.fail(GH.format("acme"), "timeout")
    summary = run(make_cfg([ACME]))
    assert summary.status == "failed"


def test_a_company_without_source_is_skipped(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    store_db.add(Company(user_id=USER_ID, name="Initrode", slug="initrode", origin="owner"))
    store_db.commit()
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    summary = run(make_cfg([ACME]))
    assert line(summary, "initrode") == {
        "slug": "initrode",
        "kind": None,
        "status": "skipped",
        "fetched": 0,
        "kept": 0,
        "new": 0,
        "closed": 0,
        "error_kind": "no_source",
        "detected": None,
        "link": None,
    }
    assert summary.status == "ok" and summary.totals["companies"] == 2


def test_paused_companies_are_left_out_and_only_limits_the_run(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    run(make_cfg([ACME, GLOBEX]), only=["globex-labs"])
    assert getter.calls == [LEVER.format("globex", 0, 100)]
    store_db.execute(Company.__table__.update().values(watch="paused"))
    store_db.commit()
    getter.calls.clear()
    assert run(make_cfg([ACME, GLOBEX])).totals["companies"] == 0
    assert getter.calls == []
    summary = run(make_cfg([ACME, GLOBEX]), only=["acme-analytics"])  # an explicit check
    assert [item["slug"] for item in summary.companies] == ["acme-analytics"]


# ---------------------------------------------------------------- closing


def test_a_job_closes_after_two_complete_reads_and_reopens(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([ACME])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Data Analyst"))
    assert run(cfg).totals["new"] == 2
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    assert run(cfg).totals["closed"] == 0
    assert job_of(store_db, "2").status == "open"
    assert run(cfg).totals["closed"] == 1
    gone = job_of(store_db, "2")
    assert gone.status == "closed" and gone.closed_at is not None
    assert job_of(store_db, "1").status == "open"
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Data Analyst"))
    back = run(cfg)
    assert back.totals["reopened"] == 1 and back.totals["unchanged"] == 1
    assert job_of(store_db, "2").status == "open"


def test_an_incomplete_or_failed_read_never_closes(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([ACME, GLOBEX], lists={"lever_page_size": 1, "max_list_pages": 1})
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 1), [lever_job("g-1", "Data Analyst")])
    run(cfg)
    getter.fail(GH.format("acme"), "http_5xx")
    getter.json(LEVER.format("globex", 0, 1), [lever_job("g-2", "Data Engineer")])  # still full
    for _ in range(3):
        summary = run(cfg)
        assert summary.totals["closed"] == 0
    assert job_of(store_db, "1").status == "open"
    assert job_of(store_db, "g-1").status == "open"
    assert count(store_db, JobSource, JobSource.missing_count > 0) == 0


def test_an_empty_careers_page_does_not_close_three_open_jobs(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    titles = ("Data Scientist", "Data Analyst", "Data Engineer")
    live = [posting(t, f"U-{i}", f"/careers/{i}") for i, t in enumerate(titles)]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*live))
    assert run(cfg).totals["new"] == 3
    expired = [dict(item, validThrough="2020-01-01") for item in live]  # read, but 0 jobs
    getter.html(UMBRELLA["careers_url"], jsonld_page(*expired))
    for _ in range(3):
        summary = run(cfg)
        assert summary.totals["closed"] == 0 and summary.totals["skipped_expired"] == 3
    assert count(store_db, Job, Job.status == "open") == 3


def test_a_careers_page_closes_a_single_missing_job(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    both = [posting("Data Scientist", "U-1", "/c/1"), posting("Data Analyst", "U-2", "/c/2")]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*both))
    run(cfg)
    getter.html(UMBRELLA["careers_url"], jsonld_page(both[0]))
    closed = [run(cfg).totals["closed"] for _ in range(2)]
    assert closed == [0, 1]
    assert job_of(store_db, "Data Analyst").status == "closed"


def test_a_careers_page_with_only_expired_postings_left_closes_its_last_job(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """A complete page read with 0 jobs counts misses on the page's own key (host and slug)."""
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    expired = posting("Data Analyst", "U-9", "/c/9", valid="2020-01-01")
    getter.html(UMBRELLA["careers_url"], jsonld_page(expired))
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, "Data Scientist").status == "closed"


# ---------------------------------------------------------------- a company changes its source


def embed_page(token: str) -> str:
    """A careers page that only embeds a Greenhouse board."""
    src = f"https://boards.greenhouse.io/embed/job_board/js?for={token}"
    return f'<!doctype html><html><body><script src="{src}"></script></body></html>'


def sources_of(session: Session, external_id: str) -> dict[str, tuple[int, bool]]:
    """kind -> (missing_count, closed) for every source of the job job_of finds."""
    return {
        source.source_kind: (source.missing_count, source.closed_at is not None)
        for source in job_of(session, external_id).sources
    }


def switch_source(session: Session, slug: str, **fields: Any) -> int:
    """Change a company's source fields as PATCH /api/companies does. Returns its id."""
    session.expire_all()
    company = session.scalar(select(Company).where(Company.slug == slug))
    assert company is not None
    for name, value in fields.items():
        setattr(company, name, value)
    session.commit()
    return company.id


def test_a_board_found_on_the_careers_page_closes_the_old_page_sources(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """B8: run 1 reads the page; then the page embeds a board that lists only one of its two
    jobs. The page source of the job the board dropped gets a miss per complete board read and
    closes after two. The page source of the job the board still lists is never counted while
    the board lists it (its job was seen in that read): it closes with the board source."""
    cfg = make_cfg([UMBRELLA])
    page = [posting("Data Scientist", "U-1", "/c/1"), posting("Data Analyst", "U-2", "/c/2")]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))
    assert run(cfg).totals["new"] == 2
    getter.html(UMBRELLA["careers_url"], embed_page("umbrella"))
    gh_board(getter, "umbrella", gh_job(31, "Data Scientist", "Ahmedabad, India", "umbrella"))
    second = run(cfg)
    assert (second.totals["merged"], second.totals["closed"]) == (1, 0)
    assert line(second, "umbrella-insights")["kind"] == "greenhouse"
    assert sources_of(store_db, "Data Analyst") == {"careers_page": (1, False)}
    assert run(cfg).totals["closed"] == 1  # the board is read directly now
    assert job_of(store_db, "Data Analyst").status == "closed"
    both = job_of(store_db, "31")
    assert both.status == "open" and both.id == job_of(store_db, "Data Scientist").id
    assert sources_of(store_db, "31") == {"careers_page": (0, False), "greenhouse": (0, False)}
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 0]
    assert job_of(store_db, "31").status == "open"
    gh_board(getter, "umbrella")  # the board drops the job: both of its sources count now
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert sources_of(store_db, "31") == {"careers_page": (2, True), "greenhouse": (2, True)}
    assert job_of(store_db, "31").status == "closed"


def test_an_owner_switch_to_another_board_closes_the_old_board_sources(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """B8 and IN-3: the owner moves Globex from Lever to Greenhouse."""
    cfg = make_cfg([GLOBEX])
    getter.json(
        LEVER.format("globex", 0, 100),
        [lever_job("g-1", "Data Analyst"), lever_job("g-2", "Data Engineer")],
    )
    run(cfg)
    switch_source(store_db, "globex-labs", ats="greenhouse", ats_token="globexgh")
    gh_board(getter, "globexgh", gh_job(5, "Machine Learning Engineer", "Bangalore", "globexgh"))
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 2]
    assert job_of(store_db, "g-1").status == "closed"
    assert job_of(store_db, "g-2").status == "closed"
    assert job_of(store_db, "5").status == "open"


@pytest.mark.parametrize("answer", ["failed", "incomplete", "wrong_token"])
def test_a_failed_or_incomplete_read_of_the_new_source_closes_nothing(
    run: Run, getter: FakeGetter, store_db: Session, answer: str
) -> None:
    """A wrong token gives board_not_found (the board does not exist), not an empty feed."""
    cfg = make_cfg([UMBRELLA], lists={"lever_page_size": 1, "max_list_pages": 1})
    page = [posting("Data Scientist", "U-1", "/c/1"), posting("Data Analyst", "U-2", "/c/2")]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="lever", ats_token="umbrella")
    feed = LEVER.format("umbrella", 0, 1)
    if answer == "failed":
        getter.fail(feed, "http_5xx")
    elif answer == "incomplete":
        getter.json(feed, [lever_job("l-1", "Data Engineer")])  # a full page: more may follow
    for _ in range(3):  # wrong_token: no route, so the feed answers 404
        summary = run(cfg)
        assert summary.totals["closed"] == 0
    errors = {"failed": "http_5xx", "incomplete": None, "wrong_token": "board_not_found"}
    assert line(summary, "umbrella-insights")["error_kind"] == errors[answer]
    assert count(store_db, Job, Job.status == "open") == (3 if answer == "incomplete" else 2)
    assert sources_of(store_db, "Data Scientist") == {"careers_page": (0, False)}
    assert sources_of(store_db, "Data Analyst") == {"careers_page": (0, False)}


def empty_feed(getter: FakeGetter, kind: str, token: str) -> None:
    """A complete read of a hiring-system feed that lists no job at all."""
    if kind == "greenhouse":
        gh_board(getter, token)
    elif kind == "lever":
        getter.json(LEVER.format(token, 0, 100), [])
    else:
        getter.json(ASHBY.format(token), {"jobs": []})


@pytest.mark.parametrize("kind", ["greenhouse", "lever", "ashby"])
def test_an_owner_token_for_an_empty_board_closes_the_old_page_jobs_after_two_reads(
    run: Run, getter: FakeGetter, store_db: Session, kind: str
) -> None:
    """B8 scenario B: the new hiring-system board is complete but empty. That is a real answer
    (ADR-013 point 3), so the careers-page jobs close after two reads of it. The "3 or more
    open jobs" guard is for an empty careers page only, not for an empty board."""
    cfg = make_cfg([UMBRELLA])
    titles = ("Data Scientist", "Data Analyst", "Data Engineer")
    page = [posting(title, f"U-{i}", f"/c/{i}") for i, title in enumerate(titles)]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats=kind, ats_token="umb")
    empty_feed(getter, kind, "umb")
    summaries = [run(cfg) for _ in range(3)]
    assert [s.totals["closed"] for s in summaries] == [0, 3, 0]
    assert line(summaries[0], "umbrella-insights")["kind"] == kind
    assert all(sources_of(store_db, title) == {"careers_page": (2, True)} for title in titles)
    assert count(store_db, Job, Job.status == "open") == 0


def test_an_empty_board_found_on_the_careers_page_closes_the_old_page_jobs(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """The page later only embeds a Greenhouse board, which is complete and empty."""
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    getter.html(UMBRELLA["careers_url"], embed_page("umbrella"))
    gh_board(getter, "umbrella")
    second = run(cfg)
    assert line(second, "umbrella-insights")["kind"] == "greenhouse"
    assert sources_of(store_db, "Data Scientist") == {"careers_page": (1, False)}
    assert run(cfg).totals["closed"] == 1  # the board is read directly now
    assert job_of(store_db, "Data Scientist").status == "closed"


def test_the_old_page_job_closes_with_the_board_job_when_the_board_empties(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Round 2 variant: the board's own job closed on empty reads while the old page job
    stayed open. Both now close on the same two reads."""
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    gh_board(getter, "umb", gh_job(5, "Data Engineer", "Ahmedabad, India", "umb"))
    assert run(cfg).totals["closed"] == 0
    assert sources_of(store_db, "Data Scientist") == {"careers_page": (1, False)}
    gh_board(getter, "umb")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [1, 1]
    assert job_of(store_db, "Data Scientist").status == "closed"
    assert job_of(store_db, "5").status == "closed"


def test_failed_reads_between_empty_board_reads_neither_count_nor_reset(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    gh_board(getter, "umb")
    assert run(cfg).totals["closed"] == 0
    getter.fail(GH.format("umb"), "http_5xx")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 0]
    assert sources_of(store_db, "Data Scientist") == {"careers_page": (1, False)}
    gh_board(getter, "umb")
    assert run(cfg).totals["closed"] == 1


def test_an_empty_board_after_a_move_between_boards_closes_the_old_board_jobs(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """IN-3 with an empty new board: Globex moves from Lever to an empty Greenhouse board."""
    cfg = make_cfg([GLOBEX])
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    run(cfg)
    switch_source(store_db, "globex-labs", ats="greenhouse", ats_token="GlobexGH")
    gh_board(getter, "GlobexGH")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert sources_of(store_db, "g-1") == {"lever": (2, True)}


def test_a_job_on_the_old_page_and_the_new_board_stays_open(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """While the board lists the job, nothing of it closes (B8: its job is seen in the read);
    when the board drops it, the old page source and the board source close together."""
    cfg = make_cfg([UMBRELLA])
    getter.html(
        UMBRELLA["careers_url"],
        jsonld_page(posting("Data Scientist", "U-1", "/careers/data-scientist")),
    )
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="UMB")
    gh_board(getter, "UMB", gh_job(4, "Data Scientist", "Ahmedabad, India", "UMB"))
    assert [run(cfg).totals["closed"] for _ in range(4)] == [0, 0, 0, 0]
    assert sources_of(store_db, "Data Scientist") == {
        "careers_page": (0, False),
        "greenhouse": (0, False),
    }
    assert job_of(store_db, "4").status == "open"
    gh_board(getter, "UMB")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert sources_of(store_db, "Data Scientist") == {
        "careers_page": (2, True),
        "greenhouse": (2, True),
    }


def test_a_board_whose_jobs_intake_skips_still_closes_the_old_page_jobs(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    gh_board(getter, "umb", gh_job(9, "Sales Manager", "Ahmedabad, India", "umb"))
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert count(store_db, Job) == 1


def test_an_empty_careers_page_never_counts_the_old_board_sources(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """The owner moves Acme from Greenhouse to its careers page. A page read with 0 jobs is
    never proof (ADR-013 point 3); a page read that gives jobs counts the old board."""
    cfg = make_cfg([ACME])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    run(cfg)
    page = "https://acme.example/careers"
    switch_source(store_db, "acme-analytics", ats=None, ats_token=None, careers_url=page)
    expired = posting("Data Analyst", "A-9", "/c/9", valid="2020-01-01")
    getter.html(page, jsonld_page(expired))  # complete, 0 jobs
    for _ in range(3):
        summary = run(cfg)
        assert summary.totals["closed"] == 0 and summary.totals["skipped_expired"] == 1
    assert sources_of(store_db, "1") == {"greenhouse": (0, False)}
    getter.html(page, jsonld_page(posting("Data Engineer", "A-2", "/c/2")))
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, "1").status == "closed"
    assert job_of(store_db, "Data Engineer").status == "open"


def test_the_careers_page_key_of_stored_jobs_is_the_current_key(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Jobs read from the page carry careers_source_key, so repeated page reads never count
    them as an old source, whatever id format the page reader uses."""
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    for _ in range(4):
        assert run(cfg).totals["closed"] == 0
    store_db.expire_all()
    company = store_db.scalar(select(Company).where(Company.slug == UMBRELLA["slug"]))
    assert company is not None
    keys = set(store_db.scalars(select(JobSource.source_key)))
    assert keys == {careers_source_key(company_spec(company))}
    assert count(store_db, JobSource, JobSource.missing_count > 0) == 0


def test_a_pasted_board_link_with_no_company_survives_the_company_moving_boards(
    run: Run, getter: FakeGetter, store_db: Session, ingest: Ingest
) -> None:
    """B8-a: a Greenhouse link pasted by hand for a role intake skips is stored with no
    company. After Acme moves to Lever (or to an empty board) it is never counted."""
    cfg = make_cfg([ACME])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Sales Manager"))
    run(cfg)
    pasted = make_raw(
        source_kind="greenhouse",
        source_key="acme",
        external_id="2",
        title="Sales Manager",
        url="https://boards.greenhouse.io/acme/jobs/2",
    )
    assert ingest(pasted, company_id=None).outcome == "new"
    store_db.commit()
    switch_source(store_db, "acme-analytics", ats="lever", ats_token="acmelever")
    getter.json(LEVER.format("acmelever", 0, 100), [lever_job("x-1", "Data Scientist", "Pune")])
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    switch_source(store_db, "acme-analytics", ats="ashby", ats_token="acmeashby")
    empty_feed(getter, "ashby", "acmeashby")
    for _ in range(3):
        run(cfg)
    job = job_of(store_db, "2")
    assert job.company_id is None and job.status == "open"
    assert sources_of(store_db, "2") == {"greenhouse": (0, False)}


def test_another_companys_jobs_on_the_old_key_are_left_alone(
    run: Run, getter: FakeGetter, store_db: Session, ingest: Ingest
) -> None:
    """Acme leaves the shared Lever token "shared" for an empty board; Globex's job on that
    token is not Acme's, so Acme's switch never counts it."""
    cfg = make_cfg([ACME])
    run(cfg)  # Acme's empty-board read: stores the company
    store_db.expire_all()
    acme_id = store_db.scalar(select(Company.id).where(Company.slug == ACME["slug"]))
    assert acme_id is not None
    globex_id = add_company(store_db, "Globex Labs", "globex-labs")
    for ident, company_id in (("s-1", acme_id), ("s-2", globex_id)):
        raw = make_raw(source_kind="lever", source_key="shared", external_id=ident)
        ingest(raw.model_copy(update={"title": f"Data Analyst {ident}"}), company_id=company_id)
    store_db.commit()
    gh_board(getter, "acme")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, "s-1").status == "closed"
    assert sources_of(store_db, "s-2") == {"lever": (0, False)}


def test_dry_runs_after_a_switch_count_nothing(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    gh_board(getter, "umb")
    for _ in range(3):
        run(cfg, dry_run=True)
    assert sources_of(store_db, "Data Scientist") == {"careers_page": (0, False)}
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]


def test_a_switch_back_to_the_page_reopens_the_old_job(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Round 2 variant V4: the page job closed after the move; the owner reverts to the page,
    which lists it again. The same job opens again, with no duplicate."""
    cfg = make_cfg([UMBRELLA])
    page = jsonld_page(posting("Data Scientist", "U-1", "/c/1"))
    getter.html(UMBRELLA["careers_url"], page)
    run(cfg)
    switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    gh_board(getter, "umb", gh_job(7, "Machine Learning Engineer", "Ahmedabad, India", "umb"))
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    switch_source(store_db, "umbrella-insights", ats=None, ats_token=None, detected_system=None)
    getter.html(UMBRELLA["careers_url"], page)
    back = run(cfg)
    assert (back.totals["reopened"], back.totals["closed"]) == (1, 0)
    assert run(cfg).totals["closed"] == 1  # now the board job is on the old source
    assert job_of(store_db, "Data Scientist").status == "open"
    assert job_of(store_db, "7").status == "closed"
    assert count(store_db, Job) == 2


def test_a_manual_source_keeps_its_job_open_after_a_source_switch(
    run: Run, getter: FakeGetter, store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    cfg = make_cfg([UMBRELLA])
    getter.html(
        UMBRELLA["careers_url"],
        jsonld_page(posting("Machine Learning Engineer", "U-1", "/careers/ml-engineer")),
    )
    run(cfg)
    company_id = switch_source(store_db, "umbrella-insights", ats="greenhouse", ats_token="umb")
    merged = raw_job_from_text(
        "Machine Learning Engineer",
        "Umbrella Insights",
        SECRET_TEXT * 10,
        "Ahmedabad",
        "https://umbrella.example/careers/ml-engineer?utm_source=mail",
        sources_cfg,
    )
    alone = raw_job_from_text(
        "Data Analyst",
        "Umbrella Insights",
        SECRET_TEXT * 10,
        "Ahmedabad",
        "https://umbrella.example/jobs/analyst-from-mail",
        sources_cfg,
    )
    assert ingest(merged, company_id=company_id).outcome == "merged"
    assert ingest(alone, company_id=company_id).outcome == "new"
    store_db.commit()
    gh_board(getter, "umb", gh_job(8, "Data Engineer", "Ahmedabad, India", "umb"))
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert sources_of(store_db, "Machine Learning Engineer") == {
        "careers_page": (2, True),
        "manual": (0, False),
    }
    assert job_of(store_db, "Machine Learning Engineer").status == "open"
    assert count(store_db, Job, Job.status == "open") == 3


def test_old_careers_keys_of_the_company_close_and_other_companies_are_left_alone(
    run: Run, getter: FakeGetter, store_db: Session, ingest: Ingest
) -> None:
    """A careers-page key from an earlier run (the bare host) is not the current key: it gets
    misses after complete reads of the page. Another company on that host keeps its job."""
    labs = dict(UMBRELLA, name="Umbrella Labs", slug="umbrella-labs")
    labs["careers_url"] = "https://umbrella.example/labs"
    cfg = make_cfg([UMBRELLA, labs])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    run(cfg, only=["umbrella-insights"])
    store_db.expire_all()
    ids = {slug: ident for slug, ident in store_db.execute(select(Company.slug, Company.id))}
    old = {"source_kind": "careers_page", "source_key": "umbrella.example"}
    for slug, ident, title in (
        ("umbrella-insights", "OLD-1", "Data Analyst"),
        ("umbrella-labs", "OLD-2", "Data Engineer"),
    ):
        raw = make_raw(**old, external_id=ident, title=title, company_name="Umbrella")
        ingest(raw, company_id=ids[slug])
    store_db.commit()
    assert [run(cfg, only=["umbrella-insights"]).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, "OLD-1").status == "closed"
    assert sources_of(store_db, "OLD-2") == {"careers_page": (0, False)}
    assert job_of(store_db, "Data Scientist").status == "open"


# ---------------------------------------------------------------- dry run


def test_a_dry_run_writes_nothing_but_the_run_row(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Data Analyst"))
    getter.html(
        ZENITH["careers_url"],
        '<script src="https://boards.greenhouse.io/embed/job_board/js?for=zenith"></script>',
    )
    gh_board(getter, "zenith", gh_job(7, "Data Engineer", token="zenith"))
    summary = run(make_cfg([ACME, ZENITH]), dry_run=True)
    assert summary.dry_run and summary.status == "ok"
    assert summary.totals["new"] == 3  # counts are real
    assert count(store_db, Company) == 0
    assert count(store_db, Job) == 0 and count(store_db, JobSource) == 0
    assert count(store_db, PipelineRun) == 1
    assert run_row(store_db, summary.run_id).dry_run is True


def test_a_dry_run_after_a_real_run_changes_no_row(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    cfg = make_cfg([ACME])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Data Analyst"))
    run(cfg)
    store_db.expire_all()
    before = [
        (s.external_id, s.missing_count, s.last_seen_at)
        for s in store_db.scalars(select(JobSource))
    ]
    checked = store_db.scalar(select(Company.last_checked_at))
    gh_board(getter, "acme", gh_job(1, "Data Scientist (changed)"))
    summary = run(cfg, dry_run=True)
    assert summary.totals["updated"] == 1
    store_db.expire_all()
    after = [
        (s.external_id, s.missing_count, s.last_seen_at)
        for s in store_db.scalars(select(JobSource))
    ]
    assert after == before
    assert store_db.scalar(select(Company.last_checked_at)) == checked
    assert job_of(store_db, "1").title == "Data Scientist"


# ---------------------------------------------------------------- three systems, no duplicates


def test_three_systems_a_careers_page_and_a_manual_job_store_no_duplicates(
    run: Run, getter: FakeGetter, store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    cfg = make_cfg([ACME, GLOBEX, INITECH, UMBRELLA, ZENITH])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"), gh_job(2, "Senior Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    getter.json(ASHBY.format("initech"), {"jobs": [ashby_job("i-1", "Data Engineer")]})
    getter.html(
        UMBRELLA["careers_url"],
        jsonld_page(posting("Machine Learning Engineer", "U-1", "/careers/ml-engineer")),
    )
    getter.html(
        ZENITH["careers_url"],
        '<script src="https://boards.greenhouse.io/embed/job_board/js?for=zenith"></script>',
    )
    gh_board(getter, "zenith", gh_job(9, "Analytics Engineer", "Mumbai", token="zenith"))

    first = run(cfg)
    assert first.status == "ok" and first.totals["new"] == 6
    assert set(first.by_source) == {"greenhouse", "lever", "ashby", "careers_page"}
    assert line(first, "zenith-retail")["kind"] == "greenhouse"
    zenith = store_db.scalar(select(Company).where(Company.slug == "zenith-retail"))
    assert zenith is not None and (zenith.ats, zenith.ats_token) == ("greenhouse", "zenith")

    getter.calls.clear()
    second = run(cfg)
    assert second.totals["new"] == 0 and second.totals["unchanged"] == 6
    assert ZENITH["careers_url"] not in getter.calls  # the saved board is used directly

    manual = raw_job_from_text(
        "Machine Learning Engineer",
        "Umbrella Insights",
        SECRET_TEXT * 10,
        "Ahmedabad",
        "https://umbrella.example/careers/ml-engineer?utm_source=mail",
        sources_cfg,
    )
    assert ingest(manual).outcome == "merged"
    store_db.commit()
    assert count(store_db, Job) == 6 and count(store_db, Job, Job.status == "open") == 6
    duplicates = store_db.execute(
        select(Job.canonical_url)
        .where(Job.status == "open")
        .group_by(Job.canonical_url)
        .having(func.count(Job.id) > 1)
    ).all()
    assert duplicates == []
    kinds = set(store_db.scalars(select(JobSource.source_kind)))
    assert kinds == {"greenhouse", "lever", "ashby", "careers_page", "manual"}


# ---------------------------------------------------------------- limits and stopping


def test_the_run_page_cap_skips_later_careers_pages(run: Run, getter: FakeGetter) -> None:
    other = dict(UMBRELLA, slug="umbrella-two", careers_url="https://umbrella2.example/careers")
    page = jsonld_page(posting("Data Scientist", "U-1", "/c/1"))
    getter.html(UMBRELLA["careers_url"], page)
    getter.html(other["careers_url"], page)
    summary = run(make_cfg([UMBRELLA, other], careers_page={"max_pages_per_run": 1}))
    assert line(summary, "umbrella-two")["status"] == "skipped"
    assert line(summary, "umbrella-two")["error_kind"] == "run_page_cap"
    assert {"slug": None, "kind": "run_page_cap"} in summary.errors
    assert summary.status == "partial"
    assert other["careers_url"] not in getter.calls


def test_no_new_company_starts_after_max_minutes(
    run: Run, getter: FakeGetter, clock: FakeClock
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    getter.on_get = lambda _url: clock.advance(6 * 60)
    summary = run(make_cfg([ACME, GLOBEX, INITECH], run={"max_minutes": 5}))
    assert [item["status"] for item in summary.companies] == ["ok", "skipped", "skipped"]
    assert line(summary, "initech-data")["error_kind"] == "run_time_limit"
    assert {"slug": None, "kind": "run_time_limit"} in summary.errors
    assert summary.status == "partial"
    assert getter.calls == [GH.format("acme"), GH_ONE.format("acme", 1)]  # only the first company


def test_should_stop_ends_the_run_before_the_next_company(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    cfg = make_cfg([ACME, GLOBEX])
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    asked: list[int] = []

    def should_stop() -> bool:
        asked.append(1)
        return len(asked) > 1

    summary = execute_run(
        run_id, factory(store_engine), cfg, getter, clock, should_stop=should_stop
    )
    assert [item["slug"] for item in summary.companies] == ["acme-analytics"]
    assert summary.errors == [{"slug": None, "kind": "stopped"}]
    assert run_row(store_db, run_id).status == "partial"


# ---------------------------------------------------------------- starting and finishing


def test_a_second_run_gives_run_in_progress(store_db: Session) -> None:
    start_run(store_db, USER_ID, "manual", False, None, T0)
    with pytest.raises(RunInProgress):
        start_run(store_db, USER_ID, "cli", False, None, T0 + timedelta(minutes=14))
    assert count(store_db, PipelineRun) == 1


def test_a_stale_running_row_is_abandoned_by_the_next_start(store_db: Session) -> None:
    old = start_run(store_db, USER_ID, "manual", False, None, T0)
    new = start_run(store_db, USER_ID, "cli", True, ["acme"], T0 + timedelta(minutes=16))
    old_row = run_row(store_db, old.id)
    assert old_row.status == "abandoned" and old_row.finished_at == T0
    assert old_row.errors == [{"slug": None, "kind": "abandoned"}]
    assert run_row(store_db, new.id).status == "running" and new.only == ["acme"]


def test_two_racing_starts_cannot_both_win(
    store_db: Session, store_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_run(store_db, USER_ID, "manual", False, None, T0)
    with SessionLocal(bind=store_engine) as racer:

        class NoRows:
            def all(self) -> list[Any]:
                return []

        monkeypatch.setattr(racer, "scalars", lambda *_a, **_k: NoRows())  # saw nothing running
        with pytest.raises(RunInProgress):
            start_run(racer, USER_ID, "cli", False, None, T0)
    assert count(store_db, PipelineRun, PipelineRun.status == "running") == 1


def test_abandon_stale_runs_at_start_up(store_db: Session) -> None:
    start_run(store_db, USER_ID, "manual", False, None, T0)
    assert abandon_stale_runs(store_db, T0 + timedelta(minutes=10), 15) == 0
    assert abandon_stale_runs(store_db, T0 + timedelta(minutes=15), 15) == 1
    assert store_db.scalar(select(PipelineRun.status)) == "abandoned"


def test_last_run_started_ignores_dry_runs(store_db: Session) -> None:
    assert last_run_started(store_db, USER_ID) is None
    start_run(store_db, USER_ID, "manual", False, None, T0)
    abandon_stale_runs(store_db, T0 + timedelta(hours=1), 15)
    start_run(store_db, USER_ID, "manual", True, None, T0 + timedelta(hours=2))
    assert last_run_started(store_db, USER_ID) == T0


def test_execute_run_leaves_a_row_that_is_not_running_alone(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    abandon_stale_runs(store_db, T0 + timedelta(hours=1), 15)
    summary = execute_run(run_id, factory(store_engine), make_cfg([ACME]), getter, clock)
    assert summary.status == "abandoned" and getter.calls == []
    missing = execute_run(999, factory(store_engine), make_cfg([ACME]), getter, clock)
    assert missing.status == "failed"


class FlakyFactory:
    """A session factory whose given call numbers fail as if the database were down."""

    def __init__(self, engine: Engine, failing: set[int]) -> None:
        self.engine = engine
        self.failing = failing
        self.calls = 0

    def __call__(self) -> Session:
        self.calls += 1
        if self.calls in self.failing:
            raise OperationalError("SELECT 1", {}, Exception("database is down"))
        return SessionLocal(bind=self.engine)


def test_a_database_outage_after_a_company_is_recorded_and_the_run_finishes(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    cfg = make_cfg([ACME, GLOBEX])
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    # calls: 1 header, 2 companies, 3 acme store, 4 acme progress, 5 globex, 6 progress, 7 finish
    flaky = FlakyFactory(store_engine, {3, 4})
    summary = execute_run(run_id, flaky, cfg, getter, clock)
    assert line(summary, "acme-analytics")["error_kind"] == "internal"
    assert line(summary, "globex-labs")["status"] == "ok"
    row = run_row(store_db, run_id)
    assert row.status == "partial" and row.companies == summary.companies


def test_finishing_is_tried_three_times(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    summary = execute_run(
        run_id, FlakyFactory(store_engine, {5, 6}), make_cfg([ACME]), getter, clock
    )
    assert summary.status == "ok" and clock.slept == [2.0, 4.0]
    assert run_row(store_db, run_id).status == "ok"


def test_a_database_that_stays_down_still_returns_a_summary(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    summary = execute_run(
        run_id, FlakyFactory(store_engine, set(range(1, 20))), make_cfg([ACME]), getter, clock
    )
    assert summary.status == "failed"
    assert summary.errors == [{"slug": None, "kind": "internal"}]
    assert run_row(store_db, run_id).status == "running"  # abandoned later by the heartbeat rule


def test_execute_with_client_closes_the_client_and_handles_a_broken_one(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    first = start_run(store_db, USER_ID, "manual", False, None, T0).id
    done = execute_with_client(
        first, factory(store_engine), make_cfg([ACME]), lambda: getter, clock
    )
    assert done.status == "ok" and getter.closed

    def broken() -> HttpGetter:
        raise OSError("no cache folder")

    second = start_run(store_db, USER_ID, "manual", False, None, T0 + timedelta(hours=1)).id
    failed = execute_with_client(second, factory(store_engine), make_cfg([ACME]), broken, clock)
    assert failed.status == "failed" and run_row(store_db, second).status == "failed"


def test_a_client_that_fails_to_close_does_not_raise(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    def bad_close() -> None:
        raise RuntimeError("close")

    getter.close = bad_close  # type: ignore[method-assign]
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    summary = execute_with_client(
        run_id, factory(store_engine), make_cfg([]), lambda: getter, clock
    )
    assert summary.status == "ok"


def test_logs_hold_counts_and_codes_never_page_text(
    run: Run, getter: FakeGetter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="jobhunter")
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.fail(LEVER.format("globex", 0, 100), "http_5xx")
    run(make_cfg([ACME, GLOBEX]))
    assert "company acme-analytics: kind=greenhouse status=ok fetched=1" in caplog.text
    assert "finished: status=partial" in caplog.text
    assert SECRET_TEXT not in caplog.text and "Data Scientist" not in caplog.text


# ---------------------------------------------------------------- config


def test_load_run_config_names_the_broken_file(
    settings: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jobhunter.config import get_settings

    folder = write_config_dir(tmp_path / "config", None)
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    with pytest.raises(RunConfigError) as missing:
        load_run_config()
    assert missing.value.name == "companies"
    assert missing.value.public_message == "config/companies.yaml is missing or invalid."
    (folder / "companies.yaml").write_text("companies: [", encoding="utf-8")
    with pytest.raises(RunConfigError, match="companies"):
        load_run_config()
    data = yaml.safe_load((folder / "sources.yaml").read_text(encoding="utf-8"))
    data["careers_page"]["job_link_patterns"] = ["(unclosed"]
    (folder / "sources.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(RunConfigError) as bad_regex:
        load_run_config()
    assert bad_regex.value.name == "sources" and "regular expression" in str(bad_regex.value)
    write_config_dir(folder, [ACME])
    assert load_run_config().companies.companies[0].slug == "acme-analytics"


# ---------------------------------------------------------------- the worker


@pytest.fixture
def worker() -> Iterator[RunWorker]:
    made = RunWorker()
    yield made
    made.stop(5)


def test_the_worker_runs_one_task_at_a_time_in_its_own_thread(
    worker: RunWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "SUBMIT_WAIT_SECONDS", 0.05)
    release = threading.Event()
    seen: list[str] = []

    def task() -> None:
        seen.append(threading.current_thread().name)
        release.wait(30)

    assert worker.submit(task)
    assert worker.busy
    assert not worker.submit(lambda: None)  # still busy after the short wait
    release.set()
    assert worker.stop(5) and not worker.busy
    assert seen == ["jobhunter-run"]
    assert worker.stopping() and not worker.submit(lambda: None)


def test_the_worker_survives_a_task_that_raises(
    worker: RunWorker, caplog: pytest.LogCaptureFixture
) -> None:
    def task() -> None:
        raise RuntimeError(SECRET_TEXT)

    assert worker.submit(task)
    worker.stop(5)
    assert "task failed (RuntimeError)" in caplog.text and SECRET_TEXT not in caplog.text


def test_launch_run_hands_the_row_to_the_worker(
    worker: RunWorker, store_db: Session, store_engine: Engine, getter: FakeGetter
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    cfg = make_cfg([ACME])
    executed: list[int] = []
    done = threading.Event()

    def execute(run_id: int, config: PipelineConfig, should_stop: Callable[[], bool]) -> None:
        executed.append(run_id)
        execute_run(
            run_id, factory(store_engine), config, getter, FakeClock(T0), should_stop=should_stop
        )
        done.set()

    run = launch_run(store_db, USER_ID, "manual", False, None, cfg, worker, execute, T0)
    assert done.wait(30)
    assert executed == [run.id] and run_row(store_db, run.id).status == "ok"


def test_launch_run_refuses_while_the_worker_is_busy(store_db: Session) -> None:
    class Busy(RunWorker):
        @property
        def busy(self) -> bool:
            return True

    with pytest.raises(RunInProgress):
        launch_run(store_db, USER_ID, "manual", False, None, make_cfg([]), Busy(), _noop, T0)
    assert count(store_db, PipelineRun) == 0


def test_a_row_the_worker_cannot_take_is_finished_as_failed(store_db: Session) -> None:
    class Refusing(RunWorker):
        def submit(self, task: Callable[[], None]) -> bool:
            return False

    with pytest.raises(RunInProgress):
        launch_run(store_db, USER_ID, "manual", False, None, make_cfg([]), Refusing(), _noop, T0)
    row = store_db.scalar(select(PipelineRun))
    assert row is not None and row.status == "failed"
    assert row.errors == [{"slug": None, "kind": "worker_busy"}]


def _noop(_run_id: int, _cfg: PipelineConfig, _stop: Callable[[], bool]) -> None:
    return None


# ---------------------------------------------------------------- odd states during a run


def test_an_outcome_the_run_does_not_count_is_left_out_of_the_totals(
    run: Run, getter: FakeGetter, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    monkeypatch.setattr(run_module, "upsert_job", lambda *_a, **_k: "odd_outcome")
    summary = run(make_cfg([ACME]))
    assert summary.status == "ok" and summary.totals["kept"] == 1
    assert "odd_outcome" not in summary.totals
    assert "odd_outcome" not in summary.by_source["greenhouse"]


def test_the_page_cap_is_one_run_error_however_many_pages_it_skips(
    run: Run, getter: FakeGetter
) -> None:
    others = [
        dict(UMBRELLA, slug=f"umbrella-{n}", careers_url=f"https://umbrella{n}.example/careers")
        for n in (2, 3)
    ]
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    summary = run(make_cfg([UMBRELLA, *others], careers_page={"max_pages_per_run": 1}))
    assert [line(summary, o["slug"])["error_kind"] for o in others] == ["run_page_cap"] * 2
    assert summary.errors == [{"slug": None, "kind": "run_page_cap"}]


def test_a_careers_link_without_a_readable_host_fails_only_that_company(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """The closing key cannot be built for such a link: nothing is counted or closed."""
    cfg = make_cfg([UMBRELLA, ACME])
    getter.html(UMBRELLA["careers_url"], jsonld_page(posting("Data Scientist", "U-1", "/c/1")))
    gh_board(getter, "acme", gh_job(1, "Data Engineer"))
    run(cfg)
    switch_source(store_db, UMBRELLA["slug"], careers_url="https://:443/careers")
    for _ in range(3):
        summary = run(cfg)
        assert line(summary, UMBRELLA["slug"])["error_kind"] == "bad_url"
        assert line(summary, "acme-analytics")["status"] == "ok"
    assert job_of(store_db, "Data Scientist").status == "open"
    assert count(store_db, JobSource, JobSource.missing_count > 0) == 0


def test_a_company_deleted_during_the_run_is_one_internal_line(
    run: Run, getter: FakeGetter, store_engine: Engine, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    getter.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    cfg = make_cfg([ACME, GLOBEX])

    def delete_acme(url: str) -> None:
        if url == GH.format("acme"):
            with SessionLocal(bind=store_engine) as other:
                other.delete(
                    other.scalars(select(Company).where(Company.slug == ACME["slug"])).one()
                )
                other.commit()

    getter.on_get = delete_acme
    summary = run(cfg)
    assert line(summary, "acme-analytics")["error_kind"] == "internal"
    assert line(summary, "globex-labs")["status"] == "ok"
    assert summary.status == "partial" and count(store_db, Job) == 1


def test_a_run_row_deleted_during_the_run_is_not_written_again(
    run: Run, getter: FakeGetter, store_engine: Engine, store_db: Session
) -> None:
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))

    def delete_runs(_url: str) -> None:
        with SessionLocal(bind=store_engine) as other:
            for row in other.scalars(select(PipelineRun)):
                other.delete(row)
            other.commit()

    getter.on_get = delete_runs
    summary = run(make_cfg([ACME]))
    assert summary.status == "ok" and summary.totals["new"] == 1
    assert count(store_db, PipelineRun) == 0


def test_a_row_with_a_status_the_run_does_not_know_is_left_alone(
    store_engine: Engine, getter: FakeGetter, clock: FakeClock, store_db: Session
) -> None:
    run_id = start_run(store_db, USER_ID, "manual", False, None, T0).id
    run_row(store_db, run_id).status = "paused"
    store_db.commit()
    summary = execute_run(run_id, factory(store_engine), make_cfg([ACME]), getter, clock)
    assert summary.status == "failed" and getter.calls == []
    assert run_row(store_db, run_id).status == "paused"


def test_a_run_follows_only_careers_links_whose_text_is_a_watched_role(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """The careers reader of a run asks roles.yaml which link texts are jobs."""
    wanted = "https://umbrella.example/jobs/data-scientist"
    other = "https://umbrella.example/jobs/office-manager"
    getter.html(
        UMBRELLA["careers_url"],
        f'<main><a href="{wanted}">Data Scientist</a><a href="{other}">Office Manager</a></main>',
    )
    getter.html(wanted, "<main><h1>Data Scientist</h1><p>Work with SQL in Ahmedabad.</p></main>")
    summary = run(make_cfg([UMBRELLA]))
    assert wanted in getter.calls and other not in getter.calls
    assert summary.totals["fetched"] == 1 and line(summary, UMBRELLA["slug"])["status"] == "ok"


def test_the_worker_waits_briefly_for_a_run_that_is_finishing(worker: RunWorker) -> None:
    started, release, second = threading.Event(), threading.Event(), threading.Event()

    def first() -> None:
        started.set()
        release.wait(30)

    assert worker.submit(first) and started.wait(5)
    timer = threading.Timer(0.2, release.set)  # the first run ends while submit waits
    timer.start()
    assert worker.submit(second.set)
    assert second.wait(5)
    timer.join()


# ---------------------------------------------------------------- needs_check is not a failure


def fixed_source(kind: SourceKind, result: SourceResult) -> Any:
    """A source of this kind that answers every company with a copy of result."""

    class Fixed:
        def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
            return result.model_copy(deep=True)

    source = Fixed()
    source.kind = kind  # type: ignore[attr-defined]
    return source


def use_source(monkeypatch: pytest.MonkeyPatch, kind: SourceKind, result: SourceResult) -> None:
    real_build = run_module.build_sources

    def build(cfg: SourcesConfig, matches: Callable[[str], bool]) -> dict[SourceKind, Any]:
        return real_build(cfg, matches) | {kind: fixed_source(kind, result)}

    monkeypatch.setattr(run_module, "build_sources", build)


def detected_with_link(system: str, link: str) -> SourceResult:
    """A careers-page result that found a system and its link. model_construct skips the checks
    of DetectedBoard, so the run's own link check is what a bad link meets."""
    board = DetectedBoard.model_construct(system=system, token=None, region="global", url=link)
    return SourceResult.model_construct(
        complete=False, error_kind="not_read_system", detected=board, pages_fetched=1
    )


@pytest.mark.parametrize("kind", [None, *ERROR_KINDS])
def test_every_error_kind_has_one_line_status(kind: Any) -> None:
    expected = (
        "ok"
        if kind is None
        else "needs_check"
        if kind in MANUAL_CHECK_KINDS or kind == "too_large"
        else "failed"
    )
    assert line_status(kind) == expected


def test_the_manual_check_kinds_include_the_not_read_systems() -> None:
    assert {"not_read_system", "needs_browser", "no_jobs_found"} <= NEEDS_CHECK_KINDS
    assert "too_large" in NEEDS_CHECK_KINDS and "timeout" not in NEEDS_CHECK_KINDS


@pytest.mark.parametrize("kind", sorted(NEEDS_CHECK_KINDS))
def test_a_company_that_needs_a_check_keeps_the_run_ok(
    run: Run,
    getter: FakeGetter,
    store_db: Session,
    monkeypatch: pytest.MonkeyPatch,
    kind: Any,
) -> None:
    use_source(
        monkeypatch,
        "careers_page",
        SourceResult(error_kind=kind, detected=DetectedBoard(system="workday"), pages_fetched=1),
    )
    gh_board(getter, "acme", gh_job(1, "Data Scientist"))
    summary = run(make_cfg([ACME, UMBRELLA]))
    assert summary.status == "ok" and summary.errors == []
    umbrella = line(summary, "umbrella-insights")
    assert (umbrella["status"], umbrella["error_kind"]) == ("needs_check", kind)
    assert (umbrella["detected"], umbrella["link"]) == ("workday", None)
    totals = summary.totals
    assert (totals["companies_ok"], totals["companies_needs_check"]) == (1, 1)
    assert totals["companies_failed"] == 0
    assert summary.by_source["careers_page"]["companies_needs_check"] == 1
    row = run_row(store_db, summary.run_id)
    assert row.status == "ok" and row.totals["companies_needs_check"] == 1
    assert row.companies[1]["status"] == "needs_check"


def test_a_run_of_only_manual_checks_is_ok_and_one_real_failure_makes_it_partial(
    run: Run, getter: FakeGetter, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_source(monkeypatch, "careers_page", SourceResult(error_kind="needs_browser"))
    assert run(make_cfg([UMBRELLA, ZENITH])).status == "ok"
    getter.fail(GH.format("acme"), "timeout")
    summary = run(make_cfg([ACME, UMBRELLA, ZENITH]))
    assert summary.status == "partial"  # a failure, but two companies were read
    assert summary.errors == [{"slug": "acme-analytics", "kind": "timeout"}]
    assert summary.totals["companies_failed"] == 1
    assert summary.totals["companies_needs_check"] == 2


def test_the_line_keeps_the_system_found_and_its_link(
    run: Run, getter: FakeGetter, store_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = "https://umbrella.wd5.myworkdayjobs.com/en-US/External"
    use_source(monkeypatch, "careers_page", detected_with_link("workday", link))
    summary = run(make_cfg([UMBRELLA]))
    umbrella = line(summary, "umbrella-insights")
    assert umbrella["status"] == "needs_check" and umbrella["error_kind"] == "not_read_system"
    assert (umbrella["detected"], umbrella["link"]) == ("workday", link)
    assert summary.status == "ok"
    assert link not in getter.calls  # the run itself never asks the not-read system
    company = store_db.scalar(select(Company))
    assert company is not None and company.check_status == "needs_manual_check"


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "//umbrella.wd5.myworkdayjobs.com/x",
        "https://umbrella.wd5.myworkdayjobs.com/" + "a" * 1000,
        "https://bad host/x",
    ],
)
def test_a_link_that_is_not_a_plain_web_link_is_not_kept(
    run: Run, monkeypatch: pytest.MonkeyPatch, link: str
) -> None:
    use_source(monkeypatch, "careers_page", detected_with_link("workday", link))
    umbrella = line(run(make_cfg([UMBRELLA])), "umbrella-insights")
    assert (umbrella["detected"], umbrella["link"]) == ("workday", None)


def test_a_board_found_on_the_careers_page_is_named_on_the_line(
    run: Run, getter: FakeGetter
) -> None:
    getter.html(UMBRELLA["careers_url"], embed_page("umbrella"))
    gh_board(getter, "umbrella", gh_job(31, "Data Scientist", "Ahmedabad, India", "umbrella"))
    umbrella = line(run(make_cfg([UMBRELLA])), "umbrella-insights")
    assert (umbrella["kind"], umbrella["status"], umbrella["detected"]) == (
        "greenhouse",
        "ok",
        "greenhouse",
    )


def test_a_board_too_big_to_read_needs_a_check(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """The run line and the company agree: a board too big to read is a manual check."""
    getter.fail(ASHBY.format("initech"), "too_large")
    summary = run(make_cfg([INITECH]))
    assert line(summary, "initech-data")["status"] == "needs_check"
    assert summary.status == "ok" and summary.totals["companies_needs_check"] == 1
    company = store_db.scalar(select(Company))
    assert company is not None and company.check_status == "needs_manual_check"


def test_the_summary_log_line_counts_the_manual_checks(
    run: Run, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    use_source(monkeypatch, "careers_page", SourceResult(error_kind="no_jobs_found"))
    with caplog.at_level(logging.INFO, logger="jobhunter.pipeline.run"):
        run(make_cfg([UMBRELLA]))
    assert any("needs_check=1 failed=0" in record.getMessage() for record in caplog.records)


# ---------------------------------------------------------------- big Greenhouse boards


BIG_OTHERS = ["Account Executive, Enterprise", "Senior Software Engineer, Payments",
              "Technical Recruiter", "Solutions Architect", "Product Designer"]  # fmt: skip
BIG_TARGETS = ["Data Scientist", "Senior Data Engineer", "Machine Learning Engineer",
               "Data Analyst - Growth", "Analytics Engineer", "Applied Scientist, LLM",
               "GenAI Engineer", "Business Intelligence Developer", "Data Scientist II",
               "ML Engineer (R-2290)", "Product Analyst", "AI Engineer, Agents"]  # fmt: skip


def big_board(getter: FakeGetter, without: frozenset[int] = frozenset()) -> list[int]:
    """A 600-job board (588 other roles, 12 target roles, all in Bengaluru), less the ids in
    without. Returns the ids of the target jobs."""
    jobs = [gh_job(10_000 + i, BIG_OTHERS[i % 5], "Bengaluru, India") for i in range(588)]
    jobs += [gh_job(20_000 + i, title, "Bengaluru, India") for i, title in enumerate(BIG_TARGETS)]
    gh_board(getter, "acme", *(job for job in jobs if job["id"] not in without))
    return [20_000 + i for i in range(len(BIG_TARGETS))]


def test_a_big_board_costs_one_call_plus_one_per_matching_job(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    targets = big_board(getter)
    summary = run(make_cfg([ACME]))
    assert len(getter.calls) == 1 + 12
    assert sorted(getter.calls[1:]) == sorted(GH_ONE.format("acme", i) for i in targets)
    totals = summary.totals
    assert (totals["fetched"], totals["kept"], totals["new"]) == (600, 12, 12)
    assert totals["skipped_role"] == 588 and summary.status == "ok"
    assert count(store_db, Job, Job.status == "open") == 12
    assert all(SECRET_TEXT in job.description_text for job in store_db.scalars(select(Job)))


def test_a_failed_full_job_call_closes_nothing_on_a_big_board(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Run 1 stores 12. Then job A leaves the board while the call for job B fails twice: the
    reads are incomplete, so A is not counted as missing and B stays. Once the calls work
    again, A closes after the usual two complete reads."""
    targets = big_board(getter)
    run(make_cfg([ACME]))
    gone, broken = targets[0], targets[1]
    big_board(getter, without=frozenset({gone}))  # job A has left the board
    getter.fail(GH_ONE.format("acme", broken), "timeout")
    for _ in range(2):
        summary = run(make_cfg([ACME]))
        acme = line(summary, "acme-analytics")
        assert (acme["status"], acme["error_kind"], acme["closed"]) == ("failed", "timeout", 0)
        assert acme["kept"] == 10  # the 11 still listed, less the one that failed
    assert job_of(store_db, str(gone)).status == "open"
    assert job_of(store_db, str(broken)).status == "open"
    assert count(store_db, JobSource, JobSource.missing_count > 0) == 0
    big_board(getter, without=frozenset({gone}))  # the call works again
    assert [run(make_cfg([ACME])).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, str(gone)).status == "closed"
    assert job_of(store_db, str(broken)).status == "open"
