"""Finding the stored job that an incoming opening is the same as (ARCHITECTURE 12.2, ADR-013).

A wrong merge hides a job from the owner, a missed merge only shows it twice. So every rule
is guarded, and a guard that fails means "not this job":

- never two different companies (company_id when both have one, else the normalised name),
  not even for the same source id: two companies on one careers host can reuse an id. A
  manual id is the owner's own link or text, so a second paste of it replaces the first;
- never two different levels: the sets of level marks (normalise.level_tokens) must be equal
  for the link rule and the title rule ("Data Scientist I" and "II", "L4" and "L5", "Grade B"
  and "Grade C" stay two jobs);
- never two places that cannot match: the cities of the location text and of the title
  count, and a stored job has the cities of all its open sources (store.py), so the order
  in which sources merge cannot get around the check;
- never into a job that has an open source of the same feed (same kind and source key) with
  another id: that feed lists two postings, so the company itself counts them as two;
- only open jobs, or jobs closed in the last posted_window_days, so a re-post is never
  buried under an old record;
- a link match also needs the same title words (page-title words and the company name
  aside) and places that can match, so a shared careers or apply page that many postings
  point at never merges them.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict
from rapidfuzz import fuzz
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session, selectinload

from jobhunter.db.base import utcnow
from jobhunter.db.models import Job, JobSource
from jobhunter.pipeline.config import DedupeConfig
from jobhunter.pipeline.normalise import (
    LocationInfo,
    NormalisedJob,
    comparable_title,
    level_tokens,
)
from jobhunter.sources.base import RawJob, SourceKind
from jobhunter.sources.domains import canonical_url

MatchReason = Literal["same_source_id", "same_url", "similar", "new"]

MANUAL: SourceKind = "manual"
# Phrases that page titles add around a job title ("Job Application for Data Scientist at
# Acme", "Data Scientist | Careers"). Trimmed from the ends only, and only for the link rule.
_PAGE_PREFIXES: tuple[tuple[str, ...], ...] = (
    ("job", "application", "for"),
    ("apply", "for"),
    ("careers",),
    ("jobs",),
)
_PAGE_SUFFIXES: tuple[tuple[str, ...], ...] = (("at",), ("careers",), ("jobs",))


class Match(BaseModel):
    """The result of find_match: the stored job (or None for a new job) and why."""

    model_config = ConfigDict(frozen=True)

    job_id: int | None
    reason: MatchReason


def find_match(
    session: Session,
    user_id: int,
    job: RawJob,
    norm: NormalisedJob,
    cfg: DedupeConfig,
    *,
    company_id: int | None = None,
    now: datetime | None = None,
) -> Match:
    """The stored job that `job` is the same as, by the four rules of ADR-013, in order.

    company_id is the watchlist company the job was read for (None for a manual job); now is
    the time of the run (for "closed in the last posted_window_days").
    """
    source = source_row(session, user_id, job)
    if source is not None and not source_id_conflict(source.job, job, norm, company_id):
        return Match(job_id=source.job_id, reason="same_source_id")
    cutoff = (now or utcnow()) - timedelta(days=cfg.posted_window_days)
    candidates = _candidates(session, user_id, norm, company_id, cutoff)
    allowed = [cand for cand in candidates if _may_merge(cand, job, norm, company_id)]
    url_job = _best(_url_scores(allowed, job, norm), cfg.title_similarity)
    if url_job is not None:
        return Match(job_id=url_job, reason="same_url")
    similar_job = _best(_similar_scores(allowed, job, norm, cfg), cfg.title_similarity)
    if similar_job is not None:
        return Match(job_id=similar_job, reason="similar")
    return Match(job_id=None, reason="new")


# ---------------------------------------------------------------- rule 1


def source_row(session: Session, user_id: int, job: RawJob) -> JobSource | None:
    """The stored source with job's exact source id (kind, source key, external id), if any."""
    found: JobSource | None = session.scalar(
        select(JobSource).where(
            JobSource.user_id == user_id,
            JobSource.source_kind == job.source_kind,
            JobSource.source_key == job.source_key,
            JobSource.external_id == job.external_id,
        )
    )
    return found


def source_id_conflict(
    stored: Job, job: RawJob, norm: NormalisedJob, company_id: int | None
) -> bool:
    """True when the stored job with job's source id is another company's job.

    Two companies on one careers host can give the same id; that is never one job. A manual
    id is the owner's own link or text, so it never conflicts.
    """
    return job.source_kind != MANUAL and not _same_company(stored, norm, company_id)


# ---------------------------------------------------------------- candidates and guards


def _company_filter(norm: NormalisedJob, company_id: int | None) -> ColumnElement[bool]:
    if company_id is None:
        return Job.norm_company == norm.company
    return or_(
        Job.company_id == company_id,
        and_(Job.company_id.is_(None), Job.norm_company == norm.company),
    )


def _candidates(
    session: Session,
    user_id: int,
    norm: NormalisedJob,
    company_id: int | None,
    cutoff: datetime,
) -> list[Job]:
    """Jobs of the same company that are open or were closed after cutoff, by id."""
    statement = (
        select(Job)
        .where(
            Job.user_id == user_id,
            _company_filter(norm, company_id),
            or_(Job.status == "open", Job.closed_at >= cutoff),
        )
        .options(selectinload(Job.sources))
        .order_by(Job.id)
    )
    return list(session.scalars(statement))


def _same_company(cand: Job, norm: NormalisedJob, company_id: int | None) -> bool:
    if company_id is not None and cand.company_id is not None:
        return cand.company_id == company_id
    return cand.norm_company == norm.company


def _feed_conflict(cand: Job, job: RawJob) -> bool:
    """True when cand has an open source of the same feed with another external id."""
    return any(
        source.closed_at is None
        and source.source_kind == job.source_kind
        and source.source_key == job.source_key
        and source.external_id != job.external_id
        for source in cand.sources
    )


def _may_merge(cand: Job, job: RawJob, norm: NormalisedJob, company_id: int | None) -> bool:
    return (
        _same_company(cand, norm, company_id)
        and level_tokens(cand.norm_title) == level_tokens(norm.title)
        and not _feed_conflict(cand, job)
    )


def _best(scored: list[tuple[float, int]], threshold: int) -> int | None:
    """The job id with the highest score at or above threshold; a tie goes to the lowest id."""
    passing = [(score, job_id) for score, job_id in scored if score >= threshold]
    if not passing:
        return None
    return min(passing, key=lambda item: (-item[0], item[1]))[1]


# ---------------------------------------------------------------- rule 2


def _job_urls(job: RawJob, norm: NormalisedJob) -> set[str]:
    urls = {norm.canonical_url}
    if job.apply_url:
        urls.add(canonical_url(job.apply_url))
    return urls


def _trim_once(words: list[str], company: tuple[str, ...]) -> list[str]:
    """words without one page-title phrase or the company name at either end."""
    for edge in (company, *_PAGE_PREFIXES):
        if edge and len(words) > len(edge) and tuple(words[: len(edge)]) == edge:
            return words[len(edge) :]
    for edge in (company, *_PAGE_SUFFIXES):
        if edge and len(words) > len(edge) and tuple(words[-len(edge) :]) == edge:
            return words[: -len(edge)]
    return words


def _link_title(norm_title: str, company: str) -> str:
    """comparable_title with page-title phrases and the company name trimmed from the ends."""
    name = tuple(company.split())
    words = norm_title.split()
    trimmed = _trim_once(words, name)
    while trimmed != words:
        words, trimmed = trimmed, _trim_once(trimmed, name)
    return comparable_title(" ".join(words))


def _url_scores(cands: list[Job], job: RawJob, norm: NormalisedJob) -> list[tuple[float, int]]:
    """Candidates that share the posting or apply link and a place, scored by title.

    token_sort_ratio on the titles with page-title phrases and the company name trimmed
    from the ends: "Data Scientist" and "Job Application for Data Scientist at Acme
    Analytics" match, but "Data Engineer" and "Data Engineer, Streaming Platform" behind one
    shared link do not, and neither do two cities that cannot match.
    """
    urls = _job_urls(job, norm)
    title = _link_title(norm.title, norm.company)
    scored = []
    for cand in cands:
        stored = {cand.canonical_url} | {source.canonical_url for source in cand.sources}
        if not urls & stored or not places_match(norm.location, cand.cities, cand.country):
            continue
        score = fuzz.token_sort_ratio(title, _link_title(cand.norm_title, cand.norm_company))
        scored.append((score, cand.id))
    return scored


# ---------------------------------------------------------------- rule 3


def _place_country(country: str, cities: list[str]) -> str:
    """The country for the place check: a job with a known city and no country in its
    location text is in India (every known city is Indian), so it never meets a job abroad."""
    return "IN" if cities and country == "unknown" else country


def places_match(a: LocationInfo, b_cities: list[str], b_country: str) -> bool:
    """Places that can match (ADR-013 point 2): never India and abroad; city sets (location
    text and title, for a stored job those of all its open sources) that overlap, or one
    side without a city."""
    countries = {_place_country(a.country, a.cities), _place_country(b_country, b_cities)}
    if countries == {"IN", "other"}:
        return False
    if not a.cities or not b_cities:
        return True
    return bool(set(a.cities) & set(b_cities))


def _dates_match(a: datetime | None, b: datetime | None, window_days: int) -> bool:
    if a is None or b is None:
        return True
    return abs(a - b) <= timedelta(days=window_days)


def _similar_scores(
    cands: list[Job], job: RawJob, norm: NormalisedJob, cfg: DedupeConfig
) -> list[tuple[float, int]]:
    title = comparable_title(norm.title, norm.company)
    scored = []
    for cand in cands:
        if not places_match(norm.location, cand.cities, cand.country):
            continue
        if not _dates_match(job.posted_at, cand.posted_at, cfg.posted_window_days):
            continue
        score = fuzz.token_sort_ratio(title, comparable_title(cand.norm_title, cand.norm_company))
        scored.append((score, cand.id))
    return scored
