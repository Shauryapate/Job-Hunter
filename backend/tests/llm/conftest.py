"""Fixtures for the LLM layer. No test here may reach the network."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
import time_machine
from fastapi import FastAPI
from fastapi.testclient import TestClient
from respx.models import AllMockedAssertionError
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from jobhunter.db.session import SessionLocal, ensure_default_user
from jobhunter.llm.config import LLMConfig, parse_llm_config
from jobhunter.llm.router import LLMRouter
from tests.api.app_client import app_client
from tests.llm.helpers import USER_ID, FakeSleep, config_data


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Test client with an allowed Host and the app header (section 12.5)."""
    return app_client(app)


@pytest.fixture(autouse=True)
def http_mock() -> Iterator[respx.MockRouter]:
    """Mock every httpx transport. Any request without a route fails the test.

    Providers turn transport errors into LLMError, so an unmatched request is also
    recorded here and checked after the test: it can never hide as an "http" error.
    """
    unmatched: list[str] = []
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as mock:
        original = mock.resolve

        def resolve(request: httpx.Request) -> Any:
            try:
                return original(request)
            except AllMockedAssertionError:
                unmatched.append(f"{request.method} {request.url.host}")
                raise

        mock.resolve = resolve  # type: ignore[method-assign]
        yield mock
    assert not unmatched, f"unmocked HTTP requests: {unmatched}"


# A fixed moment for budget tests, one second before midnight UTC: with the real clock a
# test that adds calls and then counts "today" could cross midnight and flake.
FROZEN_NOW = datetime(2026, 12, 13, 23, 59, 59, tzinfo=UTC)


@pytest.fixture
def frozen_clock() -> Iterator[datetime]:
    """Freeze time (no ticking) for the whole test, for budget and per-day counts."""
    with time_machine.travel(FROZEN_NOW, tick=False):
        yield FROZEN_NOW


@pytest.fixture
def llm_config() -> LLMConfig:
    return parse_llm_config(config_data())


@pytest.fixture
def session_factory(engine: Engine) -> Callable[[], Session]:
    """Sessions on the in-memory test database, with the default user present."""
    with SessionLocal(bind=engine) as session:
        ensure_default_user(session, USER_ID)

    def factory() -> Session:
        return SessionLocal(bind=engine)

    return factory


@pytest.fixture
def fake_sleep() -> FakeSleep:
    return FakeSleep()


RouterFactory = Callable[..., LLMRouter]


@pytest.fixture
def make_router(
    llm_config: LLMConfig, session_factory: Callable[[], Session], fake_sleep: FakeSleep
) -> RouterFactory:
    """Build a router over the given providers, optionally with another config."""

    def build(*providers: Any, config: LLMConfig | None = None) -> LLMRouter:
        return LLMRouter(
            list(providers), config or llm_config, session_factory, USER_ID, sleep=fake_sleep
        )

    return build
