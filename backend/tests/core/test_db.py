from datetime import UTC

import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.db.base import Base
from jobhunter.db.models import AppSetting, LlmCache, LlmCall, Resume, User
from jobhunter.db.session import create_db_engine, ensure_default_user, get_db, get_engine

NO_USER_ID = {"users", "llm_cache"}


def test_all_tables_exist(engine: Engine) -> None:
    assert set(inspect(engine).get_table_names()) == {
        "users",
        "resumes",
        "llm_cache",
        "llm_calls",
        "app_settings",
        "companies",
        "jobs",
        "job_sources",
        "pipeline_runs",
        "tracker_entries",
    }


@pytest.mark.parametrize("table", sorted(Base.metadata.tables))
def test_every_table_has_standard_columns(table: str) -> None:
    """Generic: covers future tables too. user_id everywhere except users and llm_cache."""
    meta = Base.metadata.tables[table]
    assert {"id", "created_at", "updated_at"} <= set(meta.columns.keys())
    if table in NO_USER_ID:
        assert "user_id" not in meta.columns
        return
    column = meta.columns["user_id"]
    assert not column.nullable
    assert column.index
    assert [fk.target_fullname for fk in column.foreign_keys] == ["users.id"]


def test_timestamps_are_timezone_aware_columns() -> None:
    for meta in Base.metadata.tables.values():
        assert meta.columns["created_at"].type.timezone  # type: ignore[attr-defined]
        assert meta.columns["updated_at"].type.timezone  # type: ignore[attr-defined]


def test_roundtrip_and_updated_at(db: Session) -> None:
    ensure_default_user(db, 1)
    resume = Resume(
        user_id=1,
        source_filename="r.pdf",
        source_sha256="0" * 64,
        raw_text="text",
        facts={"version": 1},
        parse_warnings=["w"],
    )
    db.add(resume)
    db.commit()
    assert resume.status == "parsed"
    assert resume.is_master is False
    assert resume.created_at.astimezone(UTC).tzinfo is not None
    first_update = resume.updated_at
    resume.status = "confirmed"
    db.commit()
    assert resume.updated_at >= first_update
    assert db.get(Resume, resume.id) is resume


def test_unique_constraints(db: Session) -> None:
    ensure_default_user(db, 1)
    db.add(AppSetting(user_id=1, key="k", value={"a": 1}))
    db.commit()
    db.add(AppSetting(user_id=1, key="k", value=2))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(LlmCache(cache_key="a" * 64, provider="p", model="m", response_text="r"))
    db.commit()
    db.add(LlmCache(cache_key="a" * 64, provider="p", model="m", response_text="r"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_foreign_keys_are_enforced_on_sqlite(db: Session) -> None:
    db.add(
        LlmCall(user_id=999, provider="p", model="m", task="extract", status="ok"),
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_ensure_default_user_is_idempotent(db: Session) -> None:
    ensure_default_user(db, 1)
    ensure_default_user(db, 1)
    users = db.query(User).all()
    assert [(u.id, u.display_name) for u in users] == [(1, "Owner")]


def test_sqlite_engine_options(tmp_path: object) -> None:
    file_engine = create_db_engine(f"sqlite:///{tmp_path}/x.db")
    with file_engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    file_engine.dispose()


def test_get_engine_is_cached_per_url(settings: Settings) -> None:
    assert get_engine() is get_engine()


def test_get_db_yields_a_session(settings: Settings) -> None:
    generator = get_db()
    session = next(generator)
    assert isinstance(session, Session)
    generator.close()  # type: ignore[attr-defined]
