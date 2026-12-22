"""pipeline/companies.py: seed sync, specs, source choice, check status, old-source misses
and slugs.

Every company here is made up.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models import Company, JobSource, User
from jobhunter.pipeline.companies import (
    company_from_seed,
    company_spec,
    count_old_source_misses,
    make_slug,
    record_check,
    runnable_slugs,
    source_kind_for,
    sync_seeds,
)
from jobhunter.pipeline.config import CompaniesFile, SourcesConfig
from jobhunter.pipeline.store import READ_FOR, count_misses
from jobhunter.sources.base import (
    CompanySpec,
    DetectedBoard,
    ErrorKind,
    RawJob,
    SourceKind,
    SourceResult,
)
from tests.pipeline.conftest import USER_ID, Ingest, add_company, make_raw

NOW = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)


def seeds(*entries: dict[str, Any]) -> CompaniesFile:
    return CompaniesFile.model_validate({"companies": list(entries)})


ACME = {
    "name": "Acme Analytics",
    "slug": "acme-analytics",
    "ats": "greenhouse",
    "ats_token": "acmeanalytics",
    "category": "analytics",
    "cities": ["Pune"],
}
GLOBEX = {
    "name": "Globex Labs",
    "slug": "globex-labs",
    "careers_url": "https://globex.example/careers",
}


def rows(session: Session) -> list[Company]:
    return list(session.scalars(select(Company).order_by(Company.id)))


def test_sync_inserts_new_seeds_as_unverified_active_seed_rows(store_db: Session) -> None:
    assert sync_seeds(store_db, USER_ID, seeds(ACME, GLOBEX)) == 2
    store_db.commit()
    acme, globex = rows(store_db)
    assert (acme.slug, acme.origin, acme.watch, acme.check_status) == (
        "acme-analytics",
        "seed",
        "active",
        "unverified",
    )
    assert acme.ats_token == "acmeanalytics" and acme.cities == ["Pune"]
    assert acme.category == "analytics" and acme.ats_region == "global"
    assert globex.careers_url == "https://globex.example/careers" and globex.ats is None


def test_sync_twice_adds_nothing_and_never_changes_a_row(store_db: Session) -> None:
    sync_seeds(store_db, USER_ID, seeds(ACME))
    store_db.commit()
    row = rows(store_db)[0]
    row.name = "Acme (renamed by owner)"
    row.check_status = "verified"
    store_db.commit()
    changed = dict(ACME, name="Acme Analytics Pvt Ltd", ats_token="other")
    assert sync_seeds(store_db, USER_ID, seeds(changed)) == 0
    store_db.commit()
    (row,) = rows(store_db)
    assert row.name == "Acme (renamed by owner)"
    assert row.ats_token == "acmeanalytics" and row.check_status == "verified"


def test_sync_never_brings_back_a_removed_company(store_db: Session) -> None:
    sync_seeds(store_db, USER_ID, seeds(ACME, GLOBEX))
    store_db.commit()
    rows(store_db)[0].watch = "removed"
    store_db.commit()
    assert sync_seeds(store_db, USER_ID, seeds(ACME, GLOBEX)) == 0
    store_db.commit()
    assert [(row.slug, row.watch) for row in rows(store_db)] == [
        ("acme-analytics", "removed"),
        ("globex-labs", "active"),
    ]


def test_runnable_slugs_skip_removed_and_include_unstored_seeds(store_db: Session) -> None:
    sync_seeds(store_db, USER_ID, seeds(ACME))
    store_db.add(Company(user_id=USER_ID, name="Paused Co", slug="paused-co", watch="paused"))
    store_db.add(Company(user_id=USER_ID, name="Gone Co", slug="gone-co", watch="removed"))
    store_db.commit()
    gone_seed = {"name": "Gone Co", "slug": "gone-co", "careers_url": "https://gone.example/"}
    found = runnable_slugs(store_db, USER_ID, seeds(ACME, GLOBEX, gone_seed))
    assert found == {"acme-analytics", "paused-co", "globex-labs"}


def test_company_spec_copies_the_source_fields(store_db: Session) -> None:
    sync_seeds(store_db, USER_ID, seeds(dict(ACME, ats="lever", ats_region="eu")))
    store_db.commit()
    spec = company_spec(rows(store_db)[0])
    assert spec.company_id is not None
    assert (spec.slug, spec.name, spec.ats, spec.ats_token, spec.ats_region) == (
        "acme-analytics",
        "Acme Analytics",
        "lever",
        "acmeanalytics",
        "eu",
    )


def test_a_transient_seed_row_gives_a_spec_without_id() -> None:
    spec = company_spec(company_from_seed(USER_ID, seeds(GLOBEX).companies[0]))
    assert spec.company_id is None and spec.careers_url == "https://globex.example/careers"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"ats": "greenhouse", "ats_token": "acme"}, "greenhouse"),
        ({"ats": "lever", "ats_token": "acme", "careers_url": "https://a.example/"}, "lever"),
        ({"ats": "ashby", "ats_token": "acme"}, "ashby"),
        ({"ats": "greenhouse", "careers_url": "https://a.example/"}, "careers_page"),
        ({"ats": "workday", "ats_token": "x", "careers_url": "https://a.example/"}, "careers_page"),
        ({"ats": "workday", "ats_token": "x"}, None),
        ({}, None),
    ],
)
def test_source_kind_for(fields: dict[str, str], expected: str | None) -> None:
    spec = CompanySpec(slug="acme", name="Acme", **fields)
    assert source_kind_for(spec) == expected


def _company() -> Company:
    return Company(user_id=USER_ID, name="Acme", slug="acme", check_status="unverified")


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        (None, "verified"),
        ("board_not_found", "needs_manual_check"),
        ("needs_browser", "needs_manual_check"),
        ("login_required", "needs_manual_check"),
        ("http_5xx", "failed"),
        ("timeout", "failed"),
        ("internal", "failed"),
    ],
)
def test_record_check_status(kind: ErrorKind | None, status: str) -> None:
    company = _company()
    record_check(company, SourceResult(complete=kind is None, error_kind=kind), NOW)
    assert company.check_status == status
    assert company.last_checked_at == NOW and company.last_error_kind == kind


def test_record_check_saves_a_board_found_on_the_careers_page() -> None:
    company = _company()
    board = DetectedBoard(system="lever", token="acmelabs", region="eu")
    record_check(company, SourceResult(complete=True, detected=board), NOW)
    assert (company.ats, company.ats_token, company.ats_region) == ("lever", "acmelabs", "eu")
    assert company.detected_system == "lever"


def test_record_check_keeps_the_careers_page_when_the_board_read_failed() -> None:
    company = _company()
    board = DetectedBoard(system="greenhouse", token="acme")
    record_check(company, SourceResult(error_kind="board_not_found", detected=board), NOW)
    assert company.ats is None and company.ats_token is None
    assert company.detected_system == "greenhouse"


def test_record_check_notes_a_system_without_a_feed() -> None:
    company = _company()
    record_check(company, SourceResult(detected=DetectedBoard(system="workday")), NOW)
    assert company.detected_system == "workday" and company.ats is None


@pytest.mark.parametrize(
    ("name", "taken", "expected"),
    [
        ("Acme Analytics", set(), "acme-analytics"),
        ("  Acme   Analytics Pvt. Ltd. ", set(), "acme-analytics-pvt-ltd"),
        ("Café Société", set(), "cafe-societe"),
        ("Acme", {"acme"}, "acme-2"),
        ("Acme", {"acme", "acme-2", "acme-3"}, "acme-4"),
        ("!!!", set(), "company"),
        ("数据", {"company"}, "company-2"),
    ],
)
def test_make_slug(name: str, taken: set[str], expected: str) -> None:
    assert make_slug(name, taken) == expected


def test_make_slug_stays_inside_the_column_and_the_seed_rule() -> None:
    slug = make_slug("Acme " * 100, set())
    assert len(slug) <= 112 and not slug.endswith("-")
    assert CompaniesFile.model_validate(
        {"companies": [{"name": "x", "slug": slug, "careers_url": "https://a.example/"}]}
    )


def _source(session: Session, external_id: str) -> JobSource:
    found = session.scalar(select(JobSource).where(JobSource.external_id == external_id))
    assert found is not None
    return found


def test_old_source_misses_count_only_open_sources_of_the_company_off_its_current_feeds(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    """B8 and B8-a: a miss for each open, non-manual source of this company's own jobs whose
    (kind, key) is not current; a job stored with no company, another company's job, another
    user's job, a closed source and a manual source are never touched."""
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    globex = add_company(store_db, "Globex Labs", "globex-labs")
    store_db.add(User(id=USER_ID + 1, display_name="Ravi Kulkarni"))
    store_db.flush()
    other_user = add_company(store_db, "Acme Analytics", "acme-analytics", user_id=USER_ID + 1)
    feeds = [
        ("greenhouse", "acme", "1"),  # current
        ("careers_page", "acme.example", "A-1"),  # an old careers key (bare host)
        ("careers_page", "acme.example/acme-analytics", "A-2"),  # the page before the board
        ("lever", "acme", "l-1"),  # the board before
        ("ashby", "acme", "closed-1"),  # closed already
        ("manual", "manual", "m-1"),  # manual: never counted
    ]
    for number, (kind, key, ident) in enumerate(feeds):
        raw = make_raw(source_kind=kind, source_key=key, external_id=ident)
        ingest(raw.model_copy(update={"title": f"Data Scientist {number}"}), company_id=acme)
    pasted = make_raw(source_kind="lever", source_key="acme", external_id="l-9", title="Sales")
    ingest(pasted, company_id=None)  # a pasted link on Acme's old board, with no company
    ingest(make_raw(source_kind="lever", source_key="acme", external_id="g-1"), company_id=globex)
    theirs = make_raw(source_kind="lever", source_key="acme", external_id="u-1")
    ingest(theirs, company_id=other_user, user_id=USER_ID + 1)
    _source(store_db, "closed-1").closed_at = NOW
    store_db.flush()
    jobs_cfg = sources_cfg.jobs
    current = {("greenhouse", "acme")}

    assert count_old_source_misses(store_db, USER_ID, acme, current, jobs_cfg, NOW) == 0
    misses = {ident: _source(store_db, ident).missing_count for _, _, ident in feeds}
    assert misses == {"1": 0, "A-1": 1, "A-2": 1, "l-1": 1, "closed-1": 0, "m-1": 0}
    assert [_source(store_db, i).missing_count for i in ("l-9", "g-1", "u-1")] == [0, 0, 0]

    assert count_old_source_misses(store_db, USER_ID, acme, current, jobs_cfg, NOW) == 3
    for ident in ("A-1", "A-2", "l-1"):
        gone = _source(store_db, ident)
        assert gone.closed_at == NOW and gone.job.status == "closed" and gone.job.closed_at == NOW
    for ident in ("1", "m-1", "l-9", "g-1", "u-1"):
        kept = _source(store_db, ident)
        assert kept.closed_at is None and kept.job.status == "open"
    assert (
        count_old_source_misses(store_db, USER_ID, globex, {("lever", "acme")}, jobs_cfg, NOW) == 0
    )


def test_an_old_source_counts_only_while_its_job_is_not_seen_in_the_current_read(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    """The page job is on the new board too (merged): while the board read sees it, its old
    page source is never counted; once the board misses it, the old source counts as well."""
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    page = make_raw(source_kind="careers_page", source_key="acme.example/acme", external_id="P")
    board = make_raw(source_kind="greenhouse", source_key="acme", external_id="7", url=page.url)
    ingest(page, company_id=acme)
    assert ingest(board, company_id=acme).outcome == "merged"
    current = {("greenhouse", "acme")}
    jobs_cfg = sources_cfg.jobs
    for _ in range(3):
        assert count_old_source_misses(store_db, USER_ID, acme, current, jobs_cfg, NOW) == 0
    assert (_source(store_db, "P").missing_count, _source(store_db, "P").closed_at) == (0, None)
    _source(store_db, "7").missing_count = 1  # the board read missed it once
    assert count_old_source_misses(store_db, USER_ID, acme, current, jobs_cfg, NOW) == 0
    assert count_old_source_misses(store_db, USER_ID, acme, current, jobs_cfg, NOW) == 0
    assert _source(store_db, "P").closed_at == NOW
    job = _source(store_db, "7").job
    assert job.status == "open" and _source(store_db, "7").closed_at is None


def _read(
    session: Session,
    ingest: Ingest,
    cfg: SourcesConfig,
    company: int,
    key: tuple[SourceKind, str],
    jobs: list[RawJob],
    now: datetime,
) -> int:
    """One complete read of the company's current source, in the order run._store uses:
    store each job, count_misses for the feed, then count_old_source_misses."""
    for job in jobs:
        ingest(job, company_id=company, now=now)
    seen = {job.external_id for job in jobs}
    closed = count_misses(session, USER_ID, key[0], key[1], seen, cfg.jobs, now, company_id=company)
    current = {key, *((job.source_kind, job.source_key) for job in jobs)}
    return closed + count_old_source_misses(session, USER_ID, company, current, cfg.jobs, now)


def _day(number: int) -> datetime:
    return NOW + timedelta(days=number)


PAGE_KEY: tuple[SourceKind, str] = ("careers_page", "umbrella.example/umbrella-insights")


def _page_job(external_id: str, title: str, location: str = "Ahmedabad, India") -> RawJob:
    return make_raw(
        source_kind=PAGE_KEY[0],
        source_key=PAGE_KEY[1],
        external_id=external_id,
        title=title,
        company_name="Umbrella Insights",
        location_raw=location,
    )


def _pasted_gh(location: str = "Ahmedabad, India") -> RawJob:
    """The owner pastes a live Greenhouse link (api/jobs._store: no company)."""
    return make_raw(
        source_key="umbgh",
        external_id="5",
        title="Data Scientist",
        company_name="Umbrella Insights",
        location_raw=location,
    )


@pytest.mark.parametrize("order", ["page_first", "paste_first", "paste_after_close"])
def test_b8_a_pasted_feed_link_is_never_closed_by_ordinary_runs(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig, order: str
) -> None:
    """QC3 B8 (variants3 n6 and n16): a pasted live Greenhouse link joined the company's job;
    the company never switched source. Runs that read only the careers page never count it,
    also after the page drops the role."""
    umb = add_company(store_db, "Umbrella Insights", "umbrella-insights")
    both = [_page_job("U-1", "Data Scientist"), _page_job("U-2", "Data Analyst")]
    only_analyst = [_page_job("U-2", "Data Analyst")]
    if order == "paste_first":
        ingest(_pasted_gh())
    _read(store_db, ingest, sources_cfg, umb, PAGE_KEY, both, _day(1))
    if order == "page_first":
        ingest(_pasted_gh(), now=_day(1))
    if order == "paste_after_close":
        for day in (2, 3):
            _read(store_db, ingest, sources_cfg, umb, PAGE_KEY, only_analyst, _day(day))
        assert _source(store_db, "U-1").job.status == "closed"
        assert ingest(_pasted_gh(), now=_day(3)).match.reason == "similar"
    for day in range(4, 9):
        _read(store_db, ingest, sources_cfg, umb, PAGE_KEY, only_analyst, _day(day))
    pasted = _source(store_db, "5")
    assert (pasted.missing_count, pasted.closed_at, pasted.job.status) == (0, None, "open")
    assert pasted.job.id == _source(store_db, "U-1").job_id  # it did join the company's job


def test_b8_a_real_switch_still_closes_the_old_feed_and_the_paste_stays(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    """The company moves from its page to a board that lacks the role: the page source (read
    for the company) closes after 2 complete board reads; a pasted link on the same job does
    not, so the job stays open through it."""
    umb = add_company(store_db, "Umbrella Insights", "umbrella-insights")
    listed = [_page_job("U-1", "Data Scientist"), _page_job("U-3", "Data Engineer")]
    _read(store_db, ingest, sources_cfg, umb, PAGE_KEY, listed, _day(1))
    ingest(_pasted_gh(), now=_day(1))
    board = [make_raw(source_key="umb", external_id="9", title="Data Analyst")]
    closed = [
        _read(store_db, ingest, sources_cfg, umb, ("greenhouse", "umb"), board, _day(day))
        for day in (2, 3)
    ]
    assert closed == [0, 1]  # the Data Engineer page job closes; Data Scientist stays open
    assert _source(store_db, "U-1").closed_at == _day(3)
    assert _source(store_db, "U-3").job.status == "closed"
    assert _source(store_db, "5").job.status == "open"


def test_n4_an_old_source_that_closes_takes_its_city_with_it(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    """QC3 N4: the old page source said "Pune; Bangalore", a pasted Bangalore text joined the
    job. After the switch the page source closes, so the job is in Bangalore only, and a
    pasted Pune posting is a new job."""
    umb = add_company(store_db, "Umbrella Insights", "umbrella-insights")
    page = _page_job("U-1", "Data Scientist", "Pune; Bangalore")
    _read(store_db, ingest, sources_cfg, umb, PAGE_KEY, [page], _day(1))
    paste = make_raw(
        source_kind="manual",
        source_key="manual",
        external_id="m-blr",
        title="Data Scientist",
        company_name="Umbrella Insights",
        location_raw="Bangalore",
    )
    assert ingest(paste, now=_day(1)).outcome == "merged"
    board = [make_raw(source_key="umb", external_id="9", title="Data Analyst")]
    for day in (2, 3):
        _read(store_db, ingest, sources_cfg, umb, ("greenhouse", "umb"), board, _day(day))
    job = _source(store_db, "U-1").job
    assert (job.status, job.cities, _source(store_db, "U-1").closed_at) == (
        "open",
        ["Bangalore"],
        _day(3),
    )
    pune = paste.model_copy(update={"external_id": "m-pune", "location_raw": "Pune, India"})
    assert ingest(pune, now=_day(4)).outcome == "new"


def test_an_old_source_of_a_job_that_is_closed_already_closes_without_a_count(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig
) -> None:
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    ingest(make_raw(source_kind="lever", source_key="acme", external_id="l-1"), company_id=acme)
    source = _source(store_db, "l-1")
    source.job.status = "closed"
    store_db.flush()
    closed = [
        count_old_source_misses(store_db, USER_ID, acme, set(), sources_cfg.jobs, NOW)
        for _ in range(2)
    ]
    assert closed == [0, 0] and _source(store_db, "l-1").closed_at == NOW


@pytest.mark.parametrize("when", ["before_close", "after_close"])
def test_b8_g_a_repasted_live_job_of_the_old_board_is_never_counted(
    store_db: Session, ingest: Ingest, sources_cfg: SourcesConfig, when: str
) -> None:
    """QC4 B8-g (variants4 v1): Acme moves from Greenhouse to Lever; the old board still lists
    one live job and the owner pastes it (no company). The paste drops READ_FOR, so the old
    source is never counted again: open after 5 Lever reads, in both orders. The old board
    job nobody pasted still closes after 2 complete reads."""
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    old: list[RawJob] = [
        make_raw(source_key="acme", external_id="1", title="Data Scientist"),
        make_raw(source_key="acme", external_id="4", title="Data Engineer"),
    ]
    _read(store_db, ingest, sources_cfg, acme, ("greenhouse", "acme"), old, _day(1))
    lever: tuple[SourceKind, str] = ("lever", "acmelv")
    board = [
        make_raw(source_kind="lever", source_key="acmelv", external_id="lv-1", title="Data Analyst")
    ]
    closed = [_read(store_db, ingest, sources_cfg, acme, lever, board, _day(2))]
    if when == "after_close":
        closed.append(_read(store_db, ingest, sources_cfg, acme, lever, board, _day(3)))
        assert closed == [0, 2]
    assert ingest(old[0], now=_day(3)).outcome == (
        "reopened" if when == "after_close" else "unchanged"
    )
    closed += [
        _read(store_db, ingest, sources_cfg, acme, lever, board, _day(d)) for d in range(4, 9)
    ]
    pasted = _source(store_db, "1")
    assert (pasted.missing_count, pasted.closed_at, pasted.job.status) == (0, None, "open")
    assert READ_FOR not in pasted.meta
    assert _source(store_db, "4").job.status == "closed"
    assert sum(closed) == (2 if when == "after_close" else 1)
