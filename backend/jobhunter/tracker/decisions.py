"""Keep and skip, undo, and the Today queue (plan today-swipe-backend.md section 6).

Every rule lives here, so the API stays thin. Keep stores the job in the tracker with the status
"saved"; it never applies to anything. Skip hides the job from the queue. Nothing here ever
writes or deletes a jobs row, so a decision keyed on job_id follows its job through a dedupe
merge, a close and a reopen (the job row stays the same).

Failure modes and what this module does about them:

- A double click or a retry: the same decision again changes nothing, not even the times.
- Two quick clicks both find no entry and both insert: the unique key (user_id, job_id) refuses
  the second insert. decide rolls back, reads the row that won and decides once more. A second
  loss raises DecisionRace (the API answers 409 "Please try again.").
- A stray click on a job that is further on in the tracker (Phase 4: applied, interview, ...):
  a flip or an undo raises DecisionLocked, so a real application is never lost. The same
  decision again is still a no-op.
- A run closes the job between the queue read and the click: deciding a closed job works.
- Another user's job or entry: every query filters by user_id; their job is JobNotFound and
  their entries never hide or show this user's jobs.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Any, Final, Literal

from sqlalchemy import ColumnElement, Exists, func, not_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.db.models import Job, TrackerEntry
from jobhunter.pipeline.store import OPEN

Decision = Literal["keep", "skip"]
DecisionFilter = Literal["keep", "skip", "none"]
TrackerStatus = Literal[
    "saved",
    "tailored",
    "drafted",
    "applied",
    "follow_up_due",
    "replied",
    "interview",
    "offer",
    "rejected",
    "closed",
]
KEEP: Final = "keep"
SAVED: Final = "saved"
CHANGEABLE: Final[frozenset[str | None]] = frozenset({None, SAVED})  # a flip or undo may leave
UNKNOWN_TIER: Final = 4  # sorts after tiers 1, 2 and 3 on every database


class JobNotFound(Exception):
    """No job with this id for this user."""


class DecisionLocked(Exception):
    """The entry is past Saved, so it may not be flipped or undone."""


class DecisionRace(Exception):
    """The insert lost the race on the unique key twice in a row."""


def decide(
    db: Session, user_id: int, job_id: int, decision: Decision, now: datetime
) -> TrackerEntry:
    """Store keep or skip for one job and commit. Returns the entry.

    Raises JobNotFound, DecisionLocked or DecisionRace. Never touches the jobs row.
    """
    _require_job(db, user_id, job_id)
    try:
        return _decide_once(db, user_id, job_id, decision, now)
    except IntegrityError:
        db.rollback()  # another click inserted first: read its row and decide again
    try:
        return _decide_once(db, user_id, job_id, decision, now)
    except IntegrityError:
        db.rollback()
        raise DecisionRace from None


def undo(db: Session, user_id: int, job_id: int) -> None:
    """Remove the decision on one job and commit, so it is undecided again.

    No decision stored: nothing happens. Raises JobNotFound or DecisionLocked. Deletes only the
    tracker entry, never the job.
    """
    _require_job(db, user_id, job_id)
    entry = _entry(db, user_id, job_id)
    if entry is None:
        return
    if entry.tracker_status not in CHANGEABLE:
        raise DecisionLocked
    db.delete(entry)
    db.commit()


def queue_conditions(user_id: int) -> list[ColumnElement[bool]]:
    """The jobs in the Today queue: this user's open jobs that have no decision yet."""
    return [Job.user_id == user_id, Job.status == OPEN, not_(_decided(user_id))]


def queue_order() -> list[ColumnElement[Any]]:
    """Tier 1, 2, 3, then unknown; newest first inside a tier; then id, newest first."""
    return [
        func.coalesce(Job.location_tier, UNKNOWN_TIER).asc(),
        Job.first_seen_at.desc(),
        Job.id.desc(),
    ]


def queue_left(db: Session, user_id: int) -> int:
    """How many jobs are in the queue now (all of them, not one batch)."""
    return db.execute(select(func.count(Job.id)).where(*queue_conditions(user_id))).scalar_one()


def saved_count(db: Session, user_id: int) -> int:
    """How many entries have the tracker status saved (the rows the Saved page lists)."""
    statement = select(func.count(TrackerEntry.id)).where(
        TrackerEntry.user_id == user_id, TrackerEntry.tracker_status == SAVED
    )
    return db.execute(statement).scalar_one()


def open_count(db: Session, user_id: int) -> int:
    """How many open jobs the user has, decided or not."""
    statement = select(func.count(Job.id)).where(Job.user_id == user_id, Job.status == OPEN)
    return db.execute(statement).scalar_one()


def entries_for(db: Session, user_id: int, job_ids: Collection[int]) -> dict[int, TrackerEntry]:
    """The entries of these jobs, by job id, in one query. Undecided jobs are left out."""
    statement = select(TrackerEntry).where(
        TrackerEntry.user_id == user_id, TrackerEntry.job_id.in_(job_ids)
    )
    return {entry.job_id: entry for entry in db.scalars(statement)}


def decision_filter(user_id: int, which: DecisionFilter) -> ColumnElement[bool]:
    """A condition on Job: kept, skipped, or not decided by this user."""
    if which == "none":
        return not_(_decided(user_id))
    return _decided(user_id, TrackerEntry.decision == which)


# ---------------------------------------------------------------- helpers


def _decided(user_id: int, *where: ColumnElement[bool]) -> Exists:
    """EXISTS an entry of this user for the job of the outer query (both parts, always)."""
    return (
        select(TrackerEntry.id)
        .where(TrackerEntry.user_id == user_id, TrackerEntry.job_id == Job.id, *where)
        .exists()
    )


def _require_job(db: Session, user_id: int, job_id: int) -> None:
    found = db.scalar(select(Job.id).where(Job.id == job_id, Job.user_id == user_id))
    if found is None:
        raise JobNotFound


def _entry(db: Session, user_id: int, job_id: int) -> TrackerEntry | None:
    return db.scalar(
        select(TrackerEntry).where(TrackerEntry.user_id == user_id, TrackerEntry.job_id == job_id)
    )


def _decide_once(
    db: Session, user_id: int, job_id: int, decision: Decision, now: datetime
) -> TrackerEntry:
    entry = _entry(db, user_id, job_id)
    if entry is None:
        entry = TrackerEntry(user_id=user_id, job_id=job_id)
        db.add(entry)
    elif entry.decision == decision:
        return entry  # a double click or a retry: the same state, times unchanged
    elif entry.tracker_status not in CHANGEABLE:
        raise DecisionLocked
    entry.decision = decision
    entry.decided_at = now
    if decision == KEEP:
        entry.tracker_status = SAVED
        entry.tracker_status_changed_at = now
    else:
        entry.tracker_status = None
        entry.tracker_status_changed_at = None
    db.commit()
    return entry
