"""Today queue, keep or skip, undo, and the tracker list (plan today-swipe-backend.md section 8).

The routes stay thin: every rule lives in jobhunter.tracker.decisions. They only read and write
the database: no LLM call, no network call, nothing leaves the computer. Keep saves the job to
the tracker with the status "saved"; it never applies to anything.

Only the queue reads config/today.yaml, so a broken file breaks the queue alone (500 with the
file name); keep, skip, undo and the tracker list still work.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.jobs import NOT_FOUND, job_out
from jobhunter.api.meta import with_config
from jobhunter.api.schemas_jobs import JobPage
from jobhunter.api.schemas_tracker import DecisionIn, DecisionOut, QueueItemOut, TodayQueueOut
from jobhunter.db.base import utcnow
from jobhunter.db.models import Job, TrackerEntry
from jobhunter.pipeline.run import load_today
from jobhunter.tracker.decisions import (
    KEEP,
    DecisionLocked,
    DecisionRace,
    JobNotFound,
    TrackerStatus,
    decide,
    open_count,
    queue_conditions,
    queue_left,
    queue_order,
    saved_count,
    undo,
)

router = APIRouter()

Db = Annotated[Session, Depends(get_db)]
UserId = Annotated[int, Depends(get_current_user_id)]

LOCKED: Final = "This job is already further on in your tracker."
TRY_AGAIN: Final = "Please try again."
ELLIPSIS: Final = "…"


def make_snippet(text: str, limit: int) -> str:
    """White space collapsed; cut at a word edge; "…" only when cut; never longer than limit."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 1]  # one place kept for the ellipsis
    if flat[limit - 1] != " ":  # the cut falls inside a word
        edge = cut.rfind(" ")
        if edge > 0:
            cut = cut[:edge]  # back to the last word edge
        # no space at all: one long word, so it is cut hard
    return cut.rstrip() + ELLIPSIS


@router.get("/today/queue", response_model=TodayQueueOut)
def today_queue(
    db: Db, user_id: UserId, limit: Annotated[int | None, Query(ge=1)] = None
) -> TodayQueueOut:
    """The next undecided open jobs in queue order. No limit: batch_size; at most max_batch."""
    cfg = with_config(load_today)
    size = cfg.batch_size if limit is None else min(limit, cfg.max_batch)
    rows = db.scalars(
        select(Job)
        .where(*queue_conditions(user_id))
        .options(selectinload(Job.sources))
        .order_by(*queue_order())
        .limit(size)
    ).all()
    items = [  # a queue job has no decision, so job_out leaves the three fields null
        QueueItemOut.model_validate(
            job_out(row).model_dump()
            | {"snippet": make_snippet(row.description_text, cfg.snippet_chars), "match": None}
        )
        for row in rows
    ]
    return TodayQueueOut(
        items=items,
        left=queue_left(db, user_id),
        saved=saved_count(db, user_id),
        open_jobs=open_count(db, user_id),
    )


@router.post("/jobs/{job_id}/decision", response_model=DecisionOut)
def post_decision(job_id: int, body: DecisionIn, db: Db, user_id: UserId) -> DecisionOut:
    """Keep or skip one job. The same call twice gives the same answer."""
    try:
        entry = decide(db, user_id, job_id, body.decision, utcnow())
    except JobNotFound:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    except DecisionLocked:
        raise HTTPException(status_code=409, detail=LOCKED) from None
    except DecisionRace:
        raise HTTPException(status_code=409, detail=TRY_AGAIN) from None
    return DecisionOut.model_validate(
        {
            "job_id": job_id,
            "decision": entry.decision,
            "tracker_status": entry.tracker_status,
            "decided_at": entry.decided_at,
            "left": queue_left(db, user_id),
        }
    )


@router.delete("/jobs/{job_id}/decision", response_model=DecisionOut)
def delete_decision(job_id: int, db: Db, user_id: UserId) -> DecisionOut:
    """Undo and restore: the job is undecided again. No decision stored: also 200."""
    try:
        undo(db, user_id, job_id)
    except JobNotFound:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    except DecisionLocked:
        raise HTTPException(status_code=409, detail=LOCKED) from None
    return DecisionOut(
        job_id=job_id,
        decision=None,
        tracker_status=None,
        decided_at=None,
        left=queue_left(db, user_id),
    )


@router.get("/tracker", response_model=JobPage)
def list_tracker(
    db: Db,
    user_id: UserId,
    tracker_status: TrackerStatus | None = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> JobPage:
    """Kept jobs, open and closed, newest decision first (decided_at, then job id)."""
    conditions = [
        Job.user_id == user_id,
        TrackerEntry.user_id == user_id,
        TrackerEntry.job_id == Job.id,
        TrackerEntry.decision == KEEP,
    ]
    if tracker_status is not None:
        conditions.append(TrackerEntry.tracker_status == tracker_status)
    total = db.scalar(select(func.count(Job.id)).where(*conditions)) or 0
    rows = db.execute(
        select(Job, TrackerEntry)
        .where(*conditions)
        .options(selectinload(Job.sources))
        .order_by(TrackerEntry.decided_at.desc(), Job.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [job_out(job, entry) for job, entry in rows]
    return JobPage(items=items, total=total, page=page, page_size=page_size)
