"""Run routes: list, one run, and start a run in the background (ARCHITECTURE 12.5).

A run never executes in the request thread: POST /api/runs writes the running row and hands
it to the app's worker (app.state.runner), then answers 202.
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.meta import with_config
from jobhunter.api.schemas_jobs import RunDetailOut, RunOut, RunStartIn
from jobhunter.db.base import utcnow
from jobhunter.db.models import PipelineRun
from jobhunter.pipeline.companies import runnable_slugs
from jobhunter.pipeline.run import (
    RunExecutor,
    RunInProgress,
    RunWorker,
    launch_run,
    load_run_config,
)

router = APIRouter(prefix="/runs")

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]

LIST_LIMIT: Final = 50
IN_PROGRESS: Final = "A run is already in progress."
NOT_FOUND: Final = "Run not found."


def get_run_worker(request: Request) -> RunWorker:
    """The app's one run worker (made in create_app)."""
    worker: RunWorker = request.app.state.runner
    return worker


def get_run_executor(request: Request) -> RunExecutor:
    """What the worker calls to execute a run (made in create_app; tests override it)."""
    execute: RunExecutor = request.app.state.run_executor
    return execute


Worker = Annotated[RunWorker, Depends(get_run_worker)]
Executor = Annotated[RunExecutor, Depends(get_run_executor)]


def _run_fields(run: PipelineRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "trigger": run.trigger,
        "dry_run": run.dry_run,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration_ms": run.duration_ms,
        "only": run.only,
        "totals": run.totals or {},
        "llm_calls": run.llm_calls,
        "cost_inr": run.cost_inr,
    }


def run_out(run: PipelineRun) -> RunOut:
    """RunOut of a row (missing counts are 0)."""
    return RunOut.model_validate(_run_fields(run))


def run_detail(run: PipelineRun) -> RunDetailOut:
    """RunDetailOut of a row."""
    return RunDetailOut.model_validate(
        _run_fields(run)
        | {"by_source": run.by_source or {}, "companies": run.companies, "errors": run.errors}
    )


@router.get("", response_model=list[RunOut])
def list_runs(db: Db, user_id: UserId) -> list[RunOut]:
    """The latest 50 runs, newest first."""
    rows = db.scalars(
        select(PipelineRun)
        .where(PipelineRun.user_id == user_id)
        .order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc())
        .limit(LIST_LIMIT)
    ).all()
    return [run_out(row) for row in rows]


@router.get("/{run_id}", response_model=RunDetailOut)
def get_run(run_id: int, db: Db, user_id: UserId) -> RunDetailOut:
    """One run with counts per source, per company, and errors."""
    run = db.get(PipelineRun, run_id)
    if run is None or run.user_id != user_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return run_detail(run)


@router.post("", status_code=202, response_model=RunOut)
def start(body: RunStartIn, db: Db, user_id: UserId, worker: Worker, execute: Executor) -> RunOut:
    """Start a run in the background. 409 while one runs, 422 for an unknown slug in `only`."""
    cfg = with_config(load_run_config)
    if body.only is not None:
        unknown = sorted(set(body.only) - runnable_slugs(db, user_id, cfg.companies))
        if unknown:
            raise HTTPException(status_code=422, detail=f"Unknown company: {', '.join(unknown)}")
    try:
        run = launch_run(
            db, user_id, "manual", body.dry_run, body.only, cfg, worker, execute, utcnow()
        )
    except RunInProgress:
        raise HTTPException(status_code=409, detail=IN_PROGRESS) from None
    return run_out(run)
