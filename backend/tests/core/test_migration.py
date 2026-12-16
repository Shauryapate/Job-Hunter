from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

import jobhunter.db.models  # noqa: F401
from alembic import command
from jobhunter.cli import alembic_config, main
from jobhunter.config import Settings, get_settings
from jobhunter.db.base import Base
from jobhunter.db.session import create_db_engine

TABLES = {"users", "resumes", "llm_cache", "llm_calls", "app_settings"}


def _url(tmp_path: Path) -> str:
    return "sqlite:///" + (tmp_path / "mig.db").as_posix()


def test_upgrade_creates_tables_and_default_user(settings: Settings, tmp_path: Path) -> None:
    url = _url(tmp_path)
    command.upgrade(alembic_config(url), "head")
    engine = create_db_engine(url)
    try:
        assert set(inspect(engine).get_table_names()) >= TABLES
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT id, display_name FROM users")).all()
        assert [tuple(r) for r in rows] == [(1, "Owner")]
    finally:
        engine.dispose()


def test_upgrade_is_repeatable_and_schema_matches_models(
    settings: Settings, tmp_path: Path
) -> None:
    url = _url(tmp_path)
    command.upgrade(alembic_config(url), "head")
    command.upgrade(alembic_config(url), "head")
    engine = create_db_engine(url)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert diff == []
    finally:
        engine.dispose()


def test_downgrade_removes_tables(settings: Settings, tmp_path: Path) -> None:
    url = _url(tmp_path)
    command.upgrade(alembic_config(url), "head")
    command.downgrade(alembic_config(url), "base")
    engine = create_db_engine(url)
    try:
        assert TABLES.isdisjoint(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_cli_migrate_uses_settings_url(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = _url(tmp_path)
    monkeypatch.setenv("JH_DATABASE_URL", url)
    get_settings.cache_clear()
    assert main(["migrate"]) == 0
    assert "up to date" in capsys.readouterr().out
    engine = create_db_engine(url)
    try:
        assert set(inspect(engine).get_table_names()) >= TABLES
    finally:
        engine.dispose()


def test_cli_version(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip()
