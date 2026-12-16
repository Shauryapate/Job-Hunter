"""Engine, session factory and the get_db dependency."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry, StaticPool

from jobhunter.config import get_settings
from jobhunter.db.models.user import User

_DEFAULT_USER_NAME = "Owner"

SessionLocal: sessionmaker[Session] = sessionmaker(autoflush=False, expire_on_commit=False)


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def _is_memory_sqlite(url: str) -> bool:
    return url in ("sqlite://", "sqlite:///:memory:") or ":memory:" in url


def _enable_foreign_keys(dbapi_connection: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(url: str) -> Engine:
    """Build an engine. SQLite gets thread-safe settings and foreign keys on.

    hide_parameters keeps bound values (resume text, facts) out of database error
    messages, so a failed statement can never put personal data into a log or a traceback.
    """
    if not _is_sqlite(url):
        return create_engine(url, pool_pre_ping=True, hide_parameters=True)
    kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}, "hide_parameters": True}
    if _is_memory_sqlite(url):
        kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    event.listen(engine, "connect", _enable_foreign_keys)
    return engine


@lru_cache
def _engine_for(url: str) -> Engine:
    return create_db_engine(url)


def get_engine() -> Engine:
    """Engine for the configured database url (one per url, cached)."""
    return _engine_for(get_settings().database_url)


def clear_engine_cache() -> None:
    """Dispose cached engines. Used by tests when settings change."""
    _engine_for.cache_clear()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with SessionLocal(bind=get_engine()) as session:
        yield session


def ensure_default_user(session: Session, user_id: int) -> None:
    """Create the default user when it does not exist yet."""
    if session.get(User, user_id) is None:
        session.add(User(id=user_id, display_name=_DEFAULT_USER_NAME))
        session.commit()
