"""Migration 0003: companies, jobs, job_sources, pipeline_runs.

Runs on SQLite always. Set JH_TEST_POSTGRES_URL (a throwaway database, it is wiped) to run the
same tests on PostgreSQL as well; without it those cases are skipped.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, Table, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from jobhunter.cli import alembic_config
from jobhunter.config import Settings
from jobhunter.db.base import Base
from jobhunter.db.models import Company, Job, JobSource, PipelineRun, User
from jobhunter.db.session import create_db_engine

NEW_TABLES = {"companies", "jobs", "job_sources", "pipeline_runs"}
RUNNING_INDEX = "uq_pipeline_runs_one_running_per_user"
SOURCE_UNIQUE = "uq_job_sources_user_id_kind_key_external_id"
NOW = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)
PG_URL = os.environ.get("JH_TEST_POSTGRES_URL", "")


def _table(model: type[Base]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


@pytest.fixture(params=["sqlite", "postgresql"])
def url(request: pytest.FixtureRequest, settings: Settings, tmp_path: Path) -> Iterator[str]:
    if request.param == "sqlite":
        yield "sqlite:///" + (tmp_path / "mig3.db").as_posix()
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


def _add_user(engine: Engine, user_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(_table(User)).values(
                id=user_id, display_name="Ravi Kumar", created_at=NOW, updated_at=NOW
            )
        )


def _run_row(user_id: int, status: str) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "trigger": "manual",
        "status": status,
        "started_at": NOW,
        "heartbeat_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }


def _insert_run(engine: Engine, user_id: int, status: str) -> None:
    with engine.begin() as conn:
        conn.execute(insert(_table(PipelineRun)).values(**_run_row(user_id, status)))


def _insert_job(engine: Engine, user_id: int) -> int:
    values = {
        "user_id": user_id,
        "title": "Data Scientist",
        "company_name": "Acme Analytics",
        "norm_title": "data scientist",
        "norm_company": "acme analytics",
        "location_raw": "Pune, India",
        "country": "IN",
        "workplace": "onsite",
        "url": "https://jobs.example.com/acme/1",
        "canonical_url": "https://jobs.example.com/acme/1",
        "description_text": "Build models.",
        "content_hash": "0" * 64,
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "status": "open",
        "primary_source_kind": "greenhouse",
        "created_at": NOW,
        "updated_at": NOW,
    }
    with engine.begin() as conn:
        result = conn.execute(insert(_table(Job)).values(**values).returning(_table(Job).c.id))
        return int(result.scalar_one())


def _insert_source(engine: Engine, user_id: int, job_id: int, external_id: str) -> None:
    values = {
        "user_id": user_id,
        "job_id": job_id,
        "source_kind": "greenhouse",
        "source_key": "acmeanalytics",
        "external_id": external_id,
        "url": "https://jobs.example.com/acme/1",
        "canonical_url": "https://jobs.example.com/acme/1",
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    with engine.begin() as conn:
        conn.execute(insert(_table(JobSource)).values(**values))


def test_upgrade_creates_the_tables_indexes_and_constraints(engine_at: Engine) -> None:
    inspector = inspect(engine_at)
    assert set(inspector.get_table_names()) >= NEW_TABLES
    jobs_ix = {ix["name"] for ix in inspector.get_indexes("jobs")}
    assert jobs_ix >= {
        "ix_jobs_user_id",
        "ix_jobs_norm_title",
        "ix_jobs_norm_company",
        "ix_jobs_canonical_url",
        "ix_jobs_status",
    }
    source_ix = {ix["name"] for ix in inspector.get_indexes("job_sources")}
    assert source_ix >= {"ix_job_sources_job_id", "ix_job_sources_canonical_url"}
    uniques = {
        uq["name"]: uq["column_names"] for uq in inspector.get_unique_constraints("job_sources")
    }
    assert uniques[SOURCE_UNIQUE] == ["user_id", "source_kind", "source_key", "external_id"]
    company_uniques = {
        uq["name"]: uq["column_names"] for uq in inspector.get_unique_constraints("companies")
    }
    assert company_uniques["uq_companies_user_id_slug"] == ["user_id", "slug"]
    runs_ix = {ix["name"]: ix for ix in inspector.get_indexes("pipeline_runs")}
    assert runs_ix[RUNNING_INDEX]["unique"]
    assert runs_ix[RUNNING_INDEX]["column_names"] == ["user_id"]
    lengths = {c["name"]: getattr(c["type"], "length", None) for c in inspector.get_columns("jobs")}
    assert (
        lengths["url"],
        lengths["canonical_url"],
        lengths["title"],
        lengths["company_name"],
    ) == (
        1000,
        1000,
        300,
        200,
    )


def test_schema_matches_the_models(engine_at: Engine) -> None:
    with engine_at.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_running_index_is_partial(engine_at: Engine) -> None:
    if engine_at.dialect.name == "sqlite":
        query = text("SELECT sql FROM sqlite_master WHERE name = :name")
    else:
        query = text("SELECT indexdef FROM pg_indexes WHERE indexname = :name")
    with engine_at.connect() as conn:
        sql = conn.execute(query, {"name": RUNNING_INDEX}).scalar_one()
    assert "running" in sql
    assert "WHERE" in sql.upper()


def test_one_running_run_per_user(engine_at: Engine) -> None:
    _add_user(engine_at, 2)
    _insert_run(engine_at, 1, "running")
    _insert_run(engine_at, 1, "ok")
    _insert_run(engine_at, 1, "abandoned")
    _insert_run(engine_at, 2, "running")  # another user may run at the same time
    with pytest.raises(IntegrityError):
        _insert_run(engine_at, 1, "running")
    with engine_at.connect() as conn:
        rows = conn.execute(
            select(_table(PipelineRun).c.user_id).where(_table(PipelineRun).c.status == "running")
        ).all()
    assert sorted(row[0] for row in rows) == [1, 2]


def test_duplicate_source_key_is_refused(engine_at: Engine) -> None:
    _add_user(engine_at, 2)
    job_id = _insert_job(engine_at, 1)
    _insert_source(engine_at, 1, job_id, "101")
    _insert_source(engine_at, 1, job_id, "102")
    other_job = _insert_job(engine_at, 2)
    _insert_source(engine_at, 2, other_job, "101")  # same key, other user
    with pytest.raises(IntegrityError):
        _insert_source(engine_at, 1, job_id, "101")


def test_models_work_on_the_migrated_schema_with_defaults(engine_at: Engine) -> None:
    with Session(engine_at) as session:
        company = Company(user_id=1, name="Acme Analytics", slug="acme-analytics")
        session.add(company)
        session.flush()
        job = Job(
            user_id=1,
            company_id=company.id,
            title="Data Scientist",
            company_name="Acme Analytics",
            norm_title="data scientist",
            norm_company="acme analytics",
            location_raw="Pune",
            country="IN",
            workplace="onsite",
            url="https://jobs.example.com/acme/1",
            canonical_url="https://jobs.example.com/acme/1",
            description_text="Build models.",
            content_hash="0" * 64,
            first_seen_at=NOW,
            last_seen_at=NOW,
            status="open",
            primary_source_kind="greenhouse",
        )
        job.sources.append(
            JobSource(
                user_id=1,
                source_kind="greenhouse",
                source_key="acmeanalytics",
                external_id="101",
                url="https://jobs.example.com/acme/1",
                canonical_url="https://jobs.example.com/acme/1",
                first_seen_at=NOW,
                last_seen_at=NOW,
            )
        )
        session.add_all([job, PipelineRun(**_run_row(1, "running"))])
        session.commit()
    with Session(engine_at) as session:
        company = session.scalars(select(Company)).one()
        assert (company.watch, company.check_status, company.origin, company.ats_region) == (
            "active",
            "unverified",
            "seed",
            "global",
        )
        assert company.cities == []
        stored = session.scalars(select(Job)).one()
        assert stored.cities == []
        assert stored.first_seen_at == NOW
        assert stored.first_seen_at.tzinfo is UTC
        assert stored.created_at.tzinfo is UTC
        source = stored.sources[0]
        assert (source.missing_count, source.meta, source.job.id) == (0, {}, stored.id)
        run = session.scalars(select(PipelineRun)).one()
        assert (run.dry_run, run.llm_calls, run.cost_inr, run.only) == (False, 0, 0.0, None)
        assert (run.totals, run.by_source, run.companies, run.errors) == ({}, {}, [], [])
        assert run.heartbeat_at - NOW == timedelta(0)


def test_downgrade_to_0002_and_upgrade_again(url: str, engine_at: Engine) -> None:
    _insert_run(engine_at, 1, "running")
    command.downgrade(alembic_config(url), "0002")
    inspector = inspect(engine_at)
    assert NEW_TABLES.isdisjoint(inspector.get_table_names())
    assert {"users", "resumes", "llm_cache", "llm_calls", "app_settings"} <= set(
        inspector.get_table_names()
    )
    command.upgrade(alembic_config(url), "head")
    assert set(inspect(engine_at).get_table_names()) >= NEW_TABLES
    with engine_at.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
    _insert_run(engine_at, 1, "running")  # the old row is gone with its table
