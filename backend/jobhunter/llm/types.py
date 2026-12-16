"""Request, response and error types shared by the whole LLM layer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["system", "user", "assistant"]
Task = Literal["extract", "write"]
ErrorKind = Literal["no_key", "rate_limit", "timeout", "http", "bad_json", "budget", "all_failed"]


class LLMMessage(BaseModel):
    """One chat message."""

    role: Role
    content: str


class LLMRequest(BaseModel):
    """What a caller asks for. The task picks the model through config/llm.yaml."""

    task: Task
    messages: list[LLMMessage] = Field(min_length=1)
    json_mode: bool = True
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2000, gt=0)
    purpose: str = Field(default="", max_length=100)  # usage-log label, no personal data
    personal: bool = False  # True when the prompt contains resume content (ADR-007)


class LLMResponse(BaseModel):
    """What a provider (or the cache) returns."""

    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False


class LLMError(Exception):
    """An LLM failure. The message never holds prompts, replies or keys."""

    def __init__(
        self,
        kind: ErrorKind,
        message: str = "",
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(f"{kind}: {message}" if message else kind)
        self.kind: ErrorKind = kind
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
        self._retryable = retryable

    @property
    def retryable(self) -> bool:
        """Rate limits, timeouts, network errors and 5xx are worth another try."""
        if self._retryable is not None:
            return self._retryable
        if self.kind in ("rate_limit", "timeout"):
            return True
        if self.kind != "http":
            return False
        return self.status_code is None or self.status_code >= 500
