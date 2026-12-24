"""POST /api/jobs/manual never answers 500 because a source misbehaved.

A pasted job link is read by the adapter of its system. When that read breaks (a feed body
nested too deep, or an adapter that raises something other than FetchError), the owner gets
the plain refusal for an unreadable job (422), and nothing is stored. The test client here
does not re-raise server errors, so a 500 would show as a 500. All companies are made up.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobhunter.api.jobs import get_client_factory
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Job
from jobhunter.sources.base import FetchResult
from tests.api.app_client import app_client
from tests.pipeline.test_run import ACME, write_config_dir

UNREADABLE = "The job could not be read from this link. Paste the job text instead."
NESTED_FEED = b'{"data": ' + b"[" * 100_000 + b"]" * 100_000 + b', "jobs": []}'
LINKS = {
    "greenhouse": "https://boards.greenhouse.io/orbitworks/jobs/4001",
    "lever": "https://jobs.lever.co/orbitworks/abc-1",
    "ashby": "https://jobs.ashbyhq.com/orbitworks/11111111-aaaa-4bbb-8ccc-000000000001",
    "pinpoint": "https://orbitworks.pinpointhq.com/en/postings/11111111-aaaa-4bbb-8ccc-000000000001",
    "workable": "https://apply.workable.com/orbitworks/j/ORBIT00001/",
}


class Getter:
    """Every URL answers `body` as that URL, or raises `error`."""

    def __init__(self, body: bytes = b"", error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        return FetchResult(url=url, status=200, content_type="application/json", body=self.body)


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", [ACME])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def plain_client(app: FastAPI, config_dir: Path) -> Iterator[TestClient]:
    yield app_client(app, raise_server_exceptions=False)


def use(app: FastAPI, getter: Getter) -> None:
    app.dependency_overrides[get_client_factory] = lambda: lambda _cfg: getter


def jobs(db: Session) -> int:
    return db.scalar(select(func.count(Job.id))) or 0


@pytest.mark.parametrize("system", LINKS)
def test_a_nested_feed_body_is_the_plain_refusal_not_500(
    app: FastAPI, plain_client: TestClient, db: Session, system: str
) -> None:
    getter = Getter(body=NESTED_FEED)
    use(app, getter)

    answer = plain_client.post("/api/jobs/manual", json={"url": LINKS[system]})

    assert (answer.status_code, answer.json()) == (422, {"detail": UNREADABLE})
    assert len(getter.calls) == 1 and jobs(db) == 0


@pytest.mark.parametrize("system", LINKS)
def test_an_adapter_that_raises_runtime_error_is_the_plain_refusal_logged_by_type_only(
    app: FastAPI,
    plain_client: TestClient,
    db: Session,
    caplog: pytest.LogCaptureFixture,
    system: str,
) -> None:
    """The real adapter's fetch_one lets a RuntimeError of its client through (it promises
    FetchError only): the route still answers the plain refusal, and logs the type only."""
    use(app, Getter(error=RuntimeError("made-up bug with https://secret.example/x")))
    caplog.set_level(logging.WARNING)

    answer = plain_client.post("/api/jobs/manual", json={"url": LINKS[system]})

    assert (answer.status_code, answer.json()) == (422, {"detail": UNREADABLE})
    assert jobs(db) == 0
    assert "manual add: read failed: RuntimeError" in caplog.text
    for secret in ("secret.example", "made-up bug", "orbitworks", "ORBIT00001"):
        assert secret not in caplog.text


def test_a_page_link_whose_read_raises_is_the_plain_refusal(
    app: FastAPI, plain_client: TestClient, db: Session
) -> None:
    use(app, Getter(error=RuntimeError("made-up bug")))
    answer: Any = plain_client.post(
        "/api/jobs/manual", json={"url": "https://careers.orbitworks.example/jobs/7"}
    )
    assert (answer.status_code, answer.json()) == (422, {"detail": UNREADABLE})
    assert jobs(db) == 0
