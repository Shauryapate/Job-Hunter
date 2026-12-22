"""API response and request shapes (ARCHITECTURE section 7.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from jobhunter.resume.schema import FactsBank


class ResumeOut(BaseModel):
    """A resume row without its raw text."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_filename: str
    status: Literal["parsed", "confirmed"]
    is_master: bool
    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    facts: FactsBank
    parse_warnings: list[str]


class FactsIn(BaseModel):
    """Body of PUT /api/resume/facts. expected_updated_at is the updated_at the client loaded
    (ISO 8601); a different value on the row gives 409."""

    facts: FactsBank
    expected_updated_at: datetime


class ConfirmIn(BaseModel):
    """Body of POST /api/resume/confirm, with the same stale-write check as FactsIn."""

    expected_updated_at: datetime


class ProviderStatus(BaseModel):
    """One provider: key present, calls used today, daily limit."""

    configured: bool
    calls_today: int
    daily_call_limit: int


class ProvidersOut(BaseModel):
    groq: ProviderStatus
    gemini: ProviderStatus


class ResumeStatus(BaseModel):
    exists: bool
    confirmed: bool


class StatusOut(BaseModel):
    """Response of GET /api/status."""

    providers: ProvidersOut
    resume: ResumeStatus
    version: str
