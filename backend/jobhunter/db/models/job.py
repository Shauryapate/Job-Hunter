"""The jobs and job_sources tables (ARCHITECTURE section 12.3, ADR-013).

A job is one opening as the owner sees it. Each place it was read from is a job_sources row,
so the same opening found on a hiring-system feed and on a careers page is stored once.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from jobhunter.db.base import (
    CODE_LENGTH,
    NAME_LENGTH,
    TITLE_LENGTH,
    URL_LENGTH,
    Base,
    TimestampMixin,
    UserOwnedMixin,
    UTCDateTime,
)
from jobhunter.db.models.company import TOKEN_LENGTH

LOCATION_LENGTH = 500  # RawJob.location_raw
EXTERNAL_ID_LENGTH = 500  # RawJob.external_id
HASH_LENGTH = 64  # sha256 hex

UNIQUE_SOURCE = "uq_job_sources_user_id_kind_key_external_id"


class Job(UserOwnedMixin, TimestampMixin, Base):
    """One opening. It is open while any of its sources is open."""

    __tablename__ = "jobs"

    company_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("companies.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(TITLE_LENGTH), nullable=False)
    company_name: Mapped[str] = mapped_column(String(NAME_LENGTH), nullable=False)
    norm_title: Mapped[str] = mapped_column(String(TITLE_LENGTH), nullable=False, index=True)
    norm_company: Mapped[str] = mapped_column(String(NAME_LENGTH), nullable=False, index=True)
    role_family: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    location_raw: Mapped[str] = mapped_column(String(LOCATION_LENGTH), nullable=False)
    cities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    country: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    workplace: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    location_tier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str] = mapped_column(String(URL_LENGTH), nullable=False)
    apply_url: Mapped[str | None] = mapped_column(String(URL_LENGTH), nullable=True)
    canonical_url: Mapped[str] = mapped_column(String(URL_LENGTH), nullable=False, index=True)
    description_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(HASH_LENGTH), nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    status: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    primary_source_kind: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)

    sources: Mapped[list[JobSource]] = relationship(back_populates="job", order_by="JobSource.id")


class JobSource(UserOwnedMixin, TimestampMixin, Base):
    """One place a job was read from: (kind, source key, external id) is unique per user."""

    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("user_id", "source_kind", "source_key", "external_id", name=UNIQUE_SOURCE),
    )

    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("jobs.id"), nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    source_key: Mapped[str] = mapped_column(String(TOKEN_LENGTH), nullable=False)
    external_id: Mapped[str] = mapped_column(String(EXTERNAL_ID_LENGTH), nullable=False)
    url: Mapped[str] = mapped_column(String(URL_LENGTH), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(URL_LENGTH), nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    missing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # departments, employment type, workplace hint
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    job: Mapped[Job] = relationship(back_populates="sources")
