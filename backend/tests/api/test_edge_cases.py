"""Failure and edge cases for the API: broken database, bad uploads, bad bodies, double parse."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.db.models.resume import Resume
from jobhunter.db.session import (
    SessionLocal,
    create_db_engine,
    ensure_default_user,
    get_db,
)
from jobhunter.resume import service
from tests.api.app_client import app_client, confirm

PDF = "application/pdf"


def _parse(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/resume/parse")
    assert response.status_code == 200, response.text
    return dict(response.json())


@pytest.fixture
def unreachable_db(app: FastAPI, tmp_path: Path) -> Path:
    """Point get_db at a SQLite file inside a folder that does not exist."""
    missing = tmp_path / "no_such_folder" / "x.db"
    engine = create_db_engine(f"sqlite:///{missing.as_posix()}")

    def override() -> Iterator[Session]:
        with SessionLocal(bind=engine) as session:
            yield session

    app.dependency_overrides[get_db] = override
    return missing


def test_health_with_unreachable_database_reports_error(
    client: TestClient, unreachable_db: Path
) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["db"] == "error"


def test_resume_routes_with_unreachable_database_fail_cleanly(
    app: FastAPI, unreachable_db: Path, master_pdf: Path
) -> None:
    quiet = app_client(app, raise_server_exceptions=False)
    for method, path in (("get", "/api/resume"), ("post", "/api/resume/parse")):
        response = getattr(quiet, method)(path)
        assert response.status_code == 500
        assert str(unreachable_db.parent.name) not in response.text
        assert "Traceback" not in response.text


def test_zero_byte_upload_is_rejected_and_stores_nothing(
    client: TestClient, settings: Settings, resume_rows: Callable[[], list[tuple[int, bool]]]
) -> None:
    response = client.post("/api/resume/parse", files={"file": ("empty.pdf", b"", PDF)})
    assert response.status_code == 400
    assert response.json() == {"detail": "The file is empty."}
    assert resume_rows() == []
    assert not (settings.data_dir / "resume" / "uploaded_resume.pdf").exists()


def test_truncated_pdf_is_rejected_and_keeps_the_old_master(
    client: TestClient,
    master_pdf: Path,
    pdf_bytes: bytes,
    resume_rows: Callable[[], list[tuple[int, bool]]],
) -> None:
    first = _parse(client)
    half = pdf_bytes[: len(pdf_bytes) // 2]
    response = client.post("/api/resume/parse", files={"file": ("cut.pdf", half, PDF)})
    assert response.status_code == 422
    assert resume_rows() == [(first["id"], True)]
    assert client.get("/api/resume").json()["id"] == first["id"]


def test_garbage_with_pdf_header_is_422(client: TestClient) -> None:
    response = client.post(
        "/api/resume/parse", files={"file": ("x.pdf", b"%PDF-1.7\n" + b"\x00\xff" * 200, PDF)}
    )
    assert response.status_code == 422
    assert "Traceback" not in response.text


@pytest.mark.parametrize(
    "filename",
    [
        "../../evil.pdf",
        "..\\..\\evil.pdf",
        "/etc/evil.pdf",
        "C:\\Windows\\evil.pdf",
        "..%2F..%2Fevil.pdf",
    ],
)
def test_upload_filename_cannot_escape_the_data_folder(
    client: TestClient, settings: Settings, pdf_bytes: bytes, tmp_path: Path, filename: str
) -> None:
    response = client.post("/api/resume/parse", files={"file": (filename, pdf_bytes, PDF)})
    assert response.status_code == 200, response.text
    label = response.json()["source_filename"]
    assert "/" not in label
    assert "\\" not in label
    assert ".." not in label.replace("..%2F..%2F", "")
    written = {p.name for p in tmp_path.rglob("*.pdf") if p.name != "fixture.pdf"}
    assert written == {"uploaded_resume.pdf"}
    assert (settings.data_dir / "resume" / "uploaded_resume.pdf").is_file()
    assert not (tmp_path / "evil.pdf").exists()
    assert not (tmp_path.parent / "evil.pdf").exists()


def test_confirm_before_any_parse_says_what_to_do(client: TestClient) -> None:
    response = confirm(client)
    assert response.status_code == 404
    assert response.json() == {"detail": "No resume has been parsed yet."}


def test_confirm_before_parse_writes_no_json(client: TestClient, settings: Settings) -> None:
    confirm(client)
    assert not (settings.data_dir / "resume" / "master_resume.json").exists()


def _mutations() -> list[tuple[str, Callable[[dict[str, Any]], Any]]]:
    def set_path(*keys: Any, value: Any) -> Callable[[dict[str, Any]], Any]:
        def apply(facts: dict[str, Any]) -> Any:
            node: Any = facts
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]] = value
            return {"facts": facts}

        return apply

    return [
        ("facts-is-string", lambda f: {"facts": "text"}),
        ("facts-is-null", lambda f: {"facts": None}),
        ("facts-is-list", lambda f: {"facts": []}),
        ("facts-missing", lambda f: {}),
        ("body-is-list", lambda f: [f]),
        ("version-is-text", set_path("version", value="one")),
        ("contact-links-not-list", set_path("contact", "links", value="x")),
        ("education-is-dict", set_path("education", value={})),
        ("education-start-is-number", set_path("education", 0, "start", value=2020)),
        ("bullet-text-is-number", set_path("experience", 0, "bullets", 0, "text", value=7)),
        ("bullet-numbers-is-string", set_path("experience", 0, "bullets", 0, "numbers", value="1")),
        ("skills-item-is-null", set_path("skills", 0, "items", 0, value=None)),
        ("project-tools-is-number", set_path("projects", 0, "tools", value=5)),
    ]


@pytest.mark.parametrize(("label", "mutate"), _mutations(), ids=[m[0] for m in _mutations()])
def test_put_facts_with_wrong_types_is_422_and_changes_nothing(
    client: TestClient, master_pdf: Path, label: str, mutate: Callable[[dict[str, Any]], Any]
) -> None:
    before = _parse(client)
    original = copy.deepcopy(before["facts"])
    body = mutate(before["facts"])
    if isinstance(body, dict):
        body["expected_updated_at"] = before["updated_at"]
    response = client.put("/api/resume/facts", json=body)
    assert response.status_code == 422, label
    assert client.get("/api/resume").json()["facts"] == original


def test_put_facts_with_invalid_json_text_is_422(client: TestClient, master_pdf: Path) -> None:
    _parse(client)
    response = client.put(
        "/api/resume/facts", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert response.status_code == 422


def test_repeated_parse_keeps_exactly_one_master(
    client: TestClient, master_pdf: Path, resume_rows: Callable[[], list[tuple[int, bool]]]
) -> None:
    for _ in range(4):
        _parse(client)
    rows = resume_rows()
    assert len(rows) == 4
    assert [is_master for _id, is_master in rows].count(True) == 1
    assert rows[-1][1] is True


def test_parse_after_confirm_returns_to_parsed_with_one_master(
    client: TestClient, master_pdf: Path, resume_rows: Callable[[], list[tuple[int, bool]]]
) -> None:
    _parse(client)
    assert confirm(client).status_code == 200
    again = _parse(client)
    assert again["status"] == "parsed"
    assert again["confirmed_at"] is None
    assert [m for _i, m in resume_rows()].count(True) == 1


def test_overlapping_parses_leave_one_master(
    engine: Engine, settings: Settings, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Request B finishes while request A sits between 'retire old masters' and 'insert'."""
    with SessionLocal(bind=engine) as setup:
        ensure_default_user(setup, settings.default_user_id)
    original = service._retire_masters
    state = {"inner": False}

    def retire_then_let_b_run(db: Session, user_id: int) -> None:
        original(db, user_id)
        if not state["inner"]:
            state["inner"] = True
            with SessionLocal(bind=engine) as other:
                service.parse_and_store(other, user_id, master_pdf)

    monkeypatch.setattr(service, "_retire_masters", retire_then_let_b_run)
    with SessionLocal(bind=engine) as first:
        service.parse_and_store(first, settings.default_user_id, master_pdf)
    with SessionLocal(bind=engine) as check:
        masters = check.query(Resume).filter(Resume.is_master.is_(True)).count()
        total = check.query(Resume).count()
    assert masters == 1
    assert total == 2
