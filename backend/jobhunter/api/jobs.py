"""Job routes: list with filters and paging, one job, and manual add (ARCHITECTURE 12.5).

Manual add reads a pasted link through the polite client (the denylist is checked before any
request) or takes pasted text, then stores it through the same dedupe and store code as a run.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Final, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import ColumnElement, String, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session, selectinload

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.meta import with_config
from jobhunter.api.schemas_jobs import (
    JobDetailOut,
    JobOut,
    JobPage,
    ManualJobOut,
    ManualLinkIn,
    ManualTextIn,
    SourceOut,
)
from jobhunter.config import get_settings
from jobhunter.db.base import utcnow
from jobhunter.db.models import Job, JobSource, TrackerEntry
from jobhunter.pipeline.config import LocationsConfig, RolesConfig, SourcesConfig
from jobhunter.pipeline.dedupe import find_match
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.normalise import normalise_job
from jobhunter.pipeline.run import load_locations, load_roles, load_sources
from jobhunter.pipeline.store import upsert_job
from jobhunter.sources.base import (
    ATS_KINDS,
    HttpGetter,
    RawJob,
    SourceKind,
    SystemClock,
    Workplace,
    is_http_url,
)
from jobhunter.sources.http import PoliteClient
from jobhunter.sources.manual import ManualAddError, raw_job_from_text, raw_job_from_url
from jobhunter.sources.registry import build_sources
from jobhunter.tracker.decisions import DecisionFilter, decision_filter, entries_for

router = APIRouter(prefix="/jobs")

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]
ClientFactory = Callable[[SourcesConfig], HttpGetter]

PLACEHOLDER_HOST: Final = "jobhunter.invalid"  # sources/manual.py: pasted text without a link
NOT_FOUND: Final = "Job not found."
PASTE_INSTEAD: Final = "Paste the job text instead."
TEXT_NEEDED: Final = "A title, a company and at least 200 characters of job text are needed."
_LINK_MESSAGES: Final[dict[str, str]] = {
    "denied_domain": f"This site cannot be read by the app. {PASTE_INSTEAD}",
    "bad_url": "This link is not a valid web address.",
    "not_public_host": "This link does not point to a public website.",
    "robots_disallowed": f"This site does not allow automated reading. {PASTE_INSTEAD}",
    "login_required": f"This page needs a login. {PASTE_INSTEAD}",
    "needs_browser": f"This page shows its job only in a browser. {PASTE_INSTEAD}",
    "no_jobs_found": f"No job could be found at this link. {PASTE_INSTEAD}",
    "board_not_found": "The job was not found at this link. It may be closed.",
    "http_404": "The job was not found at this link. It may be closed.",
    "too_large": f"This page is too large to read. {PASTE_INSTEAD}",
    "bad_content_type": f"This link is not a web page. {PASTE_INSTEAD}",
}
_UNREACHABLE: Final = "The site did not answer. Try again later, or paste the job text."
_UNREACHABLE_KINDS: Final = frozenset(
    {
        "timeout",
        "network",
        "rate_limited",
        "http_5xx",
        "host_circuit_open",
        "robots_unreachable",
        "crawl_delay_too_long",
    }
)
_OTHER: Final = f"The job could not be read from this link. {PASTE_INSTEAD}"
_SYSTEM_NAMES: Final[dict[str, str]] = {
    "workday": "Workday",
    "smartrecruiters": "SmartRecruiters",
    "keka": "Keka",
    "darwinbox": "Darwinbox",
}


def get_client_factory() -> ClientFactory:
    """Makes the polite client for one manual add. Tests override this dependency."""
    cache_dir = get_settings().data_dir / "cache" / "http"

    def make(cfg: SourcesConfig) -> HttpGetter:
        return PoliteClient(cfg.http, cache_dir, SystemClock())

    return make


Clients = Annotated[ClientFactory, Depends(get_client_factory)]


# ---------------------------------------------------------------- shapes


def shown_url(url: str) -> str:
    """The posting link as the UI may show it.

    "" for the placeholder of pasted text, and for a stored link that is not a readable http(s)
    URL (a row stored before RawJob refused such links), so one bad row never breaks a page.
    """
    if not is_http_url(url):
        return ""
    return "" if urlsplit(url).hostname == PLACEHOLDER_HOST else url


def shown_apply_url(url: str | None) -> str | None:
    """The apply link as the UI may show it: None when there is none or it cannot be read."""
    return url if url is not None and is_http_url(url) else None


def _kinds(job: Job) -> list[str]:
    return list(dict.fromkeys(source.source_kind for source in job.sources))


def job_out(job: Job, entry: TrackerEntry | None = None) -> JobOut:
    """JobOut of a row (its sources must be loaded) with the owner's decision, if any."""
    return JobOut.model_validate(_job_fields(job, entry))


def _job_fields(job: Job, entry: TrackerEntry | None) -> dict[str, object]:
    return {
        "id": job.id,
        "title": job.title,
        "company_name": job.company_name,
        "company_id": job.company_id,
        "role_family": job.role_family,
        "location_raw": job.location_raw,
        "cities": list(job.cities),
        "country": job.country,
        "workplace": job.workplace,
        "location_tier": job.location_tier,
        "url": shown_url(job.url),
        "apply_url": shown_apply_url(job.apply_url),
        "posted_at": job.posted_at,
        "first_seen_at": job.first_seen_at,
        "last_seen_at": job.last_seen_at,
        "status": job.status,
        "closed_at": job.closed_at,
        "source_kinds": _kinds(job),
        "decision": None if entry is None else entry.decision,
        "tracker_status": None if entry is None else entry.tracker_status,
        "decided_at": None if entry is None else entry.decided_at,
    }


def job_detail(job: Job, entry: TrackerEntry | None = None) -> JobDetailOut:
    """JobDetailOut of a row (its sources must be loaded) with the owner's decision, if any."""
    sources = [
        SourceOut(
            kind=source.source_kind,
            source_key=source.source_key,
            url=shown_url(source.url),
            first_seen_at=source.first_seen_at,
            last_seen_at=source.last_seen_at,
            closed_at=source.closed_at,
        )
        for source in job.sources
    ]
    return JobDetailOut.model_validate(
        _job_fields(job, entry) | {"description_text": job.description_text, "sources": sources}
    )


# ---------------------------------------------------------------- list and one


def _json_list_has(column: InstrumentedAttribute[list[str]], value: str) -> ColumnElement[bool]:
    """A JSON list column holds value (any case). Portable: a LIKE on the JSON text."""
    needle = json.dumps(value.strip().lower())
    return func.lower(cast(column, String)).contains(needle, autoescape=True)


def _filters(
    user_id: int,
    q: str | None,
    status: str,
    source: str | None,
    city: str | None,
    workplace: str | None,
    family: str | None,
    company_id: int | None,
    decision: DecisionFilter | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [Job.user_id == user_id]
    if status != "all":
        conditions.append(Job.status == status)
    if q and q.strip():
        needle = q.strip().lower()
        conditions.append(
            or_(
                func.lower(Job.title).contains(needle, autoescape=True),
                func.lower(Job.company_name).contains(needle, autoescape=True),
            )
        )
    if source:
        kinds = select(JobSource.job_id).where(
            JobSource.user_id == user_id, JobSource.source_kind == source
        )
        conditions.append(Job.id.in_(kinds))
    if city and city.strip():
        conditions.append(_json_list_has(Job.cities, city))
    if workplace:
        conditions.append(Job.workplace == workplace)
    if family:
        conditions.append(Job.role_family == family)
    if company_id is not None:
        conditions.append(Job.company_id == company_id)
    if decision is not None:
        conditions.append(decision_filter(user_id, decision))
    return conditions


@router.get("", response_model=JobPage)
def list_jobs(
    db: Db,
    user_id: UserId,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Literal["open", "closed", "all"] = "open",
    source: SourceKind | None = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    workplace: Workplace | None = None,
    family: Annotated[str | None, Query(max_length=40)] = None,
    company_id: int | None = None,
    decision: DecisionFilter | None = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> JobPage:
    """Jobs, newest first (first_seen_at). decision: keep, skip or none (not decided)."""
    conditions = _filters(user_id, q, status, source, city, workplace, family, company_id, decision)
    total = db.scalar(select(func.count(Job.id)).where(*conditions)) or 0
    rows = db.scalars(
        select(Job)
        .where(*conditions)
        .options(selectinload(Job.sources))
        .order_by(Job.first_seen_at.desc(), Job.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    decided = entries_for(db, user_id, [row.id for row in rows])  # one query for the page
    items = [job_out(row, decided.get(row.id)) for row in rows]
    return JobPage(items=items, total=total, page=page, page_size=page_size)


def _load_job(db: Session, user_id: int, job_id: int) -> Job | None:
    found: Job | None = db.scalar(
        select(Job)
        .where(Job.id == job_id, Job.user_id == user_id)
        .options(selectinload(Job.sources))
    )
    return found


def _entry(db: Session, user_id: int, job_id: int) -> TrackerEntry | None:
    return entries_for(db, user_id, [job_id]).get(job_id)


@router.get("/{job_id}", response_model=JobDetailOut)
def get_job(job_id: int, db: Db, user_id: UserId) -> JobDetailOut:
    """One job with its text and sources."""
    job = _load_job(db, user_id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return job_detail(job, _entry(db, user_id, job_id))


# ---------------------------------------------------------------- manual add


def link_message(kind: str, system: str | None = None) -> str:
    """The plain message for a manual-add link that could not be read.

    For a link on a system we do not read (ADR-012 point 8), the message names that system.
    """
    if kind == "not_read_system":
        name = _SYSTEM_NAMES.get(system or "", "a hiring system")
        return f"This job is on {name}, which JobHunter does not read. {PASTE_INSTEAD}"
    if kind in _UNREACHABLE_KINDS:
        return _UNREACHABLE
    return _LINK_MESSAGES.get(kind, _OTHER)


def _read(
    body: ManualLinkIn | ManualTextIn,
    cfg: SourcesConfig,
    roles: RolesConfig,
    make_client: ClientFactory,
) -> RawJob:
    if isinstance(body, ManualTextIn):
        try:
            return raw_job_from_text(
                body.title, body.company, body.text, body.location, body.url, cfg
            )
        except ManualAddError as error:
            message = TEXT_NEEDED if error.kind == "no_jobs_found" else link_message(error.kind)
            raise HTTPException(status_code=422, detail=message) from None
    sources = build_sources(cfg, lambda text: role_family(text, roles) is not None)
    adapters = {kind: sources[kind] for kind in ATS_KINDS}
    client = make_client(cfg)
    try:
        return raw_job_from_url(body.url, client, cfg, adapters)
    except ManualAddError as error:
        raise HTTPException(
            status_code=422, detail=link_message(error.kind, error.system)
        ) from None
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


def _store(
    db: Session,
    user_id: int,
    raw: RawJob,
    cfg: SourcesConfig,
    roles: RolesConfig,
    locations: LocationsConfig,
) -> tuple[int, bool]:
    """Store one manual job (no intake filter, no company). Returns (job id, merged)."""
    now = utcnow()
    norm = normalise_job(raw, role_family(raw.title, roles), locations)
    for attempt in range(2):  # a double click can race on the job_sources unique key
        try:
            match = find_match(db, user_id, raw, norm, cfg.dedupe, company_id=None, now=now)
            upsert_job(db, user_id, raw, norm, match, None, cfg, now)
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempt:
                raise HTTPException(status_code=409, detail="Please try again.") from None
    job_id = db.scalar(
        select(JobSource.job_id).where(
            JobSource.user_id == user_id,
            JobSource.source_kind == raw.source_kind,
            JobSource.source_key == raw.source_key,
            JobSource.external_id == raw.external_id,
        )
    )
    if job_id is None:  # pragma: no cover  (upsert_job always writes this row)
        raise HTTPException(status_code=500, detail="The job could not be stored.")
    return job_id, match.job_id is not None


@router.post("/manual", status_code=201, response_model=ManualJobOut)
def add_manual(
    body: ManualLinkIn | ManualTextIn, db: Db, user_id: UserId, make_client: Clients
) -> ManualJobOut:
    """Add one job by link or pasted text. 422 with a plain message when it cannot be read."""
    cfg = with_config(load_sources)
    roles = with_config(load_roles)
    locations = with_config(load_locations)
    raw = _read(body, cfg, roles, make_client)
    job_id, merged = _store(db, user_id, raw, cfg, roles, locations)
    db.expire_all()
    job = _load_job(db, user_id, job_id)
    if job is None:  # pragma: no cover
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    detail = job_detail(job, _entry(db, user_id, job_id))
    return ManualJobOut.model_validate(detail.model_dump() | {"merged": merged})
