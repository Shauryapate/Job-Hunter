"""llm_calls rows and the per-day UTC count."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from jobhunter.db.models.llm import LlmCall
from jobhunter.llm.usage import CallRecord, count_calls_today, record_call, start_of_day
from tests.llm.helpers import USER_ID, call_rows

Factory = Callable[[], Session]
NOW = datetime(2026, 12, 13, 0, 30, tzinfo=UTC)


def _row(provider: str, created: datetime, status: str = "ok") -> LlmCall:
    return LlmCall(
        user_id=USER_ID,
        provider=provider,
        model="m",
        task="extract",
        status=status,
        created_at=created,
        updated_at=created,
    )


def test_record_call_writes_one_row(session_factory: Factory) -> None:
    record = CallRecord("groq", "m1", "write", "p" * 150, "error", "timeout", 1, 2, 30)
    record_call(session_factory, USER_ID, record)
    [row] = call_rows(session_factory)
    assert (row.provider, row.model, row.task, row.status, row.error_kind) == (
        "groq",
        "m1",
        "write",
        "error",
        "timeout",
    )
    assert (row.prompt_tokens, row.completion_tokens, row.latency_ms) == (1, 2, 30)
    assert row.purpose == "p" * 100


def test_record_call_for_missing_user_is_swallowed(session_factory: Factory) -> None:
    record_call(session_factory, 999, CallRecord("groq", "m", "extract", "", "ok"))
    assert call_rows(session_factory) == []


def test_start_of_day_is_utc_midnight() -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    local = datetime(2026, 12, 13, 3, 0, tzinfo=ist)  # 2026-12-12 21:30 UTC
    assert start_of_day(local) == datetime(2026, 12, 12, tzinfo=UTC)
    assert start_of_day(NOW) == datetime(2026, 12, 13, tzinfo=UTC)


def test_count_calls_today(session_factory: Factory) -> None:
    with session_factory() as session:
        session.add_all(
            [
                _row("groq", NOW - timedelta(minutes=10)),
                _row("groq", NOW - timedelta(minutes=31)),  # yesterday in UTC
                _row("groq", NOW, status="error"),
                _row("groq", NOW, status="cache_hit"),
                _row("gemini", NOW),
            ]
        )
        session.commit()
        assert count_calls_today(session, "groq", NOW) == 2
        assert count_calls_today(session, "gemini", NOW) == 1
        assert count_calls_today(session, "other", NOW) == 0


@pytest.mark.usefixtures("frozen_clock")
def test_count_defaults_to_now(session_factory: Factory) -> None:
    record_call(session_factory, USER_ID, CallRecord("groq", "m", "extract", "", "ok"))
    with session_factory() as session:
        assert count_calls_today(session, "groq") == 1
