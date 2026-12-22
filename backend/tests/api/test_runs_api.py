"""GET and POST /api/runs (ARCHITECTURE 12.5). The worker runs inline, so no thread races the
in-memory test database; the executor reads made-up feeds through a FakeGetter."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jobhunter.api.runs import get_run_executor, get_run_worker
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, PipelineRun
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.run import RunWorker, execute_run, start_run
from tests.pipeline.test_run import (
    ACME,
    GH,
    GLOBEX,
    LEVER,
    SECRET_TEXT,
    FakeGetter,
    gh_job,
    lever_job,
    write_config_dir,
)
from tests.sources.conftest import FakeClock

COUNT_KEYS = {
    "companies",
    "companies_ok",
    "companies_needs_check",
    "companies_failed",
    "fetched",
    "kept",
    "skipped_role",
    "skipped_location",
    "skipped_invalid",
    "skipped_expired",
    "new",
    "updated",
    "unchanged",
    "merged",
    "reopened",
    "closed",
}


class InlineWorker(RunWorker):
    """Runs the task in the request thread (tests only)."""

    def __init__(self, busy: bool = False) -> None:
        super().__init__()
        self._fake_busy = busy

    @property
    def busy(self) -> bool:
        return self._fake_busy

    def submit(self, task: Callable[[], None]) -> bool:
        task()
        return True


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", [ACME, GLOBEX])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def getter() -> FakeGetter:
    fake = FakeGetter()
    fake.json(GH.format("acme"), {"jobs": [gh_job(1, "Data Scientist")]})
    fake.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])
    return fake


@pytest.fixture
def executed(app: FastAPI, engine: Engine, getter: FakeGetter) -> list[int]:
    """Wire an inline worker and a real execute_run on the test database."""
    ran: list[int] = []

    def execute(run_id: int, cfg: PipelineConfig, should_stop: Callable[[], bool]) -> None:
        ran.append(run_id)

        def session() -> Session:
            return SessionLocal(bind=engine)

        execute_run(run_id, session, cfg, getter, FakeClock(), should_stop=should_stop)

    app.dependency_overrides[get_run_worker] = InlineWorker
    app.dependency_overrides[get_run_executor] = lambda: execute
    return ran


def running_row(db: Session, minutes_ago: float = 1) -> PipelineRun:
    now = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    return start_run(db, 1, "cli", False, None, now)


# ---------------------------------------------------------------- start


def test_start_a_run_answers_202_and_runs_it_in_the_worker(
    client: TestClient, config_dir: Path, executed: list[int], db: Session
) -> None:
    answer = client.post("/api/runs", json={})
    assert answer.status_code == 202, answer.text
    body = answer.json()
    assert set(body) == {
        "id",
        "trigger",
        "dry_run",
        "status",
        "started_at",
        "finished_at",
        "duration_ms",
        "only",
        "totals",
        "llm_calls",
        "cost_inr",
    }
    assert (body["trigger"], body["dry_run"], body["status"], body["only"]) == (
        "manual",
        False,
        "running",
        None,
    )
    assert set(body["totals"]) == COUNT_KEYS and body["started_at"].endswith("Z")
    assert executed == [body["id"]]
    detail = client.get(f"/api/runs/{body['id']}").json()
    assert detail["status"] == "ok" and detail["totals"]["new"] == 2
    assert detail["finished_at"].endswith("Z") and detail["duration_ms"] >= 0
    assert set(detail["by_source"]) == {"greenhouse", "lever"}
    assert set(detail["by_source"]["lever"]) == COUNT_KEYS
    assert [line["slug"] for line in detail["companies"]] == ["acme-analytics", "globex-labs"]
    assert detail["errors"] == []
    assert SECRET_TEXT not in str(detail)
    assert db.scalar(select(Company.check_status)) == "verified"


def test_a_dry_run_limited_to_one_company(
    client: TestClient, config_dir: Path, executed: list[int], getter: FakeGetter, db: Session
) -> None:
    answer = client.post("/api/runs", json={"dry_run": True, "only": ["Globex-Labs"]})
    assert answer.status_code == 202
    assert answer.json()["only"] == ["globex-labs"] and answer.json()["dry_run"] is True
    assert getter.calls == [LEVER.format("globex", 0, 100)]
    detail = client.get(f"/api/runs/{answer.json()['id']}").json()
    assert detail["totals"]["new"] == 1 and detail["dry_run"] is True
    assert db.scalar(select(Company.id)) is None  # a dry run stores nothing, not even seeds


def test_a_second_run_gives_409(
    client: TestClient, config_dir: Path, executed: list[int], db: Session
) -> None:
    running_row(db)
    answer = client.post("/api/runs", json={})
    assert answer.status_code == 409
    assert answer.json() == {"detail": "A run is already in progress."}
    assert executed == []


def test_a_stale_running_row_does_not_block(
    client: TestClient, config_dir: Path, executed: list[int], db: Session
) -> None:
    old = running_row(db, minutes_ago=16)
    assert client.post("/api/runs", json={}).status_code == 202
    db.expire_all()
    assert db.get(PipelineRun, old.id).status == "abandoned"  # type: ignore[union-attr]


def test_a_busy_worker_gives_409(app: FastAPI, client: TestClient, config_dir: Path) -> None:
    app.dependency_overrides[get_run_worker] = lambda: InlineWorker(busy=True)
    assert client.post("/api/runs", json={}).status_code == 409


@pytest.mark.parametrize(
    ("only", "status"),
    [
        (["no-such-company"], 422),
        (["acme-analytics", "nope"], 422),
        ([], 422),
        (["Not A Slug!"], 422),
        (["acme-analytics"], 202),
    ],
)
def test_only_must_name_known_companies(
    client: TestClient, config_dir: Path, executed: list[int], only: list[str], status: int
) -> None:
    answer = client.post("/api/runs", json={"only": only})
    assert answer.status_code == status, answer.text


def test_an_unknown_slug_is_named_in_the_message(client: TestClient, config_dir: Path) -> None:
    answer = client.post("/api/runs", json={"only": ["no-such-company"]})
    assert answer.json() == {"detail": "Unknown company: no-such-company"}


def test_a_removed_company_cannot_be_run(
    client: TestClient, config_dir: Path, executed: list[int], db: Session
) -> None:
    db.add(Company(user_id=1, name="Acme", slug="acme-analytics", watch="removed"))
    db.commit()
    assert client.post("/api/runs", json={"only": ["acme-analytics"]}).status_code == 422


@pytest.mark.parametrize("name", ["companies", "sources", "roles", "locations"])
def test_a_broken_config_file_gives_500_with_its_name(
    client: TestClient, config_dir: Path, executed: list[int], name: str
) -> None:
    (config_dir / f"{name}.yaml").unlink()
    answer = client.post("/api/runs", json={})
    assert answer.status_code == 500
    assert answer.json() == {"detail": f"config/{name}.yaml is missing or invalid."}
    assert executed == []


def test_unknown_body_fields_give_422(client: TestClient, config_dir: Path) -> None:
    assert client.post("/api/runs", json={"dryrun": True}).status_code == 422


def test_starting_needs_the_app_header(app: FastAPI, config_dir: Path) -> None:
    bare = TestClient(app, base_url="http://localhost")
    assert bare.post("/api/runs", json={}).status_code == 403


def test_the_default_dependencies_come_from_the_app(app: FastAPI) -> None:
    class Request:
        def __init__(self, application: FastAPI) -> None:
            self.app = application

    request: Any = Request(app)
    assert isinstance(get_run_worker(request), RunWorker)
    assert callable(get_run_executor(request))


# ---------------------------------------------------------------- read


def test_no_runs_yet(client: TestClient) -> None:
    assert client.get("/api/runs").json() == []
    assert client.get("/api/runs/1").status_code == 404


def test_the_latest_50_runs_newest_first(client: TestClient, db: Session) -> None:
    base = datetime(2026, 12, 1, tzinfo=UTC)
    for n in range(55):
        db.add(
            PipelineRun(
                user_id=1,
                trigger="schedule",
                status="ok",
                started_at=base + timedelta(hours=n),
                heartbeat_at=base + timedelta(hours=n),
            )
        )
    db.commit()
    runs = client.get("/api/runs").json()
    assert len(runs) == 50
    starts = [run["started_at"] for run in runs]
    assert starts == sorted(starts, reverse=True)
    assert set(runs[0]["totals"]) == COUNT_KEYS and runs[0]["totals"]["new"] == 0


def test_a_running_row_reads_with_zero_counts(client: TestClient, db: Session) -> None:
    run = running_row(db)
    detail = client.get(f"/api/runs/{run.id}").json()
    assert detail["status"] == "running" and detail["finished_at"] is None
    assert detail["by_source"] == {} and detail["companies"] == [] and detail["errors"] == []
