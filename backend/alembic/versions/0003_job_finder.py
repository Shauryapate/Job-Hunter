"""Job finder tables: companies, jobs, job_sources, pipeline_runs (ARCHITECTURE section 12.3).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

URL = 1000
TITLE = 300
NAME = 200
CODE = 40
TOKEN = 200

ONE_RUNNING_INDEX = "uq_pipeline_runs_one_running_per_user"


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


def _create_companies() -> None:
    op.create_table(
        "companies",
        *_standard_columns(),
        sa.Column("name", sa.String(NAME), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("careers_url", sa.String(URL), nullable=True),
        sa.Column("ats", sa.String(CODE), nullable=True),
        sa.Column("ats_token", sa.String(TOKEN), nullable=True),
        sa.Column("ats_region", sa.String(CODE), nullable=False),
        sa.Column("category", sa.String(CODE), nullable=True),
        sa.Column("cities", sa.JSON(), nullable=False),
        sa.Column("origin", sa.String(CODE), nullable=False),
        sa.Column("watch", sa.String(CODE), nullable=False),
        sa.Column("check_status", sa.String(CODE), nullable=False),
        _time("last_checked_at", nullable=True),
        sa.Column("last_error_kind", sa.String(CODE), nullable=True),
        sa.Column("detected_system", sa.String(CODE), nullable=True),
        *_owner_constraints("companies"),
        sa.UniqueConstraint("user_id", "slug", name="uq_companies_user_id_slug"),
    )
    op.create_index("ix_companies_user_id", "companies", ["user_id"])


def _create_jobs() -> None:
    op.create_table(
        "jobs",
        *_standard_columns(),
        sa.Column("company_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(TITLE), nullable=False),
        sa.Column("company_name", sa.String(NAME), nullable=False),
        sa.Column("norm_title", sa.String(TITLE), nullable=False),
        sa.Column("norm_company", sa.String(NAME), nullable=False),
        sa.Column("role_family", sa.String(CODE), nullable=True),
        sa.Column("location_raw", sa.String(500), nullable=False),
        sa.Column("cities", sa.JSON(), nullable=False),
        sa.Column("country", sa.String(CODE), nullable=False),
        sa.Column("workplace", sa.String(CODE), nullable=False),
        sa.Column("location_tier", sa.Integer(), nullable=True),
        sa.Column("url", sa.String(URL), nullable=False),
        sa.Column("apply_url", sa.String(URL), nullable=True),
        sa.Column("canonical_url", sa.String(URL), nullable=False),
        sa.Column("description_text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        _time("posted_at", nullable=True),
        _time("first_seen_at", nullable=False),
        _time("last_seen_at", nullable=False),
        sa.Column("status", sa.String(CODE), nullable=False),
        _time("closed_at", nullable=True),
        sa.Column("primary_source_kind", sa.String(CODE), nullable=False),
        *_owner_constraints("jobs"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name="fk_jobs_company_id_companies"
        ),
    )
    for column in ("user_id", "norm_title", "norm_company", "canonical_url", "status"):
        op.create_index(f"ix_jobs_{column}", "jobs", [column])


def _create_job_sources() -> None:
    op.create_table(
        "job_sources",
        *_standard_columns(),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(CODE), nullable=False),
        sa.Column("source_key", sa.String(TOKEN), nullable=False),
        sa.Column("external_id", sa.String(500), nullable=False),
        sa.Column("url", sa.String(URL), nullable=False),
        sa.Column("canonical_url", sa.String(URL), nullable=False),
        _time("first_seen_at", nullable=False),
        _time("last_seen_at", nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        _time("closed_at", nullable=True),
        sa.Column("meta", sa.JSON(), nullable=False),
        *_owner_constraints("job_sources"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_job_sources_job_id_jobs"),
        sa.UniqueConstraint(
            "user_id",
            "source_kind",
            "source_key",
            "external_id",
            name="uq_job_sources_user_id_kind_key_external_id",
        ),
    )
    for column in ("user_id", "job_id", "canonical_url"):
        op.create_index(f"ix_job_sources_{column}", "job_sources", [column])


def _create_pipeline_runs() -> None:
    op.create_table(
        "pipeline_runs",
        *_standard_columns(),
        sa.Column("trigger", sa.String(CODE), nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(CODE), nullable=False),
        _time("started_at", nullable=False),
        _time("heartbeat_at", nullable=False),
        _time("finished_at", nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("only", sa.JSON(), nullable=True),
        sa.Column("totals", sa.JSON(), nullable=False),
        sa.Column("by_source", sa.JSON(), nullable=False),
        sa.Column("companies", sa.JSON(), nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("llm_calls", sa.Integer(), nullable=False),
        sa.Column("cost_inr", sa.Float(), nullable=False),
        *_owner_constraints("pipeline_runs"),
    )
    op.create_index("ix_pipeline_runs_user_id", "pipeline_runs", ["user_id"])
    op.create_index(
        ONE_RUNNING_INDEX,
        "pipeline_runs",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'running'"),
        postgresql_where=sa.text("status = 'running'"),
    )


def upgrade() -> None:
    _create_companies()
    _create_jobs()
    _create_job_sources()
    _create_pipeline_runs()


def downgrade() -> None:
    # Dropping a table drops its indexes and constraints. Children before parents.
    op.drop_table("pipeline_runs")
    op.drop_table("job_sources")
    op.drop_table("jobs")
    op.drop_table("companies")
