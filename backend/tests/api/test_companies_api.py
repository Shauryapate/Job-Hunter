"""GET, POST and PATCH /api/companies (ARCHITECTURE 12.5). Every company here is made up."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, User
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline.run import run_pipeline
from tests.api.test_jobs_api import add_job
from tests.pipeline.test_run import (
    ACME,
    UMBRELLA,
    FakeGetter,
    gh_board,
    gh_job,
    jsonld_page,
    make_cfg,
    posting,
    write_config_dir,
)
from tests.sources.conftest import FakeClock

T0 = datetime(2026, 12, 10, 4, 0, tzinfo=UTC)


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", [ACME])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


def stored(db: Session, **fields: Any) -> Company:
    data: dict[str, Any] = {"user_id": 1, "name": "Acme Analytics", "slug": "acme-analytics"}
    data.update(fields)
    company = Company(**data)
    db.add(company)
    db.commit()
    return company


def add(client: TestClient, **fields: Any) -> Any:
    return client.post("/api/companies", json={"name": "Globex Labs", **fields})


# ---------------------------------------------------------------- list


def test_the_list_shape(client: TestClient, db: Session) -> None:
    company = stored(db, ats="greenhouse", ats_token="acme", cities=["Pune"], category="product")
    (item,) = client.get("/api/companies").json()
    assert item == {
        "id": company.id,
        "name": "Acme Analytics",
        "slug": "acme-analytics",
        "careers_url": None,
        "ats": "greenhouse",
        "ats_token": "acme",
        "ats_region": "global",
        "category": "product",
        "cities": ["Pune"],
        "origin": "seed",
        "watch": "active",
        "check_status": "unverified",
        "last_checked_at": None,
        "last_error_kind": None,
        "detected_system": None,
        "open_jobs": 0,
    }


def test_by_name_without_removed_and_with_filters(client: TestClient, db: Session) -> None:
    stored(db, name="zenith Retail", slug="zenith-retail", check_status="verified")
    stored(db, name="Acme Analytics", slug="acme-analytics", watch="paused")
    stored(db, name="Globex Labs", slug="globex-labs", watch="removed")
    names = [c["name"] for c in client.get("/api/companies").json()]
    assert names == ["Acme Analytics", "zenith Retail"]
    removed = client.get("/api/companies", params={"watch": "removed"}).json()
    assert [c["slug"] for c in removed] == ["globex-labs"]
    paused = client.get("/api/companies", params={"watch": "paused"}).json()
    assert [c["slug"] for c in paused] == ["acme-analytics"]
    verified = client.get("/api/companies", params={"check_status": "verified"}).json()
    assert [c["slug"] for c in verified] == ["zenith-retail"]
    found = client.get("/api/companies", params={"q": "ZENITH"}).json()
    assert [c["slug"] for c in found] == ["zenith-retail"]
    assert (
        client.get("/api/companies", params={"q": "acme-anal"}).json()[0]["slug"]
        == "acme-analytics"
    )
    assert client.get("/api/companies", params={"watch": "gone"}).status_code == 422


def test_open_jobs_counts_only_open_jobs_of_that_company(client: TestClient, db: Session) -> None:
    acme = stored(db)
    other = stored(db, name="Globex Labs", slug="globex-labs")
    add_job(db, company_id=acme.id)
    add_job(db, company_id=acme.id)
    add_job(db, company_id=acme.id, status="closed", closed_at=T0)
    add_job(db, company_id=None)
    counts = {c["slug"]: c["open_jobs"] for c in client.get("/api/companies").json()}
    assert counts == {"acme-analytics": 2, "globex-labs": 0}
    assert other.id


def test_other_users_companies_are_hidden(client: TestClient, db: Session) -> None:
    db.add(User(id=2, display_name="Ravi Kumar"))
    db.commit()
    theirs = stored(db, user_id=2)
    assert client.get("/api/companies").json() == []
    assert client.patch(f"/api/companies/{theirs.id}", json={"watch": "paused"}).status_code == 404


# ---------------------------------------------------------------- add


def test_add_a_company(client: TestClient, config_dir: Path, db: Session) -> None:
    answer = add(
        client,
        careers_url="https://globex.example/careers",
        ats="Lever",
        ats_token="globex",
        ats_region="eu",
        category="ai_startup",
        cities=[" Pune ", "", "Ahmedabad"],
    )
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert (body["slug"], body["origin"], body["watch"], body["check_status"]) == (
        "globex-labs",
        "owner",
        "active",
        "unverified",
    )
    assert (body["ats"], body["ats_token"], body["ats_region"]) == ("lever", "globex", "eu")
    assert body["cities"] == ["Pune", "Ahmedabad"] and body["open_jobs"] == 0
    assert db.scalar(select(Company.origin)) == "owner"


def test_the_slug_is_made_unique(client: TestClient, config_dir: Path, db: Session) -> None:
    stored(db, name="Globex Labs", slug="globex-labs", watch="removed")
    assert add(client).json()["slug"] == "globex-labs-2"
    assert add(client).json()["slug"] == "globex-labs-3"


def test_blank_optional_fields_are_null(client: TestClient, config_dir: Path) -> None:
    body = add(client, careers_url="", ats=" ", ats_token="", category="").json()
    assert (body["careers_url"], body["ats"], body["ats_token"], body["category"]) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("fields", "detail"),
    [
        ({"careers_url": "not a link"}, "The careers link is not a valid web address."),
        ({"careers_url": "javascript:alert(1)"}, "The careers link is not a valid web address."),
        (
            {"careers_url": "https://www.linkedin.com/company/globex/jobs"},
            "This site cannot be read by the app.",
        ),
        (
            {"careers_url": "https://in.indeed.com/cmp/globex"},
            "This site cannot be read by the app.",
        ),
        ({"ats": "greenhouse"}, "Greenhouse, Lever and Ashby need the board token."),
    ],
)
def test_a_bad_or_denied_link_gives_422(
    client: TestClient, config_dir: Path, db: Session, fields: dict[str, Any], detail: str
) -> None:
    answer = add(client, **fields)
    assert answer.status_code == 422 and answer.json() == {"detail": detail}
    assert db.scalar(select(Company.id)) is None


def test_an_extra_denied_domain_from_config_is_refused(
    client: TestClient, config_dir: Path
) -> None:
    data = yaml.safe_load((config_dir / "sources.yaml").read_text(encoding="utf-8"))
    data["http"]["extra_denied_domains"] = ["jobs-portal.example"]
    (config_dir / "sources.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    answer = add(client, careers_url="https://www.jobs-portal.example/globex")
    assert answer.status_code == 422


@pytest.mark.parametrize(
    "fields",
    [
        {"name": ""},
        {"name": "x" * 201},
        {"ats_token": "bad token"},
        {"ats": "Green house"},
        {"ats_region": "us"},
        {"category": "unknown"},
        {"watch": "paused"},
        {"slug": "chosen"},
        {"cities": ["Pune"] * 51},
    ],
)
def test_invalid_fields_give_422_with_paths_only(
    client: TestClient, config_dir: Path, fields: dict[str, Any]
) -> None:
    answer = add(client, **fields)
    assert answer.status_code == 422
    assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])


def test_a_broken_sources_file_gives_500(client: TestClient, config_dir: Path) -> None:
    (config_dir / "sources.yaml").write_text("http: [", encoding="utf-8")
    answer = add(client, careers_url="https://globex.example/careers")
    assert answer.json() == {"detail": "config/sources.yaml is missing or invalid."}
    assert answer.status_code == 500


def test_a_broken_companies_file_does_not_matter_here(client: TestClient, config_dir: Path) -> None:
    (config_dir / "companies.yaml").write_text("companies: [", encoding="utf-8")
    assert add(client, careers_url="https://globex.example/careers").status_code == 201
    assert client.get("/api/companies").status_code == 200


# ---------------------------------------------------------------- patch


def test_pause_resume_remove_and_restore(client: TestClient, db: Session) -> None:
    company = stored(db)
    url = f"/api/companies/{company.id}"
    for watch in ("paused", "active", "removed"):
        assert client.patch(url, json={"watch": watch}).json()["watch"] == watch
    assert client.get("/api/companies").json() == []
    db.expire_all()
    assert db.get(Company, company.id) is not None  # removing keeps the row
    assert client.patch(url, json={"watch": "active"}).json()["watch"] == "active"


def test_edit_the_source_fields_and_clear_them(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    company = stored(db, careers_url="https://acme.example/careers", category="product")
    url = f"/api/companies/{company.id}"
    body = client.patch(
        url, json={"ats": "ashby", "ats_token": "acme", "name": " Acme  AI ", "ats_region": "eu"}
    ).json()
    assert (body["ats"], body["ats_token"], body["name"], body["slug"]) == (
        "ashby",
        "acme",
        "Acme AI",
        "acme-analytics",
    )
    cleared = client.patch(
        url, json={"ats": "", "ats_token": "", "careers_url": "", "category": None, "cities": []}
    ).json()
    assert (cleared["ats"], cleared["ats_token"], cleared["careers_url"]) == (None, None, None)
    assert cleared["category"] is None and cleared["ats_region"] == "eu"
    assert client.patch(url, json={"ats_region": None}).json()["ats_region"] == "global"


def test_fields_not_sent_are_kept(client: TestClient, db: Session) -> None:
    company = stored(db, ats="greenhouse", ats_token="acme", cities=["Pune"])
    body = client.patch(f"/api/companies/{company.id}", json={"watch": "paused"}).json()
    assert (body["ats"], body["ats_token"], body["cities"]) == ("greenhouse", "acme", ["Pune"])


@pytest.mark.parametrize(
    ("fields", "status"),
    [
        ({"name": ""}, 422),
        ({"name": None}, 422),
        ({"ats_token": ""}, 422),  # greenhouse without a token
        ({"careers_url": "https://www.naukri.com/acme-jobs"}, 422),
        ({"careers_url": "mailto:hr@acme.example"}, 422),
        ({"origin": "owner"}, 422),
        ({"watch": "gone"}, 422),
    ],
)
def test_patch_refusals(
    client: TestClient, config_dir: Path, db: Session, fields: dict[str, Any], status: int
) -> None:
    company = stored(db, ats="greenhouse", ats_token="acme")
    answer = client.patch(f"/api/companies/{company.id}", json=fields)
    assert answer.status_code == status
    db.expire_all()
    row = db.get(Company, company.id)
    assert row is not None and row.name == "Acme Analytics" and row.ats_token == "acme"


def test_patch_an_unknown_company_is_404(client: TestClient) -> None:
    answer = client.patch("/api/companies/999", json={"watch": "paused"})
    assert answer.status_code == 404 and answer.json() == {"detail": "Company not found."}


def test_writes_need_the_app_header(app: Any, db: Session) -> None:
    company = stored(db)
    bare = TestClient(app, base_url="http://localhost")
    assert bare.patch(f"/api/companies/{company.id}", json={"watch": "paused"}).status_code == 403
    assert bare.post("/api/companies", json={"name": "Globex"}).status_code == 403


def test_a_source_changed_through_patch_closes_the_old_jobs_after_two_board_reads(
    client: TestClient, engine: Engine
) -> None:
    """B8: jobs read from the careers page close once the owner's new board was read twice
    without them; a job on the new board stays open."""
    cfg, getter, clock = make_cfg([UMBRELLA]), FakeGetter(), FakeClock(T0)
    page = [posting("Data Scientist", "U-1", "/c/1"), posting("Data Analyst", "U-2", "/c/2")]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))

    def run() -> int:
        summary = run_pipeline(lambda: SessionLocal(bind=engine), cfg, getter, clock, user_id=1)
        clock.advance(3600)
        return summary.totals["closed"]

    assert run() == 0
    (company,) = client.get("/api/companies").json()
    assert company["open_jobs"] == 2
    body = {"ats": "greenhouse", "ats_token": "umbrella"}
    assert client.patch(f"/api/companies/{company['id']}", json=body).status_code == 200
    gh_board(getter, "umbrella", gh_job(40, "Data Engineer", "Ahmedabad, India", "umbrella"))
    assert [run(), run()] == [0, 2]
    (company,) = client.get("/api/companies").json()
    assert company["open_jobs"] == 1
    with SessionLocal(bind=engine) as session:
        titles = session.scalars(select(Job.title).where(Job.status == "open")).all()
    assert titles == ["Data Engineer"]


@pytest.mark.parametrize(("token", "open_after"), [("umbrella", 0), ("umbrela", 2)])
def test_a_token_patched_to_an_empty_board_closes_the_old_jobs_and_a_wrong_one_does_not(
    client: TestClient, engine: Engine, token: str, open_after: int
) -> None:
    """B8 scenario B: the "umbrella" board is complete and empty, so the page jobs close after
    two reads; the "umbrela" board does not exist (board_not_found), so nothing closes."""
    cfg, getter, clock = make_cfg([UMBRELLA]), FakeGetter(), FakeClock(T0)
    page = [posting("Data Scientist", "U-1", "/c/1"), posting("Data Analyst", "U-2", "/c/2")]
    getter.html(UMBRELLA["careers_url"], jsonld_page(*page))
    gh_board(getter, "umbrella")

    def run() -> int:
        summary = run_pipeline(lambda: SessionLocal(bind=engine), cfg, getter, clock, user_id=1)
        clock.advance(3600)
        return summary.totals["closed"]

    assert run() == 0
    (company,) = client.get("/api/companies").json()
    body = {"ats": "greenhouse", "ats_token": token}
    assert client.patch(f"/api/companies/{company['id']}", json=body).status_code == 200
    assert [run() for _ in range(3)] == ([0, 2, 0] if open_after == 0 else [0, 0, 0])
    (company,) = client.get("/api/companies").json()
    assert company["open_jobs"] == open_after
