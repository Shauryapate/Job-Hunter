"""pipeline/run.py: the per-feed closing rules of config/sources.yaml `feeds` and the public
run-lock helper finish_lock_run (design 2026-12-23 sections 3.0, 4.6 and 4.8; ADR-013 point 3).

The contract under test:
- may_close false: a read of that feed counts no miss at all, so it closes nothing (its own
  jobs and old sources alike).
- empty_is_proof false: an empty read never counts an old source; while 3 or more jobs are open
  under its key it is not complete for closing; with no job open under its key the company gets
  no_jobs_found (needs a check) and a board found on the careers page is not saved.
- Greenhouse, Lever and Ashby (true, true) close exactly as before; an empty careers page still
  never counts old sources.

The new feeds are fake sources here (their adapters are other tasks), the careers page and
Greenhouse are the real readers on made-up pages through FakeGetter. No network. Every company,
person and posting is made up.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jobhunter.config import get_settings
from jobhunter.db.models import Company, Job, PipelineRun
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline import run as run_module
from jobhunter.pipeline.config import PipelineConfig, SourcesConfig
from jobhunter.pipeline.run import (
    RunInProgress,
    RunSummary,
    abandon_stale_runs,
    finish_lock_run,
    refresh_lock_run,
    run_pipeline,
    start_run,
)
from jobhunter.sources.base import (
    CompanySpec,
    DetectedBoard,
    HttpGetter,
    RawJob,
    SourceKind,
    SourceResult,
)
from tests.pipeline.conftest import USER_ID, make_raw
from tests.pipeline.test_run import (
    T0,
    UMBRELLA,
    FakeGetter,
    count,
    factory,
    gh_board,
    gh_job,
    job_of,
    jsonld_page,
    line,
    make_cfg,
    posting,
    sources_of,
    switch_source,
    write_config_dir,
)
from tests.sources.conftest import FakeClock

NEW_FEEDS = ("pinpoint", "teamtailor", "workable")
TOKEN = "umbrella"
PAGE_TITLES = ("Data Scientist", "Data Analyst")
NOT_PROOF_BUT_MAY_CLOSE = {"empty_is_proof": False, "may_close": True}


class Switch:
    """A source of one kind: the real reader (if any) until .result is set, then that result."""

    def __init__(self, kind: SourceKind, real: Any) -> None:
        self.kind = kind
        self.real = real
        self.result: SourceResult | None = None

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        if self.result is not None:
            return self.result.model_copy(deep=True)
        assert self.real is not None, f"no answer set for {self.kind}"
        result: SourceResult = self.real.fetch(spec, client)
        return result


Switches = dict[str, Switch]


@pytest.fixture
def switches(monkeypatch: pytest.MonkeyPatch) -> Switches:
    """Every source of a run, the careers page and the three new feeds included, as a Switch."""
    made: Switches = {}
    real_build = run_module.build_sources

    def build(cfg: SourcesConfig, matches: Callable[[str], bool]) -> dict[SourceKind, Any]:
        real = real_build(cfg, matches)
        kinds: list[SourceKind] = [*real, "pinpoint", "teamtailor", "workable"]
        sources: dict[SourceKind, Any] = {}
        for kind in kinds:
            switch = made.setdefault(kind, Switch(kind, real.get(kind)))
            switch.real = real.get(kind)
            sources[kind] = switch
        return sources

    monkeypatch.setattr(run_module, "build_sources", build)
    for kind in ("careers_page", "greenhouse", *NEW_FEEDS):
        made[kind] = Switch(kind, None)
    return made


Run = Callable[[PipelineConfig], RunSummary]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(T0)


@pytest.fixture
def getter() -> FakeGetter:
    return FakeGetter()


@pytest.fixture
def run(store_engine: Engine, getter: FakeGetter, clock: FakeClock, switches: Switches) -> Run:
    """One CLI-style run; the clock moves 1 hour after it."""

    def _run(cfg: PipelineConfig) -> RunSummary:
        summary = run_pipeline(factory(store_engine), cfg, getter, clock, user_id=USER_ID)
        clock.advance(3600)
        return summary

    return _run


def feed_job(kind: str, external_id: str, title: str = "Machine Learning Engineer") -> RawJob:
    return make_raw(
        source_kind=kind,
        source_key=TOKEN,
        external_id=external_id,
        title=title,
        company_name="Umbrella Insights",
        location_raw="Bangalore, India",
    )


def complete_read(kind: str, *ids: str) -> SourceResult:
    """A complete, error-free read of a feed that lists these jobs (none: an empty board)."""
    jobs = [feed_job(kind, ident, f"Machine Learning Engineer {ident}") for ident in ids]
    return SourceResult(complete=True, jobs=jobs, seen_external_ids=set(ids), pages_fetched=1)


def old_page_jobs(run: Run, getter: FakeGetter, cfg: PipelineConfig) -> None:
    """Two careers-page jobs stored by a real careers-page run (so READ_FOR is set on them)."""
    page = [posting(title, f"U-{i}", f"/c/{i}") for i, title in enumerate(PAGE_TITLES)]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))
    assert run(cfg).totals["new"] == len(PAGE_TITLES)


def page_sources(session: Session) -> list[dict[str, tuple[int, bool]]]:
    return [sources_of(session, title) for title in PAGE_TITLES]


def company(session: Session) -> Company:
    session.expire_all()
    row = session.scalar(select(Company).where(Company.slug == UMBRELLA["slug"]))
    assert row is not None
    return row


OPEN_UNCOUNTED = {"careers_page": (0, False)}
CLOSED = {"careers_page": (2, True)}


# ---------------------------------------------------------------- may_close


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_a_feed_that_may_not_close_closes_nothing(
    run: Run, getter: FakeGetter, store_db: Session, switches: Switches, kind: str
) -> None:
    """H10 / acceptance 8: complete, non-empty reads of the new feed after a switch, with the
    real config (may_close false). The old page jobs get no miss, and the feed's own job that
    later drops off the feed never closes either."""
    cfg = make_cfg([UMBRELLA])
    assert not cfg.sources.feeds[kind].may_close  # type: ignore[index]
    old_page_jobs(run, getter, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKEN)
    switches[kind].result = complete_read(kind, "f-1")
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    switches[kind].result = complete_read(kind, "f-2")  # f-1 is gone from the feed
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]
    assert sources_of(store_db, "f-1") == {kind: (0, False)}
    assert count(store_db, Job, Job.status == "closed") == 0


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_a_feed_that_may_close_closes_old_page_jobs_after_two_reads(
    run: Run, getter: FakeGetter, store_db: Session, switches: Switches, kind: str
) -> None:
    """Positive control for the test above: the same flow with may_close true in a test config
    closes the old page jobs after 2 reads, and the dropped feed job after 2 more."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, getter, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKEN)
    switches[kind].result = complete_read(kind, "f-1")
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 2, 0]
    assert page_sources(store_db) == [CLOSED, CLOSED]
    switches[kind].result = complete_read(kind, "f-2")
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 1]
    assert job_of(store_db, "f-1").status == "closed"


# ---------------------------------------------------------------- empty_is_proof


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_an_empty_read_of_a_not_proof_feed_never_counts_old_sources(
    run: Run, getter: FakeGetter, store_db: Session, switches: Switches, kind: str
) -> None:
    """H9 / acceptance 7: may_close true in a test config, so only empty_is_proof is under
    test. Three complete empty reads: the old page jobs stay open with no miss, and the company
    needs a check (no_jobs_found) instead of being verified."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, getter, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKEN)
    switches[kind].result = complete_read(kind)
    summaries = [run(cfg) for _ in range(3)]
    assert [summary.totals["closed"] for summary in summaries] == [0, 0, 0]
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]
    last = line(summaries[-1], UMBRELLA["slug"])
    assert (last["kind"], last["status"], last["error_kind"]) == (
        kind,
        "needs_check",
        "no_jobs_found",
    )
    row = company(store_db)
    assert (row.check_status, row.last_error_kind) == ("needs_manual_check", "no_jobs_found")
    assert (row.ats, row.ats_token) == (kind, TOKEN)  # the owner's choice is kept as it was


def test_an_empty_greenhouse_board_still_closes_the_old_page_jobs(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Positive control of H9 in this module: the same setup switched to Greenhouse (empty is
    proof there) closes both page jobs after 2 empty reads, and the company is verified."""
    cfg = make_cfg([UMBRELLA])
    old_page_jobs(run, getter, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats="greenhouse", ats_token=TOKEN)
    gh_board(getter, TOKEN)
    summaries = [run(cfg) for _ in range(2)]
    assert [summary.totals["closed"] for summary in summaries] == [0, 2]
    assert page_sources(store_db) == [CLOSED, CLOSED]
    assert line(summaries[-1], UMBRELLA["slug"])["error_kind"] is None
    assert company(store_db).check_status == "verified"


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_the_default_config_also_gives_no_jobs_found_for_an_empty_new_feed(
    run: Run, store_db: Session, switches: Switches, kind: str
) -> None:
    """With the real config (false, false) an empty read of a new feed is never "verified"."""
    cfg = make_cfg([{**UMBRELLA, "ats": kind, "ats_token": TOKEN}])
    switches[kind].result = complete_read(kind)
    summary = run(cfg)
    assert line(summary, UMBRELLA["slug"])["error_kind"] == "no_jobs_found"
    assert company(store_db).check_status == "needs_manual_check"


def test_an_error_of_a_not_proof_feed_is_kept_as_it_is(
    run: Run, store_db: Session, switches: Switches
) -> None:
    """Only an error-free empty read becomes no_jobs_found; a real error keeps its own kind."""
    cfg = make_cfg([{**UMBRELLA, "ats": "pinpoint", "ats_token": TOKEN}])
    switches["pinpoint"].result = SourceResult(error_kind="board_not_found")
    assert line(run(cfg), UMBRELLA["slug"])["error_kind"] == "board_not_found"
    assert company(store_db).last_error_kind == "board_not_found"


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_jobs_stored_under_the_same_token_still_close_on_empty_reads(
    run: Run, store_db: Session, switches: Switches, kind: str
) -> None:
    """The same-key rule stays: a token that gave jobs before is proven real, so with 2 jobs
    open under it two empty reads close them (may_close true in a test config), and the company
    is not sent to a manual check while jobs are open under the key."""
    cfg = make_cfg(
        [{**UMBRELLA, "ats": kind, "ats_token": TOKEN}], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE}
    )
    switches[kind].result = complete_read(kind, "f-1", "f-2")
    assert run(cfg).totals["new"] == 2
    switches[kind].result = complete_read(kind)
    summaries = [run(cfg) for _ in range(2)]
    assert [summary.totals["closed"] for summary in summaries] == [0, 2]
    assert line(summaries[0], UMBRELLA["slug"])["error_kind"] is None


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_empty_reads_of_a_proven_token_close_its_own_job_but_never_count_old_sources(
    run: Run, getter: FakeGetter, store_db: Session, switches: Switches, kind: str
) -> None:
    """The token gave a job after the switch (one miss for each old page job), then answers
    empty. The empty reads count the token's own job (it closes after 2) but never an old page
    job: those keep their one miss and stay open (may_close true in a test config)."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, getter, cfg)
    switch_source(store_db, UMBRELLA["slug"], ats=kind, ats_token=TOKEN)
    switches[kind].result = complete_read(kind, "f-1")
    assert run(cfg).totals["closed"] == 0
    switches[kind].result = complete_read(kind)
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 1, 0]
    assert job_of(store_db, "f-1").status == "closed"
    assert page_sources(store_db) == [{"careers_page": (1, False)}] * 2


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_an_empty_not_proof_feed_with_three_open_jobs_closes_nothing(
    run: Run, store_db: Session, switches: Switches, kind: str
) -> None:
    """The empty limit for not-proof feeds: 0 jobs while 3 or more are open under the key is
    not complete for closing (the careers-page limit), even with may_close true."""
    cfg = make_cfg(
        [{**UMBRELLA, "ats": kind, "ats_token": TOKEN}], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE}
    )
    switches[kind].result = complete_read(kind, "f-1", "f-2", "f-3")
    assert run(cfg).totals["new"] == 3
    switches[kind].result = complete_read(kind)
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert [sources_of(store_db, ident) for ident in ("f-1", "f-2", "f-3")] == [
        {kind: (0, False)}
    ] * 3


def test_an_empty_greenhouse_board_with_three_open_jobs_still_closes_them(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Positive control of the empty limit: a proof feed has no such limit (unchanged)."""
    acme = {"name": "Umbrella Insights", "slug": UMBRELLA["slug"], "ats": "greenhouse"}
    cfg = make_cfg([{**acme, "ats_token": TOKEN}])
    titles = ("Data Scientist", "Data Analyst", "Data Engineer")
    gh_board(getter, TOKEN, *(gh_job(i, title, token=TOKEN) for i, title in enumerate(titles)))
    assert run(cfg).totals["new"] == 3
    gh_board(getter, TOKEN)
    assert [run(cfg).totals["closed"] for _ in range(2)] == [0, 3]


# ---------------------------------------------------------------- delegated from a careers page


def delegated(kind: str, *ids: str) -> SourceResult:
    """A careers-page read that found a board of this kind with a token and read it."""
    board = DetectedBoard(system=kind, token=TOKEN, url=f"https://{TOKEN}.example/careers")
    return complete_read(kind, *ids).model_copy(update={"detected": board})


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_an_empty_board_found_on_the_careers_page_is_not_saved(
    run: Run, getter: FakeGetter, store_db: Session, switches: Switches, kind: str
) -> None:
    """Acceptance 7: a delegated empty read of a not-proof feed gives no_jobs_found, saves no
    board (ats and token stay empty; the system found is still named) and counts no old page
    job, even with may_close true."""
    cfg = make_cfg([UMBRELLA], feeds={kind: NOT_PROOF_BUT_MAY_CLOSE})
    old_page_jobs(run, getter, cfg)
    switches["careers_page"].result = delegated(kind)
    summaries = [run(cfg) for _ in range(3)]
    assert [summary.totals["closed"] for summary in summaries] == [0, 0, 0]
    assert line(summaries[-1], UMBRELLA["slug"])["error_kind"] == "no_jobs_found"
    row = company(store_db)
    assert (row.ats, row.ats_token, row.detected_system) == (None, None, kind)
    assert row.check_status == "needs_manual_check"
    assert page_sources(store_db) == [OPEN_UNCOUNTED, OPEN_UNCOUNTED]


@pytest.mark.parametrize("kind", NEW_FEEDS)
def test_a_board_with_jobs_found_on_the_careers_page_is_saved(
    run: Run, store_db: Session, switches: Switches, kind: str
) -> None:
    """Control for the test above: the same delegated read with a job saves the board."""
    cfg = make_cfg([UMBRELLA])
    switches["careers_page"].result = delegated(kind, "f-1")
    assert line(run(cfg), UMBRELLA["slug"])["error_kind"] is None
    row = company(store_db)
    assert (row.ats, row.ats_token, row.check_status) == (kind, TOKEN, "verified")


# ---------------------------------------------------------------- careers page (regression)


def test_an_empty_careers_page_still_never_counts_old_sources(
    run: Run, getter: FakeGetter, store_db: Session
) -> None:
    """Regression: the company moves from Greenhouse to its careers page; complete page reads
    with 0 jobs never count the old board job."""
    cfg = make_cfg([{**UMBRELLA, "careers_url": None, "ats": "greenhouse", "ats_token": TOKEN}])
    gh_board(getter, TOKEN, gh_job(1, "Data Scientist", token=TOKEN))
    run(cfg)
    page = UMBRELLA["careers_url"]
    switch_source(store_db, UMBRELLA["slug"], ats=None, ats_token=None, careers_url=page)
    getter.html(page, jsonld_page(posting("Data Analyst", "U-9", "/c/9", valid="2020-01-01")))
    assert [run(cfg).totals["closed"] for _ in range(3)] == [0, 0, 0]
    assert sources_of(store_db, "1") == {"greenhouse": (0, False)}


# ---------------------------------------------------------------- finish_lock_run


def test_finish_lock_run_finishes_the_row_and_frees_the_lock(store_db: Session) -> None:
    lock = start_run(store_db, USER_ID, "manual", True, ["umbrella-insights"], T0)
    with pytest.raises(RunInProgress):
        start_run(store_db, USER_ID, "manual", False, None, T0)
    later = T0 + timedelta(seconds=7)
    finish_lock_run(store_db, lock, later)
    store_db.expire_all()
    row = store_db.get(PipelineRun, lock.id)
    assert row is not None
    assert (row.status, row.finished_at, row.heartbeat_at, row.duration_ms) == (
        "ok",
        later,
        later,
        7000,
    )
    assert row.dry_run and row.totals["fetched"] == 0  # a lock row reads and stores nothing
    assert start_run(store_db, USER_ID, "manual", False, None, later).status == "running"


def test_finish_lock_run_takes_another_status(store_db: Session) -> None:
    lock = start_run(store_db, USER_ID, "cli", True, None, T0)
    finish_lock_run(store_db, lock, T0, status="failed")
    store_db.expire_all()
    assert store_db.get(PipelineRun, lock.id).status == "failed"  # type: ignore[union-attr]


def test_finish_lock_run_leaves_a_row_that_is_no_longer_running_alone(store_db: Session) -> None:
    """A lock row abandoned meanwhile (a stale heartbeat) is not turned back into "ok", and a
    newer run's row is never touched."""
    stale = start_run(store_db, USER_ID, "manual", True, None, T0)
    newer = start_run(store_db, USER_ID, "manual", False, None, T0 + timedelta(minutes=16))
    finish_lock_run(store_db, stale, T0 + timedelta(minutes=17))
    store_db.expire_all()
    assert store_db.get(PipelineRun, stale.id).status == "abandoned"  # type: ignore[union-attr]
    assert store_db.get(PipelineRun, newer.id).status == "running"  # type: ignore[union-attr]


def test_start_run_without_an_age_takes_run_stale_minutes_from_config(
    store_db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """start_run has no age in code. Left out, it reads run.stale_minutes from
    config/sources.yaml: with 60 there, a run 20 minutes old still holds the lock (the old code
    age of 15 abandoned it), and one 61 minutes old is abandoned."""
    folder = write_config_dir(tmp_path / "config", None)
    path = folder / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["run"]["stale_minutes"] = 60
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    try:
        live = start_run(store_db, USER_ID, "schedule", False, None, T0, stale_minutes=60)

        with pytest.raises(RunInProgress):
            start_run(store_db, USER_ID, "manual", True, None, T0 + timedelta(minutes=20))
        store_db.expire_all()
        assert store_db.get(PipelineRun, live.id).status == "running"  # type: ignore[union-attr]

        start_run(store_db, USER_ID, "manual", True, None, T0 + timedelta(minutes=61))
        store_db.expire_all()
        assert store_db.get(PipelineRun, live.id).status == "abandoned"  # type: ignore[union-attr]
    finally:
        get_settings.cache_clear()  # later tests read their own config dir again


def test_refresh_lock_run_keeps_the_lock_and_changes_only_the_heartbeat(
    store_db: Session,
) -> None:
    lock = start_run(store_db, USER_ID, "cli", True, None, T0, stale_minutes=15)
    refresh_lock_run(store_db, lock, T0 + timedelta(minutes=14))
    assert (lock.status, lock.heartbeat_at) == ("running", T0 + timedelta(minutes=14))
    assert (lock.started_at, lock.finished_at) == (T0, None)
    with pytest.raises(RunInProgress):  # 20 minutes after the start, 6 after the heartbeat
        start_run(
            store_db, USER_ID, "manual", False, None, T0 + timedelta(minutes=20), stale_minutes=15
        )


def test_refresh_lock_run_never_takes_a_lost_lock_back(
    store_engine: Engine, store_db: Session
) -> None:
    """The caller's copy still says running, but another process marked the row abandoned: it
    stays as that process left it."""
    lock = start_run(store_db, USER_ID, "cli", True, None, T0)
    _abandon_elsewhere(store_engine, lock.id)
    assert lock.status == "running"
    refresh_lock_run(store_db, lock, T0 + timedelta(minutes=32))
    assert (lock.status, lock.heartbeat_at) == ("abandoned", T0)


def _abandon_elsewhere(engine: Engine, lock_id: int) -> None:
    """Another process: start_run or app start marks the stale lock row abandoned."""
    with SessionLocal(bind=engine) as other:
        assert abandon_stale_runs(other, T0 + timedelta(minutes=31), stale_minutes=30) == 1


def _finish_elsewhere(engine: Engine, lock_id: int) -> None:
    """Another process finished the same row already (its own copy, its own commit)."""
    with SessionLocal(bind=engine) as other:
        row = other.get(PipelineRun, lock_id)
        assert row is not None
        finish_lock_run(other, row, T0 + timedelta(seconds=3), status="failed")


@pytest.mark.parametrize(
    ("change_elsewhere", "stored"),
    [
        (_abandon_elsewhere, ("abandoned", T0)),
        (_finish_elsewhere, ("failed", T0 + timedelta(seconds=3))),
    ],
    ids=["abandoned", "finished"],
)
def test_finish_lock_run_reads_the_database_not_the_sessions_copy(
    store_engine: Engine,
    store_db: Session,
    change_elsewhere: Callable[[Engine, int], None],
    stored: tuple[str, Any],
) -> None:
    """The session keeps its loaded copy after a commit (expire_on_commit=False),
    and that copy still says running. A row another session marked abandoned (or finished)
    meanwhile stays exactly as that session left it; "ok" is never written over it."""
    lock = start_run(store_db, USER_ID, "manual", True, ["umbrella-insights"], T0)
    change_elsewhere(store_engine, lock.id)
    assert lock.status == "running"  # the stale copy this session still holds

    finish_lock_run(store_db, lock, T0 + timedelta(minutes=32))

    with SessionLocal(bind=store_engine) as check:
        row = check.get(PipelineRun, lock.id)
        assert row is not None
        assert (row.status, row.finished_at) == stored
    assert (lock.status, lock.finished_at) == stored  # the caller's copy shows the database


def test_finish_lock_run_leaves_the_callers_copy_as_stored(store_db: Session) -> None:
    """No expire_all needed: after the finish, the run the caller holds says what is stored."""
    lock = start_run(store_db, USER_ID, "cli", True, None, T0)
    finish_lock_run(store_db, lock, T0 + timedelta(seconds=2), status="partial")
    assert (lock.status, lock.heartbeat_at, lock.duration_ms) == (
        "partial",
        T0 + timedelta(seconds=2),
        2000,
    )
