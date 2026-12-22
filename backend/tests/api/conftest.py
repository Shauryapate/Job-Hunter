"""Fixtures for the API tests: a made-up resume PDF in the temp data folder."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.db.models.resume import Resume
from tests.api.app_client import app_client
from tests.resume.pdf_builder import build_fixture_pdf


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Test client with an allowed Host and the app header, like the real UI (section 12.5)."""
    return app_client(app)


@pytest.fixture
def pdf_bytes(tmp_path: Path) -> bytes:
    """The made-up fixture resume as PDF bytes."""
    return build_fixture_pdf(tmp_path / "fixture.pdf").read_bytes()


@pytest.fixture
def master_pdf(settings: Settings, pdf_bytes: bytes) -> Path:
    """Place the fixture resume where the owner would put the real one."""
    folder = settings.data_dir / "resume"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "master_resume.pdf"
    path.write_bytes(pdf_bytes)
    return path


@pytest.fixture
def resume_rows(db: Session) -> Callable[[], list[tuple[int, bool]]]:
    """Returns a function that lists (id, is_master) of every stored resume row."""

    def read() -> list[tuple[int, bool]]:
        db.expire_all()
        rows = db.execute(select(Resume.id, Resume.is_master).order_by(Resume.id)).all()
        return [(row.id, row.is_master) for row in rows]

    return read
