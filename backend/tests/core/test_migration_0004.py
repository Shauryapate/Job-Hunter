"""Migration 0004: the tracker_entries table (keep or skip per job).

Runs on SQLite always. Set JH_TEST_POSTGRES_URL (a throwaway database, it is wiped) to run the
same tests on PostgreSQL as well; without it those cases are skipped.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, Table, delete, func, insert, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from jobhunter.cli import alembic_config
from jobhunter.config import Settings
from jobhunter.db.base import Base
from jobhunter.db.models import Job, TrackerEntry
from jobhunter.db.session import create_db_engine
from jobhunter.tracker.decisions import queue_conditions, queue_order

TABLE = "tracker_entries"
UNIQUE = "uq_tracker_entries_user_id_job_id"
NOW = datetime(2026, 12, 22, 4, 30, tzinfo=UTC)
PG_URL = os.environ.get("JH_TEST_POSTGRES_URL", "")
COLUMNS = {
    "id",
    "user_id",
    "created_at",
    "updated_at",
    "job_id",
    "decision",
    "tracker_status",
    "decided_at",
    "tracker_status_changed_at",
}


def _table(model: type[Base]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


@pytest.fixture(params=["sqlite", "postgresql"])
def url(request: pytest.FixtureRequest, settings: Settings, tmp_path: Path) -> Iterator[str]:
    if request.param == "sqlite":
        yield "sqlite:///" + (tmp_path / "mig4.db").as_posix()
        return
    if not PG_URL:
        pytest.skip("JH_TEST_POSTGRES_URL is not set")
    command.downgrade(alembic_config(PG_URL), "base")
    yield PG_URL
    command.downgrade(alembic_config(PG_URL), "base")


@pytest.fixture
def engine_at(url: str) -> Iterator[Engine]:
    command.upgrade(alembic_config(url), "head")
    engine = create_db_engine(url)
    yield engine
    engine.dispose()


def _insert_job(engine: Engine, tier: int | None = 1, first_seen_at: datetime = NOW) -> int:
    values = {
        "user_id": 1,
        "title": "Data Scientist",
        "company_name": "Acme Analytics",
        "norm_title": "data scientist",
        "norm_company": "acme analytics",
        "location_raw": "Pune, India",
        "cities": ["Pune"],
        "country": "IN",
        "workplace": "onsite",
        "location_tier": tier,
        "url": "https://jobs.example.com/acme/1",
        "canonical_url": "https://jobs.example.com/acme/1",
        "description_text": "Build models.",
        "content_hash": "0" * 64,
        "first_seen_at": first_seen_at,
        "last_seen_at": first_seen_at,
        "status": "open",
        "primary_source_kind": "greenhouse",
        "created_at": NOW,
        "updated_at": NOW,
    }
    with engine.begin() as conn:
        result = conn.execute(insert(_table(Job)).values(**values).returning(_table(Job).c.id))
        return int(result.scalar_one())


def _insert_entry(engine: Engine, job_id: int) -> None:
    values = {
        "user_id": 1,
        "job_id": job_id,
        "decision": "skip",
        "decided_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    with engine.begin() as conn:
        conn.execute(insert(_table(TrackerEntry)).values(**values))


def _job_count(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(_table(Job))).scalar_one()


def test_upgrade_creates_the_table_its_index_and_constraints(engine_at: Engine) -> None:
    inspector = inspect(engine_at)
    assert {c["name"] for c in inspector.get_columns(TABLE)} == COLUMNS
    nullable = {c["name"]: c["nullable"] for c in inspector.get_columns(TABLE)}
    assert (nullable["tracker_status"], nullable["tracker_status_changed_at"]) == (True, True)
    assert not any(
        v for k, v in nullable.items() if k not in {"tracker_status", "tracker_status_changed_at"}
    )
    indexes = {
        ix["name"]: ix["column_names"]
        for ix in inspector.get_indexes(TABLE)
        if "duplicates_constraint" not in ix  # PostgreSQL lists the unique key's index too
    }
    assert indexes == {"ix_tracker_entries_user_id": ["user_id"]}
    uniques = {uq["name"]: uq["column_names"] for uq in inspector.get_unique_constraints(TABLE)}
    assert uniques == {UNIQUE: ["user_id", "job_id"]}
    keys = {
        fk["name"]: (fk["constrained_columns"], fk["referred_table"], fk["options"].get("ondelete"))
        for fk in inspector.get_foreign_keys(TABLE)
    }
    assert keys == {
        "fk_tracker_entries_user_id_users": (["user_id"], "users", None),
        "fk_tracker_entries_job_id_jobs": (["job_id"], "jobs", None),  # no ON DELETE CASCADE
    }
    assert inspector.get_pk_constraint(TABLE)["constrained_columns"] == ["id"]


def test_schema_matches_the_models(engine_at: Engine) -> None:
    with engine_at.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_a_second_row_for_the_same_user_and_job_is_refused(engine_at: Engine) -> None:
    job_id = _insert_job(engine_at)
    _insert_entry(engine_at, job_id)
    with pytest.raises(IntegrityError):
        _insert_entry(engine_at, job_id)


def test_a_row_for_a_job_that_does_not_exist_is_refused(engine_at: Engine) -> None:
    with pytest.raises(IntegrityError):
        _insert_entry(engine_at, 9999)


def test_deleting_a_job_that_has_an_entry_is_refused(engine_at: Engine) -> None:
    job_id = _insert_job(engine_at)
    _insert_entry(engine_at, job_id)
    with pytest.raises(IntegrityError), engine_at.begin() as conn:
        conn.execute(delete(_table(Job)).where(_table(Job).c.id == job_id))
    assert _job_count(engine_at) == 1


def test_the_model_writes_and_reads_a_row_with_aware_utc_times(engine_at: Engine) -> None:
    job_id = _insert_job(engine_at)
    later = NOW + timedelta(minutes=5)
    with Session(engine_at) as session:
        session.add(
            TrackerEntry(
                user_id=1,
                job_id=job_id,
                decision="keep",
                tracker_status="saved",
                decided_at=NOW,
                tracker_status_changed_at=later,
            )
        )
        session.commit()
    with Session(engine_at) as session:
        entry = session.scalars(select(TrackerEntry)).one()
        assert (entry.decision, entry.tracker_status) == ("keep", "saved")
        assert (entry.decided_at, entry.tracker_status_changed_at) == (NOW, later)
        for value in (entry.decided_at, entry.tracker_status_changed_at, entry.created_at):
            assert value is not None and value.tzinfo is UTC


def test_the_queue_order_puts_an_unknown_tier_last_on_this_database(engine_at: Engine) -> None:
    newer = NOW + timedelta(days=1)
    ids = {
        "null": _insert_job(engine_at, tier=None, first_seen_at=newer),
        "3": _insert_job(engine_at, tier=3, first_seen_at=newer),
        "1-old": _insert_job(engine_at, tier=1),
        "2": _insert_job(engine_at, tier=2, first_seen_at=newer),
        "1-new-a": _insert_job(engine_at, tier=1, first_seen_at=newer),
        "1-new-b": _insert_job(engine_at, tier=1, first_seen_at=newer),
    }
    decided = _insert_job(engine_at, tier=1, first_seen_at=newer)
    _insert_entry(engine_at, decided)
    statement = select(Job.id).where(*queue_conditions(1)).order_by(*queue_order())
    with Session(engine_at) as session:
        order = list(session.scalars(statement))
    assert order == [ids[k] for k in ("1-new-b", "1-new-a", "1-old", "2", "3", "null")]


def test_downgrade_to_0003_and_upgrade_again(url: str, engine_at: Engine) -> None:
    job_id = _insert_job(engine_at)
    _insert_entry(engine_at, job_id)
    command.downgrade(alembic_config(url), "0003")
    inspector = inspect(engine_at)
    assert TABLE not in inspector.get_table_names()
    assert {"jobs", "job_sources", "companies", "pipeline_runs"} <= set(inspector.get_table_names())
    assert _job_count(engine_at) == 1
    command.upgrade(alembic_config(url), "head")
    assert TABLE in inspect(engine_at).get_table_names()
    with engine_at.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    _insert_entry(engine_at, job_id)  # the old entry went with its table, so this is no clash
