"""Seed fixes: change one field of a seed row, only while it still holds the old seed value.

Design 5.2 (2026-12-23). Seed sync never changes a row, so a corrected link in
config/companies.yaml never reaches a stored company. config/seed_fixes.yaml lists each fix as
slug, field, the old seed value (`was`) and the new one (`now`). A fix is written only when the
row is a seed row and the field still equals `was`; any other value means the owner edited it,
and it is reported and never touched. No network, no jobs, no job sources. The caller holds
the run lock for `apply` (a run writes the same rows) and commits.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.config import load_yaml_config
from jobhunter.db.models import Company
from jobhunter.pipeline.companies import REMOVED
from jobhunter.pipeline.config import PipelineConfigError
from jobhunter.sources.base import ATS_KINDS

FixField = Literal["careers_url", "ats", "ats_token"]
FixStatus = Literal["apply", "done", "owner_changed", "removed", "missing"]


class SeedFix(BaseModel):
    """One fix: set `field` of seed `slug` from `was` to `now`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str = Field(min_length=1, max_length=120)
    field: FixField
    was: str | None = Field(max_length=1000)
    now: str | None = Field(max_length=1000)
    why: str = Field(min_length=1, max_length=300)

    def resets_status(self) -> bool:
        """True when the fix changes what is read, so the old check result no longer holds.

        A link or token change always does. An `ats` change does only when the old or the new
        value is a system we read; a note-only rename (oracle -> oraclecloud) keeps the
        detected system, which the JavaScript-only reason needs (design section 6).
        """
        if self.field != "ats":
            return True
        return self.was in ATS_KINDS or self.now in ATS_KINDS


class SeedFixesFile(BaseModel):
    """The whole of config/seed_fixes.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fixes: list[SeedFix]

    @field_validator("fixes")
    @classmethod
    def _checked(cls, value: list[SeedFix]) -> list[SeedFix]:
        keys = [(fix.slug, fix.field) for fix in value]
        if len(keys) != len(set(keys)):
            raise ValueError("two fixes change the same field of the same seed")
        if any(fix.was == fix.now for fix in value):
            raise ValueError("a fix must change the value (was equals now)")
        return value


@dataclass(frozen=True)
class PlannedFix:
    """A fix and what it would do to the stored row (`current` is the stored value)."""

    fix: SeedFix
    status: FixStatus
    company_id: int | None = None
    current: str | None = None


def load_seed_fixes() -> SeedFixesFile:
    """Read and validate config/seed_fixes.yaml. The error names the file, never its content."""
    try:
        return SeedFixesFile.model_validate(load_yaml_config("seed_fixes"))
    except OSError as exc:
        kind = type(exc).__name__
        raise PipelineConfigError(f"config/seed_fixes.yaml could not be read ({kind})") from None
    except ValidationError as exc:
        count = exc.error_count()
        raise PipelineConfigError(f"config/seed_fixes.yaml is invalid ({count} errors)") from None
    except ValueError as exc:
        raise PipelineConfigError(f"config/seed_fixes.yaml could not be read: {exc}") from None


def plan(session: Session, user_id: int, fixes: Sequence[SeedFix]) -> list[PlannedFix]:
    """What each fix would do to this user's rows. Writes nothing."""
    slugs = {fix.slug for fix in fixes}
    rows = session.scalars(
        select(Company).where(Company.user_id == user_id, Company.slug.in_(slugs))
    )
    by_slug = {row.slug: row for row in rows}
    return [_plan_one(fix, by_slug.get(fix.slug)) for fix in fixes]


def _plan_one(fix: SeedFix, company: Company | None) -> PlannedFix:
    if company is None:
        return PlannedFix(fix, "missing")
    current: str | None = getattr(company, fix.field)
    return PlannedFix(fix, _status(fix, company, current), company.id, current)


def _status(fix: SeedFix, company: Company, current: str | None) -> FixStatus:
    if company.watch == REMOVED:
        return "removed"
    if current == fix.now:
        return "done"
    if company.origin == "seed" and current == fix.was:
        return "apply"
    return "owner_changed"


def apply(session: Session, planned: Sequence[PlannedFix]) -> int:
    """Write the `apply` fixes and return how many were written. Flushes; the caller commits.

    Each write checks again that the field still equals `was` (compare and set). The three
    check fields (check_status, last_error_kind, detected_system) describe the old link, so
    they are reset only for a fix that changes what is read (SeedFix.resets_status).
    """
    written = 0
    for item in planned:
        if item.status != "apply" or item.company_id is None:
            continue
        company = session.get(Company, item.company_id)
        if company is None or getattr(company, item.fix.field) != item.fix.was:
            continue
        setattr(company, item.fix.field, item.fix.now)
        if item.fix.resets_status():
            company.check_status = "unverified"
            company.last_error_kind = None
            company.detected_system = None
        written += 1
    session.flush()
    return written
