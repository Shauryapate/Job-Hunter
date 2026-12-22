"""pipeline/scheduler.py and the scheduler in the app lifespan (ARCHITECTURE 12.2 "Scheduler").

Times are fixed values, never the wall clock: 07:30 in Asia/Kolkata is 02:00 UTC.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import jobhunter.main as main_module
from jobhunter.config import Settings, get_settings
from jobhunter.db.base import Base
from jobhunter.db.models import PipelineRun
from jobhunter.db.session import SessionLocal, clear_engine_cache, get_engine
from jobhunter.main import create_app, scheduled_start
from jobhunter.pipeline.config import ScheduleConfig
from jobhunter.pipeline.run import RunWorker, start_run
from jobhunter.pipeline.scheduler import (
    CATCH_UP_JOB_ID,
    DAILY_JOB_ID,
    add_catch_up,
    build_scheduler,
    catch_up_due,
    daily_trigger,
    todays_run_time,
)
from tests.api.app_client import APP_BASE_URL, APP_HEADERS
from tests.pipeline.test_run import ACME, write_config_dir

RUN_TIME_UTC = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)  # 07:30 IST


def schedule(**overrides: Any) -> ScheduleConfig:
    data: dict[str, Any] = {
        "enabled": True,
        "daily_time": "07:30",
        "timezone": "Asia/Kolkata",
        "catch_up_on_start": True,
        "startup_delay_seconds": 60,
    }
    data.update(overrides)
    return ScheduleConfig.model_validate(data)


def _noop(_trigger: str) -> None:
    return None


# ---------------------------------------------------------------- the cron job


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 16, 0, 0, tzinfo=UTC), RUN_TIME_UTC),
        (datetime(2026, 12, 16, 1, 59, tzinfo=UTC), RUN_TIME_UTC),
        (datetime(2026, 12, 16, 2, 1, tzinfo=UTC), RUN_TIME_UTC + timedelta(days=1)),
        (datetime(2026, 12, 15, 21, 0, tzinfo=UTC), RUN_TIME_UTC),  # 02:30 IST on the 16th
    ],
)
def test_the_daily_run_is_at_07_30_in_india(now: datetime, expected: datetime) -> None:
    fire = daily_trigger(schedule()).get_next_fire_time(None, now)
    assert fire == expected
    assert fire.utcoffset() == timedelta(hours=5, minutes=30)


def test_another_zone_and_time_are_read_from_config() -> None:
    cfg = schedule(daily_time="18:05", timezone="Europe/Berlin")
    fire = daily_trigger(cfg).get_next_fire_time(None, datetime(2026, 12, 16, tzinfo=UTC))
    assert fire == datetime(2026, 12, 16, 17, 5, tzinfo=UTC)


def test_build_scheduler_has_one_safe_daily_job_and_is_not_started() -> None:
    calls: list[str] = []
    scheduler = build_scheduler(schedule(), calls.append)
    assert not scheduler.running
    (job,) = scheduler.get_jobs()
    assert job.id == DAILY_JOB_ID and job.args == ("schedule",)
    assert (job.max_instances, job.coalesce, job.misfire_grace_time) == (1, True, 3600)
    job.func(*job.args)
    assert calls == ["schedule"]


# ---------------------------------------------------------------- catch-up


def test_todays_run_time_uses_the_local_date() -> None:
    late_evening_utc = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)  # 01:30 IST on the 17th
    assert todays_run_time(late_evening_utc, schedule()) == RUN_TIME_UTC + timedelta(days=1)


@pytest.mark.parametrize(
    ("last", "now", "expected"),
    [
        (None, RUN_TIME_UTC - timedelta(minutes=1), False),  # not time yet: the cron will run
        (None, RUN_TIME_UTC, True),
        (None, RUN_TIME_UTC + timedelta(hours=5), True),
        (RUN_TIME_UTC - timedelta(days=1), RUN_TIME_UTC + timedelta(hours=1), True),
        (RUN_TIME_UTC - timedelta(minutes=1), RUN_TIME_UTC + timedelta(hours=1), True),
        (RUN_TIME_UTC, RUN_TIME_UTC + timedelta(hours=1), False),
        (RUN_TIME_UTC + timedelta(minutes=30), RUN_TIME_UTC + timedelta(hours=1), False),
    ],
)
def test_catch_up_due(last: datetime | None, now: datetime, expected: bool) -> None:
    assert catch_up_due(last, now, schedule()) is expected


def test_catch_up_off_never_runs() -> None:
    assert not catch_up_due(
        None, RUN_TIME_UTC + timedelta(hours=3), schedule(catch_up_on_start=False)
    )


def test_add_catch_up_schedules_one_run_after_the_delay() -> None:
    scheduler = build_scheduler(schedule(), _noop)
    now = RUN_TIME_UTC + timedelta(hours=1)
    assert add_catch_up(scheduler, schedule(), _noop, None, now)
    job = scheduler.get_job(CATCH_UP_JOB_ID)
    assert job is not None and job.args == ("schedule",)
    assert job.trigger.run_date == now + timedelta(seconds=60)
    assert not add_catch_up(scheduler, schedule(), _noop, now, now)


# ---------------------------------------------------------------- in the app


def test_tests_switch_the_scheduler_off(settings: Settings) -> None:
    assert settings.scheduler_enabled is False


def test_the_scheduler_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("JH_SCHEDULER_ENABLED", raising=False)
    assert Settings().scheduler_enabled is True


def _never_execute(run_id: int, _cfg: object, _stop: object) -> None:
    raise AssertionError(f"a lifespan test started real run {run_id}")


@pytest.fixture(autouse=True)
def _no_real_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scheduled job that fires during a test must never reach the real polite client."""
    monkeypatch.setattr(main_module, "default_executor", _never_execute)


@pytest.fixture
def live_app(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Settings for a lifespan test: a SQLite file with every table, and a config folder."""
    folder = write_config_dir(tmp_path / "config", [ACME])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    monkeypatch.setenv("JH_DATABASE_URL", f"sqlite:///{tmp_path / 'app.db'}")
    get_settings.cache_clear()
    clear_engine_cache()
    Base.metadata.create_all(get_engine())
    yield folder
    clear_engine_cache()


def _client() -> TestClient:
    return TestClient(create_app(), base_url=APP_BASE_URL, headers=APP_HEADERS)


def test_the_lifespan_starts_and_stops_the_scheduler(
    live_app: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    # Run time 00:00 UTC has always passed today; the catch-up fires an hour from the real now,
    # so nothing fires while the test runs.
    text = (live_app / "sources.yaml").read_text(encoding="utf-8")
    text = text.replace('daily_time: "07:30"', 'daily_time: "00:00"')
    text = text.replace("timezone: Asia/Kolkata", "timezone: UTC")
    text = text.replace("startup_delay_seconds: 60", "startup_delay_seconds: 3600")
    (live_app / "sources.yaml").write_text(text, encoding="utf-8")
    with _client() as client:
        scheduler = client.app.state.scheduler  # type: ignore[attr-defined]
        assert scheduler is not None and scheduler.running
        assert {job.id for job in scheduler.get_jobs()} == {DAILY_JOB_ID, CATCH_UP_JOB_ID}
        catch_up = scheduler.get_job(CATCH_UP_JOB_ID)
        assert catch_up.next_run_time > datetime.now(UTC) + timedelta(minutes=50)
        assert client.get("/api/health").status_code == 200
    assert not scheduler.running


def test_no_catch_up_when_todays_run_already_started(
    live_app: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    with SessionLocal(bind=get_engine()) as session:
        from jobhunter.db.session import ensure_default_user

        ensure_default_user(session, 1)
        run = start_run(session, 1, "schedule", False, None, RUN_TIME_UTC)
        run.status = "ok"
        session.commit()
    monkeypatch.setattr(main_module, "utcnow", lambda: RUN_TIME_UTC + timedelta(hours=1))
    with _client() as client:
        jobs = client.app.state.scheduler.get_jobs()  # type: ignore[attr-defined]
        assert [job.id for job in jobs] == [DAILY_JOB_ID]


def test_the_scheduler_stays_off_when_disabled(live_app: Path) -> None:
    with _client() as client:
        assert client.app.state.scheduler is None  # type: ignore[attr-defined]


def test_schedule_enabled_false_in_config_keeps_it_off(
    live_app: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    text = (live_app / "sources.yaml").read_text(encoding="utf-8")
    (live_app / "sources.yaml").write_text(text.replace("  enabled: true", "  enabled: false"))
    with _client() as client:
        assert client.app.state.scheduler is None  # type: ignore[attr-defined]


def test_a_broken_companies_file_keeps_the_app_up_without_a_scheduler(
    live_app: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    (live_app / "companies.yaml").write_text("companies:\n- name: [", encoding="utf-8")
    caplog.set_level(logging.INFO, logger="jobhunter")
    with _client() as client:
        assert client.app.state.scheduler is None  # type: ignore[attr-defined]
        assert client.get("/api/jobs").status_code == 200
        assert client.get("/api/companies").status_code == 200
        answer = client.post("/api/runs", json={"dry_run": True})
        assert answer.status_code == 500
        assert answer.json() == {"detail": "config/companies.yaml is missing or invalid."}
    lines = [r for r in caplog.records if r.getMessage().startswith("job finder not scheduled")]
    assert len(lines) == 1 and "companies.yaml" in lines[0].getMessage()


def test_stale_runs_are_abandoned_at_start_up(live_app: Path) -> None:
    with SessionLocal(bind=get_engine()) as session:
        from jobhunter.db.session import ensure_default_user

        ensure_default_user(session, 1)
        start_run(session, 1, "manual", False, None, RUN_TIME_UTC - timedelta(days=1))
    with _client():
        pass
    with SessionLocal(bind=get_engine()) as session:
        assert session.scalar(select(PipelineRun.status)) == "abandoned"


def test_start_up_survives_a_database_without_tables(
    settings: Settings, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    with _client() as client:
        assert client.app.state.scheduler is not None  # type: ignore[attr-defined]
    assert "could not check for stale runs" in caplog.text
    assert "catch-up check skipped" in caplog.text


def test_shutdown_reports_a_run_that_did_not_stop(
    live_app: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(RunWorker, "stop", lambda self, timeout: False)
    with _client():
        pass
    assert "it will show as abandoned" in caplog.text


# ---------------------------------------------------------------- the scheduled start


def test_scheduled_start_launches_a_schedule_run(live_app: Path) -> None:
    app = create_app()
    started: list[int] = []
    app.state.run_executor = lambda run_id, cfg, stop: started.append(run_id)
    with SessionLocal(bind=get_engine()) as session:
        from jobhunter.db.session import ensure_default_user

        ensure_default_user(session, 1)
    scheduled_start(app, "schedule")
    app.state.runner.stop(5)
    with SessionLocal(bind=get_engine()) as session:
        row = session.scalar(select(PipelineRun))
        assert row is not None and row.trigger == "schedule" and not row.dry_run
    assert started == [row.id]


def test_scheduled_start_skips_while_a_run_is_going(
    live_app: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="jobhunter")
    app = create_app()
    with SessionLocal(bind=get_engine()) as session:
        from jobhunter.db.session import ensure_default_user

        ensure_default_user(session, 1)
        start_run(session, 1, "manual", False, None, datetime.now(UTC))
    scheduled_start(app, "schedule")
    assert "a run is already in progress" in caplog.text


def test_scheduled_start_never_raises(
    live_app: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app()
    (live_app / "roles.yaml").write_text("families: {}", encoding="utf-8")
    scheduled_start(app, "schedule")
    assert "scheduled run skipped: config/roles.yaml" in caplog.text

    def boom(*_args: Any) -> None:
        raise RuntimeError("bug")

    write_config_dir(live_app, [ACME])
    monkeypatch.setattr(main_module, "launch_run", boom)
    scheduled_start(app, "schedule")
    assert "scheduled run not started (RuntimeError)" in caplog.text
