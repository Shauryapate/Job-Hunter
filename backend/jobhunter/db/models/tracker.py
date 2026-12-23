"""The tracker_entries table: the owner's keep or skip choice on a job (Today swipe view).

One row per job the owner has decided on. Phase 4's tracker uses the same table and only adds
status changes. The rules that write it live in jobhunter.tracker.decisions.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import CODE_LENGTH, Base, TimestampMixin, UserOwnedMixin, UTCDateTime

UNIQUE_JOB = "uq_tracker_entries_user_id_job_id"


class TrackerEntry(UserOwnedMixin, TimestampMixin, Base):
    """The owner's decision on one job (keep or skip) and its tracker status."""

    __tablename__ = "tracker_entries"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name=UNIQUE_JOB),)

    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("jobs.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    tracker_status: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    tracker_status_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
