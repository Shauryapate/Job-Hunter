"""One job finder run (ARCHITECTURE 12.1 and 12.2 "Runs").

Failure modes and what this module does about them:

- One company crashes: every company runs inside its own try; the crash becomes an "internal"
  line (only the exception type is logged) and the run goes on.
- The database is briefly down after a company: the company's commit fails (that company is
  "internal"), a progress write that fails is logged and skipped, and finishing the row is tried
  three times. execute_run never raises.
- A run never finishes (the process was killed): the row keeps its last heartbeat. A row whose
  heartbeat is older than run.stale_minutes is marked abandoned by start_run and at app start.
- Two runs at once: start_run refuses while a running row has a fresh heartbeat
  (RunInProgress), and a partial unique index allows one running row per user, so two racing
  starts cannot both win. Inside the app, RunWorker runs one run at a time.
- The app stops during a run: RunWorker.stop asks the run to stop before the next company; the
  row is finished as partial with the error "stopped".
- A dry run writes: each company is read, then stored in its own transaction that is rolled
  back. Seeds are not synced; seeds not stored yet are processed as rows that are rolled back
  too. Only the run row is written. The network read happens before the transaction opens, so
  SQLite is never locked while a page is fetched.
- A config file is broken: load_run_config raises RunConfigError naming the file.
- A company changes its source (a board found on its careers page, or the owner edits the
  board, token or careers link): the old feed is never read again, so after each complete read
  of the current source a miss goes to each open source that a run read for this company
  (job_sources.meta read_for) under a key that is no longer current, unless its job was seen in
  this read; it closes after the usual close_after_misses reads (ADR-013 point 3). An empty
  complete read of a hiring-system feed counts only when its rule in sources.yaml feeds says
  empty_is_proof (a wrong token is board_not_found, not an empty feed); an empty careers-page
  read never does. A failed or incomplete read counts nothing, and a pasted link of any kind is
  never counted. companies.count_old_source_misses runs after store.count_misses of the same
  read, so "seen in this read" is known.
- A feed is not trusted yet (sources.yaml feeds): with may_close false its reads count no miss
  at all, so they close nothing. With empty_is_proof false an empty read counts no old source,
  is not complete for closing while 3 or more jobs are open under its key (the careers-page
  limit), and with no open job under its key the company gets no_jobs_found (needs a check), so
  a wrong token that answers empty is never taken as a verified board and is never saved.
- A company that needs a person to look (its jobs are on Workday, the page needs JavaScript, the
  board is too big, ...) is not a failure: its line is needs_check with the reason, the system
  found and its link, and it never makes the run partial. Only a real failure does.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.db.models import Company, JobSource, PipelineRun
from jobhunter.pipeline.codes import (
    ABANDONED,
    INTERNAL,
    NO_JOBS_FOUND,
    NO_SOURCE,
    RUN_PAGE_CAP,
    RUN_TIME_LIMIT,
    STOPPED,
    WORKER_BUSY,
    LineKind,
    RunErrorKind,
)
from jobhunter.pipeline.companies import (
    ACTIVE,
    REMOVED,
    company_from_seed,
    company_spec,
    count_old_source_misses,
    existing_slugs,
    record_check,
    source_kind_for,
    sync_seeds,
)
from jobhunter.pipeline.config import (
    CompaniesFile,
    CompanySeed,
    FeedRule,
    LocationsConfig,
    PipelineConfig,
    PipelineConfigError,
    RolesConfig,
    SourcesConfig,
    load_companies_file,
    load_locations_config,
    load_roles_config,
    load_sources_config,
)
from jobhunter.pipeline.dedupe import find_match
from jobhunter.pipeline.intake import intake_decision, role_family
from jobhunter.pipeline.normalise import normalise_job
from jobhunter.pipeline.store import (
    CAREERS_PAGE_EMPTY_LIMIT,
    complete_for_closing,
    count_misses,
    upsert_job,
)
from jobhunter.sources.base import (
    ATS_KINDS,
    MANUAL_CHECK_KINDS,
    AtsKind,
    Clock,
    CompanySpec,
    DetectedBoard,
    FetchError,
    HttpGetter,
    Source,
    SourceKind,
    SourceResult,
    is_http_url,
)
from jobhunter.sources.careers_page import careers_source_key
from jobhunter.sources.registry import build_sources
from jobhunter.tracker.config import TodayConfig, load_today_config

logger = logging.getLogger(__name__)

Trigger = Literal["schedule", "manual", "cli"]
RunStatus = Literal["running", "ok", "partial", "failed", "abandoned"]
LockStatus = Literal["ok", "partial", "failed"]  # how a run row taken only as the lock ends
LineStatus = Literal["ok", "needs_check", "failed", "skipped"]
ConfigName = Literal["sources", "roles", "locations", "companies", "today"]

RUNNING: Final = "running"
DEFAULT_STALE_MINUTES: Final = 15
FINISH_ATTEMPTS: Final = 3
FINISH_RETRY_SECONDS: Final = 2.0
SUBMIT_WAIT_SECONDS: Final = 5.0
MAX_LINK_CHARS: Final = 1000
_ATS_BY_NAME: Final[dict[str, SourceKind]] = {kind: kind for kind in ATS_KINDS}
# A person must look at the company: the manual-check kinds (too_large included), the same kinds
# that give the company needs_manual_check. Everything else that went wrong is a real failure.
NEEDS_CHECK_KINDS: Final[frozenset[str]] = frozenset(MANUAL_CHECK_KINDS)

COUNT_KEYS: Final[tuple[str, ...]] = (
    "companies",
    "companies_ok",
    "companies_needs_check",
    "companies_failed",
    "fetched",
    "kept",
    "skipped_role",
    "skipped_location",
    "skipped_invalid",
    "skipped_expired",
    "new",
    "updated",
    "unchanged",
    "merged",
    "reopened",
    "closed",
)


class RunInProgress(Exception):
    """Another run is running (fresh heartbeat), so a new one is not started."""


class RunConfigError(PipelineConfigError):
    """A Phase 1 config file is missing or invalid. `name` is the file (sources, roles, ...)."""

    def __init__(self, name: ConfigName, detail: str) -> None:
        super().__init__(detail)
        self.name: ConfigName = name

    @property
    def public_message(self) -> str:
        """The message for the API: the file name only."""
        return f"config/{self.name}.yaml is missing or invalid."


class RunSummary(BaseModel):
    """What a run did. Short codes and numbers only, never page text."""

    run_id: int
    status: RunStatus
    dry_run: bool = False
    totals: dict[str, int]
    by_source: dict[str, dict[str, int]]
    companies: list[dict[str, Any]]
    errors: list[dict[str, str | None]]


# ---------------------------------------------------------------- config


def _checked[T](name: ConfigName, loader: Callable[[], T]) -> T:
    try:
        return loader()
    except PipelineConfigError as exc:
        raise RunConfigError(name, str(exc)) from None


def load_sources() -> SourcesConfig:
    """config/sources.yaml. Raises RunConfigError."""
    return _checked("sources", load_sources_config)


def load_roles() -> RolesConfig:
    """config/roles.yaml. Raises RunConfigError."""
    return _checked("roles", load_roles_config)


def load_locations() -> LocationsConfig:
    """config/locations.yaml. Raises RunConfigError."""
    return _checked("locations", load_locations_config)


def load_companies() -> CompaniesFile:
    """config/companies.yaml. Raises RunConfigError."""
    return _checked("companies", load_companies_file)


def load_today() -> TodayConfig:
    """config/today.yaml (the Today queue limits). Raises RunConfigError."""
    return _checked("today", load_today_config)


def load_run_config() -> PipelineConfig:
    """All four config files. Raises RunConfigError naming the first bad file."""
    return PipelineConfig(
        sources=load_sources(),
        roles=load_roles(),
        locations=load_locations(),
        companies=load_companies(),
    )


# ---------------------------------------------------------------- run rows


def empty_counts() -> dict[str, int]:
    """A RunCounts dict with every count 0."""
    return dict.fromkeys(COUNT_KEYS, 0)


def _ms(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() * 1000))


def _abandon(run: PipelineRun) -> None:
    run.status = "abandoned"
    run.finished_at = run.heartbeat_at
    run.duration_ms = _ms(run.started_at, run.heartbeat_at)
    run.errors = [*run.errors, {"slug": None, "kind": ABANDONED}]


def abandon_stale_runs(session: Session, now: datetime, stale_minutes: int) -> int:
    """Mark every running row whose heartbeat is older than stale_minutes abandoned. Commits."""
    cutoff = now - timedelta(minutes=stale_minutes)
    rows = session.scalars(
        select(PipelineRun).where(PipelineRun.status == RUNNING, PipelineRun.heartbeat_at <= cutoff)
    ).all()
    for run in rows:
        _abandon(run)
    session.commit()
    return len(rows)


def start_run(
    session: Session,
    user_id: int,
    trigger: Trigger,
    dry_run: bool,
    only: Sequence[str] | None,
    now: datetime,
    *,
    stale_minutes: int | None = None,
) -> PipelineRun:
    """Insert a running row and commit it. Raises RunInProgress.

    A running row with a heartbeat newer than stale_minutes means a run is in progress. An
    older one is marked abandoned first. Two starts that race both pass the check, but the
    partial unique index lets only one insert win; the other gets RunInProgress.

    stale_minutes is run.stale_minutes of the config the caller loaded; every caller in the app
    passes it. Left out, it is read from config/sources.yaml here (RunConfigError when
    that file is broken), never a number in code, so a caller cannot get another age by
    forgetting it.
    """
    if stale_minutes is None:
        stale_minutes = load_sources().run.stale_minutes
    cutoff = now - timedelta(minutes=stale_minutes)
    running = session.scalars(
        select(PipelineRun).where(PipelineRun.user_id == user_id, PipelineRun.status == RUNNING)
    ).all()
    if any(run.heartbeat_at > cutoff for run in running):
        raise RunInProgress
    for run in running:
        _abandon(run)
    session.flush()
    new_run = PipelineRun(
        user_id=user_id,
        trigger=trigger,
        dry_run=dry_run,
        status=RUNNING,
        started_at=now,
        heartbeat_at=now,
        only=list(only) if only else None,
        totals=empty_counts(),
        by_source={},
        companies=[],
        errors=[],
        llm_calls=0,
        cost_inr=0.0,
    )
    session.add(new_run)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise RunInProgress from None
    return new_run


def last_run_started(session: Session, user_id: int) -> datetime | None:
    """When the latest real (not dry) run started, or None."""
    found: datetime | None = session.scalar(
        select(func.max(PipelineRun.started_at)).where(
            PipelineRun.user_id == user_id, PipelineRun.dry_run.is_(False)
        )
    )
    return found


def refresh_lock_run(session: Session, run: PipelineRun, now: datetime) -> None:
    """Write a new heartbeat on a lock row, so a long holder (find-feeds with several companies)
    keeps the lock while it works. Commits the session.

    One UPDATE ... WHERE status = 'running', as in finish_lock_run: a row that is abandoned or
    finished meanwhile is left alone, so a lost lock is never taken back.
    """
    session.execute(
        update(PipelineRun)
        .where(PipelineRun.id == run.id, PipelineRun.status == RUNNING)
        .values(heartbeat_at=now),
        execution_options={"synchronize_session": False},
    )
    session.commit()
    session.refresh(run)


def finish_lock_run(
    session: Session, run: PipelineRun, now: datetime, status: LockStatus = "ok"
) -> None:
    """Finish a run row that start_run took only as the run lock (the feed check, its confirm,
    the CLI). Commits the session, so a caller first commits or rolls back its own work.

    A row that is not running any more (abandoned or finished meanwhile, by any process) is
    left alone, so "ok" never replaces "abandoned" and a newer run's lock is never released by
    mistake. The database decides, not the session's copy: the app's sessions keep loaded rows
    after a commit (expire_on_commit=False), so the copy can still say running. The check and
    the write are one UPDATE ... WHERE status = 'running' (atomic in SQLite and PostgreSQL, no
    gap between a read and the write). Afterwards `run` is read again, so it shows the row as
    stored.
    """
    session.execute(
        update(PipelineRun)
        .where(PipelineRun.id == run.id, PipelineRun.status == RUNNING)
        .values(
            status=status,
            heartbeat_at=now,
            finished_at=now,
            duration_ms=_ms(run.started_at, now),  # started_at never changes after the insert
        ),
        execution_options={"synchronize_session": False},
    )
    session.commit()
    session.refresh(run)


# ---------------------------------------------------------------- counting


def line_status(error_kind: str | None) -> LineStatus:
    """ok without an error, needs_check for a kind a person must look at, else failed."""
    if error_kind is None:
        return "ok"
    return "needs_check" if error_kind in NEEDS_CHECK_KINDS else "failed"


def _detected_link(board: DetectedBoard | None) -> str | None:
    """The link where the system was found. Only a valid http(s) link of at most
    MAX_LINK_CHARS is kept, so the run page never shows anything else as a link."""
    link = board.url if board is not None else None
    if link is not None and len(link) <= MAX_LINK_CHARS and is_http_url(link):
        return link
    return None


@dataclass
class _Line:
    """One company of a run."""

    slug: str
    kind: str | None
    status: LineStatus
    counts: Counter[str] = field(default_factory=Counter)
    error_kind: LineKind | None = None
    detected: str | None = None  # the hiring system found (workday, greenhouse, ...)
    link: str | None = None  # where it was found

    def as_json(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "kind": self.kind,
            "status": self.status,
            "fetched": self.counts["fetched"],
            "kept": self.counts["kept"],
            "new": self.counts["new"],
            "closed": self.counts["closed"],
            "error_kind": self.error_kind,
            "detected": self.detected,
            "link": self.link,
        }


_STATUS_COUNT: Final[dict[str, str]] = {
    "ok": "companies_ok",
    "needs_check": "companies_needs_check",
    "failed": "companies_failed",
}


def _bump(target: dict[str, int], line: _Line) -> None:
    target["companies"] += 1
    if line.status in _STATUS_COUNT:
        target[_STATUS_COUNT[line.status]] += 1
    for key, value in line.counts.items():
        if key in target:
            target[key] += value


@dataclass
class _Tally:
    """Everything the run row shows, kept in memory and written after each company."""

    totals: dict[str, int] = field(default_factory=empty_counts)
    by_source: dict[str, dict[str, int]] = field(default_factory=dict)
    companies: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, str | None]] = field(default_factory=list)
    fatal: bool = False

    def add(self, line: _Line) -> None:
        _bump(self.totals, line)
        if line.kind is not None:
            _bump(self.by_source.setdefault(line.kind, empty_counts()), line)
        self.companies.append(line.as_json())
        if line.status == "failed":
            self.errors.append({"slug": line.slug, "kind": line.error_kind or INTERNAL})

    def add_error(self, kind: RunErrorKind) -> None:
        """A run-level error (no company), recorded once."""
        entry: dict[str, str | None] = {"slug": None, "kind": kind}
        if entry not in self.errors:
            self.errors.append(entry)

    def status(self) -> RunStatus:
        """failed: an error outside the loop, or failures and no company read. partial: some
        real failure. ok otherwise: a needs_check line alone is not a failure of the run."""
        if self.fatal:
            return "failed"
        read = self.totals["companies_ok"] + self.totals["companies_needs_check"]
        if self.totals["companies_failed"] and not read:
            return "failed"
        return "partial" if self.errors else "ok"

    def write(self, run: PipelineRun) -> None:
        run.totals = dict(self.totals)
        run.by_source = {kind: dict(counts) for kind, counts in self.by_source.items()}
        run.companies = [dict(line) for line in self.companies]
        run.errors = [dict(error) for error in self.errors]

    def summary(self, run_id: int, status: RunStatus, dry_run: bool) -> RunSummary:
        return RunSummary(
            run_id=run_id,
            status=status,
            dry_run=dry_run,
            totals=dict(self.totals),
            by_source={kind: dict(counts) for kind, counts in self.by_source.items()},
            companies=list(self.companies),
            errors=list(self.errors),
        )


# ---------------------------------------------------------------- one run


@dataclass(frozen=True)
class _Header:
    user_id: int
    dry_run: bool
    only: list[str] | None
    status: str
    started_at: datetime


@dataclass(frozen=True)
class _Target:
    """A company to read: a stored row, or (dry run only) a seed that is not stored yet."""

    spec: CompanySpec
    row: int | CompanySeed  # the stored row's id, or the seed


@dataclass
class _Context:
    run_id: int
    header: _Header
    session_factory: Callable[[], Session]
    cfg: PipelineConfig
    client: HttpGetter
    clock: Clock
    sources: dict[SourceKind, Source]
    pages_used: int = 0


def _load_header(session_factory: Callable[[], Session], run_id: int) -> _Header | None:
    with session_factory() as session:
        run = session.get(PipelineRun, run_id)
        if run is None:
            return None
        return _Header(run.user_id, run.dry_run, run.only, run.status, run.started_at)


def _targets(
    session_factory: Callable[[], Session], header: _Header, cfg: PipelineConfig
) -> list[_Target]:
    """The companies of this run, in id order. A real run syncs the seeds first."""
    only = set(header.only) if header.only else None
    with session_factory() as session:
        if not header.dry_run:
            added = sync_seeds(session, header.user_id, cfg.companies)
            session.commit()
            if added:
                logger.info("seed sync: %d new companies", added)
        statement = select(Company).where(Company.user_id == header.user_id).order_by(Company.id)
        if only is None:
            statement = statement.where(Company.watch == ACTIVE)
        else:
            statement = statement.where(Company.slug.in_(only), Company.watch != REMOVED)
        targets = [_Target(company_spec(row), row.id) for row in session.scalars(statement)]
        if header.dry_run:
            stored = existing_slugs(session, header.user_id)
            for seed in cfg.companies.companies:
                if seed.slug in stored or (only is not None and seed.slug not in only):
                    continue
                targets.append(_Target(company_spec(company_from_seed(header.user_id, seed)), seed))
    return targets


def _fetch(source: Source, spec: CompanySpec, client: HttpGetter) -> SourceResult:
    try:
        return source.fetch(spec, client)
    except Exception as exc:  # a source must never raise; if one does, it is a bug
        logger.warning("source %s raised %s", source.kind, type(exc).__name__)
        return SourceResult(error_kind=INTERNAL)


def _delegated_kind(kind: SourceKind, result: SourceResult) -> SourceKind:
    """The kind the jobs were read as: a careers page that found a board hands it on."""
    board = result.detected
    if kind == "careers_page" and board is not None and board.token:
        return _ATS_BY_NAME.get(board.system, kind)
    return kind


def _closing_key(
    kind: SourceKind, spec: CompanySpec, result: SourceResult
) -> tuple[SourceKind, str] | None:
    """(kind, source key) of the feed that was read, for counting misses."""
    read_as = _delegated_kind(kind, result)
    if read_as != kind and result.detected is not None and result.detected.token:
        return read_as, result.detected.token.lower()
    if result.jobs:
        return result.jobs[0].source_kind, result.jobs[0].source_key
    if kind in ATS_KINDS and spec.ats_token:
        return kind, spec.ats_token.lower()
    try:  # a careers page (source_kind_for gives no other kind here)
        return kind, careers_source_key(spec)
    except FetchError:  # a careers link without a readable host
        return None


def _company_row(session: Session, user_id: int, target: _Target) -> Company:
    if isinstance(target.row, int):
        row = session.get(Company, target.row)
        if row is None or row.user_id != user_id:
            raise LookupError("company row is gone")
        return row
    row = company_from_seed(user_id, target.row)
    session.add(row)  # dry run only: rolled back with the rest
    session.flush()
    return row


def _store(
    session: Session,
    ctx: _Context,
    company: Company,
    kind: SourceKind,
    spec: CompanySpec,
    result: SourceResult,
    now: datetime,
) -> Counter[str]:
    """normalise -> intake -> dedupe -> store each job, then count misses after a full read."""
    cfg, user_id = ctx.cfg, ctx.header.user_id
    counts: Counter[str] = Counter()
    for job in result.jobs:
        family = role_family(job.title, cfg.roles)
        norm = normalise_job(job, family, cfg.locations)
        decision = intake_decision(job, norm.location, cfg.roles)
        if decision != "keep":
            counts["skipped_role" if decision == "skip_role" else "skipped_location"] += 1
            continue
        counts["kept"] += 1
        match = find_match(
            session, user_id, job, norm, cfg.sources.dedupe, company_id=company.id, now=now
        )
        counts[upsert_job(session, user_id, job, norm, match, company.id, cfg.sources, now)] += 1
    key = _closing_key(kind, spec, result)
    if key is not None and _may_count_misses(session, ctx, key, result):
        seen = set(result.seen_external_ids)
        seen.update(job.external_id for job in result.jobs if job.source_key == key[1])
        counts["closed"] += count_misses(
            session, user_id, key[0], key[1], seen, cfg.sources.jobs, now, company_id=company.id
        )
        counts["closed"] += _count_old_sources(session, ctx, company.id, key, result, now)
    return counts


def _feed_rule(ctx: _Context, kind: SourceKind) -> FeedRule | None:
    """The sources.yaml feeds rule of a hiring-system kind; None for any other kind."""
    feeds: dict[AtsKind, FeedRule] = ctx.cfg.sources.feeds
    return next((feeds[ats] for ats in ATS_KINDS if ats == kind), None)


def _empty_is_proof(ctx: _Context, kind: SourceKind) -> bool:
    """An empty, well-formed read of this kind is a real answer (never for a careers page)."""
    rule = _feed_rule(ctx, kind)
    return rule is not None and rule.empty_is_proof


def _open_under(session: Session, user_id: int, key: tuple[SourceKind, str]) -> int:
    """The open sources stored under this (kind, source key)."""
    found = session.scalar(
        select(func.count(JobSource.id)).where(
            JobSource.user_id == user_id,
            JobSource.source_kind == key[0],
            JobSource.source_key == key[1],
            JobSource.closed_at.is_(None),
        )
    )
    return int(found or 0)


def _may_count_misses(
    session: Session, ctx: _Context, key: tuple[SourceKind, str], result: SourceResult
) -> bool:
    """True when this read may count misses (its own key's and old sources').

    Never for a feed whose rule says may_close false. Else store.complete_for_closing decides,
    and an empty read of a feed whose empty answer is no proof is, like an empty careers page,
    not complete for closing while CAREERS_PAGE_EMPTY_LIMIT or more jobs are open under its key.
    """
    rule = _feed_rule(ctx, key[0])
    if rule is not None and not rule.may_close:
        return False
    user_id = ctx.header.user_id
    if not complete_for_closing(session, user_id, key[0], key[1], result):
        return False
    if rule is None or rule.empty_is_proof or result.jobs:
        return True
    return _open_under(session, user_id, key) < CAREERS_PAGE_EMPTY_LIMIT


def _unproven_empty(
    session: Session, ctx: _Context, kind: SourceKind, spec: CompanySpec, result: SourceResult
) -> SourceResult:
    """result, or a copy with no_jobs_found when it is an empty read without an error of a feed
    whose empty answer is no proof and no job is open under its key: a wrong token may answer
    exactly like that, so the company needs a check and the board is not saved (record_check
    saves a board only for a read without an error)."""
    if result.jobs or result.error_kind is not None:
        return result
    key = _closing_key(kind, spec, result)
    rule = _feed_rule(ctx, key[0]) if key is not None else None
    if key is None or rule is None or rule.empty_is_proof:
        return result
    if _open_under(session, ctx.header.user_id, key):
        return result
    return result.model_copy(update={"error_kind": NO_JOBS_FOUND})


def _count_old_sources(
    session: Session,
    ctx: _Context,
    company_id: int,
    key: tuple[SourceKind, str],
    result: SourceResult,
    now: datetime,
) -> int:
    """After a complete read of the company's current source (and after store.count_misses for
    it): a miss for each open source a run read for this company under a key that is no longer
    current, unless its job was seen in this read; never a pasted link. Returns the number of
    jobs closed.

    An empty read counts only when key is a hiring-system feed whose rule says empty_is_proof
    (an empty board is a real answer there; a wrong token is board_not_found and never gets
    here). An empty careers page, or an empty read of a feed not trusted that far, is never
    proof that the old jobs are gone. The keys of the jobs just read are always current, so a
    key spelt differently from key can never close the company's live jobs.
    """
    if not result.jobs and not _empty_is_proof(ctx, key[0]):
        return 0
    current = {key, *((job.source_kind, job.source_key) for job in result.jobs)}
    return count_old_source_misses(
        session, ctx.header.user_id, company_id, current, ctx.cfg.sources.jobs, now
    )


def _process(target: _Target, ctx: _Context) -> _Line:
    """Read and store one company. Raises only on a database or programming error."""
    spec = target.spec
    kind = source_kind_for(spec)
    if kind is None:
        return _Line(spec.slug, None, "skipped", error_kind=NO_SOURCE)
    if kind == "careers_page" and ctx.pages_used >= ctx.cfg.sources.careers_page.max_pages_per_run:
        return _Line(spec.slug, kind, "skipped", error_kind=RUN_PAGE_CAP)
    result = _fetch(ctx.sources[kind], spec, ctx.client)
    if kind == "careers_page":
        ctx.pages_used += result.pages_fetched
    counts: Counter[str] = Counter(
        fetched=len(result.jobs),
        skipped_invalid=result.skipped_invalid,
        skipped_expired=result.skipped_expired,
    )
    now = ctx.clock.now()
    with ctx.session_factory() as session:
        company = _company_row(session, ctx.header.user_id, target)
        result = _unproven_empty(session, ctx, kind, spec, result)
        counts.update(_store(session, ctx, company, kind, spec, result, now))
        if ctx.header.dry_run:
            session.rollback()
        else:
            record_check(company, result, now)
            session.commit()
    board = result.detected
    return _Line(
        spec.slug,
        _delegated_kind(kind, result),
        line_status(result.error_kind),
        counts,
        result.error_kind,
        detected=board.system if board is not None else None,
        link=_detected_link(board),
    )


def _safe_process(target: _Target, ctx: _Context) -> _Line:
    try:
        return _process(target, ctx)
    except Exception as exc:
        logger.warning(
            "run %d company %s: failed with %s", ctx.run_id, target.spec.slug, type(exc).__name__
        )
        return _Line(target.spec.slug, source_kind_for(target.spec), "failed", error_kind=INTERNAL)


def _log_line(run_id: int, line: _Line) -> None:
    logger.info(
        "run %d company %s: kind=%s status=%s fetched=%d kept=%d new=%d closed=%d error=%s",
        run_id,
        line.slug,
        line.kind,
        line.status,
        line.counts["fetched"],
        line.counts["kept"],
        line.counts["new"],
        line.counts["closed"],
        line.error_kind,
    )


def _save_progress(ctx: _Context, tally: _Tally) -> None:
    """Write the counts so far and a heartbeat. A failure is logged, never raised."""
    try:
        with ctx.session_factory() as session:
            run = session.get(PipelineRun, ctx.run_id)
            if run is None:
                return
            tally.write(run)
            run.heartbeat_at = ctx.clock.now()
            session.commit()
    except Exception as exc:
        logger.warning("run %d: progress not saved (%s)", ctx.run_id, type(exc).__name__)


def _finish(
    run_id: int,
    session_factory: Callable[[], Session],
    clock: Clock,
    tally: _Tally,
    dry_run: bool,
) -> RunSummary:
    """Write the final row (three tries). Never raises."""
    status = tally.status()
    for attempt in range(FINISH_ATTEMPTS):
        try:
            with session_factory() as session:
                run = session.get(PipelineRun, run_id)
                if run is not None:
                    now = clock.now()
                    tally.write(run)
                    run.status = status
                    run.heartbeat_at = now
                    run.finished_at = now
                    run.duration_ms = _ms(run.started_at, now)
                    session.commit()
            break
        except Exception as exc:
            logger.warning(
                "run %d: finishing failed, try %d (%s)", run_id, attempt + 1, type(exc).__name__
            )
            if attempt + 1 < FINISH_ATTEMPTS:
                clock.sleep(FINISH_RETRY_SECONDS * (attempt + 1))
    totals = tally.totals
    logger.info(
        "run %d finished: status=%s companies=%d ok=%d needs_check=%d failed=%d fetched=%d "
        "kept=%d new=%d closed=%d errors=%d",
        run_id,
        status,
        totals["companies"],
        totals["companies_ok"],
        totals["companies_needs_check"],
        totals["companies_failed"],
        totals["fetched"],
        totals["kept"],
        totals["new"],
        totals["closed"],
        len(tally.errors),
    )
    return tally.summary(run_id, status, dry_run)


def _title_matcher(roles: RolesConfig) -> Callable[[str], bool]:
    def matches(text: str) -> bool:
        return role_family(text, roles) is not None

    return matches


def _loop(ctx: _Context, tally: _Tally, should_stop: Callable[[], bool] | None) -> None:
    targets = _targets(ctx.session_factory, ctx.header, ctx.cfg)
    deadline = ctx.clock.monotonic() + ctx.cfg.sources.run.max_minutes * 60
    for index, target in enumerate(targets):
        if should_stop is not None and should_stop():
            tally.add_error(STOPPED)
            return
        if ctx.clock.monotonic() >= deadline:
            tally.add_error(RUN_TIME_LIMIT)
            for rest in targets[index:]:
                kind = source_kind_for(rest.spec)
                tally.add(_Line(rest.spec.slug, kind, "skipped", error_kind=RUN_TIME_LIMIT))
            return
        line = _safe_process(target, ctx)
        if line.error_kind == RUN_PAGE_CAP:
            tally.add_error(RUN_PAGE_CAP)
        tally.add(line)
        _log_line(ctx.run_id, line)
        _save_progress(ctx, tally)


def execute_run(
    run_id: int,
    session_factory: Callable[[], Session],
    cfg: PipelineConfig,
    client: HttpGetter,
    clock: Clock,
    *,
    should_stop: Callable[[], bool] | None = None,
) -> RunSummary:
    """Run every company of the run row one at a time and finish the row. Never raises.

    should_stop is asked before each company (the app is stopping). A row that is not running
    (abandoned meanwhile, or unknown) is left alone.
    """
    tally = _Tally()
    dry_run = False
    try:
        header = _load_header(session_factory, run_id)
        if header is None or header.status != RUNNING:
            logger.warning("run %d: not running, nothing done", run_id)
            status: RunStatus = "failed" if header is None else _as_status(header.status)
            return tally.summary(run_id, status, False if header is None else header.dry_run)
        dry_run = header.dry_run
        sources = build_sources(cfg.sources, _title_matcher(cfg.roles))
        ctx = _Context(run_id, header, session_factory, cfg, client, clock, sources)
        _loop(ctx, tally, should_stop)
    except Exception as exc:
        logger.error("run %d: failed outside the company loop (%s)", run_id, type(exc).__name__)
        tally.fatal = True
        tally.add_error(INTERNAL)
    return _finish(run_id, session_factory, clock, tally, dry_run)


def _as_status(value: str) -> RunStatus:
    for status in ("running", "ok", "partial", "failed", "abandoned"):
        if value == status:
            return status
    return "failed"


def execute_with_client(
    run_id: int,
    session_factory: Callable[[], Session],
    cfg: PipelineConfig,
    make_client: Callable[[], HttpGetter],
    clock: Clock,
    *,
    should_stop: Callable[[], bool] | None = None,
) -> RunSummary:
    """execute_run with a client made (and closed) here. Never raises: if the client cannot be
    made, the row is finished as failed."""
    try:
        client = make_client()
    except Exception as exc:
        logger.error("run %d: no HTTP client (%s)", run_id, type(exc).__name__)
        tally = _Tally(fatal=True)
        tally.add_error(INTERNAL)
        return _finish(run_id, session_factory, clock, tally, False)
    try:
        return execute_run(run_id, session_factory, cfg, client, clock, should_stop=should_stop)
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                logger.warning("run %d: HTTP client did not close cleanly", run_id)


def run_pipeline(
    session_factory: Callable[[], Session],
    cfg: PipelineConfig,
    client: HttpGetter,
    clock: Clock,
    *,
    user_id: int,
    trigger: Trigger = "cli",
    dry_run: bool = False,
    only: Sequence[str] | None = None,
) -> RunSummary:
    """start_run + execute_run in this thread, for the CLI. Raises RunInProgress."""
    with session_factory() as session:
        run = start_run(
            session,
            user_id,
            trigger,
            dry_run,
            only,
            clock.now(),
            stale_minutes=cfg.sources.run.stale_minutes,
        )
        run_id = run.id
    return execute_run(run_id, session_factory, cfg, client, clock)


# ---------------------------------------------------------------- the app's worker

# (run id, config, should_stop) -> None. The app's default builds a PoliteClient and calls
# execute_with_client; tests pass their own.
RunExecutor = Callable[[int, PipelineConfig, Callable[[], bool]], None]


class RunWorker:
    """The one worker thread of the app (app.state.runner): at most one run at a time, never in
    a request thread. The thread is a daemon, so a stuck read cannot keep the process alive; the
    row it leaves behind is abandoned after run.stale_minutes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    @property
    def busy(self) -> bool:
        """True while a run is executing."""
        thread = self._thread
        return thread is not None and thread.is_alive()

    def stopping(self) -> bool:
        """True after stop(): a run stops before its next company."""
        return self._stop.is_set()

    def submit(self, task: Callable[[], None]) -> bool:
        """Start task in the worker thread. False when stopping or still busy after a short wait."""
        with self._lock:
            if self._stop.is_set():
                return False
            current = self._thread
            if current is not None and current.is_alive():
                current.join(SUBMIT_WAIT_SECONDS)  # a run that just finished its row
                if current.is_alive():
                    return False
            thread = threading.Thread(
                target=self._guarded, args=(task,), name="jobhunter-run", daemon=True
            )
            self._thread = thread
            thread.start()
            return True

    @staticmethod
    def _guarded(task: Callable[[], None]) -> None:
        try:
            task()
        except Exception as exc:
            logger.error("run worker: task failed (%s)", type(exc).__name__)

    def stop(self, timeout: float) -> bool:
        """Ask the run to stop and wait up to timeout seconds. True when no run is left."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout)
        return not self.busy


def launch_run(
    session: Session,
    user_id: int,
    trigger: Trigger,
    dry_run: bool,
    only: Sequence[str] | None,
    cfg: PipelineConfig,
    worker: RunWorker,
    execute: RunExecutor,
    now: datetime,
) -> PipelineRun:
    """Start a run row and hand it to the worker (API and scheduler). Raises RunInProgress."""
    if worker.busy:
        raise RunInProgress
    run = start_run(
        session, user_id, trigger, dry_run, only, now, stale_minutes=cfg.sources.run.stale_minutes
    )
    run_id = run.id

    def task() -> None:
        execute(run_id, cfg, worker.stopping)

    if not worker.submit(task):
        run.status = "failed"
        run.finished_at = now
        run.duration_ms = 0
        run.errors = [{"slug": None, "kind": WORKER_BUSY}]
        session.commit()
        raise RunInProgress
    return run
