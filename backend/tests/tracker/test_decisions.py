"""The decision rules (jobhunter.tracker.decisions, plan section 6), at the service level.

Fixed times, a SQLite file database, made-up jobs only.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from jobhunter.db.models import TrackerEntry
from jobhunter.db.session import SessionLocal
from jobhunter.tracker import decisions
from jobhunter.tracker.decisions import DecisionLocked, DecisionRace, JobNotFound, decide, undo
from tests.tracker.helpers import NOW, OTHER_USER, USER_ID, add_entry, add_job, entries, job_row

LATER = NOW + timedelta(hours=1)
EVEN_LATER = NOW + timedelta(hours=2)


def _state(entry: TrackerEntry) -> tuple[object, ...]:
    return (
        entry.decision,
        entry.tracker_status,
        entry.decided_at,
        entry.tracker_status_changed_at,
    )


# ---------------------------------------------------------------- decide on a new job


def test_keep_on_a_new_job_saves_it_with_both_times_now(tdb: Session) -> None:
    job = add_job(tdb)
    entry = decide(tdb, USER_ID, job.id, "keep", NOW)
    assert _state(entry) == ("keep", "saved", NOW, NOW)
    assert (entry.user_id, entry.job_id) == (USER_ID, job.id)
    [stored] = entries(tdb)
    assert _state(stored) == ("keep", "saved", NOW, NOW)
    assert stored.decided_at.tzinfo is not None


def test_skip_on_a_new_job_leaves_both_status_fields_null(tdb: Session) -> None:
    job = add_job(tdb)
    entry = decide(tdb, USER_ID, job.id, "skip", NOW)
    assert _state(entry) == ("skip", None, NOW, None)
    [stored] = entries(tdb)
    assert _state(stored) == ("skip", None, NOW, None)


@pytest.mark.parametrize("decision", ["keep", "skip"])
def test_the_same_decision_twice_is_one_row_with_times_unchanged(
    tdb: Session, decision: decisions.Decision
) -> None:
    job = add_job(tdb)
    decide(tdb, USER_ID, job.id, decision, NOW)
    [first] = entries(tdb)
    before = (*_state(first), first.created_at, first.updated_at, first.id)
    again = decide(tdb, USER_ID, job.id, decision, LATER)
    [stored] = entries(tdb)
    assert (*_state(stored), stored.created_at, stored.updated_at, stored.id) == before
    assert _state(again) == before[:4]


def test_keep_then_skip_clears_the_status_and_moves_the_decision_time(tdb: Session) -> None:
    job = add_job(tdb)
    decide(tdb, USER_ID, job.id, "keep", NOW)
    entry = decide(tdb, USER_ID, job.id, "skip", LATER)
    assert _state(entry) == ("skip", None, LATER, None)
    [stored] = entries(tdb)
    assert _state(stored) == ("skip", None, LATER, None)


def test_skip_then_keep_saves_it_at_the_new_time(tdb: Session) -> None:
    job = add_job(tdb)
    decide(tdb, USER_ID, job.id, "skip", NOW)
    entry = decide(tdb, USER_ID, job.id, "keep", LATER)
    assert _state(entry) == ("keep", "saved", LATER, LATER)
    [stored] = entries(tdb)
    assert _state(stored) == ("keep", "saved", LATER, LATER)


def test_a_closed_job_can_be_decided(tdb: Session) -> None:
    job = add_job(tdb, status="closed")
    assert decide(tdb, USER_ID, job.id, "keep", NOW).tracker_status == "saved"


# ---------------------------------------------------------------- past Saved: locked


def test_an_entry_past_saved_is_locked_for_skip_and_undo_and_keep_is_a_no_op(
    tdb: Session,
) -> None:
    job = add_job(tdb)
    add_entry(tdb, job.id, decision="keep", tracker_status="applied")
    with pytest.raises(DecisionLocked):
        decide(tdb, USER_ID, job.id, "skip", LATER)
    with pytest.raises(DecisionLocked):
        undo(tdb, USER_ID, job.id)
    kept = decide(tdb, USER_ID, job.id, "keep", LATER)
    assert _state(kept) == ("keep", "applied", NOW, NOW)
    [stored] = entries(tdb)
    assert _state(stored) == ("keep", "applied", NOW, NOW)


# ---------------------------------------------------------------- undo


@pytest.mark.parametrize("decision", ["keep", "skip"])
def test_undo_removes_the_entry(tdb: Session, decision: decisions.Decision) -> None:
    job = add_job(tdb)
    other = add_job(tdb)
    decide(tdb, USER_ID, job.id, decision, NOW)
    decide(tdb, USER_ID, other.id, "keep", NOW)
    undo(tdb, USER_ID, job.id)
    assert [e.job_id for e in entries(tdb)] == [other.id]  # only that job's entry went


def test_undo_with_no_entry_does_nothing(tdb: Session) -> None:
    job = add_job(tdb)
    undo(tdb, USER_ID, job.id)
    undo(tdb, USER_ID, job.id)
    assert entries(tdb) == []


def test_undo_then_decide_again_works(tdb: Session) -> None:
    job = add_job(tdb)
    decide(tdb, USER_ID, job.id, "keep", NOW)
    undo(tdb, USER_ID, job.id)
    entry = decide(tdb, USER_ID, job.id, "keep", LATER)
    assert _state(entry) == ("keep", "saved", LATER, LATER)


# ---------------------------------------------------------------- not found


@pytest.mark.parametrize("call", ["keep", "skip", "undo"])
def test_an_unknown_job_and_another_users_job_are_not_found(tdb: Session, call: str) -> None:
    theirs = add_job(tdb, user_id=OTHER_USER)
    tdb.commit()

    def run(job_id: int) -> None:
        if call == "undo":
            undo(tdb, USER_ID, job_id)
        else:
            decide(tdb, USER_ID, job_id, call, NOW)  # type: ignore[arg-type]

    for job_id in (theirs.id, theirs.id + 999):
        with pytest.raises(JobNotFound):
            run(job_id)
    assert entries(tdb) == []
    assert entries(tdb, OTHER_USER) == []


def test_another_users_entry_on_the_same_job_id_is_never_read(tdb: Session) -> None:
    # An odd row: user 2 holds an entry for user 1's job. User 1's decide and undo ignore it.
    job = add_job(tdb)
    add_entry(tdb, job.id, user_id=OTHER_USER, decision="keep", tracker_status="applied")
    entry = decide(tdb, USER_ID, job.id, "skip", NOW)
    assert (entry.user_id, entry.decision) == (USER_ID, "skip")
    undo(tdb, USER_ID, job.id)
    assert entries(tdb) == []
    [theirs] = entries(tdb, OTHER_USER)
    assert (theirs.decision, theirs.tracker_status) == ("keep", "applied")


# ---------------------------------------------------------------- the job row is never touched


def test_keep_skip_and_undo_never_change_the_job_row(tdb: Session) -> None:
    job = add_job(tdb)
    tdb.commit()
    before = job_row(tdb, job.id)
    decide(tdb, USER_ID, job.id, "keep", NOW)
    assert job_row(tdb, job.id) == before
    decide(tdb, USER_ID, job.id, "skip", LATER)
    assert job_row(tdb, job.id) == before
    decide(tdb, USER_ID, job.id, "keep", EVEN_LATER)
    undo(tdb, USER_ID, job.id)
    assert job_row(tdb, job.id) == before
    assert before["updated_at"] is not None


# ---------------------------------------------------------------- the insert race


def _lose_the_race(
    monkeypatch: pytest.MonkeyPatch, engine: Engine, winner: str, losses: int
) -> list[int]:
    """Make the entry lookup miss `losses` times; on the first miss another session inserts
    the winning row first, as a second click would. Returns the lookup call log."""
    real = decisions._entry
    calls: list[int] = []

    def racing(db: Session, user_id: int, job_id: int) -> TrackerEntry | None:
        calls.append(job_id)
        if len(calls) == 1:
            with SessionLocal(bind=engine) as other:
                other.add(
                    TrackerEntry(
                        user_id=user_id,
                        job_id=job_id,
                        decision=winner,
                        tracker_status="saved" if winner == "keep" else None,
                        decided_at=NOW,
                        tracker_status_changed_at=NOW if winner == "keep" else None,
                    )
                )
                other.commit()
        if len(calls) <= losses:
            return None
        return real(db, user_id, job_id)

    monkeypatch.setattr(decisions, "_entry", racing)
    return calls


def _committed_job(tdb: Session) -> int:
    job = add_job(tdb)
    tdb.commit()  # the racing session must see the job
    return job.id


@pytest.mark.parametrize(
    ("winner", "decision", "expected"),
    [
        ("keep", "keep", ("keep", "saved", NOW, NOW)),  # the same click twice
        ("skip", "keep", ("keep", "saved", LATER, LATER)),  # the later click wins
    ],
)
def test_a_lost_insert_race_ends_in_one_row_with_the_right_decision(
    tdb: Session,
    tracker_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    winner: str,
    decision: decisions.Decision,
    expected: tuple[object, ...],
) -> None:
    job_id = _committed_job(tdb)
    calls = _lose_the_race(monkeypatch, tracker_engine, winner, losses=1)
    entry = decide(tdb, USER_ID, job_id, decision, LATER)
    assert len(calls) == 2  # read, lost the insert, read the winner's row
    assert _state(entry) == expected
    [stored] = entries(tdb)
    assert _state(stored) == expected


def test_a_second_lost_race_raises_decision_race(
    tdb: Session, tracker_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _committed_job(tdb)
    calls = _lose_the_race(monkeypatch, tracker_engine, "keep", losses=2)
    with pytest.raises(DecisionRace):
        decide(tdb, USER_ID, job_id, "skip", LATER)
    assert len(calls) == 2
    [stored] = entries(tdb)
    assert _state(stored) == ("keep", "saved", NOW, NOW)  # the winner's row, untouched


def test_the_session_is_usable_after_a_lost_race(
    tdb: Session, tracker_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _committed_job(tdb)
    _lose_the_race(monkeypatch, tracker_engine, "keep", losses=2)
    with pytest.raises(DecisionRace):
        decide(tdb, USER_ID, job_id, "skip", LATER)
    monkeypatch.undo()
    entry = decide(tdb, USER_ID, job_id, "skip", EVEN_LATER)
    assert _state(entry) == ("skip", None, EVEN_LATER, None)
