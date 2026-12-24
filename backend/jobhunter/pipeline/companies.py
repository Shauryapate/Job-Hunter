"""The watchlist: seed sync, the spec a source needs, the check status after a read, and the
misses of sources a company is no longer read from.

ARCHITECTURE 12.2 and 12.3. A seed is inserted once, when its slug is new for the user. It is
never inserted again, also after the owner removed it, and seed sync never changes a row.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from datetime import datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from jobhunter.db.models import Company, Job, JobSource
from jobhunter.db.models.company import SLUG_LENGTH
from jobhunter.pipeline.config import CompaniesFile, CompanySeed, JobsConfig
from jobhunter.pipeline.store import MANUAL, READ_FOR, close_source
from jobhunter.sources.base import (
    ATS_KINDS,
    MANUAL_CHECK_KINDS,
    CompanySpec,
    SourceKind,
    SourceResult,
)

ACTIVE: Final = "active"
PAUSED: Final = "paused"
REMOVED: Final = "removed"
_SLUG_SPLIT = re.compile(r"[^a-z0-9]+")
_FALLBACK_SLUG: Final = "company"


def company_from_seed(user_id: int, seed: CompanySeed) -> Company:
    """A new (not yet added) companies row for one seed: origin seed, unverified, active."""
    return Company(
        user_id=user_id,
        name=seed.name,
        slug=seed.slug,
        careers_url=seed.careers_url,
        ats=seed.ats,
        ats_token=seed.ats_token,
        ats_region=seed.ats_region,
        category=seed.category,
        cities=list(seed.cities),
        origin="seed",
        watch=ACTIVE,
        check_status="unverified",
    )


def existing_slugs(session: Session, user_id: int) -> set[str]:
    """Every slug the user has, whatever its watch state (removed included)."""
    return set(session.scalars(select(Company.slug).where(Company.user_id == user_id)))


def sync_seeds(session: Session, user_id: int, seeds: CompaniesFile) -> int:
    """Insert the seeds whose slug the user does not have yet. Returns how many.

    Existing rows are never changed, and a removed company is never brought back. The session
    is flushed; the caller commits.
    """
    known = existing_slugs(session, user_id)
    added = 0
    for seed in seeds.companies:
        if seed.slug in known:
            continue
        session.add(company_from_seed(user_id, seed))
        known.add(seed.slug)
        added += 1
    session.flush()
    return added


def runnable_slugs(session: Session, user_id: int, seeds: CompaniesFile) -> set[str]:
    """Slugs a run may be limited to (`only`): companies not removed, plus seeds not stored yet."""
    rows = session.execute(
        select(Company.slug, Company.watch).where(Company.user_id == user_id)
    ).all()
    stored = {row.slug for row in rows}
    allowed = {row.slug for row in rows if row.watch != REMOVED}
    return allowed | {seed.slug for seed in seeds.companies if seed.slug not in stored}


def company_spec(company: Company) -> CompanySpec:
    """What a source needs to read this company."""
    return CompanySpec(
        company_id=company.id,
        slug=company.slug,
        name=company.name,
        careers_url=company.careers_url,
        ats=company.ats,
        ats_token=company.ats_token,
        ats_region="eu" if company.ats_region == "eu" else "global",
    )


def source_kind_for(spec: CompanySpec) -> SourceKind | None:
    """A hiring-system kind (any of the six in ATS_KINDS) with a token: that adapter; else a
    careers link; else None."""
    for kind in ATS_KINDS:
        if spec.ats == kind and spec.ats_token:
            return kind
    if spec.careers_url:
        return "careers_page"
    return None


def record_check(company: Company, result: SourceResult, now: datetime) -> None:
    """Write what one read learned about the company. Never called in a dry run.

    Status: no error kind: verified; a kind in MANUAL_CHECK_KINDS: needs_manual_check; any
    other kind: failed. last_checked_at and last_error_kind are set every time. A board found
    on the careers page is saved (detected_system; and ats, token and region when the adapter
    read it without error), so later runs use the adapter directly.
    """
    kind = result.error_kind
    if kind is None:
        company.check_status = "verified"
    elif kind in MANUAL_CHECK_KINDS:
        company.check_status = "needs_manual_check"
    else:
        company.check_status = "failed"
    company.last_checked_at = now
    company.last_error_kind = kind
    board = result.detected
    if board is None:
        return
    company.detected_system = board.system[:40]
    if board.system in ATS_KINDS and board.token and kind is None:
        company.ats = board.system
        company.ats_token = board.token
        company.ats_region = board.region


def count_old_source_misses(
    session: Session,
    user_id: int,
    company_id: int,
    current: Collection[tuple[str, str]],
    cfg: JobsConfig,
    now: datetime,
) -> int:
    """A miss for each open old source of this company (see _is_old_source).

    ADR-013 point 3 "After a source switch". Call it only after a complete read of the
    company's current source and after store.count_misses for that read (a source of the
    current feed then has missing_count 0 exactly when the read saw it). At close_after_misses
    misses the source is closed (store.close_source, which refreshes the job's places), and a
    job with no open source left is closed. Returns the number of jobs closed.
    """
    statement = (
        select(JobSource)
        .join(Job, JobSource.job_id == Job.id)
        .where(
            JobSource.user_id == user_id,
            Job.company_id == company_id,
            JobSource.closed_at.is_(None),
            JobSource.source_kind != MANUAL,
        )
        .options(selectinload(JobSource.job).selectinload(Job.sources))
        .order_by(JobSource.id)
    )
    closed = 0
    for source in session.scalars(statement):
        if not _is_old_source(source, company_id, current):
            continue
        source.missing_count += 1
        if source.missing_count >= cfg.close_after_misses:
            closed += close_source(source, cfg, now)
    session.flush()
    return closed


def _is_old_source(
    source: JobSource, company_id: int, current: Collection[tuple[str, str]]
) -> bool:
    """True for a feed this company was read from before a real source switch.

    A switch is known from the source itself: a run read it for this company (its meta has
    READ_FOR = company_id; a manual add never sets it and drops it from a source it re-adds, so
    a pasted link of any kind is never counted), and its (kind, key) is not one of the current
    read. A run reads only the
    company's current source, so a key the company was read from that is not current any more
    is a key from before a switch (a board found on the page, the owner's edit, or an older
    careers-page key format). Never counted either: a source whose job was also seen in the
    current read (it has an open source of a current key with missing_count 0).
    """
    if (source.source_kind, source.source_key) in current:
        return False
    if source.meta.get(READ_FOR) != company_id:
        return False
    return not any(
        other.closed_at is None
        and other.missing_count == 0
        and (other.source_kind, other.source_key) in current
        for other in source.job.sources
    )


def make_slug(name: str, taken: Collection[str]) -> str:
    """A slug from a company name (lower-case letters, digits, single hyphens), unique in taken."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    base = "-".join(part for part in _SLUG_SPLIT.split(folded.lower()) if part)
    base = base[: SLUG_LENGTH - 8].strip("-") or _FALLBACK_SLUG
    slug, number = base, 2
    while slug in taken:
        slug = f"{base}-{number}"
        number += 1
    return slug
