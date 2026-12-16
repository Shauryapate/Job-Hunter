"""The app_settings table (per-user key/value)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import Base, TimestampMixin, UserOwnedMixin


class AppSetting(UserOwnedMixin, TimestampMixin, Base):
    """A setting saved from the UI."""

    __tablename__ = "app_settings"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Any] = mapped_column(JSON, nullable=True)
