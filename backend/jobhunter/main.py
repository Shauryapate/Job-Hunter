"""FastAPI app factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from functools import partial

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from jobhunter.api import companies, health, jobs, meta, resume, runs, status, today
from jobhunter.api.security import APP_HEADER, AppHeaderGuard, OriginGuard
from jobhunter.config import Settings, get_settings, get_version
from jobhunter.db.base import utcnow
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.logging_setup import setup_logging
from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.run import (
    DEFAULT_STALE_MINUTES,
    RunConfigError,
    RunExecutor,
    RunInProgress,
    RunWorker,
    Trigger,
    abandon_stale_runs,
    execute_with_client,
    last_run_started,
    launch_run,
    load_run_config,
    load_sources,
)
from jobhunter.pipeline.scheduler import add_catch_up, build_scheduler
from jobhunter.sources.base import HttpGetter, SystemClock
from jobhunter.sources.http import PoliteClient

# Add new routers here: one line each.
ROUTERS: list[APIRouter] = [
    health.router,
    status.router,
    resume.router,
    jobs.router,
    companies.router,
    runs.router,
    meta.router,
    today.router,
]

STOP_WAIT_SECONDS = 10.0  # how long shutdown waits for a run to stop before its next company

logger = logging.getLogger(__name__)


def _session() -> Session:
    return SessionLocal(bind=get_engine())


def _make_client(cfg: PipelineConfig) -> HttpGetter:
    cache_dir = get_settings().data_dir / "cache" / "http"
    return PoliteClient(cfg.sources.http, cache_dir, SystemClock())


def default_executor(run_id: int, cfg: PipelineConfig, should_stop: Callable[[], bool]) -> None:
    """Execute one run with a fresh polite client, in the worker thread."""
    execute_with_client(
        run_id, _session, cfg, partial(_make_client, cfg), SystemClock(), should_stop=should_stop
    )


def scheduled_start(app: FastAPI, trigger: Trigger) -> None:
    """What the scheduler calls: start a run unless one is running. Never raises."""
    try:
        cfg = load_run_config()
        with _session() as session:
            launch_run(
                session,
                get_settings().default_user_id,
                trigger,
                False,
                None,
                cfg,
                app.state.runner,
                app.state.run_executor,
                utcnow(),
            )
    except RunInProgress:
        logger.info("scheduled run skipped: a run is already in progress")
    except RunConfigError as error:
        logger.warning("scheduled run skipped: %s", error)
    except Exception as exc:
        logger.warning("scheduled run not started (%s)", type(exc).__name__)


def _start_scheduler(app: FastAPI, settings: Settings) -> None:
    """Start the daily run when it is switched on and the config files are usable."""
    app.state.scheduler = None
    try:
        cfg = load_run_config()
    except RunConfigError as error:
        logger.warning("job finder not scheduled: %s", error)  # the one line
        return
    schedule = cfg.sources.schedule
    if not (settings.scheduler_enabled and schedule.enabled):
        return
    start = partial(scheduled_start, app)
    scheduler = build_scheduler(schedule, start)
    try:
        with _session() as session:
            last = last_run_started(session, settings.default_user_id)
        add_catch_up(scheduler, schedule, start, last, utcnow())
    except SQLAlchemyError:
        logger.warning("catch-up check skipped: database not reachable")
    scheduler.start()
    app.state.scheduler = scheduler


def _abandon_stale() -> None:
    try:
        stale = DEFAULT_STALE_MINUTES
        with suppress(RunConfigError):  # a broken file is reported by _start_scheduler
            stale = load_sources().run.stale_minutes
        with _session() as session:
            count = abandon_stale_runs(session, utcnow(), stale)
        if count:
            logger.info("marked %d stale runs abandoned", count)
    except SQLAlchemyError:
        logger.warning("could not check for stale runs; run 'python -m jobhunter.cli migrate'")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """On startup: the default user, stale runs abandoned, the scheduler. On shutdown: stop."""
    settings = get_settings()
    try:
        with _session() as session:
            ensure_default_user(session, settings.default_user_id)
    except SQLAlchemyError:
        logger.warning("could not ensure default user; run 'python -m jobhunter.cli migrate'")
    _abandon_stale()
    _start_scheduler(app, settings)
    try:
        yield
    finally:
        if app.state.scheduler is not None:
            app.state.scheduler.shutdown(wait=False)
        if not app.state.runner.stop(STOP_WAIT_SECONDS):
            logger.warning("a run was still going at shutdown; it will show as abandoned")


async def validation_error(_request: Request, exc: Exception) -> JSONResponse:
    """422 with the field path and message of each error, never the input that was sent."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    detail = [
        {"loc": list(error.get("loc", ())), "msg": str(error.get("msg", ""))} for error in errors
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


def _add_request_safety(app: FastAPI, settings: Settings) -> None:
    """Outermost first: Host check, Origin check, CORS, app header check (section 12.5)."""
    app.add_middleware(AppHeaderGuard)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["content-type", APP_HEADER],
    )
    app.add_middleware(OriginGuard, allowed_origins=settings.cors_origins)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


def create_app() -> FastAPI:
    """Build the API application."""
    settings = get_settings()
    setup_logging(settings.log_level)
    docs = settings.env != "prod"
    app = FastAPI(
        title="JobHunter",
        version=get_version(),
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_exception_handler(RequestValidationError, validation_error)
    app.state.runner = RunWorker()
    executor: RunExecutor = default_executor
    app.state.run_executor = executor
    app.state.scheduler = None
    _add_request_safety(app, settings)
    for router in ROUTERS:
        app.include_router(router, prefix="/api")
    return app
