"""Architecture section 4: every table except users and llm_cache has an indexed user_id FK."""

from __future__ import annotations

from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table

import jobhunter.db.models  # noqa: F401  (registers all tables on Base.metadata)
from jobhunter.db.base import Base

EXEMPT = frozenset({"users", "llm_cache"})


def user_id_problems(metadata: MetaData) -> list[str]:
    """Describe every table that breaks the user_id rule."""
    problems = []
    for name, table in metadata.tables.items():
        if name in EXEMPT:
            continue
        column = table.columns.get("user_id")
        if column is None:
            problems.append(f"{name}: no user_id column")
            continue
        if column.nullable:
            problems.append(f"{name}: user_id is nullable")
        targets = {fk.target_fullname for fk in column.foreign_keys}
        if "users.id" not in targets:
            problems.append(f"{name}: user_id has no foreign key to users.id")
        indexed = any([c.name for c in index.columns][:1] == ["user_id"] for index in table.indexes)
        if not indexed:
            problems.append(f"{name}: user_id is not indexed")
    return problems


def test_every_table_is_owned_by_a_user() -> None:
    assert user_id_problems(Base.metadata) == []


def test_exempt_tables_exist_and_nothing_else_is_exempt() -> None:
    assert set(Base.metadata.tables) >= EXEMPT
    owned = set(Base.metadata.tables) - EXEMPT
    assert {"resumes", "llm_calls", "app_settings"} <= owned


def test_checker_flags_each_kind_of_violation() -> None:
    bad = MetaData()
    Table("users", bad, Column("id", Integer, primary_key=True))
    Table("no_column", bad, Column("id", Integer, primary_key=True))
    Table(
        "nullable_unindexed",
        bad,
        Column("id", Integer, primary_key=True),
        Column("user_id", Integer, ForeignKey("users.id")),
    )
    Table(
        "no_fk",
        bad,
        Column("id", Integer, primary_key=True),
        Column("user_id", Integer, nullable=False, index=True),
        Column("note", String),
    )
    problems = user_id_problems(bad)
    assert "no_column: no user_id column" in problems
    assert "nullable_unindexed: user_id is nullable" in problems
    assert "nullable_unindexed: user_id is not indexed" in problems
    assert "no_fk: user_id has no foreign key to users.id" in problems
    assert not any(p.startswith("users:") for p in problems)

    good = MetaData()
    Table("users", good, Column("id", Integer, primary_key=True))
    Table(
        "ok",
        good,
        Column("id", Integer, primary_key=True),
        Column("user_id", Integer, ForeignKey("users.id"), nullable=False, index=True),
    )
    assert user_id_problems(good) == []
