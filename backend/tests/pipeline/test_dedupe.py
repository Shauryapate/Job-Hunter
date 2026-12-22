"""Duplicate rules (jobhunter.pipeline.dedupe, ADR-013): unit cases and the labelled evaluation set.

The evaluation reads dedupe_cases.yaml, stores job a of each pair, asks find_match about job b,
and prints the wrong merges (target 0) and the share of true duplicates found (target 90 %).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.db.models import Job, JobSource, User
from jobhunter.pipeline.config import DedupeConfig, LocationsConfig, RolesConfig, SourcesConfig
from jobhunter.pipeline.dedupe import Match, find_match
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.normalise import normalise_job
from jobhunter.sources.base import RawJob
from tests.pipeline.conftest import NOW, USER_ID, Ingest, add_company, make_raw

CASES_FILE = Path(__file__).with_name("dedupe_cases.yaml")
MIN_CASES = 40
MIN_FOUND = 0.90

_URL_PATTERNS = {
    "greenhouse": "https://boards.greenhouse.io/{key}/jobs/{id}",
    "lever": "https://jobs.lever.co/{key}/{id}",
    "ashby": "https://jobs.ashbyhq.com/{key}/{id}",
    "careers_page": "https://{key}/jobs/{id}",
    "manual": "https://manual.example/{id}",
}


def _load_cases() -> list[dict[str, Any]]:
    data = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = data["cases"]
    return cases


CASES = _load_cases()


# ---------------------------------------------------------------- evaluation set


def _raw(spec: dict[str, Any]) -> RawJob:
    kind = spec.get("kind", "greenhouse")
    key = spec.get("key", "acmeanalytics")
    external_id = str(spec["id"])
    posted = spec.get("posted_days_ago")
    return make_raw(
        source_kind=kind,
        source_key=key,
        external_id=external_id,
        title=spec.get("title", "Data Scientist"),
        company_name=spec.get("company", "Acme Analytics"),
        location_raw=spec.get("location", "Pune, India"),
        workplace_hint=spec.get("workplace", "unknown"),
        url=spec.get("url") or _URL_PATTERNS[kind].format(key=key, id=external_id),
        apply_url=spec.get("apply_url"),
        posted_at=None if posted is None else NOW - timedelta(days=posted),
        description_text=f"Made-up posting {external_id}.",
    )


class _Companies:
    """Watchlist companies of one case, made on first use by their ref."""

    def __init__(self, session: Session, user_id: int) -> None:
        self._session = session
        self._user_id = user_id
        self._ids: dict[str, int] = {}

    def id_for(self, spec: dict[str, Any]) -> int | None:
        ref = spec.get("company_ref", "acme")
        if ref is None:
            return None
        if ref not in self._ids:
            self._ids[ref] = add_company(self._session, f"Company {ref}", ref, self._user_id)
        return self._ids[ref]


def _set_state(session: Session, job_id: int, spec: dict[str, Any]) -> None:
    job = session.get(Job, job_id)
    assert job is not None
    if "closed_days_ago" in spec:
        closed_at = NOW - timedelta(days=spec["closed_days_ago"])
        job.status, job.closed_at = "closed", closed_at
        for source in job.sources:
            source.closed_at = closed_at
    for source in job.sources:
        source.missing_count = spec.get("missing_count", 0)
    session.flush()


def _run_case(case: dict[str, Any], index: int, session: Session, ingest: Ingest) -> Match:
    user_id = 100 + index  # every case has its own user, so cases never see each other
    session.add(User(id=user_id, display_name="Asha Mehta"))
    session.flush()
    companies = _Companies(session, user_id)
    a, b = case["a"], case["b"]
    stored = ingest(_raw(a), company_id=companies.id_for(a), user_id=user_id)
    a_id = session.scalar(select(JobSource.job_id).where(JobSource.user_id == user_id))
    assert stored.outcome == "new" and a_id is not None
    _set_state(session, a_id, a)
    match = ingest(_raw(b), company_id=companies.id_for(b), user_id=user_id).match
    return match if match.job_id == a_id else Match(job_id=None, reason="new")


def test_the_evaluation_set_is_big_enough() -> None:
    labels = [case["label"] for case in CASES]
    assert len(CASES) >= MIN_CASES
    assert set(labels) == {"same", "different"}
    assert labels.count("same") >= 15 and labels.count("different") >= 15
    names = [case["name"] for case in CASES]
    assert len(names) == len(set(names))


def test_evaluation_set(
    store_db: Session, ingest: Ingest, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong: list[str] = []
    missed: list[str] = []
    true_same = found = 0
    reasons: dict[str, int] = {}
    for index, case in enumerate(CASES):
        match = _run_case(case, index, store_db, ingest)
        merged = match.job_id is not None
        if case["label"] == "same":
            true_same += 1
            if merged:
                found += 1
                reasons[match.reason] = reasons.get(match.reason, 0) + 1
            else:
                missed.append(case["name"])
        elif merged:
            wrong.append(case["name"])
    share = found / true_same
    with capsys.disabled():
        print(
            f"\ndedupe evaluation: {len(CASES)} pairs, wrong merges {len(wrong)}, "
            f"true duplicates found {found}/{true_same} = {share:.1%}, by rule {reasons}"
        )
        print(f"missed: {missed}")
    assert wrong == []
    assert share >= MIN_FOUND


# ---------------------------------------------------------------- unit cases


def _norm(job: RawJob, roles: RolesConfig, locations: LocationsConfig) -> Any:
    return normalise_job(job, role_family(job.title, roles), locations)


def test_same_source_id_wins_over_everything(
    store_db: Session,
    ingest: Ingest,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    first = ingest(make_raw())
    assert first.match == Match(job_id=None, reason="new")
    # The same feed id with a new title, city and link is still the same posting.
    changed = make_raw(
        title="Senior Data Analyst", location_raw="Mumbai", url="https://x.example/1"
    )
    match = find_match(
        store_db, USER_ID, changed, _norm(changed, roles_cfg, locations_cfg), sources_cfg.dedupe
    )
    assert match.reason == "same_source_id"
    assert match.job_id is not None


def test_another_user_never_matches(
    store_db: Session,
    ingest: Ingest,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    ingest(make_raw())
    store_db.add(User(id=2, display_name="Ravi Kumar"))
    store_db.flush()
    job = make_raw()
    match = find_match(store_db, 2, job, _norm(job, roles_cfg, locations_cfg), sources_cfg.dedupe)
    assert match == Match(job_id=None, reason="new")


def test_now_defaults_to_the_current_time(
    store_db: Session,
    ingest: Ingest,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    stored = ingest(make_raw(external_id="1"))
    job_id = store_db.scalar(select(Job.id))
    assert stored.outcome == "new" and job_id is not None
    job = store_db.get(Job, job_id)
    assert job is not None
    job.status, job.closed_at = "closed", datetime.now(NOW.tzinfo) - timedelta(days=1)
    for source in job.sources:
        source.closed_at = job.closed_at
    store_db.flush()
    other = make_raw(external_id="2")
    norm = _norm(other, roles_cfg, locations_cfg)
    assert find_match(store_db, USER_ID, other, norm, sources_cfg.dedupe).reason == "similar"


def _insert_job(session: Session, title: str, norm_title: str) -> int:
    """A stored open job of Acme Analytics in Pune with no source rows."""
    job = Job(
        user_id=USER_ID,
        title=title,
        company_name="Acme Analytics",
        norm_title=norm_title,
        norm_company="acme analytics",
        location_raw="Pune",
        cities=["Pune"],
        country="IN",
        workplace="onsite",
        url=f"https://acmeanalytics.example/jobs/{norm_title.replace(' ', '-')}",
        canonical_url=f"https://acmeanalytics.example/jobs/{norm_title.replace(' ', '-')}",
        description_text="",
        content_hash="0" * 64,
        first_seen_at=NOW,
        last_seen_at=NOW,
        status="open",
        primary_source_kind="greenhouse",
    )
    session.add(job)
    session.flush()
    return job.id


def test_best_score_wins_and_a_tie_goes_to_the_lowest_id(
    store_db: Session, roles_cfg: RolesConfig, locations_cfg: LocationsConfig
) -> None:
    cfg = DedupeConfig(title_similarity=85, posted_window_days=45)
    first = _insert_job(store_db, "ML Engineer", "ml engineer")
    _insert_job(store_db, "ML Engineer", "ml engineer")  # an exact twin, higher id
    plural = _insert_job(store_db, "ML Engineers", "ml engineers")
    for title, expected in (("ML Engineers", plural), ("ML Engineer", first)):
        job = make_raw(source_key="k9", external_id="9", title=title)
        match = find_match(store_db, USER_ID, job, _norm(job, roles_cfg, locations_cfg), cfg)
        assert match == Match(job_id=expected, reason="similar")


def test_posted_dates_outside_the_window_never_merge(
    ingest: Ingest,
) -> None:
    ingest(make_raw(external_id="1", posted_at=NOW - timedelta(days=60)))
    second = ingest(
        make_raw(source_key="other-board", external_id="2", posted_at=NOW - timedelta(days=1))
    )
    assert second.match.reason == "new"
    third = ingest(make_raw(source_key="third-board", external_id="3"))  # no posted date
    assert third.match.reason == "similar"


def test_watchlist_company_id_is_compared_when_both_have_one(
    store_db: Session, ingest: Ingest
) -> None:
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    other = add_company(store_db, "Acme Analytics", "acme-analytics-2")
    ingest(make_raw(external_id="1"), company_id=acme)
    assert (
        ingest(make_raw(source_key="b2", external_id="2"), company_id=other).match.reason == "new"
    )
    # A job without a company id falls back to the normalised name.
    manual = make_raw(
        source_kind="manual",
        source_key="manual",
        external_id="m1",
        company_name="Acme Analytics Ltd",
    )
    assert ingest(manual).match.reason == "similar"


def test_a_job_without_company_id_matches_a_watchlist_job_by_name(
    store_db: Session, ingest: Ingest
) -> None:
    ingest(make_raw(external_id="1"))  # stored without a company id
    acme = add_company(store_db, "Acme Analytics", "acme-analytics")
    second = ingest(make_raw(source_key="b2", external_id="2"), company_id=acme)
    assert second.match.reason == "similar"


def test_same_url_needs_similar_titles(ingest: Ingest) -> None:
    shared = "https://acmeanalytics.example/careers"
    ingest(make_raw(external_id="1", url=shared))
    other = make_raw(
        source_kind="manual",
        source_key="manual",
        external_id="m1",
        title="Data Engineer",
        url=shared,
    )
    assert ingest(other).match.reason == "new"
    same = make_raw(
        source_kind="manual",
        source_key="manual",
        external_id="m2",
        title="Data Scientist",
        url=shared,
    )
    assert ingest(same).match.reason == "same_url"


def test_apply_url_matches_a_stored_posting_url(ingest: Ingest) -> None:
    ingest(make_raw(external_id="1", url="https://acmeanalytics.example/jobs/1"))
    job = make_raw(
        source_kind="careers_page",
        source_key="careers.acmeanalytics.example",
        external_id="c1",
        title="Data Scientist",
        location_raw="Pune",
        url="https://careers.acmeanalytics.example/data-scientist",
        apply_url="https://acmeanalytics.example/jobs/1/",
    )
    assert ingest(job).match.reason == "same_url"


# ---------------------------------------------------------------- QC1 B4 to B7


def _careers(**fields: Any) -> RawJob:
    """A careers-page job of Acme Analytics (another source kind than the default feed)."""
    data: dict[str, Any] = {
        "source_kind": "careers_page",
        "source_key": "careers.acmeanalytics.example",
        "external_id": "c1",
    }
    data.update(fields)
    return make_raw(**data)


def _manual(**fields: Any) -> RawJob:
    data: dict[str, Any] = {"source_kind": "manual", "source_key": "manual", "external_id": "m1"}
    data.update(fields)
    return make_raw(**data)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Data Scientist L4", "Data Scientist L5"),
        ("Data Scientist IC3", "Data Scientist IC4"),
        ("Data Scientist E5", "Data Scientist E6"),
        ("Data Scientist Grade B", "Data Scientist Grade C"),
        ("L2 Support Engineer", "L3 Support Engineer"),
    ],
)
def test_level_codes_never_merge(ingest: Ingest, first: str, second: str) -> None:
    ingest(make_raw(title=first))
    assert ingest(_careers(title=second)).match.reason == "new"


def test_the_same_level_code_still_merges(ingest: Ingest) -> None:
    ingest(make_raw(title="Data Scientist L4"))
    assert ingest(_careers(title="Data Scientist (L4)")).match.reason == "similar"


def test_a_city_only_in_the_title_never_merges_with_another_city(ingest: Ingest) -> None:
    ingest(make_raw(title="Data Scientist", location_raw="Pune"))
    pasted = _manual(title="Data Scientist - Bangalore", location_raw="", url="https://a.example/1")
    assert ingest(pasted).match.reason == "new"
    link_job = _careers(title="Data Scientist (Hyderabad)", location_raw="")
    assert ingest(link_job).match.reason == "new"


def test_a_city_only_in_the_title_merges_with_the_same_city(ingest: Ingest) -> None:
    ingest(make_raw(title="Data Scientist", location_raw="Pune"))
    pasted = _manual(title="Data Scientist - Pune", location_raw="", url="https://a.example/1")
    assert ingest(pasted).match.reason == "similar"


@pytest.mark.parametrize("city", ["Pune", "Bangalore"])
def test_a_shared_link_never_merges_a_general_and_a_specific_title(
    ingest: Ingest, city: str
) -> None:
    shared = "https://acmeanalytics.example/careers"
    ingest(_careers(title="Data Engineer", location_raw="Pune", url=shared))
    specific = _manual(title="Data Engineer, Streaming Platform", location_raw=city, url=shared)
    assert ingest(specific).match.reason == "new"
    ingest(_careers(external_id="c2", title="Data Scientist, Computer Vision", url=shared))
    general = _manual(external_id="m2", title="Data Scientist", url=shared)
    assert ingest(general).match.reason == "new"


def test_a_shared_apply_link_never_merges_a_specific_title_from_a_feed(ingest: Ingest) -> None:
    page = "https://acmeanalytics.example/careers"
    ingest(_careers(title="Data Engineer", location_raw="Pune", url=page))
    lever = make_raw(
        source_kind="lever",
        source_key="acme",
        external_id="0a1b",
        title="Data Engineer, Streaming Platform",
        location_raw="Pune",
        apply_url=page,
    )
    assert ingest(lever).match.reason == "new"


def test_a_shared_link_needs_places_that_can_match(ingest: Ingest) -> None:
    ingest(make_raw(external_id="1", url="https://acmeanalytics.example/jobs/1"))
    job = _careers(
        title="Data Scientist",
        location_raw="Mumbai",
        url="https://careers.acmeanalytics.example/data-scientist",
        apply_url="https://acmeanalytics.example/jobs/1/",
    )
    assert ingest(job).match.reason == "new"


@pytest.mark.parametrize(
    "page_title",
    [
        "Job Application for Data Scientist at Acme Analytics",
        "Data Scientist | Careers at Acme Analytics",
        "Acme Analytics - Data Scientist",
        "Apply for Data Scientist",
    ],
)
def test_a_shared_link_still_matches_a_page_title(ingest: Ingest, page_title: str) -> None:
    ingest(make_raw(url="https://acmeanalytics.example/jobs/1"))
    pasted = _manual(title=page_title, url="https://acmeanalytics.example/jobs/1")
    assert ingest(pasted).match.reason == "same_url"


def test_a_shared_link_keeps_company_words_inside_the_title(ingest: Ingest) -> None:
    shared = "https://acmeanalytics.example/careers"
    ingest(_careers(title="Data Engineer", url=shared))
    other = _manual(title="Data Analytics Engineer", url=shared)
    assert ingest(other).match.reason == "new"


def test_the_same_source_id_of_another_company_is_never_a_match(
    store_db: Session,
    ingest: Ingest,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    orchid = add_company(store_db, "Orchid Data", "orchid")
    banyan = add_company(store_db, "Banyan AI", "banyan")
    host = {"source_key": "jobs.sharedhost.example", "external_id": "1"}
    ingest(_careers(**host, company_name="Orchid Data"), company_id=orchid)
    other = _careers(**host, title="Data Engineer", company_name="Banyan AI")
    norm = _norm(other, roles_cfg, locations_cfg)
    for company_id in (banyan, None):  # by company id, and by name without one
        match = find_match(
            store_db, USER_ID, other, norm, sources_cfg.dedupe, company_id=company_id
        )
        assert match == Match(job_id=None, reason="new")


def test_the_same_source_id_of_the_same_company_survives_a_new_name(
    store_db: Session,
    ingest: Ingest,
    sources_cfg: SourcesConfig,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    orchid = add_company(store_db, "Orchid Data", "orchid")
    ingest(_careers(company_name="Orchid Data"), company_id=orchid)
    renamed = _careers(company_name="Orchid Data Systems India")
    norm = _norm(renamed, roles_cfg, locations_cfg)
    match = find_match(store_db, USER_ID, renamed, norm, sources_cfg.dedupe, company_id=orchid)
    assert match.reason == "same_source_id"


def test_a_second_paste_of_one_link_is_the_same_manual_source(ingest: Ingest) -> None:
    ingest(_manual(company_name="Acme Analytcs"))  # the owner fixes a typo in the company
    assert ingest(_manual(company_name="Acme Analytics")).match.reason == "same_source_id"


# ---------------------------------------------------------------- QC2 B4 and B5 (round 3)

_LEVEL_PAIRS = [
    ("Data Scientist (B Grade)", "Data Scientist (C Grade)"),
    ("Data Scientist Grade 10A", "Data Scientist Grade 10B"),
    ("Data Scientist L4A", "Data Scientist L4B"),
    ("Software Engineer SWE2 Data", "Software Engineer SWE3 Data"),
    ("Data Engineer MTS2", "Data Engineer MTS3"),
    ("Data Engineer T4", "Data Engineer T5"),
    ("Data Scientist", "Data Scientist 2"),
    ("Analyst I", "Analyst II"),
    ("Engineer 3", "Engineer III-A"),
    ("Data Scientist - 10A", "Data Scientist - 10B"),
    ("Senior Data Platform Engineer Level Two", "Senior Data Platform Engineer Level Three"),
    ("Data Scientist 12345", "Data Scientist 12346"),
]


@pytest.mark.parametrize(("first", "second"), _LEVEL_PAIRS)
@pytest.mark.parametrize("shared_link", [False, True])
def test_different_level_marks_never_merge_by_either_rule(
    ingest: Ingest, first: str, second: str, shared_link: bool
) -> None:
    url = "https://acmeanalytics.example/jobs/77"
    ingest(make_raw(title=first, url=url) if shared_link else make_raw(title=first))
    later = _manual(title=second, url=url) if shared_link else _careers(title=second)
    assert ingest(later).match.reason == "new"
    assert ingest(_careers(external_id="c2", title=first)).match.reason == "similar"  # control


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Data Scientist L.4", "Data Scientist L4"),
        ("Data Scientist L/4", "Data Scientist (L 4)"),
        ("Data Scientist L–4", "Data Scientist L-04"),
        ("Data Platform SDE II", "Data Platform SDE2"),
        ("Data Scientist (B Grade)", "Data Scientist, Grade B"),
        ("Data Engineer Level III", "Data Engineer (Level 3)"),
        ("Sr. Data Scientist II", "Senior Data Scientist 2"),
    ],
)
def test_one_level_in_two_spellings_still_merges(ingest: Ingest, first: str, second: str) -> None:
    ingest(make_raw(title=first))
    assert ingest(_careers(title=second)).match.reason == "similar"


_LONG = "Principal Data Platform Engineer"


@pytest.mark.parametrize(
    "title",
    [
        f"Pune | {_LONG}",
        f"Pune - {_LONG}",
        f"Pune: {_LONG}",
        f"(Pune) {_LONG}",
        f"{_LONG} @ Pune",
        f"{_LONG} Pune",
        f"{_LONG} in Pune",
        f"{_LONG} - Pune - JR12345",
        f"{_LONG} - Pune | REQ-20391",
        f"{_LONG} - Pune (R-12345)",
        f"{_LONG} (Pune) (12345)",
        f"{_LONG} (Pune) [REQ-20391]",
    ],
)
@pytest.mark.parametrize("shared_link", [False, True])
def test_a_city_anywhere_in_the_title_never_merges_with_another_city(
    store_db: Session, ingest: Ingest, title: str, shared_link: bool
) -> None:
    """The page posting names Pune only in its title: it joins the Pune job, never the
    Bangalore job, also when it shares the Bangalore job's link."""
    url = "https://acmeanalytics.example/jobs/88"
    bangalore = make_raw(title=_LONG, location_raw="Bangalore, Karnataka, India", url=url)
    ingest(bangalore)
    ingest(make_raw(source_key="pune-board", title=_LONG, location_raw="Pune"))
    pune_job = store_db.scalar(select(JobSource.job_id).where(JobSource.source_key == "pune-board"))
    page = _careers(title=title, location_raw="", url=url if shared_link else "https://a.example/1")
    assert ingest(page).match == Match(job_id=pune_job, reason="similar")


def test_a_job_with_a_title_city_never_meets_a_job_abroad(ingest: Ingest) -> None:
    """B5-a keeps the country of a title-city job "unknown"; its city still puts it in India
    for the place check, in both directions."""
    ingest(_careers(title="Data Scientist - Pune", location_raw=""))
    london = _manual(title="Data Scientist", location_raw="London, UK", url="https://a.example/1")
    assert ingest(london).match.reason == "new"
    pasted = _manual(
        external_id="m2", title="Data Engineer - Pune", location_raw="", url="https://a.example/2"
    )
    ingest(_careers(external_id="c2", title="Data Engineer", location_raw="Remote - US"))
    assert ingest(pasted).match.reason == "new"
