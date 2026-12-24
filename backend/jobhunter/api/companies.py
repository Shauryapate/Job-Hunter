"""Company routes: the watchlist list, add and edit, and the feed check (ARCHITECTURE 12.5).

Removing a company is watch = removed: the row is kept, so seed sync never adds it back.

The feed check (design 4.4 to 4.8, hard rule 7): find-feed only shows what each official feed
answered and writes nothing to companies, jobs or job sources. A found board is a suggestion
until the owner presses "Use this board" (confirm-feed). Both hold the run lock while they
fetch, so no run and no second press fetches or writes at the same time. The confirm reads
the board again as it is now (no page from the cache) before it saves it.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.meta import with_config
from jobhunter.api.runs import IN_PROGRESS, Worker
from jobhunter.api.schemas_jobs import (
    CheckStatus,
    CompanyIn,
    CompanyOut,
    CompanyPatch,
    ConfirmFeedIn,
    ConfirmFeedOut,
    FeedProbeOut,
    FindFeedIn,
    FindFeedOut,
    Watch,
)
from jobhunter.config import get_settings
from jobhunter.db.models import Company, Job, PipelineRun
from jobhunter.pipeline.companies import ACTIVE, REMOVED, existing_slugs, make_slug
from jobhunter.pipeline.config import HttpConfig, RolesConfig, SourcesConfig
from jobhunter.pipeline.feed_finder import (
    CountingGetter,
    FeedNotConfirmable,
    FinderProbe,
    confirm_feed,
    confirm_http_config,
    feed_hint,
    find_feeds,
    finder_http_config,
)
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.run import (
    LockStatus,
    RunInProgress,
    RunWorker,
    finish_lock_run,
    load_roles,
    load_sources,
    start_run,
)
from jobhunter.sources.adapters import BY_KIND
from jobhunter.sources.base import (
    ATS_KINDS,
    AdapterInfo,
    AtsKind,
    Clock,
    FeedAdapter,
    FetchError,
    SystemClock,
)
from jobhunter.sources.denylist import is_denied
from jobhunter.sources.domains import url_host
from jobhunter.sources.http import PoliteClient

router = APIRouter(prefix="/companies")
logger = logging.getLogger(__name__)

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]

NOT_FOUND: Final = "Company not found."
BAD_URL: Final = "The careers link is not a valid web address."
DENIED_URL: Final = "This site cannot be read by the app."
TOKEN_NEEDED: Final = "This hiring system needs the board name."
REMOVED_COMPANY: Final = "This company was removed. Add it back first."
BAD_TOKEN: Final = "This board name is not valid for this hiring system."
NOT_CONFIRMABLE: Final = "This board lists no jobs, so it cannot be confirmed."
_INSERT_TRIES: Final = 3
_TEAMTAILOR_DOMAIN: Final = "teamtailor.com"


@dataclass(frozen=True)
class FeedFinder:
    """What the feed routes probe with (tests replace it through get_feed_finder)."""

    infos: Mapping[AtsKind, AdapterInfo]  # one per hiring system, in registry order
    # a polite client with these http settings (finder_http_config or confirm_http_config)
    make_client: Callable[[HttpConfig], CountingGetter]
    clock: Clock


def get_feed_finder() -> FeedFinder:
    """The adapter list, the finder's polite client and the clock. The route picks the client's
    settings: the finder's for find-feed, the same without the page cache for confirm-feed."""
    cache_dir = get_settings().data_dir / "cache" / "http"

    def make(http: HttpConfig) -> CountingGetter:
        return PoliteClient(http, cache_dir, SystemClock())

    return FeedFinder(infos=BY_KIND, make_client=make, clock=SystemClock())


Finder = Annotated[FeedFinder, Depends(get_feed_finder)]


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


# ---------------------------------------------------------------- feed check


def _feed_company(db: Session, user_id: int, company_id: int) -> Company:
    """404 for another user's company, 422 for a removed one (a run skips it too)."""
    company = _owned(db, user_id, company_id)
    if company.watch == REMOVED:
        raise HTTPException(status_code=422, detail=REMOVED_COMPANY)
    return company


def _take_lock(
    db: Session, user_id: int, slug: str, worker: RunWorker, clock: Clock, stale_minutes: int
) -> PipelineRun:
    """The run lock for one press: 409 while a run is going or another press holds it. A run
    row counts as going until its heartbeat is run.stale_minutes old (config), as for a run."""
    if worker.busy:
        raise HTTPException(status_code=409, detail=IN_PROGRESS)
    try:
        return start_run(
            db, user_id, "manual", True, [slug], clock.now(), stale_minutes=stale_minutes
        )
    except RunInProgress:
        raise HTTPException(status_code=409, detail=IN_PROGRESS) from None


def _finish_lock(db: Session, run: PipelineRun, now: datetime, status: LockStatus) -> None:
    """Finish a press's lock row. A failure here never changes the answer: find-feed wrote
    nothing and its probes are good; confirm-feed has already committed the board (or nothing),
    so the owner gets the true result. The row is then left running and is marked abandoned
    after run.stale_minutes (a press until then gets 409). Logged by exception type only."""
    try:
        finish_lock_run(db, run, now, status)
    except Exception as exc:
        logger.warning("feed check: lock row not finished (%s)", type(exc).__name__)


def _finder_form(system: AtsKind, token: str) -> bool:
    """A Teamtailor board is taken only in the form the finder probes, {name}.teamtailor.com
    (any letter case). A custom careers host comes only through careers-page detection. The
    name itself, and every other system's token, is checked by the adapter's token rule."""
    if system != "teamtailor":
        return True
    name, _dot, domain = token.lower().partition(".")
    return bool(name) and domain == _TEAMTAILOR_DOMAIN


def _adapters(
    infos: Mapping[AtsKind, AdapterInfo], cfg: SourcesConfig, roles: RolesConfig
) -> dict[AtsKind, FeedAdapter]:
    def title_matches(text: str) -> bool:
        return role_family(text, roles) is not None

    return {kind: info.make(cfg, title_matches) for kind, info in infos.items()}


def _probe(
    finder: FeedFinder,
    company: Company,
    cfg: SourcesConfig,
    roles: RolesConfig,
    infos: Mapping[AtsKind, AdapterInfo],
    skip: Collection[tuple[str, str]],
    http: HttpConfig,
) -> list[FinderProbe]:
    """One find_feeds call through a new client with these http settings, closed afterwards."""
    client = finder.make_client(http)
    try:
        return find_feeds(
            company.slug,
            list(infos.values()),
            _adapters(infos, cfg, roles),
            client,
            cfg.finder,
            clock=finder.clock,
            hint=feed_hint(company.ats, company.detected_system),
            skip=skip,
        )
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


@router.post("/{company_id}/find-feed", response_model=FindFeedOut)
def find_feed(
    company_id: int, body: FindFeedIn, db: Db, user_id: UserId, worker: Worker, finder: Finder
) -> FindFeedOut:
    """Try the company's slug on the official feeds. Writes nothing but its own dry run row.

    Uses the page cache as a run does: a second press within http.cache_ttl_minutes sends no
    feed request. A skip pair in a form the finder never shows is 422, with no request.
    """
    company = _feed_company(db, user_id, company_id)
    skip = [(pair.system, pair.token) for pair in body.skip]
    if not all(_finder_form(system, token) for system, token in skip):
        raise HTTPException(status_code=422, detail=BAD_TOKEN)
    cfg = with_config(load_sources)
    roles = with_config(load_roles)
    run = _take_lock(db, user_id, company.slug, worker, finder.clock, cfg.run.stale_minutes)
    status: LockStatus = "ok"
    try:
        http = finder_http_config(cfg)
        probes = _probe(finder, company, cfg, roles, finder.infos, skip, http)
    except Exception:
        status = "failed"
        raise
    finally:
        _finish_lock(db, run, finder.clock.now(), status)
    return FindFeedOut(probes=[FeedProbeOut.model_validate(probe) for probe in probes])


@router.post("/{company_id}/confirm-feed", response_model=ConfirmFeedOut)
def confirm_feed_route(
    company_id: int, body: ConfirmFeedIn, db: Db, user_id: UserId, worker: Worker, finder: Finder
) -> ConfirmFeedOut:
    """Save the board the owner confirmed, after probing it again (never the browser's copy).

    The second probe reads the board as it is now: no page comes from the cache. Writes
    only ats, ats_token, ats_region, check_status and last_error_kind; never jobs or job
    sources. 409 unless that probe is found with jobs. A Teamtailor board in any form but
    {name}.teamtailor.com is 422 with no request. The route commits the confirmed board
    itself, before the lock row is finished, so the board never depends on that second write;
    after any error it rolls back first, so the lock row's commit saves nothing of it.
    """
    company = _feed_company(db, user_id, company_id)
    if not _finder_form(body.system, body.token):
        raise HTTPException(status_code=422, detail=BAD_TOKEN)
    cfg = with_config(load_sources)
    roles = with_config(load_roles)
    run = _take_lock(db, user_id, company.slug, worker, finder.clock, cfg.run.stale_minutes)
    status: LockStatus = "ok"
    try:
        out = _confirm(db, user_id, company, body, finder, cfg, roles)
    except Exception as exc:
        db.rollback()  # nothing half-written is committed by the lock row's commit below
        if not isinstance(exc, HTTPException):
            status = "failed"
        raise
    finally:
        _finish_lock(db, run, finder.clock.now(), status)
    return out


def _confirm(
    db: Session,
    user_id: int,
    company: Company,
    body: ConfirmFeedIn,
    finder: FeedFinder,
    cfg: SourcesConfig,
    roles: RolesConfig,
) -> ConfirmFeedOut:
    """Probe exactly (system, token) again, without the page cache, then write and commit the 5
    fields (the commit is the route's own: the owner's board is saved once it is known good)."""
    info = dataclasses.replace(finder.infos[body.system], candidates=lambda _slug: [body.token])
    http = confirm_http_config(cfg)
    probes = _probe(finder, company, cfg, roles, {body.system: info}, [], http)
    probe = probes[0]
    if probe.error_kind == "bad_url":
        raise HTTPException(status_code=422, detail=BAD_TOKEN)
    try:
        result = confirm_feed(db, company, probe, cfg.feeds)
    except FeedNotConfirmable:
        raise HTTPException(status_code=409, detail=NOT_CONFIRMABLE) from None
    db.commit()
    open_jobs = _open_jobs(db, user_id, [company.id]).get(company.id, 0)
    return ConfirmFeedOut.model_validate(
        _out(company, open_jobs).model_dump()
        | {"old_open_jobs": result.old_open_jobs, "may_close": result.may_close}
    )
