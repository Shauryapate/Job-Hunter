"""Shared fixtures. Tests never read the real .env or touch real data."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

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
    monkeypatch.setenv("JH_SCHEDULER_ENABLED", "false")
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


# ---------------------------------------------------------------- network guard (ARCHITECTURE 12.9)

_LOOPBACK_NAMES = frozenset({"localhost", "localhost.localdomain"})


def is_loopback_address(address: Any) -> bool:
    """True for a connect() target that stays on this computer (unix socket or loopback IP)."""
    if not isinstance(address, tuple) or not address:
        return True  # a unix socket path (or something that is not an internet address)
    host = address[0]
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    if host in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False  # a host name that is not loopback: it would need DNS and the network


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fail any test that connects a socket to a non-loopback address.

    respx, httpx.MockTransport and TestClient never open sockets, so they are not affected.
    The failure is raised with pytest.fail (not an Exception), so code that catches Exception
    cannot hide it; a violation is also checked again when the test ends.
    """
    violations: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def refuse(address: Any) -> None:
        shown = address[0] if isinstance(address, tuple) and address else address
        violations.append(str(shown))
        pytest.fail(
            f"Tests must not use the network: a socket tried to connect to {shown!r}. "
            "Mock HTTP with respx or httpx.MockTransport.",
            pytrace=False,
        )

    def guarded_connect(self: socket.socket, address: Any) -> None:
        if not is_loopback_address(address):
            refuse(address)
        real_connect(self, address)

    def guarded_connect_ex(self: socket.socket, address: Any) -> int:
        if not is_loopback_address(address):
            refuse(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    yield
    if violations:
        pytest.fail(f"Tests must not use the network (connected to {violations[0]!r}).")
