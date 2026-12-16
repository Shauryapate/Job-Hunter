"""Shared fixtures. Tests never read the real .env or touch real data."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

import jobhunter.db.models  # noqa: F401  (registers all tables on Base.metadata)
from jobhunter.config import Settings, get_settings
from jobhunter.db.base import Base
from jobhunter.db.session import (
    SessionLocal,
    clear_engine_cache,
    create_db_engine,
    ensure_default_user,
    get_db,
)
from jobhunter.main import create_app


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    """Test settings: temp data dir, in-memory SQLite, no API keys, env=test, no .env file."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("JH_ENV", "test")
    monkeypatch.setenv("JH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JH_DATABASE_URL", "sqlite://")
    for name in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    clear_engine_cache()
    yield get_settings()
    get_settings.cache_clear()
    clear_engine_cache()


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """In-memory SQLite engine (one shared connection) with all tables created."""
    test_engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A session that is rolled back and closed after the test."""
    session = SessionLocal(bind=engine)
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def app(engine: Engine, settings: Settings) -> Iterator[FastAPI]:
    """The FastAPI app wired to the test engine, with the default user created."""
    application = create_app()

    def override_get_db() -> Iterator[Session]:
        with SessionLocal(bind=engine) as session:
            yield session

    application.dependency_overrides[get_db] = override_get_db
    with SessionLocal(bind=engine) as session:
        ensure_default_user(session, settings.default_user_id)
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Test client. Used without a context manager, so the lifespan hook does not run."""
    return TestClient(app)
