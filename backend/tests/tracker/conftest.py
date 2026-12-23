"""Fixtures for the tracker tests: a SQLite file database with two made-up users."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

import jobhunter.db.models  # noqa: F401  (registers all tables on Base.metadata)
from jobhunter.db.base import Base
from jobhunter.db.models import User
from jobhunter.db.session import SessionLocal, create_db_engine
from tests.tracker.helpers import OTHER_USER, USER_ID


@pytest.fixture
def tracker_engine(tmp_path: Path) -> Iterator[Engine]:
    """A SQLite file (so a second session is a real second connection) with users 1 and 2."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'tracker.db'}")
    Base.metadata.create_all(engine)
    with SessionLocal(bind=engine) as session:
        session.add_all(
            [
                User(id=USER_ID, display_name="Asha Mehta"),
                User(id=OTHER_USER, display_name="Ravi Kumar"),
            ]
        )
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def tdb(tracker_engine: Engine) -> Iterator[Session]:
    """A session on that database, set up like the app's (no autoflush)."""
    session = SessionLocal(bind=tracker_engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()
