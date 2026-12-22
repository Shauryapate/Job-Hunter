"""UTCDateTime: naive values refused, aware values stored in UTC, reads always aware UTC."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import DateTime, Engine, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session

from alembic import command
from jobhunter.cli import alembic_config
from jobhunter.config import Settings, get_settings
from jobhunter.db.base import Base, UTCDateTime
from jobhunter.db.models import Company, LlmCache, LlmCall, PipelineRun, Resume, User
from jobhunter.db.session import clear_engine_cache, create_db_engine
from jobhunter.main import create_app
from tests.resume.pdf_builder import build_fixture_pdf

IST = timezone(timedelta(hours=5, minutes=30))
SQLITE = sqlite.dialect()
APP_HEADERS = {"X-JobHunter": "1"}
_OFFSET_RE = re.compile(r"(Z|\+00:00)$")


# ---------------------------------------------------------------- the type itself


def test_bind_refuses_a_naive_datetime() -> None:
    with pytest.raises(ValueError, match="naive"):
        UTCDateTime().process_bind_param(datetime(2026, 12, 16, 9, 0), SQLITE)


def test_bind_refuses_a_value_that_is_not_a_datetime() -> None:
    with pytest.raises(TypeError):
        UTCDateTime().process_bind_param(date(2026, 12, 16), SQLITE)  # type: ignore[arg-type]


def test_bind_converts_aware_values_to_utc() -> None:
    local = datetime(2026, 12, 16, 5, 0, tzinfo=IST)
    stored = UTCDateTime().process_bind_param(local, SQLITE)
    assert stored == datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
    assert stored is not None and stored.tzinfo is UTC


def test_none_passes_both_ways() -> None:
    assert UTCDateTime().process_bind_param(None, SQLITE) is None
    assert UTCDateTime().process_result_value(None, SQLITE) is None


def test_result_attaches_utc_to_naive_and_converts_aware() -> None:
    naive = UTCDateTime().process_result_value(datetime(2026, 12, 16, 9, 0), SQLITE)
    assert naive == datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
    assert naive is not None and naive.tzinfo is UTC
    aware = UTCDateTime().process_result_value(datetime(2026, 12, 16, 9, 0, tzinfo=IST), SQLITE)
    assert aware == datetime(2026, 12, 16, 3, 30, tzinfo=UTC)
    assert aware is not None and aware.tzinfo is UTC


def test_sql_type_is_datetime_with_time_zone() -> None:
    column_type = UTCDateTime()
    assert isinstance(column_type.impl, DateTime)
    assert column_type.impl.timezone is True
    assert column_type.compile(dialect=postgresql.dialect()) == "TIMESTAMP WITH TIME ZONE"
    assert column_type.compile(dialect=SQLITE) == "DATETIME"


def test_every_time_column_uses_utc_datetime() -> None:
    time_columns = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, DateTime | UTCDateTime)
    ]
    assert "resumes.confirmed_at" in time_columns
    assert "llm_cache.created_at" in time_columns
    assert "llm_calls.updated_at" in time_columns
    assert "pipeline_runs.heartbeat_at" in time_columns
    wrong = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, DateTime)
    ]
    assert wrong == []


# ---------------------------------------------------------------- through the ORM on SQLite


def test_orm_round_trip_on_sqlite_is_aware_utc(engine: Engine) -> None:
    local = datetime(2026, 12, 16, 5, 0, tzinfo=IST)
    with Session(engine) as session:
        session.add(User(id=7, display_name="Asha Mehta"))
        session.flush()  # no relationship orders the inserts, so the user goes first
        session.add(Company(user_id=7, name="Acme Analytics", slug="acme", last_checked_at=local))
        session.add(LlmCache(cache_key="k" * 64, provider="groq", model="m", response_text="{}"))
        session.add(LlmCall(user_id=7, provider="groq", model="m", task="extract", status="ok"))
        session.commit()
    with engine.connect() as conn:
        raw = conn.execute(text("SELECT last_checked_at FROM companies")).scalar_one()
    assert str(raw).startswith("2026-12-15 23:30:00")  # stored in UTC
    with Session(engine) as session:
        company = session.query(Company).one()
        for value in (
            company.last_checked_at,
            company.created_at,
            session.query(LlmCache).one().created_at,
            session.query(LlmCall).one().updated_at,
        ):
            assert value is not None
            assert value.tzinfo is UTC
        assert company.last_checked_at == local


def test_orm_refuses_a_naive_write(engine: Engine) -> None:
    naive = datetime(2026, 12, 16, 9, 0)
    with Session(engine) as session:
        session.add(User(id=8, display_name="Asha Mehta"))
        session.flush()
        session.add(
            PipelineRun(
                user_id=8, trigger="cli", status="running", started_at=naive, heartbeat_at=naive
            )
        )
        with pytest.raises(StatementError) as caught:
            session.commit()
    assert isinstance(caught.value.orig, ValueError)


def test_comparing_with_an_aware_value_matches_stored_rows(engine: Engine) -> None:
    stamp = datetime(2026, 12, 16, 5, 0, tzinfo=IST)
    with Session(engine) as session:
        session.add(User(id=9, display_name="Asha Mehta", created_at=stamp, updated_at=stamp))
        session.commit()
    with Session(engine) as session:
        same_moment = stamp.astimezone(UTC)
        found = session.query(User).filter(User.created_at == same_moment).one()
        assert found.id == 9


# ---------------------------------------------------------------- the Phase 0 API


@pytest.fixture
def file_app(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    """The real app against a migrated SQLite file, with the made-up resume on disk."""
    url = "sqlite:///" + (tmp_path / "utc.db").as_posix()
    monkeypatch.setenv("JH_DATABASE_URL", url)
    get_settings.cache_clear()
    clear_engine_cache()
    command.upgrade(alembic_config(url), "head")
    folder = get_settings().data_dir / "resume"
    folder.mkdir(parents=True, exist_ok=True)
    build_fixture_pdf(folder / "master_resume.pdf")
    yield TestClient(create_app(), base_url="http://localhost", headers=APP_HEADERS)
    clear_engine_cache()


def _times(body: dict[str, Any]) -> list[str]:
    return [body[key] for key in ("created_at", "updated_at", "confirmed_at") if body[key]]


def test_api_timestamps_carry_a_utc_offset(file_app: TestClient) -> None:
    parsed = file_app.post("/api/resume/parse")
    assert parsed.status_code == 200, parsed.text
    loaded = file_app.get("/api/resume")
    assert loaded.status_code == 200
    confirmed = file_app.post(
        "/api/resume/confirm", json={"expected_updated_at": loaded.json()["updated_at"]}
    )
    assert confirmed.status_code == 200, confirmed.text
    reread = file_app.get("/api/resume").json()
    assert reread["confirmed_at"] is not None
    stamps = [
        stamp
        for body in (parsed.json(), loaded.json(), confirmed.json(), reread)
        for stamp in _times(body)
    ]
    assert len(stamps) == 10  # 2 + 2 + 3 + 3
    assert all(_OFFSET_RE.search(stamp) for stamp in stamps), stamps
    db_engine = create_db_engine(get_settings().database_url)
    try:
        with Session(db_engine) as session:
            row = session.query(Resume).one()
            assert row.confirmed_at is not None and row.confirmed_at.tzinfo is UTC
    finally:
        db_engine.dispose()
