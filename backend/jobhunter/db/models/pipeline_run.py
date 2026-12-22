"""The pipeline_runs table: one row per job finder run (ARCHITECTURE section 12.3)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import CODE_LENGTH, Base, TimestampMixin, UserOwnedMixin, UTCDateTime

ONE_RUNNING_INDEX = "uq_pipeline_runs_one_running_per_user"


class PipelineRun(UserOwnedMixin, TimestampMixin, Base):
    """A run: its status, heartbeat and counts. Errors are short codes, never page text."""

    __tablename__ = "pipeline_runs"
    __table_args__ = (
        # At most one running row per user, on SQLite and PostgreSQL alike.
        Index(
            ONE_RUNNING_INDEX,
            "user_id",
            unique=True,
            sqlite_where=text("status = 'running'"),
            postgresql_where=text("status = 'running'"),
        ),
    )

    trigger: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    only: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    totals: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    by_source: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    companies: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
