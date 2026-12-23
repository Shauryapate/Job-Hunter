"""Today queue and tracker API shapes (plan today-swipe-backend.md section 8)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from jobhunter.api.schemas_jobs import JobOut
from jobhunter.tracker.decisions import Decision, TrackerStatus


class DecisionIn(BaseModel):
    """Body of POST /api/jobs/{job_id}/decision. Extra fields are refused (422)."""

    model_config = ConfigDict(extra="forbid")

    decision: Decision


class DecisionOut(BaseModel):
    """The decision on one job after a POST or a DELETE. All three fields are null after undo."""

    job_id: int
    decision: Decision | None
    tracker_status: TrackerStatus | None
    decided_at: datetime | None
    left: int  # jobs still in the queue, all of them


class MatchOut(BaseModel):
    """Why a job matched (Phase 2). Always null for now."""

    score: int
    reasons: list[str]


class QueueItemOut(JobOut):
    snippet: str  # plain text, never HTML
    match: MatchOut | None = None


class TodayQueueOut(BaseModel):
    items: list[QueueItemOut]
    left: int  # jobs in the queue now, not only this batch
    saved: int  # entries with the tracker status saved
    open_jobs: int  # all open jobs of the user, decided or not
