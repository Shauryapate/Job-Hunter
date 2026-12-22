"""The companies table: the watchlist (ARCHITECTURE section 12.3)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import (
    CODE_LENGTH,
    NAME_LENGTH,
    URL_LENGTH,
    Base,
    TimestampMixin,
    UserOwnedMixin,
    UTCDateTime,
)

SLUG_LENGTH = 120
TOKEN_LENGTH = 200

UNIQUE_SLUG = "uq_companies_user_id_slug"


class Company(UserOwnedMixin, TimestampMixin, Base):
    """One watched company. Removing a company sets watch = removed; the row is kept."""

    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("user_id", "slug", name=UNIQUE_SLUG),)

    name: Mapped[str] = mapped_column(String(NAME_LENGTH), nullable=False)
    slug: Mapped[str] = mapped_column(String(SLUG_LENGTH), nullable=False)
    careers_url: Mapped[str | None] = mapped_column(String(URL_LENGTH), nullable=True)
    ats: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    ats_token: Mapped[str | None] = mapped_column(String(TOKEN_LENGTH), nullable=True)
    ats_region: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False, default="global")
    category: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    cities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    origin: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False, default="seed")
    watch: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False, default="active")
    check_status: Mapped[str] = mapped_column(
        String(CODE_LENGTH), nullable=False, default="unverified"
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_error_kind: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    detected_system: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
