"""Migration 0002: source_links column, one master per user, partial unique index."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from jobhunter.cli import alembic_config
from jobhunter.config import Settings
from jobhunter.db.session import create_db_engine

INDEX = "uq_resumes_one_master_per_user"
_INSERT = text(
    "INSERT INTO resumes (id, user_id, created_at, updated_at, source_filename, source_sha256,"
    " raw_text, facts, parse_warnings, status, confirmed_at, is_master)"
    " VALUES (:id, :user_id, '2026-01-01 00:00:00', '2026-01-01 00:00:00', 'cv.pdf', 'x',"
    " 'text', :facts, '[]', 'parsed', NULL, :is_master)"
)


@pytest.fixture
def url(settings: Settings, tmp_path: Path) -> str:
    return "sqlite:///" + (tmp_path / "mig2.db").as_posix()


@pytest.fixture
def engine_at(url: str) -> Iterator[Engine]:
    engine = create_db_engine(url)
    yield engine
    engine.dispose()


def _facts(*links: str) -> str:
    items = [{"id": f"contact.link{n}", "kind": "link", "text": t} for n, t in enumerate(links)]
    return json.dumps({"version": 1, "contact": {"links": items}})


def _insert(engine: Engine, row_id: int, user_id: int, is_master: bool, facts: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            _INSERT,
            {"id": row_id, "user_id": user_id, "facts": facts, "is_master": is_master},
        )


def _rows(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as conn:
        result = conn.execute(text("SELECT id, user_id, is_master, source_links FROM resumes"))
        return [tuple(row) for row in result.all()]


def _second_user(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, display_name, created_at, updated_at)"
                " VALUES (2, 'Ravi Kumar', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        )


def test_upgrade_keeps_the_newest_master_per_user_and_backfills_links(
    url: str, engine_at: Engine
) -> None:
    command.upgrade(alembic_config(url), "0001")
    _second_user(engine_at)
    _insert(engine_at, 1, 1, True, _facts("https://example.com/asha"))
    _insert(engine_at, 2, 1, False, _facts())
    _insert(engine_at, 3, 1, True, _facts())
    _insert(engine_at, 4, 2, True, _facts())
    _insert(engine_at, 5, 1, True, "{}")
    command.upgrade(alembic_config(url), "head")
    rows = {row[0]: row for row in _rows(engine_at)}
    assert {row_id: bool(row[2]) for row_id, row in rows.items()} == {
        1: False,
        2: False,
        3: False,
        4: True,
        5: True,
    }
    assert json.loads(rows[1][3]) == ["https://example.com/asha"]
    assert all(json.loads(rows[i][3]) == [] for i in (2, 3, 4, 5))


def test_index_rejects_a_second_master_but_allows_old_rows(url: str, engine_at: Engine) -> None:
    command.upgrade(alembic_config(url), "head")
    _insert(engine_at, 1, 1, True, _facts())
    _insert(engine_at, 2, 1, False, _facts())
    _insert(engine_at, 3, 1, False, _facts())
    with pytest.raises(IntegrityError):
        _insert(engine_at, 4, 1, True, _facts())
    assert [row[0] for row in _rows(engine_at) if row[2]] == [1]


def test_index_is_partial_and_unique(url: str, engine_at: Engine) -> None:
    command.upgrade(alembic_config(url), "head")
    indexes = {ix["name"]: ix for ix in inspect(engine_at).get_indexes("resumes")}
    assert indexes[INDEX]["unique"]
    assert indexes[INDEX]["column_names"] == ["user_id"]
    with engine_at.connect() as conn:
        sql = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE name = :name"), {"name": INDEX}
        ).scalar_one()
    assert "WHERE is_master = 1" in sql


def test_downgrade_to_0001_and_upgrade_again(url: str, engine_at: Engine) -> None:
    command.upgrade(alembic_config(url), "head")
    _insert(engine_at, 1, 1, True, _facts("https://example.com/asha"))
    command.downgrade(alembic_config(url), "0001")
    inspector = inspect(engine_at)
    assert "source_links" not in {c["name"] for c in inspector.get_columns("resumes")}
    assert INDEX not in {ix["name"] for ix in inspector.get_indexes("resumes")}
    assert "ix_resumes_user_id" in {ix["name"] for ix in inspector.get_indexes("resumes")}
    _insert(engine_at, 2, 1, True, _facts())  # no rule at 0001
    command.upgrade(alembic_config(url), "head")
    assert [(row[0], bool(row[2])) for row in _rows(engine_at)] == [(1, False), (2, True)]
    assert json.loads(_rows(engine_at)[0][3]) == ["https://example.com/asha"]
