"""resumes: add source_links, keep one master per user, enforce it with a partial unique index.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "uq_resumes_one_master_per_user"

_resumes = sa.table(
    "resumes",
    sa.column("id", sa.Integer),
    sa.column("user_id", sa.Integer),
    sa.column("is_master", sa.Boolean),
    sa.column("facts", sa.JSON),
    sa.column("source_links", sa.JSON),
)


def _stored_link_texts(facts: Any) -> list[str]:
    """Link targets of a row parsed before this migration: its stored link facts."""
    contact = facts.get("contact") if isinstance(facts, dict) else None
    links = contact.get("links") if isinstance(contact, dict) else None
    if not isinstance(links, list):
        return []
    return [
        item["text"]
        for item in links
        if isinstance(item, dict) and isinstance(item.get("text"), str)
    ]


def _backfill_source_links() -> None:
    """One snapshot for old rows, taken once here, so later edits can never ground themselves."""
    bind = op.get_bind()
    for row_id, facts in bind.execute(sa.select(_resumes.c.id, _resumes.c.facts)).all():
        links = _stored_link_texts(facts)
        if links:
            bind.execute(
                sa.update(_resumes).where(_resumes.c.id == row_id).values(source_links=links)
            )


def _keep_newest_master() -> None:
    """Where a user has several master rows, only the newest id stays master."""
    newer = _resumes.alias("newer")
    newest_id = (
        sa.select(sa.func.max(newer.c.id))
        .where(newer.c.user_id == _resumes.c.user_id, newer.c.is_master.is_(True))
        .scalar_subquery()
    )
    op.execute(
        sa.update(_resumes)
        .where(_resumes.c.is_master.is_(True), _resumes.c.id != newest_id)
        .values(is_master=False)
    )


def upgrade() -> None:
    with op.batch_alter_table("resumes") as batch:
        batch.add_column(
            sa.Column("source_links", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
        )
    _backfill_source_links()
    _keep_newest_master()
    op.create_index(
        INDEX,
        "resumes",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("is_master = 1"),
        postgresql_where=sa.text("is_master"),
    )


def downgrade() -> None:
    op.drop_index(INDEX, table_name="resumes")
    with op.batch_alter_table("resumes") as batch:
        batch.drop_column("source_links")
