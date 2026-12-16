"""Shared test helpers for the LLM layer (fake providers, config, requests)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models.llm import LlmCache, LlmCall
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest, LLMResponse

GROQ_URL = "https://api.groq.test/openai/v1"
GEMINI_URL = "https://gemini.test/v1beta"
GROQ_CHAT = f"{GROQ_URL}/chat/completions"
GEMINI_EXTRACT = f"{GEMINI_URL}/models/gemini-lite:generateContent"
USER_ID = 1


def config_data(**overrides: Any) -> dict[str, Any]:
    """A config mapping with the same shape as config/llm.yaml."""
    data: dict[str, Any] = {
        "providers": {
            "groq": {
                "base_url": GROQ_URL,
                "models": {"extract": "groq-small", "write": "groq-large"},
                "allow_personal": True,
                "daily_call_limit": 5,
                "timeout_seconds": 5,
            },
            "gemini": {
                "base_url": GEMINI_URL,
                "models": {"extract": "gemini-lite", "write": "gemini-lite"},
                "allow_personal": False,
                "daily_call_limit": 5,
                "timeout_seconds": 5,
            },
        },
        "order": ["groq", "gemini"],
        "retries": 2,
        "backoff_seconds": 2,
        "max_wait_seconds": 30,
        "cache": {"enabled": True},
    }
    data.update(overrides)
    return data


@dataclass
class FakeSleep:
    """Records waits instead of sleeping."""

    waits: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


Outcome = LLMResponse | str | Exception


@dataclass
class FakeProvider:
    """A scripted provider. A str outcome becomes a reply with that text."""

    name: str
    outcomes: list[Outcome] = field(default_factory=list)
    configured: bool = True
    requests: list[LLMRequest] = field(default_factory=list)

    def is_configured(self) -> bool:
        return self.configured

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if not self.outcomes:
            # pytest.fail raises a BaseException, so the router cannot swallow it.
            pytest.fail(f"{self.name} called more often than scripted")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, str):
            return LLMResponse(
                text=outcome,
                provider=self.name,
                model=f"{self.name}-model",
                prompt_tokens=11,
                completion_tokens=7,
            )
        return outcome


def rate_limited(retry_after: float | None = None) -> LLMError:
    return LLMError("rate_limit", "rate limited", status_code=429, retry_after=retry_after)


def http_error(status: int | None) -> LLMError:
    return LLMError("http", f"HTTP {status}", status_code=status)


def make_request(text: str = "Extract the job as JSON.", **kwargs: Any) -> LLMRequest:
    return LLMRequest(task="extract", messages=[LLMMessage(role="user", content=text)], **kwargs)


class Job(BaseModel):
    """A small schema used by complete_json tests."""

    title: str
    years: int


def call_rows(factory: Callable[[], Session]) -> list[LlmCall]:
    with factory() as session:
        return list(session.scalars(select(LlmCall).order_by(LlmCall.id)))


def cache_rows(factory: Callable[[], Session]) -> list[LlmCache]:
    with factory() as session:
        return list(session.scalars(select(LlmCache)))


def statuses(factory: Callable[[], Session]) -> list[tuple[str, str, str | None]]:
    return [(r.provider, r.status, r.error_kind) for r in call_rows(factory)]
