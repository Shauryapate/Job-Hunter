"""Phase 0 tables: users, resumes, llm_cache, llm_calls, app_settings.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _standard_columns(*, owned: bool) -> list[sa.Column[object]]:
    columns: list[sa.Column[object]] = [sa.Column("id", sa.Integer(), nullable=False)]
    if owned:
        columns.append(sa.Column("user_id", sa.Integer(), nullable=False))
    columns += [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]
    return columns


def _owner_constraints(table: str) -> list[sa.schema.SchemaItem]:
    return [
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=f"fk_{table}_user_id_users"),
    ]


def _insert_default_user() -> None:
    bind = op.get_bind()
    users = sa.table(
        "users",
        sa.column("id", sa.Integer),
        sa.column("display_name", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    if bind.execute(sa.select(users.c.id).where(users.c.id == 1)).first() is not None:
        return
    now = datetime.now(UTC)
    bind.execute(
        sa.insert(users).values(id=1, display_name="Owner", created_at=now, updated_at=now)
    )
    if bind.dialect.name == "postgresql":
        bind.execute(
            sa.text(
                "SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT MAX(id) FROM users))"
            )
        )


def upgrade() -> None:
    op.create_table(
        "users",
        *_standard_columns(owned=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_table(
        "resumes",
        *_standard_columns(owned=True),
        sa.Column("source_filename", sa.String(255), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("parse_warnings", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_master", sa.Boolean(), nullable=False),
        *_owner_constraints("resumes"),
    )
    op.create_index("ix_resumes_user_id", "resumes", ["user_id"])
    op.create_table(
        "llm_cache",
        *_standard_columns(owned=False),
        sa.Column("cache_key", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_llm_cache"),
        sa.UniqueConstraint("cache_key", name="uq_llm_cache_cache_key"),
    )
    op.create_table(
        "llm_calls",
        *_standard_columns(owned=True),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("task", sa.String(20), nullable=False),
        sa.Column("purpose", sa.String(100), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_kind", sa.String(30), nullable=True),
        *_owner_constraints("llm_calls"),
    )
    op.create_index("ix_llm_calls_user_id", "llm_calls", ["user_id"])
    op.create_table(
        "app_settings",
        *_standard_columns(owned=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", sa.JSON(), nullable=True),
        *_owner_constraints("app_settings"),
        sa.UniqueConstraint("user_id", "key", name="uq_app_settings_user_id"),
    )
    op.create_index("ix_app_settings_user_id", "app_settings", ["user_id"])
    _insert_default_user()


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_table("llm_calls")
    op.drop_table("llm_cache")
    op.drop_table("resumes")
    op.drop_table("users")
