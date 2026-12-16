"""The users table."""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from jobhunter.db.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    """A person who owns data. Phase 0 has one default user."""

    __tablename__ = "users"

    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
