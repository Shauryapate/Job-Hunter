"""Hard rules 5 and 7: the feed check only suggests, the owner confirms, new feeds prove first.

Design 2026-12-23 section 7.2 (H1, H2, H3, H7, H9, H10, H13); H4-H6, H8, H11 and H12 are in
test_polite_crawling.py. The real adapters, the real PoliteClient, the real pipeline and a
SQLite database; only the web is faked (FakeSite) and the clock never waits. Every company,
board and job here is made up. Each guard's mutant is recorded in the run's mutants.md.

H1, H2, H3 and H7 are proven at every entry point: the CLI, the confirm_feed service and the
app routes POST find-feed and POST confirm-feed (design 4.8). The route tests go through the
FastAPI TestClient and the route's own get_feed_finder, so the real adapter list (BY_KIND) and a
real PoliteClient with the finder's settings answer them; only its transport, DNS and clock are
faked.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from jobhunter import cli
from jobhunter.api import companies as companies_api
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, JobSource, PipelineRun
from jobhunter.db.session import SessionLocal, ensure_default_user
from jobhunter.pipeline.companies import sync_seeds
from jobhunter.pipeline.config import HttpConfig, PipelineConfig, SourcesConfig
from jobhunter.pipeline.feed_finder import (
    FeedNotConfirmable,
    confirm_feed,
    finder_http_config,
)
from jobhunter.pipeline.run import (
    RunInProgress,
    RunSummary,
    load_companies,
    run_pipeline,
    start_run,
)
from jobhunter.sources import pinpoint, teamtailor
from jobhunter.sources.base import FeedProbe, FetchResult, HttpGetter
from jobhunter.sources.http import PoliteClient
from tests.api.app_client import app_client
from tests.pipeline.conftest import USER_ID
from tests.pipeline.conftest import store_db as store_db
from tests.pipeline.conftest import store_engine as store_engine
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
    write_config_dir,
)
from tests.sources.conftest import ClientFactory, FakeClock, FakeSite, public_resolve

NEW_FEEDS = ("pinpoint", "teamtailor", "workable")
PAGE_TITLES = ("Data Scientist", "Data Analyst")
BETWEEN_RUNS = 2 * 3600  # more than http.cache_ttl_minutes, so every run reads the web again
NOT_PROOF_BUT_MAY_CLOSE = {"empty_is_proof": False, "may_close": True}
TT_HOST = "umbrella.teamtailor.com"
TOKENS = {"pinpoint": "umbrella", "teamtailor": TT_HOST, "workable": "umbrella"}
GH_API = "https://boards-api.greenhouse.io/v1/boards"
JSON = {"content-type": "application/json"}
RSS = {"content-type": "application/rss+xml"}


# ---------------------------------------------------------------- made-up feeds


def pinpoint_entry(ident: str, title: str) -> dict[str, Any]:
    return {
        "id": ident,
        "title": title,
        "url": f"https://umbrella.pinpointhq.com/en/postings/{ident}",
        "path": f"/en/postings/{ident}",
        "description": f"<p>Made-up role {ident} at Umbrella.</p>",
        "workplace_type": "hybrid",
        "location": {"name": "Bangalore, India", "city": "Bangalore"},
    }


def teamtailor_item(ident: str, title: str, host: str = TT_HOST) -> str:
    return (
        f"<item><title>{title}</title>"
        f"<description>&lt;p&gt;Made-up role {ident} at Umbrella.&lt;/p&gt;</description>"
        f"<link>https://{host}/jobs/{ident}-made-up-role</link>"
        f"<guid>made-up-guid-{ident}</guid><remoteStatus>hybrid</remoteStatus>"
        "<tt:locations><tt:location><tt:city>Bangalore</tt:city>"
        "<tt:country>India</tt:country></tt:location></tt:locations></item>"
    )


def teamtailor_feed(*items: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>'
        f"<title>Umbrella Insights</title>{''.join(items)}</channel></rss>"
    )


def workable_job(code: str, title: str) -> dict[str, Any]:
    return {
        "title": title,
        "shortcode": code,
        "url": f"https://apply.workable.com/j/{code}",
        "telecommuting": False,
        "description": f"<p>Made-up role {code} at Umbrella.</p>",
        "locations": [{"country": "India", "city": "Bangalore", "hidden": False}],
    }


def feed_url(kind: str, cfg: SourcesConfig) -> str:
    if kind == "pinpoint":
        return pinpoint.feed_url("umbrella")
    if kind == "teamtailor":
        return teamtailor.feed_url(TT_HOST, cfg.lists.teamtailor_page_size, 0)
    return "https://www.workable.com/api/accounts/umbrella?details=true"


def serve_feed(site: FakeSite, kind: str, cfg: SourcesConfig, *idents: str) -> None:
    """The made-up Umbrella board of this kind lists these jobs (none: an empty board)."""
    titles = {ident: f"Machine Learning Engineer {ident}" for ident in idents}
    if kind == "teamtailor":
        body = teamtailor_feed(*(teamtailor_item(i, t) for i, t in titles.items()))
        site.add(feed_url(kind, cfg), content=body.encode(), headers=RSS)
        return
    if kind == "pinpoint":
        data: Any = {"data": [pinpoint_entry(i, t) for i, t in titles.items()]}
    else:
        data = {
            "name": "Umbrella Insights",
            "jobs": [workable_job(i, t) for i, t in titles.items()],
        }
    site.add(feed_url(kind, cfg), json=data, headers=JSON)


def feed_ids(kind: str, *numbers: int) -> tuple[str, ...]:
    """Ids each feed accepts: digits for Teamtailor, shortcodes for Workable."""
    if kind == "workable":
        return tuple(f"UMB{n:04d}X" for n in numbers)
    return tuple(f"41000{n}" for n in numbers)


def serve_greenhouse(site: FakeSite, token: str, *jobs: tuple[int, str]) -> None:
    """A made-up Greenhouse board: its name, the short list and each job in full."""
    site.add(f"{GH_API}/{token}", json={"name": "Umbrella Insights"}, headers=JSON)
    short = [
        {
            "id": n,
            "title": title,
            "location": {"name": "Pune, India"},
            "absolute_url": f"https://boards.greenhouse.io/{token}/jobs/{n}",
        }
        for n, title in jobs
    ]
    site.add(f"{GH_API}/{token}/jobs", json={"jobs": short}, headers=JSON)
    for entry in short:
        full = {**entry, "content": f"&lt;p&gt;Made-up role {entry['id']} at {token}.&lt;/p&gt;"}
        site.add(f"{GH_API}/{token}/jobs/{entry['id']}?content=true", json=full, headers=JSON)


# ---------------------------------------------------------------- a run on the fake web


class NoStay:
    """A client that drops `stay`, as if the first guard let a hop through (H13 tests the
    second guard: the final-URL check)."""

    def __init__(self, client: PoliteClient) -> None:
        self._client = client

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        return self._client.get(url, accept=accept)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(T0)


@pytest.fixture
def site(clock: FakeClock) -> FakeSite:
    return FakeSite(clock)


@pytest.fixture
def client(clock: FakeClock, site: FakeSite, tmp_path: Path) -> Iterator[PoliteClient]:
    made = ClientFactory(clock, site, tmp_path / "cache")
    yield made()
    made.close_all()


Run = Callable[..., RunSummary]


@pytest.fixture
def run(store_engine: Engine, client: PoliteClient, clock: FakeClock) -> Run:
    """One CLI-style run on the fake web with the real registry; then time passes beyond the
    cache age."""

    def _run(cfg: PipelineConfig, getter: HttpGetter | None = None) -> RunSummary:
        used = getter if getter is not None else client
        summary = run_pipeline(factory(store_engine), cfg, used, clock, user_id=USER_ID)
        clock.advance(BETWEEN_RUNS)
        return summary

    return _run


def old_page_jobs(run: Run, site: FakeSite, cfg: PipelineConfig) -> None:
    """Two careers-page jobs stored by a real careers-page run (so READ_FOR is set)."""
    page = [posting(title, f"U-{i}", f"/c/{i}") for i, title in enumerate(PAGE_TITLES)]
    site.add(
        UMBRELLA["careers_url"], text=jsonld_page(*page), headers={"content-type": "text/html"}
    )
    assert run(cfg).totals["new"] == len(PAGE_TITLES)


def page_sources(session: Session) -> list[dict[str, tuple[int, bool]]]:
    return [sources_of(session, title) for title in PAGE_TITLES]


def feed_job_count(session: Session, kind: str) -> int:
    session.expire_all()
    return int(
        session.scalar(select(func.count(JobSource.id)).where(JobSource.source_kind == kind)) or 0
    )


OPEN_UNCOUNTED = {"careers_page": (0, False)}
CLOSED = {"careers_page": (2, True)}


# ---------------------------------------------------------------- H9: empty is no proof


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_empty_reads_of_a_not_proof_feed_never_count_old_sources(
    run: Run, site: FakeSite, store_db: Session, kind: str
) -> None:
    """H9 (lesson 3, ADR-013 point 3): old sources from a real careers-page run; the company
    is switched to the new feed (may_close true in a test config, so only empty_is_proof is
    under test); 3 complete empty reads leave both old jobs open with no miss."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    serve_feed(site, kind, cfg.sources)
    summaries = [run(cfg) for _ in range(3)]
    assert [summary.totals["closed"] for summary in summaries] == [0, 0, 0]
    assert [line(s, UMBRELLA["slug"])["kind"] for s in summaries] == [kind] * 3
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_empty_reads_of_a_proven_token_never_count_old_sources(
    run: Run, site: FakeSite, store_db: Session, kind: str
) -> None:
    """H9: the token listed a job once (one miss for each old job), then answers empty. The
    empty reads close the token's own job but never add a miss to an old page job."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    (first,) = feed_ids(kind, 1)
    serve_feed(site, kind, cfg.sources, first)
    assert run(cfg).totals["new"] == 1
    serve_feed(site, kind, cfg.sources)
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 1, 0]
    assert page_sources(store_db) == [{"careers_page": (1, False)}] * 2


def test_empty_greenhouse_reads_close_the_old_page_jobs(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """Positive control of H9: the same setup switched to Greenhouse (empty is proof there)
    closes both old page jobs after 2 empty reads. If this fails, the fixture is not armed."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats="greenhouse", ats_token="umbrella")
    serve_greenhouse(site, "umbrella")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 2]
    assert page_sources(store_db) == [CLOSED, CLOSED]


# ---------------------------------------------------------------- H10: may_close false


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_a_feed_that_may_not_close_closes_nothing(
    run: Run, site: FakeSite, store_db: Session, kind: str
) -> None:
    """H10: the shipped config (may_close false). After the switch the feed lists job A, then
    only job B for 3 complete reads: A and both old page jobs stay open with no miss."""
    cfg = make_cfg([UMBRELLA])
    assert not cfg.sources.feeds[kind].may_close  # type: ignore[index]
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    job_a, job_b = feed_ids(kind, 1, 2)
    serve_feed(site, kind, cfg.sources, job_a)
    assert run(cfg).totals["new"] == 1
    serve_feed(site, kind, cfg.sources, job_b)
    summaries = [run(cfg) for _ in range(3)]
    assert [s.totals["closed"] for s in summaries] == [0, 0, 0]
    assert all(line(s, UMBRELLA["slug"])["error_kind"] is None for s in summaries)
    assert sources_of(store_db, job_a) == {kind: (0, False)}
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_a_feed_that_may_close_does_close(
    run: Run, site: FakeSite, store_db: Session, kind: str
) -> None:
    """Positive control of H10: the same reads with may_close true in a test config close the
    old page jobs after 2 reads and job A after 2 reads without it."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    job_a, job_b = feed_ids(kind, 1, 2)
    serve_feed(site, kind, cfg.sources, job_a)
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 2]
    assert page_sources(store_db) == [CLOSED, CLOSED]
    serve_feed(site, kind, cfg.sources, job_b)
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert sources_of(store_db, job_a) == {kind: (2, True)}


# ---------------------------------------------------------------- H13: another company's board


def _elsewhere(kind: str, cfg: SourcesConfig, site: FakeSite) -> None:
    """The feed redirects to another company's board, which lists 3 valid jobs."""
    if kind == "teamtailor":
        other = "https://career.teamtailor.com/jobs.rss"
        items = (teamtailor_item(i, f"Data Engineer {i}", "career.teamtailor.com") for i in "123")
        site.add(other, content=teamtailor_feed(*items).encode(), headers=RSS)
    else:
        other = "https://apply.workable.com/api/v1/widget/accounts/other"
        jobs = [workable_job(f"OTH000{i}X", f"Data Engineer {i}") for i in "123"]
        site.add(other, json={"name": "Other Co", "jobs": jobs}, headers=JSON)
    site.add(feed_url(kind, cfg), status_code=302, headers={"location": other})


@pytest.mark.parametrize("kind", ["teamtailor", "workable"])
def test_a_read_that_ends_on_another_board_stores_and_closes_nothing(
    run: Run, site: FakeSite, store_db: Session, client: PoliteClient, kind: str
) -> None:
    """H13 (lesson 3): the redirect is let through (stay dropped), so only the final-URL check
    stands between the run and another company's jobs. 3 runs: board_not_found, 0 jobs of this
    kind stored, old page jobs untouched (may_close true in a test config, so closing is armed)."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    _elsewhere(kind, cfg.sources, site)
    summaries = [run(cfg, NoStay(client)) for _ in range(3)]
    assert [line(s, UMBRELLA["slug"])["error_kind"] for s in summaries] == ["board_not_found"] * 3
    assert [s.totals["closed"] for s in summaries] == [0, 0, 0]
    assert feed_job_count(store_db, kind) == 0
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]


@pytest.mark.parametrize("kind", ["teamtailor", "workable"])
def test_a_read_of_the_own_board_through_the_same_client_stores_jobs(
    run: Run, site: FakeSite, store_db: Session, client: PoliteClient, kind: str
) -> None:
    """Positive control of H13: the same client and setup, the feed answering itself, stores
    its jobs and counts the old page jobs (the fixture is armed)."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, site, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKENS[kind])
    serve_feed(site, kind, cfg.sources, *feed_ids(kind, 1, 2, 3))
    assert [run(cfg, NoStay(client)).totals["closed"] for _ in range(2)] == [0, 2]
    assert feed_job_count(store_db, kind) == 3


# ---------------------------------------------------------------- H2, H3: confirm_feed


def company_columns(session: Session) -> dict[str, Any]:
    session.expire_all()
    row = session.scalar(select(Company).where(Company.slug == UMBRELLA["slug"]))
    assert row is not None
    return {column.key: getattr(row, column.key) for column in inspect(Company).column_attrs}


def job_source_rows(session: Session) -> list[dict[str, Any]]:
    session.expire_all()
    return [
        {column.key: getattr(row, column.key) for column in inspect(JobSource).column_attrs}
        for row in session.scalars(select(JobSource).order_by(JobSource.id))
    ]


def found_probe(job_count: int = 4) -> FeedProbe:
    return FeedProbe(
        system="greenhouse",
        token="umbrella",
        status="found" if job_count else "empty",
        job_count=job_count,
        board_name="Umbrella Insights",
    )


def umbrella_row(session: Session) -> Company:
    session.expire_all()
    row = session.scalar(select(Company).where(Company.slug == UMBRELLA["slug"]))
    assert row is not None
    return row


def test_confirm_writes_only_the_five_fields_and_no_job_source(
    run: Run, site: FakeSite, store_db: Session
) -> None:
    """H2 (rule 7): the owner confirms a found board. Only ats, ats_token, ats_region,
    check_status and last_error_kind change (updated_at aside); every job-source row and the
    job rows stay exactly as they were, and nothing closes."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    row = umbrella_row(store_db)
    row.detected_system = "custom"
    row.last_error_kind = "no_jobs_found"
    row.ats_region = "eu"
    store_db.commit()
    before, sources_before = company_columns(store_db), job_source_rows(store_db)
    jobs_before = store_db.scalar(select(func.count(Job.id)).where(Job.status == "open"))
    result = confirm_feed(store_db, umbrella_row(store_db), found_probe(), cfg.sources.feeds)
    store_db.commit()
    after = company_columns(store_db)
    changed = {key for key in before if before[key] != after[key]} - {"updated_at"}
    assert changed == {"ats", "ats_token", "ats_region", "check_status", "last_error_kind"}
    assert (after["ats"], after["ats_token"], after["ats_region"]) == (
        "greenhouse",
        "umbrella",
        "global",
    )
    assert (after["check_status"], after["last_error_kind"]) == ("unverified", None)
    assert job_source_rows(store_db) == sources_before
    assert store_db.scalar(select(func.count(Job.id)).where(Job.status == "open")) == jobs_before
    assert result.old_open_jobs == len(PAGE_TITLES)


@pytest.mark.parametrize(
    "probe",
    [
        found_probe(0),
        FeedProbe(system="greenhouse", token="umbrella", status="found", job_count=0),
        FeedProbe(system="greenhouse", token="umbrella", status="found"),
        FeedProbe(system="greenhouse", token="umbrella", status="empty", job_count=0),
    ],
    ids=["empty", "found-with-0-jobs", "found-without-a-count", "empty-status"],
)
def test_an_empty_board_is_never_confirmable(
    run: Run, site: FakeSite, store_db: Session, probe: FeedProbe
) -> None:
    """H3 (design 4.7): a board that lists no jobs is refused and the row is unchanged. The
    "found with 0 jobs" case is what catches a mutant that drops the whole check."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, site, cfg)
    before = company_columns(store_db)
    with pytest.raises(FeedNotConfirmable):
        confirm_feed(store_db, umbrella_row(store_db), probe, cfg.sources.feeds)
    store_db.commit()
    assert company_columns(store_db) == before


# ---------------------------------------------------------------- H1, H7: the CLI feed check

KESTREL = {
    "name": "Kestrel Labs",
    "slug": "kestrel-labs",
    "careers_url": "https://kestrel.example/jobs",
}


@pytest.fixture
def cli_web(
    settings: Settings,
    engine: Engine,
    tmp_path: Path,
    clock: FakeClock,
    site: FakeSite,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[FakeSite]:
    """The CLI with its real adapters (finder_parts) and a finder client built as the CLI
    builds it (finder_http_config) on the fake web. A Greenhouse board kestrel-labs lists 2
    jobs, so the first probe is found."""
    folder = write_config_dir(tmp_path / "config", [KESTREL])
    fix = {"slug": "kestrel-labs", "field": "careers_url", "was": KESTREL["careers_url"]}
    fixes = [{**fix, "now": "https://kestrel.example/jobs/open", "why": "made-up test fix"}]
    (folder / "seed_fixes.yaml").write_text(yaml.safe_dump({"fixes": fixes}), encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    monkeypatch.setattr(cli, "SystemClock", lambda: clock)
    made: list[PoliteClient] = []

    def make(cfg: PipelineConfig) -> PoliteClient:
        made.append(
            PoliteClient(
                finder_http_config(cfg.sources),
                tmp_path / "finder-cache",
                clock,
                transport=httpx.MockTransport(site.handler),
                resolve=public_resolve,
            )
        )
        return made[-1]

    def no_run_client(_cfg: PipelineConfig) -> HttpGetter:
        raise AssertionError("the feed check never builds a run client")

    monkeypatch.setattr(cli, "make_finder_client", make)
    monkeypatch.setattr(cli, "make_client", no_run_client)
    site.add(f"{GH_API}/kestrel-labs", json={"name": "Kestrel Labs"}, headers=JSON)
    jobs = [{"id": n, "title": f"Data Scientist {n}"} for n in (1, 2)]
    site.add(f"{GH_API}/kestrel-labs/jobs", json={"jobs": jobs}, headers=JSON)
    with SessionLocal(bind=engine) as session:
        ensure_default_user(session, USER_ID)
        sync_seeds(session, USER_ID, load_companies())
        session.commit()
    yield site
    for each in made:
        each.close()


def everything(engine: Engine) -> dict[str, Any]:
    """Every column of every company row, and every jobs and job_sources row."""
    with SessionLocal(bind=engine) as session:

        def rows(model: type[Any]) -> list[dict[str, Any]]:
            columns = inspect(model).column_attrs
            ordered = session.scalars(select(model).order_by(model.id))
            return [{c.key: getattr(row, c.key) for c in columns} for row in ordered]

        return {"companies": rows(Company), "jobs": rows(Job), "job_sources": rows(JobSource)}


def lock_rows(engine: Engine) -> list[tuple[str, bool, str]]:
    with SessionLocal(bind=engine) as session:
        runs = session.scalars(select(PipelineRun).order_by(PipelineRun.id))
        return [(r.trigger, r.dry_run, r.status) for r in runs]


def test_the_cli_feed_check_writes_nothing(
    cli_web: FakeSite, engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    """H1 (rule 7), CLI entry: the check finds a board and saves nothing; its only write is
    its own finished dry lock row."""
    before = everything(engine)
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0
    assert "kestrel-labs  greenhouse  kestrel-labs  found  2 jobs" in capsys.readouterr().out
    assert everything(engine) == before
    assert lock_rows(engine) == [("cli", True, "ok")]


def test_the_cli_feed_check_refuses_during_a_run_and_sends_nothing(
    cli_web: FakeSite, engine: Engine, clock: FakeClock
) -> None:
    """H7 (rule 5), CLI entry: a running row -> exit 2 and not one request."""
    with SessionLocal(bind=engine) as session:
        start_run(session, USER_ID, "manual", False, None, clock.now())
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 2
    assert cli_web.calls == []


def test_no_run_can_start_while_the_cli_feed_check_fetches(
    cli_web: FakeSite, engine: Engine, clock: FakeClock
) -> None:
    """H7: during every request of the check, start_run raises RunInProgress."""
    refused: list[bool] = []
    real_handler = cli_web.handler

    def handler(request: httpx.Request) -> httpx.Response:
        with SessionLocal(bind=engine) as other:
            try:
                start_run(other, USER_ID, "manual", False, None, clock.now())
            except RunInProgress:
                refused.append(True)
            else:
                refused.append(False)
        return real_handler(request)

    cli_web.handler = handler  # type: ignore[method-assign]
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0
    assert refused and all(refused), refused
    assert lock_rows(engine) == [("cli", True, "ok")]


def test_seed_fixes_apply_refuses_during_a_run_and_writes_nothing(
    cli_web: FakeSite, engine: Engine, clock: FakeClock
) -> None:
    """H7, seed-fixes entry: --apply during a run exits 2 and writes nothing."""
    with SessionLocal(bind=engine) as session:
        start_run(session, USER_ID, "manual", False, None, clock.now())
    before = everything(engine)
    assert cli.main(["seed-fixes", "--apply"]) == 2
    assert everything(engine) == before
    assert len(lock_rows(engine)) == 1


def test_seed_fixes_apply_writes_when_no_run_is_going(cli_web: FakeSite, engine: Engine) -> None:
    """Positive control of the test above: the same fix is written without a run."""
    assert cli.main(["seed-fixes", "--apply"]) == 0
    with SessionLocal(bind=engine) as session:
        row = session.scalar(select(Company).where(Company.slug == "kestrel-labs"))
        assert row is not None and row.careers_url == "https://kestrel.example/jobs/open"
    assert lock_rows(engine) == [("cli", True, "ok")]


# ---------------------------------------------------------------- H1, H2, H3, H7: the app routes

ROUTE_SLUG = UMBRELLA["slug"]
ROUTE_TITLE = "Machine Learning Engineer"
ROUTE_BOARD = f"{GH_API}/{ROUTE_SLUG}"
IN_PROGRESS = "A run is already in progress."
NOT_CONFIRMABLE = "This board lists no jobs, so it cannot be confirmed."
FIVE = {"ats", "ats_token", "ats_region", "check_status", "last_error_kind"}
ROUTES = ("find-feed", "confirm-feed")


@dataclass
class RouteWeb:
    """The app on the fake web: Umbrella's two careers-page jobs were stored by a real run."""

    app: FastAPI
    api: TestClient
    site: FakeSite
    engine: Engine
    clock: FakeClock
    company_id: int

    def press(self, route: str, api: TestClient | None = None) -> httpx.Response:
        body: dict[str, Any] = {}
        if route == "confirm-feed":
            body = {"system": "greenhouse", "token": ROUTE_SLUG, "region": "global"}
        used = api if api is not None else self.api
        answer: httpx.Response = used.post(f"/api/companies/{self.company_id}/{route}", json=body)
        return answer


@pytest.fixture
def route_web(
    app: FastAPI,
    engine: Engine,
    tmp_path: Path,
    clock: FakeClock,
    site: FakeSite,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[RouteWeb]:
    """The routes keep their own get_feed_finder (BY_KIND, finder_http_config, PoliteClient);
    only the client's transport, DNS and clock are swapped for the fake web."""
    folder = write_config_dir(tmp_path / "route-config", [UMBRELLA])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    made: list[PoliteClient] = []

    def polite(cfg: HttpConfig, cache_dir: Path, _clock: Any) -> PoliteClient:
        made.append(
            PoliteClient(
                cfg,
                cache_dir,
                clock,
                transport=httpx.MockTransport(site.handler),
                resolve=public_resolve,
            )
        )
        return made[-1]

    monkeypatch.setattr(companies_api, "PoliteClient", polite)
    monkeypatch.setattr(companies_api, "SystemClock", lambda: clock)
    runner = ClientFactory(clock, site, tmp_path / "run-cache")
    cfg = make_cfg([UMBRELLA])
    page = [posting(title, f"U-{i}", f"/c/{i}") for i, title in enumerate(PAGE_TITLES)]
    site.add(
        UMBRELLA["careers_url"], text=jsonld_page(*page), headers={"content-type": "text/html"}
    )
    summary = run_pipeline(factory(engine), cfg, runner(), clock, user_id=USER_ID)
    assert summary.totals["new"] == len(PAGE_TITLES)
    clock.advance(BETWEEN_RUNS)
    with SessionLocal(bind=engine) as session:
        row = session.scalar(select(Company).where(Company.slug == ROUTE_SLUG))
        assert row is not None
        company_id = row.id
    site.calls.clear()
    yield RouteWeb(app, app_client(app), site, engine, clock, company_id)
    for each in made:
        each.close()
    runner.close_all()


def press_rows(web: RouteWeb) -> list[tuple[str, bool, str, list[str] | None, bool]]:
    """The run rows the presses left: (trigger, dry_run, status, only, finished)."""
    with SessionLocal(bind=web.engine) as session:
        rows = session.scalars(
            select(PipelineRun).where(PipelineRun.dry_run.is_(True)).order_by(PipelineRun.id)
        )
        return [(r.trigger, r.dry_run, r.status, r.only, r.finished_at is not None) for r in rows]


ONE_FINISHED_PRESS = [("manual", True, "ok", [ROUTE_SLUG], True)]


def umbrella_columns(engine: Engine) -> dict[str, Any]:
    with SessionLocal(bind=engine) as session:
        row = session.scalar(select(Company).where(Company.slug == ROUTE_SLUG))
        assert row is not None
        return {column.key: getattr(row, column.key) for column in inspect(Company).column_attrs}


def test_the_find_feed_route_writes_nothing_but_its_finished_dry_run_row(
    route_web: RouteWeb,
) -> None:
    """H1 (rule 7), route entry: the press finds Umbrella's Greenhouse board through the real
    adapters and client, and changes nothing in companies, jobs or job_sources. Its only write
    is its own finished dry "manual" run row."""
    serve_greenhouse(route_web.site, ROUTE_SLUG, (201, ROUTE_TITLE))
    before = everything(route_web.engine)
    answer = route_web.press("find-feed")
    assert answer.status_code == 200
    probes = answer.json()["probes"]
    assert [(p["system"], p["token"], p["status"], p["job_count"]) for p in probes] == [
        ("greenhouse", ROUTE_SLUG, "found", 1)
    ]
    assert f"{ROUTE_BOARD}/jobs" in route_web.site.urls()  # the real probe asked the real feed
    assert everything(route_web.engine) == before
    assert press_rows(route_web) == ONE_FINISHED_PRESS


def test_the_confirm_route_writes_only_the_five_fields_and_no_job_source(
    route_web: RouteWeb,
) -> None:
    """H2 (rule 7), route entry: the owner posts confirm for a found board. Only ats,
    ats_token, ats_region, check_status and last_error_kind change (updated_at aside); every
    job and job-source row stays exactly as it was."""
    with SessionLocal(bind=route_web.engine) as session:
        row = session.scalar(select(Company).where(Company.slug == ROUTE_SLUG))
        assert row is not None
        row.detected_system = "custom"
        row.check_status = "needs_manual_check"
        row.last_error_kind = "no_jobs_found"
        row.ats_region = "eu"
        session.commit()
    serve_greenhouse(route_web.site, ROUTE_SLUG, (201, ROUTE_TITLE))
    before = everything(route_web.engine)
    answer = route_web.press("confirm-feed")
    assert answer.status_code == 200, answer.text
    assert (answer.json()["old_open_jobs"], answer.json()["may_close"]) == (2, True)
    after = everything(route_web.engine)
    old, new = before["companies"][0], after["companies"][0]
    assert {key for key in old if old[key] != new[key]} - {"updated_at"} == FIVE
    assert (new["ats"], new["ats_token"], new["ats_region"]) == ("greenhouse", ROUTE_SLUG, "global")
    assert (new["check_status"], new["last_error_kind"]) == ("unverified", None)
    assert (after["jobs"], after["job_sources"]) == (before["jobs"], before["job_sources"])
    assert press_rows(route_web) == ONE_FINISHED_PRESS


def _serve_unconfirmable(site: FakeSite, board: str) -> None:
    if board == "empty":
        serve_greenhouse(site, ROUTE_SLUG)
    elif board == "not-found":
        site.add(ROUTE_BOARD, status_code=404, json={"status": 404}, headers=JSON)
    elif board == "unsure":
        site.add(ROUTE_BOARD, status_code=503, text="busy")
    else:  # robots.txt forbids the feed: unsure, never "not there"
        site.add("https://boards-api.greenhouse.io/robots.txt", text="User-agent: *\nDisallow: /\n")


@pytest.mark.parametrize("board", ["empty", "not-found", "unsure", "robots"])
def test_the_confirm_route_refuses_a_board_without_jobs_and_saves_nothing(
    route_web: RouteWeb, board: str
) -> None:
    """H3 (design 4.5 step 4, 4.7), route entry: the route probes the posted board again; an
    empty, not-found or unsure board is refused with 409 and nothing is saved. The lock row of
    the press is finished."""
    _serve_unconfirmable(route_web.site, board)
    before = everything(route_web.engine)
    answer = route_web.press("confirm-feed")
    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert everything(route_web.engine) == before
    assert press_rows(route_web) == ONE_FINISHED_PRESS


@pytest.mark.parametrize("route", ROUTES)
def test_a_route_press_during_a_run_is_409_and_sends_nothing(
    route_web: RouteWeb, route: str
) -> None:
    """H7 (rule 5), route entry: a running row (a CLI run, another process) holds the lock:
    409, not one request, nothing written, no lock row of the press."""
    serve_greenhouse(route_web.site, ROUTE_SLUG, (201, ROUTE_TITLE))
    with SessionLocal(bind=route_web.engine) as session:
        start_run(session, USER_ID, "cli", False, None, route_web.clock.now())
    before = everything(route_web.engine)
    answer = route_web.press(route)
    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert route_web.site.calls == []
    assert everything(route_web.engine) == before
    assert press_rows(route_web) == []


@pytest.mark.parametrize("route", ROUTES)
def test_a_route_press_while_the_app_worker_runs_is_409_and_sends_nothing(
    route_web: RouteWeb, route: str
) -> None:
    """H7, route entry: the app's own worker thread is busy (runner.busy, the cheap check
    before start_run): 409, not one request, no lock row."""
    serve_greenhouse(route_web.site, ROUTE_SLUG, (201, ROUTE_TITLE))
    release = threading.Event()
    worker = route_web.app.state.runner
    assert worker.submit(lambda: release.wait(30))
    try:
        assert worker.busy
        answer = route_web.press(route)
    finally:
        release.set()
        worker.stop(5)
    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert route_web.site.calls == []
    assert press_rows(route_web) == []


SECOND_PRESS_SECONDS = 20  # real seconds; a press that waits this long is a failure


def press_from_another_tab(web: RouteWeb) -> list[int | str]:
    """Both routes pressed from a second tab, in a thread, so a press that is let through and
    then blocks (a mutant without the lock) fails the test instead of hanging it."""
    answers: list[int | str] = []

    def press_both() -> None:
        other_tab = app_client(web.app)
        answers.extend(web.press(each, other_tab).status_code for each in ROUTES)

    thread = threading.Thread(target=press_both, daemon=True)
    thread.start()
    thread.join(SECOND_PRESS_SECONDS)
    return answers if not thread.is_alive() else [*answers, "still waiting"]


@pytest.mark.parametrize("route", ROUTES)
def test_a_route_holds_the_run_lock_while_it_fetches(route_web: RouteWeb, route: str) -> None:
    """H7, route entry: during the first request of the press (fake site hook) a second press
    of either route gets 409, and during every request start_run raises RunInProgress.
    Afterwards the press's lock row is finished and a run can start again."""
    serve_greenhouse(route_web.site, ROUTE_SLUG, (201, ROUTE_TITLE))
    refused: list[bool] = []
    second: list[int | str] = []
    real_handler = route_web.site.handler

    def handler(request: httpx.Request) -> httpx.Response:
        if not refused:  # once, before the run below could take the lock itself
            second.extend(press_from_another_tab(route_web))
        with SessionLocal(bind=route_web.engine) as other:
            try:
                start_run(other, USER_ID, "schedule", False, None, route_web.clock.now())
            except RunInProgress:
                refused.append(True)
            else:
                refused.append(False)
        return real_handler(request)

    route_web.site.handler = handler  # type: ignore[method-assign]
    assert route_web.press(route).status_code == 200
    assert second == [409, 409]
    assert refused and all(refused), refused
    assert press_rows(route_web) == ONE_FINISHED_PRESS
    with SessionLocal(bind=route_web.engine) as session:
        assert start_run(session, USER_ID, "manual", True, None, route_web.clock.now()).id


CRASH_TEXT = "made-up crash in Principal Data Scientist"
CRASH_LINK = "https://leak.example/jobs/9999"


def _crash(request: httpx.Request) -> httpx.Response:
    raise RuntimeError(f"{CRASH_TEXT} at {CRASH_LINK}")


def _connect_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"{CRASH_TEXT} at {CRASH_LINK}", request=request)


@pytest.mark.parametrize("error", [_crash, _connect_error], ids=["crash", "connect-error"])
def test_a_press_that_meets_an_error_answers_in_plain_words_and_logs_no_detail(
    route_web: RouteWeb, caplog: pytest.LogCaptureFixture, error: Callable[..., Any]
) -> None:
    """Design 4.8 and rule 6: the Greenhouse feed raises (a crash of the transport, or a
    connection error) with a job title and a link in its text. Both routes answer in plain
    words (probes "unsure", confirm 409) and no jobhunter log line holds the raw exception
    text, a job title or a link, at DEBUG."""
    route_web.site.add(ROUTE_BOARD, error)
    with caplog.at_level(logging.DEBUG, logger="jobhunter"):
        found = route_web.press("find-feed")
        confirmed = route_web.press("confirm-feed")
    assert found.status_code == 200
    first = found.json()["probes"][0]
    assert (first["system"], first["status"]) == ("greenhouse", "unsure")
    assert CRASH_TEXT not in found.text and "leak.example" not in found.text
    assert (confirmed.status_code, confirmed.json()) == (409, {"detail": NOT_CONFIRMABLE})
    messages = [r.getMessage() for r in caplog.records if r.name.startswith("jobhunter")]
    assert any("feed probe" in m for m in messages)  # the routes did log (the check is armed)
    for message in messages:
        for leak in (CRASH_TEXT, "leak.example", "Principal Data Scientist", "http://", "https://"):
            assert leak not in message, message
        for title in (*PAGE_TITLES, ROUTE_TITLE):
            assert title not in message, message
    assert press_rows(route_web) == ONE_FINISHED_PRESS * 2
