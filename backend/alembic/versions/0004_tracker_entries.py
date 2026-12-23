"""Today swipe view: the tracker_entries table (keep or skip per job).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CODE = 40


def _time(name: str, *, nullable: bool) -> sa.Column[object]:
    # The models use UTCDateTime, a TypeDecorator over exactly this SQL type.
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _standard_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        _time("created_at", nullable=False),
        _time("updated_at", nullable=False),
    ]


def _owner_constraints(table: str) -> list[sa.schema.SchemaItem]:
    return [
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=f"fk_{table}_user_id_users"),
    ]


def upgrade() -> None:
    # No ON DELETE CASCADE: deleting a job that has a decision is refused by the database.
    op.create_table(
        "tracker_entries",
        *_standard_columns(),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(CODE), nullable=False),
        sa.Column("tracker_status", sa.String(CODE), nullable=True),
        _time("decided_at", nullable=False),
        _time("tracker_status_changed_at", nullable=True),
        *_owner_constraints("tracker_entries"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_tracker_entries_job_id_jobs"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_tracker_entries_user_id_job_id"),
    )
    op.create_index("ix_tracker_entries_user_id", "tracker_entries", ["user_id"])


def downgrade() -> None:
    # Dropping the table drops its index and constraints. The jobs tables are untouched.
    op.drop_table("tracker_entries")
