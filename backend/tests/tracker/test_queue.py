"""The Today queue, the counts and the Jobs decision filter (plan section 6 "Queue")."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models import Job
from jobhunter.tracker.decisions import (
    DecisionFilter,
    decide,
    decision_filter,
    entries_for,
    open_count,
    queue_conditions,
    queue_left,
    queue_order,
    saved_count,
)
from tests.tracker.helpers import NOW, OTHER_USER, USER_ID, add_entry, add_job

OLDER = NOW - timedelta(days=3)


def _queue(db: Session, user_id: int = USER_ID) -> list[int]:
    statement = select(Job.id).where(*queue_conditions(user_id)).order_by(*queue_order())
    return list(db.scalars(statement))


def _filtered(db: Session, which: DecisionFilter, user_id: int = USER_ID) -> list[int]:
    statement = select(Job.id).where(Job.user_id == user_id, decision_filter(user_id, which))
    return list(db.scalars(statement.order_by(Job.id)))


def test_order_is_tier_then_newest_then_id(tdb: Session) -> None:
    null_tier = add_job(tdb, tier=None, first_seen_at=NOW + timedelta(days=9))
    tier3 = add_job(tdb, tier=3)
    tier1_old = add_job(tdb, tier=1, first_seen_at=OLDER)
    tier2 = add_job(tdb, tier=2, first_seen_at=NOW + timedelta(days=5))
    tier1_new_a = add_job(tdb, tier=1)
    tier1_new_b = add_job(tdb, tier=1)  # same first_seen_at as _a: the higher id comes first
    tdb.commit()
    assert _queue(tdb) == [
        tier1_new_b.id,
        tier1_new_a.id,
        tier1_old.id,
        tier2.id,
        tier3.id,
        null_tier.id,
    ]


def test_closed_decided_and_other_users_jobs_are_not_in_the_queue(tdb: Session) -> None:
    waiting = add_job(tdb)
    add_job(tdb, status="closed")
    kept = add_job(tdb)
    skipped = add_job(tdb)
    add_job(tdb, user_id=OTHER_USER)
    decide(tdb, USER_ID, kept.id, "keep", NOW)
    decide(tdb, USER_ID, skipped.id, "skip", NOW)
    assert _queue(tdb) == [waiting.id]
    assert queue_left(tdb, USER_ID) == 1


def test_another_users_entry_never_hides_the_owners_job(tdb: Session) -> None:
    job = add_job(tdb)
    add_entry(tdb, job.id, user_id=OTHER_USER, decision="skip", tracker_status=None)
    assert _queue(tdb) == [job.id]
    assert _queue(tdb, OTHER_USER) == []  # and their entry does not show the job to them


def test_the_counts_match_the_rows(tdb: Session) -> None:
    assert (queue_left(tdb, USER_ID), saved_count(tdb, USER_ID), open_count(tdb, USER_ID)) == (
        0,
        0,
        0,
    )
    waiting = [add_job(tdb) for _ in range(3)]
    kept = add_job(tdb)
    skipped = add_job(tdb)
    closed_kept = add_job(tdb, status="closed")
    applied = add_job(tdb)
    add_job(tdb, status="closed")
    theirs = add_job(tdb, user_id=OTHER_USER)
    decide(tdb, USER_ID, kept.id, "keep", NOW)
    decide(tdb, USER_ID, skipped.id, "skip", NOW)
    decide(tdb, USER_ID, closed_kept.id, "keep", NOW)
    add_entry(tdb, applied.id, tracker_status="applied")
    add_entry(tdb, theirs.id, user_id=OTHER_USER)
    add_entry(tdb, waiting[0].id, user_id=OTHER_USER)  # an odd row: hides nothing, counts nothing
    assert queue_left(tdb, USER_ID) == len(waiting)
    assert saved_count(tdb, USER_ID) == 2  # kept and closed_kept; applied is past Saved
    assert open_count(tdb, USER_ID) == 6  # 3 waiting, kept, skipped, applied
    assert (queue_left(tdb, OTHER_USER), saved_count(tdb, OTHER_USER)) == (0, 2)
    assert open_count(tdb, OTHER_USER) == 1


def test_decision_filter_keep_skip_none(tdb: Session) -> None:
    kept = add_job(tdb)
    skipped = add_job(tdb)
    undecided = add_job(tdb, status="closed")
    decide(tdb, USER_ID, kept.id, "keep", NOW)
    decide(tdb, USER_ID, skipped.id, "skip", NOW)
    assert _filtered(tdb, "keep") == [kept.id]
    assert _filtered(tdb, "skip") == [skipped.id]
    assert _filtered(tdb, "none") == [undecided.id]


@pytest.mark.parametrize("decision", ["keep", "skip"])
def test_decision_filter_ignores_another_users_entries(tdb: Session, decision: str) -> None:
    job = add_job(tdb)
    add_entry(
        tdb,
        job.id,
        user_id=OTHER_USER,
        decision=decision,
        tracker_status="saved" if decision == "keep" else None,
    )
    assert _filtered(tdb, "keep") == []
    assert _filtered(tdb, "skip") == []
    assert _filtered(tdb, "none") == [job.id]


def test_entries_for_gives_this_users_entries_by_job_id(tdb: Session) -> None:
    kept = add_job(tdb)
    skipped = add_job(tdb)
    undecided = add_job(tdb)
    outside = add_job(tdb)
    decide(tdb, USER_ID, kept.id, "keep", NOW)
    decide(tdb, USER_ID, skipped.id, "skip", NOW)
    decide(tdb, USER_ID, outside.id, "keep", NOW)
    add_entry(tdb, undecided.id, user_id=OTHER_USER)
    found = entries_for(tdb, USER_ID, [kept.id, skipped.id, undecided.id])
    assert {job_id: e.decision for job_id, e in found.items()} == {
        kept.id: "keep",
        skipped.id: "skip",
    }
    assert all(e.user_id == USER_ID for e in found.values())
    assert entries_for(tdb, USER_ID, []) == {}
