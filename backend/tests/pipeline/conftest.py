"""Shared helpers for the pipeline tests: the real role, location and source config, a SQLite
database in tmp_path, a RawJob factory and an `ingest` helper (normalise, find_match, upsert).

Every company, person and posting here is made up.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine
from sqlalchemy.orm import Session

import jobhunter.db.models  # noqa: F401  (registers all tables on Base.metadata)
from jobhunter.db.base import Base
from jobhunter.db.models import Company, User
from jobhunter.db.session import SessionLocal, create_db_engine
from jobhunter.pipeline.config import LocationsConfig, RolesConfig, SourcesConfig
from jobhunter.pipeline.dedupe import Match, find_match
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.normalise import NormalisedJob, normalise_job
from jobhunter.pipeline.store import UpsertOutcome, upsert_job
from jobhunter.sources.base import RawJob

CONFIG = Path(__file__).resolve().parents[3] / "config"
NOW = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)
USER_ID = 1


def _read(name: str) -> Any:
    return yaml.safe_load((CONFIG / f"{name}.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def roles_cfg() -> RolesConfig:
    """config/roles.yaml, validated by the real model."""
    return RolesConfig.model_validate(_read("roles"))


@pytest.fixture(scope="session")
def locations_cfg() -> LocationsConfig:
    """config/locations.yaml, validated by the real model."""
    return LocationsConfig.model_validate(_read("locations"))


@pytest.fixture(scope="session")
def sources_cfg() -> SourcesConfig:
    """config/sources.yaml, validated by the real model."""
    return SourcesConfig.model_validate(_read("sources"))


def make_raw(**fields: Any) -> RawJob:
    """A made-up RawJob; any field can be given. The default url is unique per source id."""
    data: dict[str, Any] = {
        "source_kind": "greenhouse",
        "source_key": "acmeanalytics",
        "external_id": "1001",
        "title": "Data Scientist",
        "company_name": "Acme Analytics",
        "location_raw": "Pune, India",
        "description_text": "Build models for Acme Analytics.",
    }
    data.update(fields)
    data.setdefault("url", f"https://jobs.example/{data['source_key']}/{data['external_id']}")
    return RawJob(**data)


@pytest.fixture
def store_engine(tmp_path: Path) -> Iterator[Engine]:
    """A SQLite file database in tmp_path with every table and the default user."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'jobs.db'}")
    Base.metadata.create_all(engine)
    with SessionLocal(bind=engine) as session:
        session.add(User(id=USER_ID, display_name="Asha Mehta"))
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def store_db(store_engine: Engine) -> Iterator[Session]:
    """A session on the tmp_path database (same settings as the app: no autoflush)."""
    session = SessionLocal(bind=store_engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add_company(session: Session, name: str, slug: str, user_id: int = USER_ID) -> int:
    """Insert a watchlist company and return its id."""
    company = Company(user_id=user_id, name=name, slug=slug)
    session.add(company)
    session.flush()
    return company.id


@dataclass(frozen=True)
class Ingested:
    """What one ingest call did."""

    match: Match
    outcome: UpsertOutcome
    norm: NormalisedJob


Ingest = Callable[..., Ingested]


@pytest.fixture
def ingest(
    store_db: Session,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
    sources_cfg: SourcesConfig,
) -> Ingest:
    """normalise -> find_match -> upsert_job for one RawJob, like the pipeline does."""

    def _ingest(
        job: RawJob,
        *,
        company_id: int | None = None,
        now: datetime = NOW,
        user_id: int = USER_ID,
    ) -> Ingested:
        norm = normalise_job(job, role_family(job.title, roles_cfg), locations_cfg)
        match = find_match(
            store_db, user_id, job, norm, sources_cfg.dedupe, company_id=company_id, now=now
        )
        outcome = upsert_job(store_db, user_id, job, norm, match, company_id, sources_cfg, now)
        return Ingested(match=match, outcome=outcome, norm=norm)

    return _ingest
