"""GET /api/jobs, GET /api/jobs/{id} and POST /api/jobs/manual (ARCHITECTURE 12.5).

No network: links are read through a FakeGetter, or through the real polite client on an
httpx.MockTransport. Every company, person and posting here is made up.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from jobhunter.api.jobs import get_client_factory, link_message, shown_apply_url, shown_url
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, JobSource, TrackerEntry, User
from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.http import PoliteClient
from tests.pipeline.test_run import ACME, SECRET_TEXT, FakeGetter, gh_job, write_config_dir
from tests.sources.conftest import FakeClock, public_resolve
from tests.sources.test_base import BAD_LINKS, BRACKET_LINKS, ODD_HOST_LINKS, PORT_AND_HOST_LINKS

T0 = datetime(2026, 12, 10, 4, 0, tzinfo=UTC)
LONG_TEXT = f"{SECRET_TEXT}. " * 20
DENIED = "This site cannot be read by the app. Paste the job text instead."
BAD_URL = "This link is not a valid web address."
# The bad links that url_host refuses too, so link mode refuses them before any request.
LINK_MODE_BAD_LINKS = [*BRACKET_LINKS, *PORT_AND_HOST_LINKS, *ODD_HOST_LINKS]
TEXT_NEEDED = "A title, a company and at least 200 characters of job text are needed."


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", [ACME])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def getter(app: FastAPI) -> Iterator[FakeGetter]:
    fake = FakeGetter()
    app.dependency_overrides[get_client_factory] = lambda: lambda _cfg: fake
    yield fake


def add_job(db: Session, **fields: Any) -> Job:
    """A stored job with one source; any column can be given."""
    seen = fields.pop("seen", T0)
    kind = fields.pop("kind", "greenhouse")
    data: dict[str, Any] = {
        "user_id": 1,
        "title": "Data Scientist",
        "company_name": "Acme Analytics",
        "norm_title": "data scientist",
        "norm_company": "acme analytics",
        "role_family": "data_scientist",
        "location_raw": "Pune, India",
        "cities": ["Pune"],
        "country": "IN",
        "workplace": "onsite",
        "location_tier": 1,
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "canonical_url": "https://boards.greenhouse.io/acme/jobs/1",
        "description_text": f"{SECRET_TEXT} detail.",
        "content_hash": "0" * 64,
        "first_seen_at": seen,
        "last_seen_at": seen,
        "status": "open",
        "primary_source_kind": kind,
    }
    data.update(fields)
    job = Job(**data)
    db.add(job)
    db.flush()
    db.add(
        JobSource(
            user_id=data["user_id"],
            job_id=job.id,
            source_kind=kind,
            source_key="acme",
            external_id=str(job.id),
            url=data["url"],
            canonical_url=data["canonical_url"],
            first_seen_at=seen,
            last_seen_at=seen,
        )
    )
    db.commit()
    return job


def ids(response: httpx.Response) -> list[int]:
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


# ---------------------------------------------------------------- list


def test_an_empty_list(client: TestClient) -> None:
    assert client.get("/api/jobs").json() == {"items": [], "total": 0, "page": 1, "page_size": 25}


def test_the_job_shape_and_times(client: TestClient, db: Session) -> None:
    job = add_job(db, posted_at=T0 - timedelta(days=2))
    (item,) = client.get("/api/jobs").json()["items"]
    assert set(item) == {
        "id",
        "title",
        "company_name",
        "company_id",
        "role_family",
        "location_raw",
        "cities",
        "country",
        "workplace",
        "location_tier",
        "url",
        "apply_url",
        "posted_at",
        "first_seen_at",
        "last_seen_at",
        "status",
        "closed_at",
        "source_kinds",
        "decision",
        "tracker_status",
        "decided_at",
    }
    assert item["decision"] is None and item["tracker_status"] is None
    assert item["decided_at"] is None
    assert item["id"] == job.id and item["source_kinds"] == ["greenhouse"]
    assert item["first_seen_at"].endswith("Z") and item["posted_at"].endswith("Z")
    assert item["closed_at"] is None and item["location_tier"] == 1
    assert "description_text" not in item


def test_newest_first_and_paging(client: TestClient, db: Session) -> None:
    made = [add_job(db, seen=T0 + timedelta(hours=n)).id for n in range(5)]
    newest = list(reversed(made))
    assert ids(client.get("/api/jobs")) == newest
    page = client.get("/api/jobs", params={"page": 2, "page_size": 2}).json()
    assert [item["id"] for item in page["items"]] == newest[2:4]
    assert (page["total"], page["page"], page["page_size"]) == (5, 2, 2)
    assert ids(client.get("/api/jobs", params={"page": 9, "page_size": 2})) == []


@pytest.mark.parametrize(
    "params",
    [{"page": 0}, {"page_size": 0}, {"page_size": 101}, {"status": "gone"}, {"workplace": "moon"}],
)
def test_bad_query_values_give_422(client: TestClient, params: dict[str, Any]) -> None:
    answer = client.get("/api/jobs", params=params)
    assert answer.status_code == 422
    assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])


def test_status_filter(client: TestClient, db: Session) -> None:
    open_job = add_job(db).id
    closed = add_job(db, status="closed", closed_at=T0, seen=T0 - timedelta(days=1)).id
    assert ids(client.get("/api/jobs")) == [open_job]
    assert ids(client.get("/api/jobs", params={"status": "closed"})) == [closed]
    assert ids(client.get("/api/jobs", params={"status": "all"})) == [open_job, closed]


def test_search_in_title_and_company_any_case(client: TestClient, db: Session) -> None:
    first = add_job(db, title="Senior Data Analyst").id
    second = add_job(db, company_name="Globex Labs", title="ML Engineer").id
    add_job(db, title="100% Remote Data Engineer", company_name="Initech")
    assert ids(client.get("/api/jobs", params={"q": "data ANALYST"})) == [first]
    assert ids(client.get("/api/jobs", params={"q": " globex "})) == [second]
    assert len(ids(client.get("/api/jobs", params={"q": "100%"}))) == 1
    assert ids(client.get("/api/jobs", params={"q": "%"})) != []
    assert ids(client.get("/api/jobs", params={"q": "_"})) == []  # LIKE wildcards are escaped


def test_city_workplace_family_source_and_company_filters(client: TestClient, db: Session) -> None:
    company = Company(user_id=1, name="Acme Analytics", slug="acme-analytics")
    db.add(company)
    db.commit()
    pune = add_job(db, cities=["Pune", "Mumbai"], company_id=company.id).id
    gift = add_job(db, cities=["GIFT City"], workplace="hybrid", role_family="ml_engineer").id
    manual = add_job(db, cities=[], workplace="remote", kind="manual", role_family=None).id
    assert ids(client.get("/api/jobs", params={"city": "pune"})) == [pune]
    assert ids(client.get("/api/jobs", params={"city": "Pun"})) == []  # whole names only
    assert ids(client.get("/api/jobs", params={"city": "GIFT City"})) == [gift]
    assert ids(client.get("/api/jobs", params={"workplace": "remote"})) == [manual]
    assert ids(client.get("/api/jobs", params={"family": "ml_engineer"})) == [gift]
    assert ids(client.get("/api/jobs", params={"source": "manual"})) == [manual]
    assert ids(client.get("/api/jobs", params={"company_id": company.id})) == [pune]


def test_other_users_jobs_are_never_listed_or_shown(client: TestClient, db: Session) -> None:
    db.add(User(id=2, display_name="Ravi Kumar"))
    db.commit()
    theirs = add_job(db, user_id=2).id
    assert ids(client.get("/api/jobs", params={"status": "all"})) == []
    assert client.get(f"/api/jobs/{theirs}").status_code == 404


# ---------------------------------------------------------------- one job


def test_one_job_with_text_and_sources(client: TestClient, db: Session) -> None:
    job = add_job(db)
    detail = client.get(f"/api/jobs/{job.id}").json()
    assert detail["description_text"] == f"{SECRET_TEXT} detail."
    (source,) = detail["sources"]
    assert set(source) == {
        "kind",
        "source_key",
        "url",
        "first_seen_at",
        "last_seen_at",
        "closed_at",
    }
    assert source["kind"] == "greenhouse" and source["last_seen_at"].endswith("Z")


def test_an_unknown_job_is_404(client: TestClient) -> None:
    assert client.get("/api/jobs/12345").json() == {"detail": "Job not found."}


def test_the_placeholder_of_pasted_text_is_never_shown_as_a_link() -> None:
    assert shown_url("https://jobhunter.invalid/manual/abc") == ""
    assert shown_url("https://acme.example/jobs/1") == "https://acme.example/jobs/1"


@pytest.mark.parametrize("url", BAD_LINKS)
def test_an_unreadable_stored_link_is_shown_as_empty(url: str) -> None:
    assert shown_url(url) == ""
    assert shown_apply_url(url) is None


def test_a_good_apply_link_is_shown_as_it_is() -> None:
    assert (
        shown_apply_url("https://acme.example/jobs/1/apply") == "https://acme.example/jobs/1/apply"
    )
    assert shown_apply_url(None) is None


@pytest.mark.parametrize("url", BAD_LINKS)
def test_one_bad_stored_link_never_breaks_the_list_or_the_detail(
    client: TestClient, db: Session, url: str
) -> None:
    """A row stored before RawJob refused such links: the pages answer and show an empty link."""
    good = add_job(db, seen=T0)
    bad = add_job(db, seen=T0 + timedelta(hours=1), url=url, canonical_url=url, apply_url=url)
    listed = client.get("/api/jobs")
    assert ids(listed) == [bad.id, good.id]
    first = listed.json()["items"][0]
    assert first["url"] == "" and first["apply_url"] is None
    assert listed.json()["items"][1]["url"] == "https://boards.greenhouse.io/acme/jobs/1"
    detail = client.get(f"/api/jobs/{bad.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["url"] == "" and detail.json()["apply_url"] is None
    assert [source["url"] for source in detail.json()["sources"]] == [""]


# ---------------------------------------------------------------- manual add: text


def manual_text(**fields: Any) -> dict[str, Any]:
    body = {"title": "Data Analyst", "company": "Acme Analytics", "text": LONG_TEXT}
    body.update(fields)
    return body


def test_pasted_text_is_stored_as_a_manual_job(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    answer = client.post("/api/jobs/manual", json=manual_text(location="Pune"))
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["merged"] is False and body["source_kinds"] == ["manual"]
    assert body["url"] == "" and body["sources"][0]["url"] == ""
    assert body["cities"] == ["Pune"] and body["role_family"] == "data_analyst"
    again = client.post("/api/jobs/manual", json=manual_text(location="Pune"))
    assert again.status_code == 201 and again.json()["merged"] is True
    assert again.json()["id"] == body["id"]
    assert db.scalar(select(func.count(Job.id))) == 1


def test_a_manual_job_outside_the_families_is_still_kept(
    client: TestClient, config_dir: Path
) -> None:
    answer = client.post("/api/jobs/manual", json=manual_text(title="Office Manager"))
    assert answer.status_code == 201 and answer.json()["role_family"] is None


def test_pasted_text_with_a_link_merges_with_the_same_posting(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    stored = add_job(
        db,
        title="Data Analyst",
        norm_title="data analyst",
        role_family="data_analyst",
        url="https://acme.example/careers/data-analyst",
        canonical_url="https://acme.example/careers/data-analyst",
    )
    link = "https://acme.example/careers/data-analyst?utm_source=newsletter"
    answer = client.post("/api/jobs/manual", json=manual_text(url=link))
    assert answer.status_code == 201
    assert answer.json()["merged"] is True and answer.json()["id"] == stored.id
    assert sorted(answer.json()["source_kinds"]) == ["greenhouse", "manual"]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"text": "too short"}, TEXT_NEEDED),
        ({"title": "   "}, TEXT_NEEDED),
        ({"company": ""}, TEXT_NEEDED),
        ({"url": "ftp://acme.example/job"}, "This link is not a valid web address."),
    ],
)
def test_pasted_text_problems_give_plain_422(
    client: TestClient, config_dir: Path, fields: dict[str, Any], message: str
) -> None:
    answer = client.post("/api/jobs/manual", json=manual_text(**fields))
    assert answer.status_code == 422 and answer.json() == {"detail": message}


@pytest.mark.parametrize("url", BAD_LINKS)
def test_pasted_text_with_an_unreadable_link_gives_422_and_stores_nothing(
    client: TestClient, config_dir: Path, db: Session, url: str
) -> None:
    answer = client.post("/api/jobs/manual", json=manual_text(url=url))
    assert answer.status_code == 422 and answer.json() == {"detail": BAD_URL}
    assert db.scalar(select(func.count(Job.id))) == 0
    assert db.scalar(select(func.count(JobSource.id))) == 0
    assert client.get("/api/jobs").status_code == 200


@pytest.mark.parametrize("url", LINK_MODE_BAD_LINKS)
def test_an_unreadable_link_gives_422_makes_no_request_and_stores_nothing(
    client: TestClient, config_dir: Path, db: Session, getter: FakeGetter, url: str
) -> None:
    answer = client.post("/api/jobs/manual", json={"url": url})
    assert answer.status_code == 422 and answer.json() == {"detail": BAD_URL}
    assert getter.calls == []
    assert db.scalar(select(func.count(Job.id))) == 0


def test_a_body_of_neither_shape_gives_422(client: TestClient, config_dir: Path) -> None:
    for body in ({}, {"url": "https://a.example/", "title": "x"}, {"title": "x"}):
        answer = client.post("/api/jobs/manual", json=body)
        assert answer.status_code == 422
        assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])


# ---------------------------------------------------------------- manual add: link


def test_a_greenhouse_link_is_read_through_its_adapter(
    client: TestClient, config_dir: Path, getter: FakeGetter
) -> None:
    job = gh_job(4001, "Data Analyst", "Bengaluru, India", token="acmeanalytics")
    getter.json(
        "https://boards-api.greenhouse.io/v1/boards/acmeanalytics/jobs/4001?content=true",
        dict(job, company_name="Acme Analytics"),
    )
    answer = client.post(
        "/api/jobs/manual", json={"url": "https://boards.greenhouse.io/acmeanalytics/jobs/4001"}
    )
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["title"] == "Data Analyst" and body["company_name"] == "Acme Analytics"
    # sources/manual.py returns adapter links with the adapter's kind (see the report)
    assert body["source_kinds"] == ["greenhouse"]
    assert body["url"] == "https://boards.greenhouse.io/acmeanalytics/jobs/4001"
    assert len(getter.calls) == 1


def test_another_page_is_read_by_its_title_and_text(
    client: TestClient, config_dir: Path, getter: FakeGetter
) -> None:
    url = "https://careers.acme.example/jobs/data-analyst"
    getter.html(
        url,
        "<html><head><title>Data Analyst - Acme</title></head>"
        f"<body><main><p>{LONG_TEXT}</p></main></body></html>",
    )
    answer = client.post("/api/jobs/manual", json={"url": url})
    assert answer.status_code == 201, answer.text
    assert answer.json()["title"] == "Data Analyst - Acme"
    assert SECRET_TEXT in answer.json()["description_text"]


def json_ld_job_page(posting_url: str, *, title: bool) -> str:
    """A made-up job page whose one JSON-LD posting has the given url."""
    posting = json.dumps({"@type": "JobPosting", "title": "Data Engineer", "url": posting_url})
    head = "<title>Data Engineer - Acme</title>" if title else ""
    return (
        f'<html><head>{head}<script type="application/ld+json">{posting}</script></head>'
        f"<body><main><p>{LONG_TEXT}</p></main></body></html>"
    )


@pytest.mark.parametrize("bad", BAD_LINKS)
def test_a_page_whose_json_ld_url_cannot_be_read_is_stored_by_its_title(
    client: TestClient, config_dir: Path, db: Session, getter: FakeGetter, bad: str
) -> None:
    """B3: never 500. The JSON-LD posting is refused; the page title and the pasted link are
    used, as for any page without usable JSON-LD (ARCHITECTURE 12.2, manual add)."""
    url = "https://careers.acme.example/jobs/data-engineer"
    getter.html(url, json_ld_job_page(bad, title=True))
    answer = client.post("/api/jobs/manual", json={"url": url})
    assert answer.status_code == 201, answer.text
    assert answer.json()["url"] == url and answer.json()["title"] == "Data Engineer - Acme"
    assert client.get("/api/jobs").status_code == 200


@pytest.mark.parametrize("bad", BAD_LINKS)
def test_a_page_whose_json_ld_url_cannot_be_read_and_has_no_title_gives_422(
    client: TestClient, config_dir: Path, db: Session, getter: FakeGetter, bad: str
) -> None:
    url = "https://careers.acme.example/jobs/data-engineer"
    getter.html(url, json_ld_job_page(bad, title=False))
    answer = client.post("/api/jobs/manual", json={"url": url})
    assert answer.status_code == 422
    assert answer.json() == {"detail": link_message("no_jobs_found")}
    assert db.scalar(select(func.count(Job.id))) == 0


def test_a_denied_link_gives_422_and_makes_no_request(
    client: TestClient, config_dir: Path, getter: FakeGetter
) -> None:
    for link in (
        "https://www.linkedin.com/jobs/view/123",
        "https://in.indeed.com/viewjob?jk=abc",
        "https://www.naukri.com/job-listings-data-analyst",
    ):
        answer = client.post("/api/jobs/manual", json={"url": link})
        assert answer.status_code == 422 and answer.json() == {"detail": DENIED}
    assert getter.calls == []


def test_a_denied_link_makes_no_request_through_the_real_client(
    client: TestClient, app: FastAPI, config_dir: Path, tmp_path: Path
) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text="ok")

    def make(cfg: SourcesConfig) -> PoliteClient:
        return PoliteClient(
            cfg.http,
            tmp_path / "cache",
            FakeClock(),
            transport=httpx.MockTransport(handler),
            resolve=public_resolve,
        )

    app.dependency_overrides[get_client_factory] = lambda: make
    answer = client.post("/api/jobs/manual", json={"url": "https://in.linkedin.com/jobs/view/9"})
    assert answer.status_code == 422 and answer.json() == {"detail": DENIED}
    assert seen == []


@pytest.mark.parametrize(
    ("link", "name"),
    [
        (
            "https://kestrel.wd3.myworkdayjobs.com/en-US/External/job/Pune/Data-Analyst_R-104",
            "Workday",
        ),
        ("https://jobs.smartrecruiters.com/KestrelLabs/743999-data-engineer", "SmartRecruiters"),
        ("https://kestrel.keka.com/careers/jobdetails/42", "Keka"),
        ("https://kestrel.darwinbox.in/ms/candidate/careers/a1b2", "Darwinbox"),
    ],
)
def test_a_link_on_a_system_we_do_not_read_gives_422_naming_it_and_makes_no_request(
    client: TestClient, app: FastAPI, config_dir: Path, tmp_path: Path, link: str, name: str
) -> None:
    """ADR-012 point 8 "Every hop is checked first": nothing is sent, the answer names the
    system (before: a Keka page was read, and a Workday hop gave the generic message)."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text="ok")

    def make(cfg: SourcesConfig) -> PoliteClient:
        return PoliteClient(
            cfg.http,
            tmp_path / "cache",
            FakeClock(),
            transport=httpx.MockTransport(handler),
            resolve=public_resolve,
        )

    app.dependency_overrides[get_client_factory] = lambda: make
    answer = client.post("/api/jobs/manual", json={"url": link})
    expected = f"This job is on {name}, which JobHunter does not read. Paste the job text instead."
    assert answer.status_code == 422 and answer.json() == {"detail": expected}
    assert seen == []


def test_a_pasted_link_that_redirects_onto_workday_names_it_and_never_asks_workday(
    client: TestClient, app: FastAPI, config_dir: Path, tmp_path: Path
) -> None:
    seen: list[str] = []
    page = "https://careers.kestrel.example/jobs/7"

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            302, headers={"location": "https://kestrel.wd5.myworkdayjobs.com/External/job/7"}
        )

    def make(cfg: SourcesConfig) -> PoliteClient:
        return PoliteClient(
            cfg.http,
            tmp_path / "cache",
            FakeClock(),
            transport=httpx.MockTransport(handler),
            resolve=public_resolve,
        )

    app.dependency_overrides[get_client_factory] = lambda: make
    answer = client.post("/api/jobs/manual", json={"url": page})
    assert answer.status_code == 422
    assert answer.json() == {"detail": link_message("not_read_system", "workday")}
    assert "Workday" in answer.json()["detail"]
    assert [url for url in seen if "myworkdayjobs" in url] == []
    assert page in seen


def test_a_not_read_message_without_a_known_system_still_reads_plainly() -> None:
    assert link_message("not_read_system") == (
        "This job is on a hiring system, which JobHunter does not read. Paste the job text instead."
    )


@pytest.mark.parametrize(
    ("kind", "message"),
    [
        ("timeout", "The site did not answer. Try again later, or paste the job text."),
        ("login_required", "This page needs a login. Paste the job text instead."),
        ("http_404", "The job was not found at this link. It may be closed."),
        (
            "robots_disallowed",
            "This site does not allow automated reading. Paste the job text instead.",
        ),
    ],
)
def test_a_link_that_cannot_be_read_gives_a_plain_message(
    client: TestClient, config_dir: Path, getter: FakeGetter, kind: str, message: str
) -> None:
    url = "https://careers.acme.example/jobs/1"
    getter.fail(url, kind)
    answer = client.post("/api/jobs/manual", json={"url": url})
    assert answer.status_code == 422 and answer.json() == {"detail": message}


def test_every_error_kind_has_a_plain_message() -> None:
    from jobhunter.sources.base import ERROR_KINDS

    for kind in ERROR_KINDS:
        text = link_message(kind)
        assert text and kind not in text


def test_a_broken_config_file_gives_500_with_its_name(client: TestClient, config_dir: Path) -> None:
    (config_dir / "roles.yaml").write_text("families: [", encoding="utf-8")
    answer = client.post("/api/jobs/manual", json=manual_text())
    assert answer.status_code == 500
    assert answer.json() == {"detail": "config/roles.yaml is missing or invalid."}
    assert client.get("/api/jobs").status_code == 200  # reading jobs needs no config


def test_the_default_client_factory_makes_a_polite_client(
    settings: Settings, config_dir: Path
) -> None:
    from jobhunter.pipeline.run import load_sources

    client = get_client_factory()(load_sources())
    try:
        assert isinstance(client, PoliteClient)
    finally:
        client.close()


# ---------------------------------------------------------------- the owner's decision


def add_entry(db: Session, job_id: int, decision: str, user_id: int = 1) -> None:
    """An entry row written directly (keep is saved, skip has no tracker status)."""
    kept = decision == "keep"
    db.add(
        TrackerEntry(
            user_id=user_id,
            job_id=job_id,
            decision=decision,
            tracker_status="saved" if kept else None,
            decided_at=T0,
            tracker_status_changed_at=T0 if kept else None,
        )
    )
    db.commit()


def test_the_decision_filter(client: TestClient, db: Session) -> None:
    db.add(User(id=2, display_name="Ravi Kumar"))
    db.commit()
    kept = add_job(db, seen=T0 + timedelta(hours=3)).id
    skipped = add_job(db, seen=T0 + timedelta(hours=2)).id
    undecided = add_job(db, seen=T0 + timedelta(hours=1)).id
    add_entry(db, kept, "keep")
    add_entry(db, skipped, "skip")
    add_entry(db, undecided, "keep", user_id=2)  # another user's odd row never counts
    assert ids(client.get("/api/jobs")) == [kept, skipped, undecided]  # skipped stays visible
    assert ids(client.get("/api/jobs", params={"decision": "keep"})) == [kept]
    assert ids(client.get("/api/jobs", params={"decision": "skip"})) == [skipped]
    assert ids(client.get("/api/jobs", params={"decision": "none"})) == [undecided]
    page = client.get("/api/jobs", params={"decision": "keep"}).json()
    assert page["total"] == 1
    (item,) = page["items"]
    assert (item["decision"], item["tracker_status"]) == ("keep", "saved")
    assert item["decided_at"] == "2026-12-10T04:00:00Z"
    by_id = {item["id"]: item for item in client.get("/api/jobs").json()["items"]}
    assert by_id[skipped]["decision"] == "skip" and by_id[skipped]["tracker_status"] is None
    assert by_id[undecided]["decision"] is None  # user 2's entry is not shown to user 1


def test_a_bad_decision_filter_gives_422(client: TestClient) -> None:
    answer = client.get("/api/jobs", params={"decision": "maybe"})
    assert answer.status_code == 422
    assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])
    assert "maybe" not in answer.text


def test_the_list_reads_the_entries_of_a_page_in_one_query(
    client: TestClient, db: Session, engine: Engine
) -> None:
    for hour in range(3):
        add_entry(db, add_job(db, seen=T0 + timedelta(hours=hour)).id, "keep")
    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", record)
    try:
        items = client.get("/api/jobs").json()["items"]
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert [item["decision"] for item in items] == ["keep"] * 3
    assert sum("FROM tracker_entries" in sql for sql in statements) == 1


def test_one_job_shows_its_decision(client: TestClient, db: Session) -> None:
    job = add_job(db).id
    assert client.get(f"/api/jobs/{job}").json()["decision"] is None
    assert client.post(f"/api/jobs/{job}/decision", json={"decision": "keep"}).status_code == 200
    detail = client.get(f"/api/jobs/{job}").json()
    assert (detail["decision"], detail["tracker_status"]) == ("keep", "saved")
    assert detail["decided_at"].endswith("Z")


def test_the_manual_add_answer_carries_the_decision(client: TestClient, config_dir: Path) -> None:
    first = client.post("/api/jobs/manual", json=manual_text())
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body["decision"], body["tracker_status"], body["decided_at"]) == (None, None, None)
    client.post(f"/api/jobs/{body['id']}/decision", json={"decision": "keep"})
    again = client.post("/api/jobs/manual", json=manual_text()).json()
    assert again["id"] == body["id"] and again["merged"] is True
    assert (again["decision"], again["tracker_status"]) == ("keep", "saved")
    assert again["decided_at"].endswith("Z")
