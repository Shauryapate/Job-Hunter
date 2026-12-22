"""Storing jobs and their sources, and closing jobs that are gone (ARCHITECTURE 12.2, ADR-013).

A job is one opening; each place it was read from is a job_sources row. A job shows the
text of its highest-priority open source (jobs.source_priority; a tie goes to the most
recently seen) and is open while any of its sources is open.

Places stay current (ADR-013 point 2): each source keeps its own cities, country and tier in
its meta, and refresh_places, the only code that writes Job.cities, Job.country and
Job.location_tier, sets them to the union over the job's OPEN sources. It runs after every
change to a job's sources: added, merged, seen again, reopened and closed (close_source is the
one way to close a source, also for companies.count_old_source_misses). A job with no open
source keeps the places it had when its last source closed. A source seen again (by its
source id, so with no place check in find_match) whose places can no longer match the other
open sources of its job moves to a job of its own: one job never holds two places that could
not have merged.

Each source read by a run also keeps in its meta the company it was read for (READ_FOR); a
manual add (upsert_job with company_id None, the paste path of api/jobs.py) never sets it and
drops it from a source it sees again, so a job the owner re-adds by hand is never counted as an
old feed (ADR-013 point 3) until a run reads that source for the company again.
companies.count_old_source_misses uses it to tell a company's own old feed from a link the
owner pasted.

Closing is the only step that can lose an open job, so it is strict: count_misses is called
only after a complete read; a source is closed after close_after_misses complete reads in a
row without it; a manual source is never counted; a source that is seen again is reopened.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from jobhunter.db.models import Job, JobSource
from jobhunter.pipeline.config import JobsConfig, SourcesConfig
from jobhunter.pipeline.dedupe import Match, places_match, source_id_conflict, source_row
from jobhunter.pipeline.normalise import NormalisedJob
from jobhunter.sources.base import RawJob, SourceKind, SourceResult

UpsertOutcome = Literal["new", "updated", "unchanged", "merged", "reopened", "skipped_invalid"]

OPEN = "open"
CLOSED = "closed"
MANUAL: SourceKind = "manual"
CAREERS_PAGE_EMPTY_LIMIT = 3  # 0 jobs from a page that had this many open: treat as incomplete
READ_FOR = "read_for"  # job_sources.meta: the company id a run read the source for


def upsert_job(
    session: Session,
    user_id: int,
    job: RawJob,
    norm: NormalisedJob,
    match: Match,
    company_id: int | None,
    cfg: SourcesConfig,
    now: datetime,
) -> UpsertOutcome:
    """Store one opening that find_match has looked at, and say what happened.

    new: a new job with one source. merged: a new source on an existing job. reopened: a
    closed source was seen again. updated: the text of the source the job shows changed.
    unchanged: anything else. skipped_invalid: a run read gave a source id already stored for
    another company's job (two companies on one careers host); nothing is written, so neither
    job is overwritten. A manual add (company_id None) is never skipped: its source id is the
    owner's own link to that one posting, so re-adding it always reopens it. A source seen
    again whose places no longer fit its job moves to a new job (outcome new). The session is
    flushed, so the next find_match sees the row; the caller commits.
    """
    source = source_row(session, user_id, job)
    if (
        source is not None
        and company_id is not None
        and source_id_conflict(source.job, job, norm, company_id)
    ):
        return "skipped_invalid"
    if source is not None:
        outcome = _seen_again(session, source, job, norm, company_id, cfg.jobs, now)
    else:
        target = session.get(Job, match.job_id) if match.job_id is not None else None
        if target is None or target.user_id != user_id:
            _new_job(session, user_id, job, norm, company_id, cfg.jobs, now)
            outcome = "new"
        else:
            _add_source(session, target, user_id, job, norm, company_id, cfg.jobs, now)
            outcome = "merged"
    session.flush()
    return outcome


def count_misses(
    session: Session,
    user_id: int,
    kind: SourceKind,
    source_key: str,
    seen_ids: set[str],
    cfg: JobsConfig,
    now: datetime,
    *,
    company_id: int | None = None,
) -> int:
    """After a COMPLETE read of one feed: count a miss for each open source not seen.

    A seen source gets missing_count 0. At close_after_misses misses the source is closed,
    and a job with no open source left is closed. Manual sources are never counted. When
    company_id is given, only jobs of that company (or without a company) are counted, so
    two companies that share a careers host never close each other's jobs. Returns the
    number of jobs closed. Never call this after a failed or incomplete read.
    """
    if kind == MANUAL:
        return 0
    statement = (
        select(JobSource)
        .join(Job, JobSource.job_id == Job.id)
        .where(
            JobSource.user_id == user_id,
            JobSource.source_kind == kind,
            JobSource.source_key == source_key,
            JobSource.closed_at.is_(None),
        )
        .options(selectinload(JobSource.job).selectinload(Job.sources))
        .order_by(JobSource.id)
    )
    if company_id is not None:
        statement = statement.where(or_(Job.company_id == company_id, Job.company_id.is_(None)))
    closed = 0
    for source in session.scalars(statement):
        if source.external_id in seen_ids:
            source.missing_count = 0
            continue
        source.missing_count += 1
        if source.missing_count >= cfg.close_after_misses:
            closed += close_source(source, cfg, now)
    session.flush()
    return closed


def close_source(source: JobSource, cfg: JobsConfig, now: datetime) -> int:
    """Close one source and refresh its job's places; close the job when no source of it is
    open any more. Returns 1 when the job was closed now, else 0. The one way to close a
    source (count_misses and companies.count_old_source_misses)."""
    source.closed_at = now
    target = source.job
    refresh_places(target, cfg)
    if target.status != OPEN or any(other.closed_at is None for other in target.sources):
        return 0
    target.status = CLOSED
    target.closed_at = now
    return 1


def refresh_places(target: Job, cfg: JobsConfig) -> None:
    """ADR-013 "Places stay current": the job's cities, country and tier are the union over its
    open sources. The only code that writes these three fields (a test checks it). A job with
    no open source keeps the places it has.

    Cities: in source priority order, each once. Country: IN when any source is in India, else
    other when any is abroad, else unknown. Tier: the best one.
    """
    open_sources = [source for source in target.sources if source.closed_at is None]
    if not open_sources:
        return
    cities, country, tier = _union(open_sources, cfg, _places(target))
    target.cities = cities
    target.country = country
    target.location_tier = tier


def complete_for_closing(
    session: Session,
    user_id: int,
    kind: SourceKind,
    source_key: str,
    result: SourceResult,
) -> bool:
    """True when this read may close jobs: count_misses is called only then.

    False for an incomplete read, a read with an error, a manual source, and a careers page
    that gave 0 jobs while 3 or more of its jobs were open (a page redesign must not close
    everything, ARCHITECTURE 12.2).
    """
    if kind == MANUAL or not result.complete or result.error_kind is not None:
        return False
    if kind != "careers_page" or result.jobs:
        return True
    open_count = session.scalar(
        select(func.count(JobSource.id)).where(
            JobSource.user_id == user_id,
            JobSource.source_kind == kind,
            JobSource.source_key == source_key,
            JobSource.closed_at.is_(None),
        )
    )
    return (open_count or 0) < CAREERS_PAGE_EMPTY_LIMIT


# ---------------------------------------------------------------- helpers


def _meta(job: RawJob, norm: NormalisedJob, read_for: int | None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "departments": list(job.departments),
        "employment_type": job.employment_type,
        "workplace_hint": job.workplace_hint,
        "cities": list(norm.location.cities),
        "country": norm.location.country,
        "location_tier": norm.location.tier,
    }
    if read_for is not None:
        meta[READ_FOR] = read_for
    return meta


def _places(target: Job) -> dict[str, Any]:
    """The places stored on a job now: used for a source whose meta has none (older rows)."""
    return {
        "cities": list(target.cities or []),
        "country": target.country or "unknown",
        "location_tier": target.location_tier,
    }


def _union(
    sources: list[JobSource], cfg: JobsConfig, fallback: dict[str, Any]
) -> tuple[list[str], str, int | None]:
    """The cities, country and tier of these sources together (see refresh_places)."""
    cities: list[str] = []
    countries: set[str] = set()
    tiers: list[int] = []
    for source in sorted(sources, key=lambda s: _priority(s.source_kind, cfg)):
        places = {**fallback, **source.meta}
        cities += [city for city in places["cities"] if city not in cities]
        countries.add(places["country"])
        if places["location_tier"] is not None:
            tiers.append(places["location_tier"])
    country = next((name for name in ("IN", "other") if name in countries), "unknown")
    return cities, country, min(tiers, default=None)


def _fits_its_job(source: JobSource, norm: NormalisedJob, cfg: JobsConfig) -> bool:
    """True when the places of source (just seen as norm) can match the other open sources of
    its job, as find_match would require for a merge (dedupe.places_match)."""
    target = source.job
    others = [s for s in target.sources if s is not source and s.closed_at is None]
    if not others:
        return True
    cities, country, _tier = _union(others, cfg, _places(target))
    return places_match(norm.location, cities, country)


def _priority(kind: str, cfg: JobsConfig) -> int:
    order: list[str] = list(cfg.source_priority)
    return order.index(kind) if kind in order else len(order)


def _is_shown_source(job: Job, source: JobSource, cfg: JobsConfig) -> bool:
    """True when source is the one whose text the job shows (source was just seen)."""
    mine = _priority(source.source_kind, cfg)
    for other in job.sources:
        if other is source or other.closed_at is not None:
            continue
        theirs = _priority(other.source_kind, cfg)
        if theirs < mine or (theirs == mine and other.last_seen_at > source.last_seen_at):
            return False
    return True


def _write_content(target: Job, job: RawJob, norm: NormalisedJob, company_id: int | None) -> None:
    """Copy the text and the normalised fields of one source onto the job (not its places:
    refresh_places writes those)."""
    target.title = job.title
    target.company_name = job.company_name
    target.norm_title = norm.title
    target.norm_company = norm.company
    target.role_family = norm.family
    target.location_raw = job.location_raw
    target.workplace = norm.location.workplace
    target.url = job.url
    target.apply_url = job.apply_url
    target.canonical_url = norm.canonical_url
    target.description_text = job.description_text
    target.content_hash = norm.content_hash
    if job.posted_at is not None:
        target.posted_at = job.posted_at
    target.primary_source_kind = job.source_kind
    if target.company_id is None and company_id is not None:
        target.company_id = company_id


def _mark_open(target: Job, now: datetime) -> None:
    target.status = OPEN
    target.closed_at = None
    target.last_seen_at = now


def _new_job(
    session: Session,
    user_id: int,
    job: RawJob,
    norm: NormalisedJob,
    company_id: int | None,
    cfg: JobsConfig,
    now: datetime,
) -> Job:
    target = Job(user_id=user_id, first_seen_at=now, last_seen_at=now, status=OPEN)
    session.add(target)
    _add_source(session, target, user_id, job, norm, company_id, cfg, now, shown=True)
    return target


def _add_source(
    session: Session,
    target: Job,
    user_id: int,
    job: RawJob,
    norm: NormalisedJob,
    company_id: int | None,
    cfg: JobsConfig,
    now: datetime,
    *,
    shown: bool | None = None,
) -> JobSource:
    source = JobSource(
        user_id=user_id,
        job=target,
        source_kind=job.source_kind,
        source_key=job.source_key,
        external_id=job.external_id,
        url=job.url,
        canonical_url=norm.canonical_url,
        first_seen_at=now,
        last_seen_at=now,
        missing_count=0,
        closed_at=None,
        meta=_meta(job, norm, company_id),
    )
    session.add(source)
    if shown is None:
        shown = _is_shown_source(target, source, cfg)
    if shown:
        _write_content(target, job, norm, company_id)
    refresh_places(target, cfg)
    _mark_open(target, now)
    return source


def _seen_again(
    session: Session,
    source: JobSource,
    job: RawJob,
    norm: NormalisedJob,
    company_id: int | None,
    cfg: JobsConfig,
    now: datetime,
) -> UpsertOutcome:
    was_closed = source.closed_at is not None
    source.closed_at = None
    source.missing_count = 0
    source.last_seen_at = now
    source.url = job.url
    source.canonical_url = norm.canonical_url
    source.meta = _meta(job, norm, company_id)  # a paste (None) drops READ_FOR: see the top
    if not _fits_its_job(source, norm, cfg):
        _move_to_new_job(session, source, job, norm, company_id, cfg, now)
        return "new"
    target = source.job
    changed = False
    if _is_shown_source(target, source, cfg):
        changed = target.content_hash != norm.content_hash
        _write_content(target, job, norm, company_id)
    refresh_places(target, cfg)
    _mark_open(target, now)
    if was_closed:
        return "reopened"
    return "updated" if changed else "unchanged"


def _move_to_new_job(
    session: Session,
    source: JobSource,
    job: RawJob,
    norm: NormalisedJob,
    company_id: int | None,
    cfg: JobsConfig,
    now: datetime,
) -> None:
    """Give source a job of its own (same company); its old job keeps its other sources."""
    old = source.job
    target = Job(
        user_id=source.user_id,
        company_id=old.company_id,
        first_seen_at=now,
        last_seen_at=now,
        status=OPEN,
    )
    session.add(target)
    source.job = target
    _write_content(target, job, norm, company_id)
    refresh_places(target, cfg)
    refresh_places(old, cfg)
