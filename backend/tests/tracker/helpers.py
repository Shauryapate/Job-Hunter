"""Helpers for the tracker tests: made-up jobs and direct entry rows. Every company is made up."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from jobhunter.db.models import Job, TrackerEntry

NOW = datetime(2026, 12, 22, 4, 30, tzinfo=UTC)
USER_ID = 1
OTHER_USER = 2


def add_job(
    db: Session,
    *,
    user_id: int = USER_ID,
    tier: int | None = 1,
    first_seen_at: datetime = NOW,
    status: str = "open",
    title: str = "Data Scientist",
) -> Job:
    """Insert one made-up job and return it (flushed, so it has an id)."""
    job = Job(
        user_id=user_id,
        title=title,
        company_name="Acme Analytics",
        norm_title=title.lower(),
        norm_company="acme analytics",
        location_raw="Pune, India",
        cities=["Pune"],
        country="IN",
        workplace="onsite",
        location_tier=tier,
        url="https://jobs.example.com/acme/1",
        canonical_url="https://jobs.example.com/acme/1",
        description_text="Build models for Acme Analytics.",
        content_hash="0" * 64,
        first_seen_at=first_seen_at,
        last_seen_at=first_seen_at,
        status=status,
        closed_at=NOW if status == "closed" else None,
        primary_source_kind="greenhouse",
    )
    db.add(job)
    db.flush()
    return job


def add_entry(
    db: Session,
    job_id: int,
    *,
    user_id: int = USER_ID,
    decision: str = "keep",
    tracker_status: str | None = "saved",
) -> TrackerEntry:
    """Insert an entry row directly (for states the service does not write yet, like applied)."""
    entry = TrackerEntry(
        user_id=user_id,
        job_id=job_id,
        decision=decision,
        tracker_status=tracker_status,
        decided_at=NOW,
        tracker_status_changed_at=NOW if tracker_status is not None else None,
    )
    db.add(entry)
    db.commit()
    return entry


def job_row(db: Session, job_id: int) -> dict[str, Any]:
    """Every column of one jobs row, read fresh from the database."""
    table = Job.__table__
    assert isinstance(table, Table)
    row = db.execute(select(table).where(table.c.id == job_id)).mappings().one()
    return dict(row)


def entries(db: Session, user_id: int = USER_ID) -> list[TrackerEntry]:
    """This user's entries, read fresh, by id."""
    db.expire_all()
    statement = select(TrackerEntry).where(TrackerEntry.user_id == user_id)
    return list(db.scalars(statement.order_by(TrackerEntry.id)))
