"""The resumes table."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import Base, TimestampMixin, UserOwnedMixin

ONE_MASTER_INDEX = "uq_resumes_one_master_per_user"


class Resume(UserOwnedMixin, TimestampMixin, Base):
    """A parsed resume: raw text, the link targets of the PDF, and the facts bank."""

    __tablename__ = "resumes"
    __table_args__ = (
        # At most one master row per user, on SQLite and PostgreSQL alike.
        Index(
            ONE_MASTER_INDEX,
            "user_id",
            unique=True,
            sqlite_where=text("is_master = 1"),
            postgresql_where=text("is_master"),
        ),
    )

    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    # Link targets found in the PDF at parse time. Never edited afterwards.
    source_links: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    facts: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    parse_warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="parsed")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_master: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
