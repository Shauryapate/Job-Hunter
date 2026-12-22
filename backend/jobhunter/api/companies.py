"""Company routes: the watchlist list, add and edit (ARCHITECTURE 12.5).

Removing a company is watch = removed: the row is kept, so seed sync never adds it back.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.meta import with_config
from jobhunter.api.schemas_jobs import CheckStatus, CompanyIn, CompanyOut, CompanyPatch, Watch
from jobhunter.db.models import Company, Job
from jobhunter.pipeline.companies import ACTIVE, REMOVED, existing_slugs, make_slug
from jobhunter.pipeline.run import load_sources
from jobhunter.sources.base import ATS_KINDS, FetchError
from jobhunter.sources.denylist import is_denied
from jobhunter.sources.domains import url_host

router = APIRouter(prefix="/companies")

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]

NOT_FOUND: Final = "Company not found."
BAD_URL: Final = "The careers link is not a valid web address."
DENIED_URL: Final = "This site cannot be read by the app."
TOKEN_NEEDED: Final = "Greenhouse, Lever and Ashby need the board token."
_INSERT_TRIES: Final = 3


def _open_jobs(db: Session, user_id: int, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = db.execute(
        select(Job.company_id, func.count(Job.id))
        .where(Job.user_id == user_id, Job.status == "open", Job.company_id.in_(ids))
        .group_by(Job.company_id)
    ).all()
    return {int(company_id): int(count) for company_id, count in rows if company_id is not None}


def _out(company: Company, open_jobs: int) -> CompanyOut:
    out = CompanyOut.model_validate(company)
    out.open_jobs = open_jobs
    return out


def _check_url(url: str | None) -> None:
    """422 for a careers link that is not http(s) or is on a denied site."""
    if url is None:
        return
    try:
        host = url_host(url)
    except FetchError:
        raise HTTPException(status_code=422, detail=BAD_URL) from None
    extra = with_config(load_sources).http.extra_denied_domains
    if is_denied(host, extra):
        raise HTTPException(status_code=422, detail=DENIED_URL)


def _check_source(company: Company) -> None:
    if company.ats in ATS_KINDS and not company.ats_token:
        raise HTTPException(status_code=422, detail=TOKEN_NEEDED)


def _owned(db: Session, user_id: int, company_id: int) -> Company:
    company = db.get(Company, company_id)
    if company is None or company.user_id != user_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return company


@router.get("", response_model=list[CompanyOut])
def list_companies(
    db: Db,
    user_id: UserId,
    watch: Watch | None = None,
    check_status: CheckStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[CompanyOut]:
    """Companies by name. Without `watch`: every company that is not removed."""
    statement = select(Company).where(Company.user_id == user_id)
    if watch is None:
        statement = statement.where(Company.watch != REMOVED)
    else:
        statement = statement.where(Company.watch == watch)
    if check_status is not None:
        statement = statement.where(Company.check_status == check_status)
    if q and q.strip():
        needle = q.strip().lower()
        statement = statement.where(
            or_(
                func.lower(Company.name).contains(needle, autoescape=True),
                func.lower(Company.slug).contains(needle, autoescape=True),
            )
        )
    rows = db.scalars(statement.order_by(func.lower(Company.name), Company.id)).all()
    counts = _open_jobs(db, user_id, [row.id for row in rows])
    return [_out(row, counts.get(row.id, 0)) for row in rows]


@router.post("", status_code=201, response_model=CompanyOut)
def add_company(body: CompanyIn, db: Db, user_id: UserId) -> CompanyOut:
    """Add a company the owner chose (origin owner). The slug comes from the name."""
    _check_url(body.careers_url)
    for attempt in range(_INSERT_TRIES):  # two adds of one name can race on the slug
        company = Company(
            user_id=user_id,
            name=" ".join(body.name.split()),
            slug=make_slug(body.name, existing_slugs(db, user_id)),
            careers_url=body.careers_url,
            ats=body.ats,
            ats_token=body.ats_token,
            ats_region=body.ats_region or "global",
            category=body.category,
            cities=body.cities or [],
            origin="owner",
            watch=ACTIVE,
            check_status="unverified",
        )
        _check_source(company)
        db.add(company)
        try:
            db.commit()
            return _out(company, 0)
        except IntegrityError:
            db.rollback()
            if attempt + 1 == _INSERT_TRIES:
                raise HTTPException(status_code=409, detail="Please try again.") from None
    raise AssertionError("unreachable")  # pragma: no cover


@router.patch("/{company_id}", response_model=CompanyOut)
def patch_company(company_id: int, body: CompanyPatch, db: Db, user_id: UserId) -> CompanyOut:
    """Change the fields that were sent. Removing is watch = removed (the row is kept)."""
    company = _owned(db, user_id, company_id)
    sent = body.model_fields_set
    if "name" in sent:
        if body.name is None:
            raise HTTPException(status_code=422, detail="The name cannot be empty.")
        company.name = " ".join(body.name.split())
    if "careers_url" in sent:
        _check_url(body.careers_url)
        company.careers_url = body.careers_url
    for name in ("ats", "ats_token", "category"):
        if name in sent:
            setattr(company, name, getattr(body, name))
    if "ats_region" in sent:
        company.ats_region = body.ats_region or "global"
    if "cities" in sent:
        company.cities = body.cities or []
    if "watch" in sent and body.watch is not None:
        company.watch = body.watch
    _check_source(company)
    db.commit()
    return _out(company, _open_jobs(db, user_id, [company.id]).get(company.id, 0))
