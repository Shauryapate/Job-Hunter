"""Storing and closing jobs (jobhunter.pipeline.store) on a SQLite file in tmp_path."""

from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import jobhunter.pipeline
from jobhunter.db.models import Job, JobSource, User
from jobhunter.pipeline.config import LocationsConfig, RolesConfig, SourcesConfig
from jobhunter.pipeline.dedupe import Match
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.normalise import normalise_job
from jobhunter.pipeline.store import (
    READ_FOR,
    close_source,
    complete_for_closing,
    count_misses,
    upsert_job,
)
from jobhunter.sources.base import RawJob, SourceResult
from tests.pipeline.conftest import NOW, USER_ID, Ingest, add_company, make_raw

LATER = NOW + timedelta(days=1)
CAREERS = {
    "source_kind": "careers_page",
    "source_key": "careers.acmeanalytics.example",
    "external_id": "https://careers.acmeanalytics.example/jobs/ds",
    "url": "https://careers.acmeanalytics.example/jobs/ds",
}


def _jobs(session: Session) -> list[Job]:
    return list(session.scalars(select(Job).order_by(Job.id)))


def _only_job(session: Session) -> Job:
    jobs = _jobs(session)
    assert len(jobs) == 1
    return jobs[0]


def _misses(session: Session, sources_cfg: SourcesConfig, seen: set[str], **kw: object) -> int:
    defaults: dict[str, object] = {"kind": "greenhouse", "source_key": "acmeanalytics"}
    defaults.update(kw)
    return count_misses(
        session,
        USER_ID,
        defaults["kind"],  # type: ignore[arg-type]
        str(defaults["source_key"]),
        seen,
        sources_cfg.jobs,
        defaults.get("now", LATER),  # type: ignore[arg-type]
        company_id=defaults.get("company_id"),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------- new, unchanged, updated


def test_new_job_has_all_fields(store_db: Session, ingest: Ingest) -> None:
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    raw = make_raw(
        title="Senior Data Scientist - Bengaluru (R-1001)",
        location_raw="Bengaluru, India",
        workplace_hint="hybrid",
        apply_url="https://jobs.example/acmeanalytics/1001/apply",
        posted_at=NOW - timedelta(days=3),
        departments=["Data"],
        employment_type="Full-time",
    )
    result = ingest(raw, company_id=company)
    assert result.outcome == "new"
    job = _only_job(store_db)
    assert (job.user_id, job.company_id, job.status, job.closed_at) == (
        USER_ID,
        company,
        "open",
        None,
    )
    assert job.title == raw.title
    assert job.norm_title == "senior data scientist"
    assert job.norm_company == "acme analytics"
    assert job.role_family == "data_scientist"
    assert (job.cities, job.country, job.workplace, job.location_tier) == (
        ["Bangalore"],
        "IN",
        "hybrid",
        1,
    )
    assert job.canonical_url == "https://jobs.example/acmeanalytics/1001"
    assert job.apply_url == raw.apply_url
    assert job.posted_at == raw.posted_at
    assert job.first_seen_at == job.last_seen_at == NOW
    assert job.primary_source_kind == "greenhouse"
    assert job.content_hash == result.norm.content_hash
    [source] = job.sources
    assert (source.source_kind, source.source_key, source.external_id) == (
        "greenhouse",
        "acmeanalytics",
        "1001",
    )
    assert source.missing_count == 0 and source.closed_at is None
    assert source.meta == {
        "departments": ["Data"],
        "employment_type": "Full-time",
        "workplace_hint": "hybrid",
        "cities": ["Bangalore"],
        "country": "IN",
        "location_tier": 1,
        READ_FOR: company,
    }


def test_seen_again_unchanged(store_db: Session, ingest: Ingest) -> None:
    ingest(make_raw())
    again = ingest(make_raw(), now=LATER)
    assert again.match.reason == "same_source_id"
    assert again.outcome == "unchanged"
    job = _only_job(store_db)
    assert job.first_seen_at == NOW and job.last_seen_at == LATER
    assert job.sources[0].last_seen_at == LATER


def test_seen_again_with_new_text_is_updated(store_db: Session, ingest: Ingest) -> None:
    ingest(make_raw())
    changed = make_raw(description_text="New text.", location_raw="Hybrid - Pune")
    assert ingest(changed, now=LATER).outcome == "updated"
    job = _only_job(store_db)
    assert job.description_text == "New text."
    assert job.workplace == "hybrid"
    assert job.content_hash == ingest(changed, now=LATER).norm.content_hash


def test_posted_date_is_kept_when_the_new_text_has_none(store_db: Session, ingest: Ingest) -> None:
    posted = NOW - timedelta(days=5)
    ingest(make_raw(posted_at=posted))
    ingest(make_raw(description_text="Other."), now=LATER)
    assert _only_job(store_db).posted_at == posted


# ---------------------------------------------------------------- merged


def test_merged_job_shows_the_higher_priority_source(store_db: Session, ingest: Ingest) -> None:
    # The careers page is read first, then the Greenhouse feed (higher priority) finds it.
    first = ingest(make_raw(**CAREERS, description_text="Careers page text."))
    assert first.outcome == "new"
    second = ingest(make_raw(description_text="Feed text."), now=LATER)
    assert second.match.reason == "similar"
    assert second.outcome == "merged"
    job = _only_job(store_db)
    assert [s.source_kind for s in job.sources] == ["careers_page", "greenhouse"]
    assert job.description_text == "Feed text."
    assert job.primary_source_kind == "greenhouse"
    assert job.first_seen_at == NOW and job.last_seen_at == LATER


def test_a_lower_priority_source_never_replaces_the_text(store_db: Session, ingest: Ingest) -> None:
    ingest(make_raw(description_text="Feed text."))
    assert ingest(make_raw(**CAREERS, description_text="Careers text.")).outcome == "merged"
    again = ingest(make_raw(**CAREERS, description_text="Careers text, changed."), now=LATER)
    assert again.outcome == "unchanged"
    job = _only_job(store_db)
    assert job.description_text == "Feed text."
    assert job.primary_source_kind == "greenhouse"


def test_when_the_shown_source_closes_the_next_one_takes_over(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(description_text="Feed text."))
    ingest(make_raw(**CAREERS, description_text="Careers text."))
    assert _misses(store_db, sources_cfg, set()) == 0
    assert _misses(store_db, sources_cfg, set(), now=LATER) == 0  # careers source still open
    job = _only_job(store_db)
    assert job.status == "open"
    assert ingest(make_raw(**CAREERS, description_text="Careers text."), now=LATER).outcome == (
        "updated"
    )
    assert job.description_text == "Careers text."
    assert job.primary_source_kind == "careers_page"


def test_same_priority_tie_goes_to_the_most_recently_seen(
    store_db: Session, ingest: Ingest
) -> None:
    ingest(make_raw(source_key="board-a", description_text="Board A."))
    assert ingest(make_raw(source_key="board-b", description_text="Board B.")).outcome == "merged"
    assert _only_job(store_db).description_text == "Board B."
    assert ingest(
        make_raw(source_key="board-a", description_text="Board A."), now=LATER
    ).outcome == ("updated")
    assert _only_job(store_db).description_text == "Board A."


def test_merge_fills_a_missing_company_id(store_db: Session, ingest: Ingest) -> None:
    manual = make_raw(source_kind="manual", source_key="manual", external_id="m1")
    ingest(manual)
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    assert ingest(make_raw(), company_id=company).outcome == "merged"
    assert _only_job(store_db).company_id == company


def test_a_stale_or_foreign_match_makes_a_new_job(
    store_db: Session,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    store_db.add(User(id=2, display_name="Ravi Kumar"))
    store_db.flush()

    def upsert(user_id: int, raw: RawJob, match: Match) -> str:
        norm = normalise_job(raw, role_family(raw.title, roles_cfg), locations_cfg)
        return upsert_job(store_db, user_id, raw, norm, match, None, sources_cfg, NOW)

    assert upsert(2, make_raw(external_id="1"), Match(job_id=None, reason="new")) == "new"
    foreign_job = _only_job(store_db).id
    # A match that points at another user's job, or at a job that does not exist.
    assert upsert(
        USER_ID, make_raw(external_id="2"), Match(job_id=foreign_job, reason="similar")
    ) == ("new")
    assert upsert(USER_ID, make_raw(external_id="3"), Match(job_id=999, reason="same_url")) == "new"
    owners = sorted(job.user_id for job in _jobs(store_db))
    assert owners == [USER_ID, USER_ID, 2]
    assert all(len(job.sources) == 1 for job in _jobs(store_db))


# ---------------------------------------------------------------- places of a merged job (QC2 B5-b)


def _page(external_id: str, title: str, location: str = "") -> RawJob:
    """A careers-page posting of Acme Analytics (lower priority than the feed)."""
    return make_raw(
        source_kind="careers_page",
        source_key="careers.acmeanalytics.example",
        external_id=external_id,
        title=title,
        location_raw=location,
    )


@pytest.mark.parametrize("feed_first", [True, False])
def test_a_merged_job_keeps_the_cities_of_all_its_open_sources(
    store_db: Session, ingest: Ingest, feed_first: bool
) -> None:
    """A job with no city, then Pune, then Bangalore: Bangalore never merges into the job
    that already has Pune, whichever source is shown."""
    feed = make_raw(title="Data Scientist", location_raw="India")
    pune = _page("p", "Data Scientist - Pune")
    for raw in (feed, pune) if feed_first else (pune, feed):
        ingest(raw)
    job = _only_job(store_db)
    assert job.primary_source_kind == "greenhouse"  # the feed without a city is shown
    assert (job.cities, job.country, job.location_tier) == (["Pune"], "IN", 1)
    bangalore = ingest(_page("b", "Data Scientist - Bangalore"))
    assert bangalore.outcome == "new"
    assert [j.cities for j in _jobs(store_db)] == [["Pune"], ["Bangalore"]]


def test_a_merged_job_lists_the_shown_source_cities_first(
    store_db: Session, ingest: Ingest
) -> None:
    ingest(_page("p", "Data Analyst", "Pune; Hyderabad"))
    assert ingest(make_raw(title="Data Analyst", location_raw="Hyderabad")).outcome == "merged"
    job = _only_job(store_db)
    assert (job.cities, job.location_tier) == (["Hyderabad", "Pune"], 1)  # the best tier


def test_a_source_abroad_keeps_a_merged_job_out_of_india(store_db: Session, ingest: Ingest) -> None:
    ingest(make_raw(title="Data Scientist", location_raw=""))
    assert ingest(_page("us", "Data Scientist", "Remote - United States")).outcome == "merged"
    job = _only_job(store_db)
    assert (job.country, job.cities) == ("other", [])
    assert ingest(_page("p", "Data Scientist", "Pune")).outcome == "new"


def test_the_cities_of_a_closed_source_leave_the_job(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(title="Data Scientist", location_raw=""))
    ingest(_page("p", "Data Scientist - Pune"))
    page = {"kind": "careers_page", "source_key": "careers.acmeanalytics.example"}
    for now in (LATER, LATER + timedelta(days=1)):
        assert _misses(store_db, sources_cfg, set(), now=now, **page) == 0
    job = _only_job(store_db)
    assert (job.status, job.cities, job.country, job.location_tier) == (
        "open",
        [],
        "unknown",
        None,
    )


def test_a_closed_job_keeps_the_places_of_its_sources(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(title="Data Scientist", location_raw="Pune"))
    for now in (LATER, LATER + timedelta(days=1)):
        _misses(store_db, sources_cfg, set(), now=now)
    job = _only_job(store_db)
    assert (job.status, job.cities, job.location_tier) == ("closed", ["Pune"], 1)


def test_a_source_seen_again_with_a_city_that_no_longer_fits_gets_its_own_job(
    store_db: Session, ingest: Ingest
) -> None:
    """A page posting without a city merged into a Pune job; read again it says Mumbai. It
    is matched by its source id (no place check), so store moves it to a job of its own."""
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    ingest(make_raw(title="Data Scientist", location_raw="Pune"), company_id=company)
    ingest(_page("c", "Data Scientist"), company_id=company)
    moved = ingest(_page("c", "Data Scientist - Mumbai"), now=LATER, company_id=company)
    assert (moved.match.reason, moved.outcome) == ("same_source_id", "new")
    pune, mumbai = _jobs(store_db)
    assert [s.source_kind for s in pune.sources] == ["greenhouse"]
    assert [s.source_kind for s in mumbai.sources] == ["careers_page"]
    assert (pune.cities, mumbai.cities) == (["Pune"], ["Mumbai"])
    assert (mumbai.status, mumbai.company_id, mumbai.title) == (
        "open",
        company,
        "Data Scientist - Mumbai",
    )
    assert (mumbai.first_seen_at, pune.status) == (LATER, "open")
    again = ingest(_page("c", "Data Scientist - Mumbai"), now=LATER, company_id=company)
    assert (again.match.job_id, again.outcome) == (mumbai.id, "unchanged")


def test_a_source_seen_again_with_a_city_that_still_fits_stays(
    store_db: Session, ingest: Ingest
) -> None:
    ingest(make_raw(title="Data Scientist", location_raw="Pune"))
    ingest(_page("c", "Data Scientist"))
    for title in ("Data Scientist - Pune", "Data Scientist"):
        assert ingest(_page("c", title), now=LATER).outcome == "unchanged"
    assert _only_job(store_db).cities == ["Pune"]
    ingest(make_raw(external_id="solo", title="Data Engineer", location_raw="Pune"))
    alone = ingest(make_raw(external_id="solo", title="Data Engineer", location_raw="Mumbai"))
    assert alone.outcome == "updated"  # no other source: the job moves with it
    assert _only_job_with_id(store_db, "solo").cities == ["Mumbai"]


def _close_feed(session: Session, sources_cfg: SourcesConfig, **kw: object) -> None:
    for day in (1, 2):
        _misses(session, sources_cfg, set(), now=NOW + timedelta(days=day), **kw)


@pytest.mark.parametrize(
    ("third", "pune_back"),
    [
        ("lever", "greenhouse"),  # the QC3 N5 run sequence
        ("manual", "greenhouse"),  # a pasted Bangalore posting instead of a feed
        ("lever", "lever-pune"),  # the Pune posting comes back on another feed (rule 3)
    ],
)
def test_n5_a_source_that_comes_back_never_joins_another_city(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig, third: str, pune_back: str
) -> None:
    """QC3 N5: a Pune feed job and a page job without a city merge; the Pune source closes
    (the job stays open through the page); a Bangalore posting merges; then the Pune posting
    comes back. No open job ever holds an open Pune and an open Bangalore source."""
    ingest(make_raw(external_id="g1", title="Data Scientist", location_raw="Pune, India"))
    ingest(_page("c1", "Data Scientist"))
    _close_feed(store_db, sources_cfg)
    assert _only_job(store_db).cities == []
    bangalore = {
        "lever": {"source_kind": "lever", "external_id": "l1"},
        "manual": {"source_kind": "manual", "source_key": "manual", "external_id": "m1"},
    }[third]
    later = NOW + timedelta(days=3)
    merged = ingest(make_raw(**bangalore, location_raw="Bangalore, India"), now=later)
    assert merged.outcome == "merged"
    back = make_raw(external_id="g1", title="Data Scientist", location_raw="Pune, India")
    if pune_back == "lever-pune":
        back = make_raw(source_kind="lever", external_id="l2", location_raw="Pune, India")
    assert ingest(back, now=later + timedelta(days=1)).outcome == "new"
    for job in _jobs(store_db):
        open_cities = {
            city for s in job.sources if s.closed_at is None for city in s.meta["cities"]
        }
        assert not {"Pune", "Bangalore"} <= open_cities
        assert set(job.cities) == open_cities
    assert sorted(job.cities for job in _jobs(store_db)) == [["Bangalore"], ["Pune"]]


def test_a_source_that_comes_back_to_a_closed_job_reopens_it_with_its_places(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(external_id="g1", location_raw="Pune, India"))
    ingest(_page("c1", "Data Scientist", "Pune"))
    _close_feed(store_db, sources_cfg)
    _close_feed(store_db, sources_cfg, kind="careers_page", source_key=CAREERS["source_key"])
    job = _only_job(store_db)
    assert (job.status, job.cities) == ("closed", ["Pune"])
    back = ingest(make_raw(external_id="g1", location_raw="Mumbai"), now=NOW + timedelta(days=3))
    assert back.outcome == "reopened"
    assert (job.status, job.cities) == ("open", ["Mumbai"])


def test_close_source_refreshes_the_places_and_closes_the_job_last(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(location_raw="Pune; Bangalore"))
    ingest(_page("c1", "Data Scientist", "Bangalore"))
    job = _only_job(store_db)
    feed, page = job.sources
    assert close_source(feed, sources_cfg.jobs, LATER) == 0
    assert (job.status, job.cities, feed.closed_at) == ("open", ["Bangalore"], LATER)
    assert close_source(page, sources_cfg.jobs, LATER) == 1
    assert (job.status, job.closed_at, job.cities) == ("closed", LATER, ["Bangalore"])
    job.status = "open"  # a job that is open again, though its sources were closed by hand
    assert close_source(page, sources_cfg.jobs, LATER) == 1
    assert close_source(page, sources_cfg.jobs, LATER) == 0  # closed already


def test_a_source_without_stored_places_counts_with_the_job_places(
    store_db: Session, ingest: Ingest
) -> None:
    """Rows written before sources kept their places (meta {}) use the job's own places."""
    ingest(make_raw(title="Data Scientist", location_raw="Pune"))
    job = _only_job(store_db)
    job.sources[0].meta = {}
    store_db.flush()
    assert ingest(_page("c", "Data Scientist")).outcome == "merged"
    assert (job.cities, job.country, job.location_tier) == (["Pune"], "IN", 1)
    assert ingest(_page("b", "Data Scientist - Bangalore")).outcome == "new"


# ---------------------------------------------------------------- closing and reopening


def test_closed_after_two_complete_misses(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw(external_id="1"))
    ingest(make_raw(external_id="2", title="Data Engineer"))
    assert _misses(store_db, sources_cfg, {"2"}) == 0
    job1, job2 = _jobs(store_db)
    assert job1.status == "open" and job1.sources[0].missing_count == 1
    assert _misses(store_db, sources_cfg, {"2"}, now=LATER) == 1
    assert job1.status == "closed" and job1.closed_at == LATER
    assert job1.sources[0].closed_at == LATER
    assert job2.status == "open" and job2.sources[0].missing_count == 0


def test_a_sighting_resets_the_miss_count(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    _misses(store_db, sources_cfg, set())
    assert _misses(store_db, sources_cfg, {"1001"}) == 0
    assert _only_job(store_db).sources[0].missing_count == 0
    _misses(store_db, sources_cfg, set())
    ingest(make_raw(), now=LATER)  # an upsert also resets it
    assert _only_job(store_db).sources[0].missing_count == 0
    assert _misses(store_db, sources_cfg, set()) == 0
    assert _only_job(store_db).status == "open"


def test_a_closed_job_reopens_when_it_comes_back(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    _misses(store_db, sources_cfg, set())
    assert _misses(store_db, sources_cfg, set()) == 1
    back = ingest(make_raw(), now=LATER + timedelta(days=1))
    assert back.match.reason == "same_source_id"
    assert back.outcome == "reopened"
    job = _only_job(store_db)
    assert (job.status, job.closed_at) == ("open", None)
    assert (job.sources[0].closed_at, job.sources[0].missing_count) == (None, 0)


def test_closing_counts_only_open_sources(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    _misses(store_db, sources_cfg, set())
    _misses(store_db, sources_cfg, set())
    assert _misses(store_db, sources_cfg, set()) == 0  # already closed: not counted again
    assert _only_job(store_db).sources[0].missing_count == 2


def test_an_incomplete_read_closes_nothing(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    for result in (
        SourceResult(complete=False),
        SourceResult(complete=False, error_kind="timeout"),
        SourceResult(complete=True, error_kind="http_5xx"),
    ):
        assert not complete_for_closing(store_db, USER_ID, "greenhouse", "acmeanalytics", result)
    assert complete_for_closing(
        store_db, USER_ID, "greenhouse", "acmeanalytics", SourceResult(complete=True)
    )
    # Runs whose read was incomplete only upsert: nothing is ever closed.
    for day in range(5):
        ingest(make_raw(external_id=f"other-{day}", title="Data Analyst"))
    assert {job.status for job in _jobs(store_db)} == {"open"}
    assert _only_job_with_id(store_db, "1001").sources[0].missing_count == 0


def _only_job_with_id(session: Session, external_id: str) -> Job:
    source = session.scalar(select(JobSource).where(JobSource.external_id == external_id))
    assert source is not None
    return source.job


def test_an_empty_careers_page_with_open_jobs_is_incomplete(
    store_db: Session, ingest: Ingest
) -> None:
    key = CAREERS["source_key"]
    empty = SourceResult(complete=True)
    with_job = SourceResult(complete=True, jobs=[make_raw(**CAREERS)])
    for n in range(2):
        ingest(make_raw(**{**CAREERS, "external_id": f"c{n}", "title": f"Data Analyst {n}"}))
    assert complete_for_closing(store_db, USER_ID, "careers_page", key, empty)
    ingest(make_raw(**{**CAREERS, "external_id": "c2", "title": "Data Engineer"}))
    assert not complete_for_closing(store_db, USER_ID, "careers_page", key, empty)
    assert complete_for_closing(store_db, USER_ID, "careers_page", key, with_job)
    assert complete_for_closing(store_db, USER_ID, "greenhouse", "acmeanalytics", empty)


def test_manual_sources_never_close(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    manual = make_raw(source_kind="manual", source_key="manual", external_id="m1")
    ingest(manual)
    for _ in range(5):
        assert _misses(store_db, sources_cfg, set(), kind="manual", source_key="manual") == 0
    job = _only_job(store_db)
    assert job.status == "open" and job.sources[0].missing_count == 0
    assert not complete_for_closing(
        store_db, USER_ID, "manual", "manual", SourceResult(complete=True)
    )


def test_a_job_with_a_manual_source_stays_open(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    ingest(make_raw())
    manual = make_raw(source_kind="manual", source_key="manual", external_id="m1")
    assert ingest(manual).outcome == "merged"
    _misses(store_db, sources_cfg, set())
    assert _misses(store_db, sources_cfg, set()) == 0
    job = _only_job(store_db)
    assert job.status == "open"
    assert [s.closed_at is None for s in job.sources] == [False, True]


def test_two_companies_on_one_careers_host_never_close_each_other(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    acme = add_company(store_db, "Acme Analytics", "acme")
    heron = add_company(store_db, "Blue Heron Labs", "blue-heron")
    shared = {"source_kind": "careers_page", "source_key": "jobs.sharedhost.example"}
    ingest(make_raw(**shared, external_id="a1"), company_id=acme)
    ingest(make_raw(**shared, external_id="h1", company_name="Blue Heron Labs"), company_id=heron)
    for _ in range(3):
        _misses(
            store_db,
            sources_cfg,
            {"a1"},
            kind="careers_page",
            source_key="jobs.sharedhost.example",
            company_id=acme,
        )
    assert {job.status for job in _jobs(store_db)} == {"open"}


def test_another_company_with_the_same_source_id_never_overwrites_a_job(
    store_db: Session, ingest: Ingest
) -> None:
    orchid = add_company(store_db, "Orchid Data", "orchid")
    banyan = add_company(store_db, "Banyan AI", "banyan")
    shared = {
        "source_kind": "careers_page",
        "source_key": "jobs.sharedhost.example",
        "external_id": "1",
    }
    ingest(make_raw(**shared, company_name="Orchid Data"), company_id=orchid)
    for _ in range(2):  # every run, not only the first
        banyan_job = make_raw(**shared, title="Data Engineer", company_name="Banyan AI")
        assert ingest(banyan_job, company_id=banyan).outcome == "skipped_invalid"
    job = _only_job(store_db)
    assert (job.company_id, job.company_name, job.title) == (
        orchid,
        "Orchid Data",
        "Data Scientist",
    )


def test_two_companies_on_one_host_with_their_own_source_keys_are_two_jobs(
    store_db: Session, ingest: Ingest
) -> None:
    orchid = add_company(store_db, "Orchid Data", "orchid")
    banyan = add_company(store_db, "Banyan AI", "banyan")
    page = {"source_kind": "careers_page", "external_id": "1"}
    ingest(
        make_raw(**page, source_key="jobs.sharedhost.example/orchid", company_name="Orchid Data"),
        company_id=orchid,
    )
    banyan_job = make_raw(
        **page,
        source_key="jobs.sharedhost.example/banyan",
        title="Data Engineer",
        company_name="Banyan AI",
    )
    assert ingest(banyan_job, company_id=banyan).outcome == "new"
    assert [(job.company_id, job.title) for job in _jobs(store_db)] == [
        (orchid, "Data Scientist"),
        (banyan, "Data Engineer"),
    ]


def test_count_misses_never_touches_another_user(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    store_db.add(User(id=2, display_name="Ravi Kumar"))
    store_db.flush()
    ingest(make_raw(), user_id=2)
    _misses(store_db, sources_cfg, set())
    _misses(store_db, sources_cfg, set())
    job = _only_job(store_db)
    assert job.status == "open" and job.sources[0].missing_count == 0


# ---------------------------------------------------------------- the unique key


def test_job_sources_key_is_unique(store_db: Session, ingest: Ingest) -> None:
    ingest(make_raw())
    job = _only_job(store_db)
    store_db.add(
        JobSource(
            user_id=USER_ID,
            job_id=job.id,
            source_kind="greenhouse",
            source_key="acmeanalytics",
            external_id="1001",
            url="https://jobs.example/x",
            canonical_url="https://jobs.example/x",
            first_seen_at=NOW,
            last_seen_at=NOW,
        )
    )
    with pytest.raises(IntegrityError):
        store_db.flush()


def test_the_same_posting_twice_in_one_read_is_stored_once(
    store_db: Session, ingest: Ingest
) -> None:
    assert ingest(make_raw()).outcome == "new"
    assert ingest(make_raw()).outcome == "unchanged"
    assert store_db.scalar(select(func.count(JobSource.id))) == 1


# ---------------------------------------------------------------- the company a source was read for


def test_a_run_source_keeps_the_company_it_was_read_for_and_a_paste_never_sets_it(
    store_db: Session, ingest: Ingest
) -> None:
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    ingest(make_raw(), company_id=company)
    ingest(make_raw(source_kind="lever", external_id="l1"))  # a pasted Lever link
    feed, pasted = _only_job(store_db).sources
    assert (feed.meta[READ_FOR], READ_FOR in pasted.meta) == (company, False)
    ingest(make_raw(), now=LATER)  # the owner pastes the feed link again (QC4 B8-g)
    assert READ_FOR not in feed.meta  # a job added by hand is never an old feed
    ingest(make_raw(), company_id=company, now=LATER)  # the next run reads it again
    assert feed.meta[READ_FOR] == company
    ingest(make_raw(source_kind="lever", external_id="l1"), company_id=company, now=LATER)
    assert pasted.meta[READ_FOR] == company  # a run read it for the company after all


def test_a_paste_of_a_closed_run_source_with_a_guessed_company_name_reopens_it(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    """QC4 B8-g (variants4 v13): a Lever link carries no company name, so a paste guesses
    one from the site. The source id is still that one posting: the paste is never
    skipped_invalid, it reopens the job and drops READ_FOR. A run read of the same id for
    another company is still refused (test above)."""
    company = add_company(store_db, "Acme Analytics", "acme-analytics")
    lever = {"source_kind": "lever", "source_key": "acmeold", "external_id": "l1"}
    ingest(make_raw(**lever), company_id=company)
    for _ in range(2):
        _misses(store_db, sources_cfg, set(), kind="lever", source_key="acmeold")
    assert _only_job(store_db).status == "closed"
    paste = make_raw(**lever, company_name="Acmeold")
    assert ingest(paste, now=LATER).outcome == "reopened"
    job = _only_job(store_db)
    assert (job.status, job.company_id, job.sources[0].closed_at) == ("open", company, None)
    assert READ_FOR not in job.sources[0].meta


# ---------------------------------------------------------------- places: one writer (ADR-013)

PLACE_FIELDS = frozenset({"cities", "country", "location_tier"})
WRITER = ("store.py", "refresh_places")


def _attribute_targets(node: ast.expr) -> list[ast.Attribute]:
    if isinstance(node, ast.Attribute):
        return [node]
    if isinstance(node, ast.Tuple | ast.List):
        return [found for item in node.elts for found in _attribute_targets(item)]
    if isinstance(node, ast.Starred):
        return _attribute_targets(node.value)
    return []


def _call_writes(node: ast.Call) -> bool:
    """setattr(x, "cities", ...), Job(cities=...) or update(Job).values(country=...)."""
    func = node.func
    if isinstance(func, ast.Name) and func.id == "setattr" and len(node.args) > 1:
        name = node.args[1]
        return isinstance(name, ast.Constant) and name.value in PLACE_FIELDS
    called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return called in ("Job", "values") and any(kw.arg in PLACE_FIELDS for kw in node.keywords)


def _place_writes(source: str, file_name: str) -> list[tuple[str, str, int]]:
    """(file, enclosing function, line) of every write to a job's cities, country or tier."""
    found: list[tuple[str, str, int]] = []

    def visit(node: ast.AST, function: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AugAssign | ast.AnnAssign):
            targets = [node.target]
        writes = [t for target in targets for t in _attribute_targets(target)]
        if any(t.attr in PLACE_FIELDS for t in writes) or (
            isinstance(node, ast.Call) and _call_writes(node)
        ):
            found.append((file_name, function, getattr(node, "lineno", 0)))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(ast.parse(source), "<module>")
    return found


def test_only_refresh_places_writes_the_places_of_a_job() -> None:
    """ADR-013 "Places stay current": no code in pipeline/ but store.refresh_places writes
    Job.cities, Job.country or Job.location_tier."""
    folder = Path(jobhunter.pipeline.__file__).parent
    writes = [
        write
        for path in sorted(folder.glob("*.py"))
        for write in _place_writes(path.read_text(encoding="utf-8"), path.name)
    ]
    assert {(name, function) for name, function, _line in writes} == {WRITER}
    assert len(writes) == 3  # the scanner sees the three writes it allows


PLANTED = """
from sqlalchemy import update
def close(job, other):
    job.cities = []
def tier(job):
    job.location_tier += 1
def ann(job):
    job.country: str = "IN"
def pair(job):
    job.cities, other = [], 1
def star(job, rest):
    *job.cities, = rest
def by_name(job):
    setattr(job, "country", "IN")
def built():
    return Job(cities=["Pune"])
def bulk(session):
    session.execute(update(Job).values(location_tier=1))
"""


def test_the_place_writer_check_finds_a_planted_write() -> None:
    found = [function for _file, function, _line in _place_writes(PLANTED, "planted.py")]
    assert found == ["close", "tier", "ann", "pair", "star", "by_name", "built", "bulk"]
    harmless = "def f(job, cfg):\n    city = job.cities\n    cfg.cities_seen = 1\n"
    harmless += "    setattr(job, name, 1)\n    Company(cities=[])\n    g(job).values()\n"
    assert _place_writes(harmless, "harmless.py") == []
