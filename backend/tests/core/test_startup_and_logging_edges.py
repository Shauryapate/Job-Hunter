"""Edge cases: app start-up with and without tables, odd log calls, non-SQLite engines."""

from __future__ import annotations

import logging

from sqlalchemy import select

from jobhunter.config import Settings
from jobhunter.db.base import Base
from jobhunter.db.models.user import User
from jobhunter.db.session import SessionLocal, create_db_engine, get_engine
from jobhunter.logging_setup import RedactingFilter
from jobhunter.main import create_app
from tests.api.app_client import app_client


def test_startup_creates_the_default_user(settings: Settings) -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    app = create_app()
    with app_client(app) as running:
        assert running.get("/api/health").json()["db"] == "ok"
    with SessionLocal(bind=engine) as session:
        users = session.scalars(select(User)).all()
    assert [user.id for user in users] == [settings.default_user_id]


def test_startup_without_tables_does_not_crash(settings: Settings) -> None:
    """No migration yet: the app still starts and health still answers."""
    app = create_app()
    with app_client(app) as running:
        assert running.get("/api/health").status_code == 200


def test_filter_masks_a_record_whose_args_do_not_fit_the_format() -> None:
    record = logging.LogRecord(
        "edge", logging.INFO, __file__, 1, "count %d for asha.mehta@example.com", ("text",), None
    )
    assert RedactingFilter().filter(record) is True
    assert record.args is None
    assert "asha.mehta" not in record.getMessage()
    assert record.getMessage() == "count %d for [email]"


def test_non_sqlite_url_builds_an_engine_without_connecting() -> None:
    engine = create_db_engine("postgresql+psycopg://user:pw@localhost:1/none")
    try:
        assert engine.dialect.name == "postgresql"
    finally:
        engine.dispose()
