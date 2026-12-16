"""Typed view of config/llm.yaml."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from jobhunter.config import load_yaml_config
from jobhunter.llm.types import Task

ProviderName = Literal["groq", "gemini"]


class LLMConfigError(ValueError):
    """config/llm.yaml is missing or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProviderModels(_Strict):
    """Task name to model name."""

    extract: str = Field(min_length=1)
    write: str = Field(min_length=1)

    def for_task(self, task: Task) -> str:
        """Model name for a task."""
        return self.extract if task == "extract" else self.write


class ProviderConfig(_Strict):
    """Settings for one provider."""

    base_url: str
    models: ProviderModels
    allow_personal: bool
    daily_call_limit: int = Field(ge=0)
    timeout_seconds: float = Field(gt=0)

    @field_validator("base_url")
    @classmethod
    def _https_only(cls, value: str) -> str:
        """Keys travel in headers, so the URL must be https."""
        if not value.startswith("https://"):
            raise ValueError("base_url must start with https://")
        return value.rstrip("/")


class CacheConfig(_Strict):
    """Response cache switch."""

    enabled: bool = True


class LLMConfig(_Strict):
    """The whole of config/llm.yaml."""

    providers: dict[ProviderName, ProviderConfig]
    order: list[ProviderName] = Field(min_length=1)
    retries: int = Field(ge=0, le=10)
    backoff_seconds: float = Field(ge=0)
    max_wait_seconds: float = Field(gt=0, le=300)
    cache: CacheConfig = CacheConfig()

    @model_validator(mode="after")
    def _order_matches_providers(self) -> LLMConfig:
        if len(set(self.order)) != len(self.order):
            raise ValueError("order lists a provider more than once")
        missing = [name for name in self.order if name not in self.providers]
        if missing:
            raise ValueError(f"order names providers with no settings: {', '.join(missing)}")
        return self


def _describe(error: ValidationError) -> str:
    parts = []
    for item in error.errors():
        location = ".".join(str(piece) for piece in item["loc"]) or "<root>"
        parts.append(f"{location}: {item['msg']}")
    return "; ".join(parts)


def parse_llm_config(data: dict[str, Any]) -> LLMConfig:
    """Validate a raw mapping. Raises LLMConfigError with every problem listed."""
    try:
        return LLMConfig.model_validate(data)
    except ValidationError as exc:
        raise LLMConfigError(f"config/llm.yaml is invalid: {_describe(exc)}") from None


def load_llm_config() -> LLMConfig:
    """Read and validate config/llm.yaml."""
    try:
        data = load_yaml_config("llm")
    except OSError as exc:  # the OS message holds the full path, so only the kind is kept
        raise LLMConfigError(f"config/llm.yaml could not be read ({type(exc).__name__})") from None
    except ValueError as exc:  # includes ConfigFileError: names the file, never its content
        raise LLMConfigError(f"config/llm.yaml could not be read: {exc}") from None
    return parse_llm_config(data)
