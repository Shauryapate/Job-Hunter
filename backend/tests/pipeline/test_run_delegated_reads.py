"""A careers page that hands its read to a hiring-system board (design 3.5, ADR-013 point 3).

The contract: the delegated read keeps the board read's own completeness. A Teamtailor read of
2 or more pages is not complete (design 3.2: no stable order across pages), so the old
careers-page sources of the company count no miss and nothing closes, even when the
Teamtailor rule may close. A board read that is complete does close the old page jobs after
2 reads (the positive controls below show the setup can close).

Real careers-page reader, real Teamtailor and Greenhouse adapters, real PoliteClient on a fake
site with a fake clock, the real run on SQLite. No network. Every company and job is made up.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.run import RunSummary, run_pipeline
from tests.pipeline.conftest import USER_ID
from tests.pipeline.test_run import (
    T0,
    UMBRELLA,
    factory,
    jsonld_page,
    line,
    make_cfg,
    posting,
    sources_of,
    switch_source,
)
from tests.sources.conftest import ClientFactory, FakeClock, FakeSite

PAGE = UMBRELLA["careers_url"]
OLD_TITLES = ("Data Scientist", "Data Analyst")
TT_HOST = "umbrella.teamtailor.com"
RSS = {"content-type": "application/rss+xml"}
JSON = {"content-type": "application/json"}
MAY_CLOSE = {"empty_is_proof": False, "may_close": True}  # armed: only completeness decides
NEVER_COUNTED = {"careers_page": (0, False)}
CLOSED = {"careers_page": (2, True)}

Run = Callable[[PipelineConfig], RunSummary]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(T0)


@pytest.fixture
def site(clock: FakeClock) -> FakeSite:
    return FakeSite(clock)


@pytest.fixture
def clients(clock: FakeClock, site: FakeSite, tmp_path: Path) -> Iterator[ClientFactory]:
    made = ClientFactory(clock, site, tmp_path / "cache")
    yield made
    made.close_all()


@pytest.fixture
def run(store_engine: Engine, clients: ClientFactory, clock: FakeClock) -> Run:
    client = clients(max_retries=0)

    def _run(cfg: PipelineConfig) -> RunSummary:
        summary = run_pipeline(factory(store_engine), cfg, client, clock, user_id=USER_ID)
        clock.advance(2 * 3600)  # past the page cache: every run reads again
        return summary

    return _run


def old_page_jobs(run: Run, site: FakeSite, cfg: PipelineConfig) -> None:
    """Two jobs read from the careers page itself (JSON-LD): the old sources."""
    jobs = [posting(title, f"U-{n}", f"/c/{n}") for n, title in enumerate(OLD_TITLES)]
    site.add(PAGE, text=jsonld_page(*jobs), headers={"content-type": "text/html"})
    assert run(cfg).totals["new"] == 2


def page_links_to(site: FakeSite, board_link: str) -> None:
    """The careers page now holds no posting, only one link to a board."""
    words = "words " * 200
    html = f'<html><body><a href="{board_link}">Open roles</a> {words}</body></html>'
    site.add(PAGE, text=html, headers={"content-type": "text/html"})


def tt_item(num: int) -> str:
    return (
        f"<item><title>Machine Learning Engineer {num}</title>"
        f"<link>https://{TT_HOST}/jobs/{num}-ml</link></item>"
    )


def tt_page(site: FakeSite, offset: int, *nums: int) -> None:
    items = "".join(tt_item(num) for num in nums)
    body = f"<rss><channel><title>Umbrella</title>{items}</channel></rss>".encode()
    site.add(f"https://{TT_HOST}/jobs.rss?per_page=2&offset={offset}", content=body, headers=RSS)


def delegated_runs(run: Run, store_db: Session, cfg: PipelineConfig, times: int) -> None:
    """Runs that each read through the careers page: the board a read saves on the company is
    cleared again before the next run (as the owner may do in Edit), so every run delegates."""
    for _ in range(times):
        assert line(run(cfg), UMBRELLA["slug"])["error_kind"] is None
        switch_source(store_db, UMBRELLA["slug"], ats=None, ats_token=None)


def old_sources(session: Session) -> list[dict[str, tuple[int, bool]]]:
    return [sources_of(session, title) for title in OLD_TITLES]


def tt_cfg() -> PipelineConfig:
    return make_cfg(
        [UMBRELLA],
        feeds={"teamtailor": MAY_CLOSE},
        lists={"teamtailor_page_size": 2, "max_list_pages": 5},
    )


def test_a_delegated_teamtailor_read_of_two_pages_never_counts_the_old_page_jobs(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """The board's feed has 2 pages (2 items, then 1): its read is not complete, so after 3
    delegated runs no old careers-page source has counted a miss and nothing closed."""
    cfg = tt_cfg()
    old_page_jobs(run, site, cfg)
    page_links_to(site, f"https://{TT_HOST}/jobs")
    tt_page(site, 0, 1, 2)
    tt_page(site, 2, 3)

    delegated_runs(run, store_db, cfg, 3)

    assert old_sources(store_db) == [NEVER_COUNTED, NEVER_COUNTED]
    assert f"https://{TT_HOST}/jobs.rss?per_page=2&offset=2" in site.urls()  # page 2 was read


def test_control_a_delegated_teamtailor_read_of_one_page_closes_the_old_page_jobs(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """Positive control: the same flow with the whole list on one page (complete) closes the
    old page jobs after 2 delegated reads."""
    cfg = tt_cfg()
    old_page_jobs(run, site, cfg)
    page_links_to(site, f"https://{TT_HOST}/jobs")
    tt_page(site, 0, 1)

    delegated_runs(run, store_db, cfg, 2)

    assert old_sources(store_db) == [CLOSED, CLOSED]


def test_control_a_delegated_complete_greenhouse_read_closes_the_old_page_jobs(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """Positive control with the shipped rules: the page links one Greenhouse board whose
    single complete read does not list the old jobs; they close after 2 delegated reads."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    page_links_to(site, "https://boards.greenhouse.io/umbrella")
    board = "https://boards-api.greenhouse.io/v1/boards/umbrella/jobs"
    job = {"id": 7, "title": "Machine Learning Engineer", "location": {"name": "Pune, India"}}
    site.add(board, json={"jobs": [job]}, headers=JSON)
    site.add(f"{board}/7?content=true", json=job | {"content": "&lt;p&gt;Made up.&lt;/p&gt;"})

    delegated_runs(run, store_db, cfg, 2)

    assert old_sources(store_db) == [CLOSED, CLOSED]
