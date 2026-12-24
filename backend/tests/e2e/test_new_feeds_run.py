"""End to end for the new feeds (design 2026-12-23 section 9.2 "End-to-end").

The real registry, adapters, PoliteClient, feed check, pipeline and a SQLite database; only the
web is faked (FakeSite) and the clock never waits. Every company, board and job is made up.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from jobhunter.db.models import JobSource
from jobhunter.pipeline.config import PipelineConfig, SourcesConfig
from jobhunter.pipeline.feed_finder import FinderProbe, confirm_feed, find_feeds
from jobhunter.pipeline.run import RunSummary, run_pipeline
from jobhunter.sources import pinpoint
from jobhunter.sources.adapters import ADAPTERS
from jobhunter.sources.http import PoliteClient
from tests.hard_rules.test_feed_finder_approval import (
    BETWEEN_RUNS,
    CLOSED,
    JSON,
    OPEN_UNCOUNTED,
    TOKENS,
    old_page_jobs,
    page_sources,
    serve_feed,
    serve_greenhouse,
    umbrella_row,
)
from tests.pipeline.conftest import USER_ID
from tests.pipeline.conftest import store_db as store_db
from tests.pipeline.conftest import store_engine as store_engine
from tests.pipeline.test_run import (
    T0,
    UMBRELLA,
    factory,
    jsonld_page,
    make_cfg,
    posting,
    sources_of,
    switch_source,
)
from tests.sources.conftest import ClientFactory, FakeClock, FakeSite

LEVER = "https://api.lever.co/v0/postings/globex?mode=json&skip=0&limit={}"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/initech?includeCompensation=false"
ZENITH_PAGE = "https://zenith.example/careers"


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(T0)


@pytest.fixture
def site(clock: FakeClock) -> FakeSite:
    return FakeSite(clock)


@pytest.fixture
def made(clock: FakeClock, site: FakeSite, tmp_path: Path) -> Iterator[ClientFactory]:
    factory_ = ClientFactory(clock, site, tmp_path / "cache")
    yield factory_
    factory_.close_all()


Run = Callable[[PipelineConfig], RunSummary]


@pytest.fixture
def run(store_engine: Engine, made: ClientFactory, clock: FakeClock) -> Run:
    """One CLI-style run with the real registry (no patched sources)."""
    client = made()

    def _run(cfg: PipelineConfig) -> RunSummary:
        summary = run_pipeline(factory(store_engine), cfg, client, clock, user_id=USER_ID)
        clock.advance(BETWEEN_RUNS)
        return summary

    return _run


def kinds_stored(session: Session) -> dict[str, int]:
    session.expire_all()
    rows = session.execute(
        select(JobSource.source_kind, func.count(JobSource.id)).group_by(JobSource.source_kind)
    )
    return {kind: int(n) for kind, n in rows}


def press_find_feed(
    cfg: SourcesConfig, made: ClientFactory, clock: FakeClock, slug: str, hint: str | None
) -> list[FinderProbe]:
    """One press of "Find feed" with the one adapter list, as the route and the CLI do."""
    adapters = {info.kind: info.make(cfg, lambda _title: True) for info in ADAPTERS}
    client: PoliteClient = made(max_redirects=cfg.finder.max_redirects, max_retries=0)
    return find_feeds(slug, ADAPTERS, adapters, client, cfg.finder, clock=clock, hint=hint)


# ---------------------------------------------------------------- one run, seven kinds


def _serve_old_feeds(site: FakeSite, cfg: SourcesConfig) -> None:
    serve_greenhouse(site, "acme", (101, "Data Scientist"))
    lever_job = {
        "id": "lv-1",
        "text": "Machine Learning Engineer",
        "hostedUrl": "https://jobs.lever.co/globex/lv-1",
        "categories": {"location": "Bangalore"},
        "descriptionPlain": "Made-up role lv-1 at Globex.",
    }
    site.add(LEVER.format(cfg.lists.lever_page_size), json=[lever_job], headers=JSON)
    ashby_job = {
        "id": "ab-1",
        "title": "Data Engineer",
        "location": "Hyderabad",
        "isListed": True,
        "jobUrl": "https://jobs.ashbyhq.com/initech/ab-1",
        "descriptionPlain": "Made-up role ab-1 at Initech.",
    }
    site.add(ASHBY, json={"jobs": [ashby_job]}, headers=JSON)
    page = jsonld_page(posting("Data Analyst", "Z-1", "/c/z1"))
    site.add(ZENITH_PAGE, text=page, headers={"content-type": "text/html"})


def test_one_run_stores_jobs_of_all_seven_kinds(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """One fake run with one company per system (6 feeds and a careers page)."""
    companies: list[dict[str, Any]] = [
        {"name": "Acme Analytics", "slug": "acme", "ats": "greenhouse", "ats_token": "acme"},
        {"name": "Globex Labs", "slug": "globex", "ats": "lever", "ats_token": "globex"},
        {"name": "Initech Data", "slug": "initech", "ats": "ashby", "ats_token": "initech"},
        *(
            {
                "name": "Umbrella Insights",
                "slug": f"umbrella-{kind}",
                "ats": kind,
                "ats_token": TOKENS[kind],
            }
            for kind in ("pinpoint", "teamtailor", "workable")
        ),
        {"name": "Zenith Retail", "slug": "zenith", "careers_url": ZENITH_PAGE},
    ]
    cfg = make_cfg(companies)
    _serve_old_feeds(site, cfg.sources)
    for kind, ident in (("pinpoint", "410001"), ("teamtailor", "410001"), ("workable", "UMB0001X")):
        serve_feed(site, kind, cfg.sources, ident)
    summary = run(cfg)
    assert summary.status == "ok", summary.companies
    assert kinds_stored(store_db) == dict.fromkeys(
        ("greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable", "careers_page"), 1
    )


# ---------------------------------------------------------------- find, confirm, run


def _find_and_confirm(
    cfg: PipelineConfig, made: ClientFactory, clock: FakeClock, store_db: Session, hint: str
) -> FinderProbe:
    probes = press_find_feed(cfg.sources, made, clock, UMBRELLA["slug"], hint)
    found = probes[-1]
    assert found.status == "found" and found.system == hint, probes
    result = confirm_feed(store_db, umbrella_row(store_db), found, cfg.sources.feeds)
    store_db.commit()
    assert result.old_open_jobs == 2
    return found


def test_find_confirm_greenhouse_then_old_page_jobs_close_after_two_reads(
    run: Run, site: FakeSite, made: ClientFactory, clock: FakeClock, store_db: Session
) -> None:
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    serve_greenhouse(site, "umbrella-insights", (201, "Machine Learning Engineer"))
    _find_and_confirm(cfg, made, clock, store_db, "greenhouse")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 2]
    assert page_sources(store_db) == [CLOSED, CLOSED]
    assert kinds_stored(store_db).get("greenhouse") == 1


def test_an_undo_before_the_second_read_closes_nothing(
    run: Run, site: FakeSite, made: ClientFactory, clock: FakeClock, store_db: Session
) -> None:
    """The owner confirms, one run reads the board, then the owner undoes the switch. The old
    page jobs never close. (The undone board's own job is now an old source; the page does not
    list it, so it closes after 2 page reads, by ADR-013 point 3.)"""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    serve_greenhouse(site, "umbrella-insights", (201, "Machine Learning Engineer"))
    _find_and_confirm(cfg, made, clock, store_db, "greenhouse")
    assert run(cfg).totals["closed"] == 0
    switch_source(store_db, UMBRELLA["slug"], ats=None, ats_token=None)
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 1, 0]
    assert all(not closed for sources in page_sources(store_db) for _, closed in sources.values())
    assert sources_of(store_db, "201") == {"greenhouse": (2, True)}


def test_find_confirm_pinpoint_then_runs_close_nothing(
    run: Run, site: FakeSite, made: ClientFactory, clock: FakeClock, store_db: Session
) -> None:
    """Pinpoint may not close in this build: its jobs are stored, nothing closes."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    entries = {
        "data": [
            {
                "id": "410001",
                "title": "Machine Learning Engineer",
                "path": "/en/postings/410001",
                "location": {"name": "Bangalore, India", "city": "Bangalore"},
            }
        ]
    }
    site.add(pinpoint.feed_url("umbrella-insights"), json=entries, headers=JSON)
    _find_and_confirm(cfg, made, clock, store_db, "pinpoint")
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert kinds_stored(store_db).get("pinpoint") == 1
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]
