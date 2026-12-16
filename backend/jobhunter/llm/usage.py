"""The llm_calls usage log: write one row per attempt, count today's calls."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobhunter.db.base import utcnow
from jobhunter.db.models.llm import LlmCall

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
_PURPOSE_MAX = 100


@dataclass(frozen=True)
class CallRecord:
    """One attempt, without prompt or reply."""

    provider: str
    model: str
    task: str
    purpose: str
    status: str  # ok / error / cache_hit
    error_kind: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0


def record_call(session_factory: SessionFactory, user_id: int, record: CallRecord) -> None:
    """Insert an llm_calls row. A failure is logged and swallowed."""
    row = LlmCall(
        user_id=user_id,
        provider=record.provider,
        model=record.model,
        task=record.task,
        purpose=record.purpose[:_PURPOSE_MAX],
        prompt_tokens=record.prompt_tokens,
        completion_tokens=record.completion_tokens,
        latency_ms=record.latency_ms,
        status=record.status,
        error_kind=record.error_kind,
    )
    try:
        with session_factory() as session:
            session.add(row)
            session.commit()
    except Exception as exc:  # the usage log must never break a call
        logger.warning("llm usage row not written (%s)", type(exc).__name__)


def start_of_day(now: datetime) -> datetime:
    """Midnight UTC of the day that holds now."""
    return datetime.combine(now.astimezone(UTC).date(), time.min, tzinfo=UTC)


def count_calls_today(session: Session, provider: str, now: datetime | None = None) -> int:
    """Real (non cache) calls to a provider since midnight UTC, all users (keys are shared)."""
    since = start_of_day(now or utcnow())
    query = select(func.count(LlmCall.id)).where(
        LlmCall.provider == provider,
        LlmCall.status != "cache_hit",
        LlmCall.created_at >= since,
    )
    return int(session.scalar(query) or 0)
