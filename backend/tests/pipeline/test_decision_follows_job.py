"""A decision follows its job (plan today-swipe-backend.md sections 2, 9 and 10).

The real store.upsert_job through the `ingest` fixture: a dedupe merge, a close and a reopen,
and a second paste all keep the same job row, so the entry keyed on job_id stays with it.
Every company and posting is made up.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models import Job, TrackerEntry
from jobhunter.pipeline.config import SourcesConfig
from jobhunter.pipeline.store import count_misses
from jobhunter.sources.base import RawJob
from jobhunter.sources.manual import raw_job_from_text
from jobhunter.tracker.decisions import decide, queue_conditions, queue_left
from tests.pipeline.conftest import NOW, USER_ID, Ingest, add_company, make_raw

LATER = NOW + timedelta(days=1)
CAREERS = {
    "source_kind": "careers_page",
    "source_key": "careers.acmeanalytics.example",
    "external_id": "https://careers.acmeanalytics.example/jobs/ds",
    "url": "https://careers.acmeanalytics.example/jobs/ds",
}
PASTED = (
    "Acme Analytics is hiring a data scientist in Pune. You will build demand forecasting "
    "models, run experiments with the product team, write clear notes on what worked, and "
    "keep the model pipelines healthy. Python and SQL are needed; Spark is a plus."
)


def _queue(db: Session) -> list[int]:
    return list(db.scalars(select(Job.id).where(*queue_conditions(USER_ID))))


def _entry(db: Session, job_id: int) -> tuple[str, str | None]:
    db.expire_all()
    entry = db.scalars(
        select(TrackerEntry).where(TrackerEntry.user_id == USER_ID, TrackerEntry.job_id == job_id)
    ).one()
    return entry.decision, entry.tracker_status


def _jobs(db: Session) -> list[Job]:
    return list(db.scalars(select(Job).order_by(Job.id)))


def _misses(db: Session, cfg: SourcesConfig, now: datetime) -> int:
    """One complete read of the Acme Analytics feed that does not list the job."""
    return count_misses(db, USER_ID, "greenhouse", "acmeanalytics", set(), cfg.jobs, now)


def test_a_kept_job_stays_kept_when_a_second_source_merges_into_it(
    store_db: Session, ingest: Ingest
) -> None:
    ingest(make_raw())
    job_id = _jobs(store_db)[0].id
    decide(store_db, USER_ID, job_id, "keep", NOW)
    second = ingest(make_raw(**CAREERS, description_text="Careers page text."), now=LATER)
    assert (second.match.job_id, second.outcome) == (job_id, "merged")
    [job] = _jobs(store_db)
    assert job.id == job_id
    assert [s.source_kind for s in job.sources] == ["greenhouse", "careers_page"]
    assert _entry(store_db, job_id) == ("keep", "saved")
    assert job_id not in _queue(store_db)


def test_a_skipped_job_stays_skipped_when_it_closes_and_reopens(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    [job] = _jobs(store_db)
    decide(store_db, USER_ID, job.id, "skip", NOW)
    assert _misses(store_db, sources_cfg, LATER) == 0
    assert _misses(store_db, sources_cfg, LATER) == 1  # two complete reads without it
    store_db.commit()
    assert job.status == "closed"
    assert _entry(store_db, job.id) == ("skip", None)
    assert _queue(store_db) == []
    back = ingest(make_raw(), now=LATER + timedelta(days=1))
    assert (back.match.job_id, back.outcome) == (job.id, "reopened")
    store_db.commit()
    [again] = _jobs(store_db)
    assert (again.id, again.status) == (job.id, "open")
    assert _entry(store_db, job.id) == ("skip", None)
    assert _queue(store_db) == []
    assert queue_left(store_db, USER_ID) == 0


def test_a_kept_closed_job_stays_kept_when_a_merge_reopens_it(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    [job] = _jobs(store_db)
    decide(store_db, USER_ID, job.id, "keep", NOW)
    _misses(store_db, sources_cfg, LATER)
    _misses(store_db, sources_cfg, LATER)
    assert job.status == "closed"
    merged = ingest(make_raw(**CAREERS), now=LATER + timedelta(days=1))
    assert merged.match.job_id == job.id
    store_db.commit()
    assert [j.id for j in _jobs(store_db)] == [job.id]
    assert job.status == "open"
    assert _entry(store_db, job.id) == ("keep", "saved")
    assert _queue(store_db) == []


def _paste(sources_cfg: SourcesConfig) -> RawJob:
    return raw_job_from_text("Data Scientist", "Acme Analytics", PASTED, "Pune", None, sources_cfg)


def test_a_kept_manual_job_stays_kept_when_the_same_text_is_pasted_again(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(_paste(sources_cfg))
    [job] = _jobs(store_db)
    assert job.primary_source_kind == "manual"
    decide(store_db, USER_ID, job.id, "keep", NOW)
    again = ingest(_paste(sources_cfg), now=LATER)
    assert again.match.job_id == job.id
    assert again.outcome in {"unchanged", "updated"}
    store_db.commit()
    assert [j.id for j in _jobs(store_db)] == [job.id]
    assert _entry(store_db, job.id) == ("keep", "saved")
    assert _queue(store_db) == []


def test_a_source_split_off_to_its_own_job_leaves_the_decision_on_the_old_job(
    store_db: Session, ingest: Ingest
) -> None:
    """store._move_to_new_job (the merge guard's allowlist entry): a page posting merged into a
    Pune job says Mumbai when read again, so it gets a job of its own. The kept Pune job keeps
    its row and its decision; the Mumbai job is a new listing and comes into the queue."""
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    page = {"source_kind": "careers_page", "source_key": "careers.acmeanalytics.example"}
    ingest(make_raw(location_raw="Pune"), company_id=company)
    ingest(make_raw(**page, external_id="c", location_raw=""), company_id=company)
    [pune] = _jobs(store_db)
    decide(store_db, USER_ID, pune.id, "keep", NOW)
    moved = ingest(
        make_raw(**page, external_id="c", title="Data Scientist - Mumbai", location_raw=""),
        now=LATER,
        company_id=company,
    )
    assert moved.outcome == "new"
    store_db.commit()
    old, new = _jobs(store_db)
    assert old.id == pune.id
    assert _entry(store_db, pune.id) == ("keep", "saved")
    assert _queue(store_db) == [new.id]
