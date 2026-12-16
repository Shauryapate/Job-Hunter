"""Shared FastAPI dependencies."""

from __future__ import annotations

from jobhunter.config import get_settings
from jobhunter.db.session import get_db


def get_current_user_id() -> int:
    """The acting user. No login yet, so always the default user."""
    return get_settings().default_user_id


__all__ = ["get_current_user_id", "get_db"]
