"""Phase 1 API shapes (ARCHITECTURE section 12.5). JSON field names exactly as written there."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from jobhunter.pipeline.config import Category
from jobhunter.sources.base import AtsKind, ProbeStatus, Region
from jobhunter.tracker.decisions import Decision, TrackerStatus

Country = Literal["IN", "other", "unknown"]
WorkplaceOut = Literal["remote", "hybrid", "onsite", "unknown"]
Watch = Literal["active", "paused", "removed"]
CheckStatus = Literal["unverified", "verified", "needs_manual_check", "failed"]
RunStatusOut = Literal["running", "ok", "partial", "failed", "abandoned"]
TriggerOut = Literal["schedule", "manual", "cli"]

_ATS_RE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# ---------------------------------------------------------------- jobs


class SourceOut(BaseModel):
    kind: str
    source_key: str
    url: str
    first_seen_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None


class JobOut(BaseModel):
    id: int
    title: str
    company_name: str
    company_id: int | None
    role_family: str | None
    location_raw: str
    cities: list[str]
    country: Country
    workplace: WorkplaceOut
    location_tier: Literal[1, 2, 3] | None
    url: str
    apply_url: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    status: Literal["open", "closed"]
    closed_at: datetime | None
    source_kinds: list[str]
    decision: Decision | None = None  # the owner's keep or skip; null when not decided
    tracker_status: TrackerStatus | None = None
    decided_at: datetime | None = None


class JobDetailOut(JobOut):
    description_text: str
    sources: list[SourceOut]


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    page: int
    page_size: int


class ManualJobOut(JobDetailOut):
    merged: bool


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ManualLinkIn(_Input):
    """Manual add by link."""

    url: str = Field(min_length=1, max_length=2000)


class ManualTextIn(_Input):
    """Manual add by pasted text."""

    title: str = Field(max_length=1000)
    company: str = Field(max_length=500)
    text: str = Field(max_length=200_000)
    location: str = Field(default="", max_length=500)
    url: str | None = Field(default=None, max_length=2000)


# ---------------------------------------------------------------- companies


def _blank_to_none(value: Any) -> Any:
    """The UI sends "" for a cleared field."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    careers_url: str | None
    ats: str | None
    ats_token: str | None
    ats_region: str
    category: str | None
    cities: list[str]
    origin: Literal["seed", "owner"]
    watch: Watch
    check_status: CheckStatus
    last_checked_at: datetime | None
    last_error_kind: str | None
    detected_system: str | None
    open_jobs: int = 0


class _CompanyFields(_Input):
    """Optional fields shared by CompanyIn and CompanyPatch. "" or null clears a field."""

    careers_url: str | None = Field(default=None, max_length=1000)
    ats: str | None = None
    ats_token: str | None = None
    ats_region: Literal["global", "eu"] | None = None
    category: Category | None = None
    cities: list[str] | None = Field(default=None, max_length=50)

    @field_validator(
        "name", "careers_url", "ats", "ats_token", "category", mode="before", check_fields=False
    )
    @classmethod
    def _blank(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("ats")
    @classmethod
    def _ats(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower()
        if not _ATS_RE.match(value):
            raise ValueError("hiring system: lower-case letters, digits, - or _")
        return value

    @field_validator("ats_token")
    @classmethod
    def _token(cls, value: str | None) -> str | None:
        if value is not None and not _TOKEN_RE.match(value):
            raise ValueError("token: letters, digits, '.', '-' or '_' only")
        return value

    @field_validator("cities")
    @classmethod
    def _cities(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [" ".join(city.split())[:100] for city in value]
        return [city for city in cleaned if city]


class CompanyIn(_CompanyFields):
    """Body of POST /api/companies. Only the name is required."""

    name: str = Field(min_length=1, max_length=200)


class CompanyPatch(_CompanyFields):
    """Any field of CompanyIn, plus watch. Only the fields sent are changed."""

    name: str | None = Field(default=None, max_length=200)
    watch: Watch | None = None


class FeedPair(_Input):
    """One (system, token) the page already showed, so "Look further" skips it."""

    system: AtsKind
    token: str = Field(min_length=1, max_length=200)


class FindFeedIn(_Input):
    """Body of POST /api/companies/{id}/find-feed."""

    skip: list[FeedPair] = Field(default_factory=list, max_length=50)


class FeedProbeOut(BaseModel):
    """What one probe of the feed check answered (design 4.2). Short values only."""

    model_config = ConfigDict(from_attributes=True)

    system: AtsKind
    token: str
    region: Region
    status: ProbeStatus
    job_count: int | None
    more: bool
    board_name: str | None
    sample_titles: list[str]
    board_url: str | None
    error_kind: str | None
    note: str | None  # "moved to {host}", "request limit" or "time limit"


class FindFeedOut(BaseModel):
    probes: list[FeedProbeOut]


class ConfirmFeedIn(_Input):
    """Body of POST /api/companies/{id}/confirm-feed. The feed check reads global hosts only."""

    system: AtsKind
    token: str = Field(min_length=1, max_length=200)
    region: Literal["global"] = "global"


class ConfirmFeedOut(CompanyOut):
    old_open_jobs: int  # open jobs of this company from other sources a run may close later
    may_close: bool  # the new system's rule: may its reads close jobs at all


# ---------------------------------------------------------------- runs


class RunCounts(BaseModel):
    companies: int = 0
    companies_ok: int = 0
    companies_needs_check: int = 0  # a person must look (Workday, page needs JavaScript, ...)
    companies_failed: int = 0
    fetched: int = 0
    kept: int = 0
    skipped_role: int = 0
    skipped_location: int = 0
    skipped_invalid: int = 0
    skipped_expired: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    merged: int = 0
    reopened: int = 0
    closed: int = 0


class RunCompanyLine(BaseModel):
    slug: str
    kind: str | None
    status: Literal["ok", "needs_check", "failed", "skipped"]
    fetched: int = 0
    kept: int = 0
    new: int = 0
    closed: int = 0
    error_kind: str | None = None
    detected: str | None = None  # the hiring system found on the way (workday, greenhouse, ...)
    link: str | None = None  # where it was found, for the owner to open


class RunError(BaseModel):
    slug: str | None
    kind: str


class RunOut(BaseModel):
    id: int
    trigger: TriggerOut
    dry_run: bool
    status: RunStatusOut
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    only: list[str] | None
    totals: RunCounts
    llm_calls: int
    cost_inr: float


class RunDetailOut(RunOut):
    by_source: dict[str, RunCounts]
    companies: list[RunCompanyLine]
    errors: list[RunError]


class RunStartIn(_Input):
    dry_run: bool = False
    only: list[str] | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("only")
    @classmethod
    def _slugs(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = list(dict.fromkeys(slug.strip().lower() for slug in value))
        if any(not _SLUG_RE.match(slug) or len(slug) > 120 for slug in cleaned):
            raise ValueError("each entry must be a company slug")
        return cleaned


# ---------------------------------------------------------------- meta


class FamilyOut(BaseModel):
    key: str
    label: str


class AtsKindOut(BaseModel):
    key: AtsKind
    label: str
    may_close: bool  # sources.yaml feeds: may a read of this system close jobs at all


class MetaOut(BaseModel):
    families: list[FamilyOut]
    cities: list[str]
    source_kinds: list[str]
    categories: list[str]
    ats_kinds: list[AtsKindOut]
