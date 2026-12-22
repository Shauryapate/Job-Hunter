"""Data consistency of the resume rows: link grounding, overlapping requests, clean errors."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.db.models.resume import Resume
from jobhunter.db.session import SessionLocal, ensure_default_user
from jobhunter.resume import service
from jobhunter.resume.schema import Fact, FactsBank
from tests.api.app_client import app_client, confirm, put_facts
from tests.resume.pdf_builder import FIXTURE_LINKS

PDF = "application/pdf"
CHANGED = {"detail": "The resume changed while this was being saved. Reload it and try again."}
EDITED_LINK = "https://github.com/someone-else-example"


def _parse(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/resume/parse")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _put(client: TestClient, facts: dict[str, Any]) -> dict[str, Any]:
    response = put_facts(client, facts)
    assert response.status_code == 200, response.text
    return dict(response.json())


def _flagged(body: dict[str, Any], fact_id: str) -> bool:
    return service.UNGROUNDED_WARNING.format(fact_id=fact_id) in body["parse_warnings"]


def _stored(engine: Engine, row_id: int) -> Resume:
    with SessionLocal(bind=engine) as session:
        row = session.get(Resume, row_id)
        assert row is not None
        return row


# --- source_links and link grounding ------------------------------------------------------


def test_parse_stores_the_pdf_link_targets(
    client: TestClient, master_pdf: Path, engine: Engine
) -> None:
    body = _parse(client)
    assert _stored(engine, body["id"]).source_links == FIXTURE_LINKS
    assert "source_links" not in body


def test_edited_link_is_flagged_on_every_save_until_it_matches_again(
    client: TestClient, master_pdf: Path
) -> None:
    facts = _parse(client)["facts"]
    link = facts["contact"]["links"][0]
    original = link["text"]
    link["text"] = EDITED_LINK
    for _ in range(3):
        assert _flagged(_put(client, facts), link["id"])
    link["text"] = FIXTURE_LINKS[-1]  # another link that really is in the PDF
    assert not _flagged(_put(client, facts), link["id"])
    link["text"] = EDITED_LINK
    assert _flagged(_put(client, facts), link["id"])
    link["text"] = original
    assert not _flagged(_put(client, facts), link["id"])


def test_added_link_is_flagged_even_when_the_pdf_has_no_links(
    db: Session, settings: Settings, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty source_links list grounds no link: it is not read as 'unknown, trust the facts'."""
    ensure_default_user(db, settings.default_user_id)
    monkeypatch.setattr(service, "read_pdf_bytes", _without_links(service.read_pdf_bytes))
    row = service.parse_and_store(db, settings.default_user_id, master_pdf)
    assert row.source_links == []
    bank = FactsBank.model_validate(row.facts)
    bank.contact.links = [Fact(id="contact.link1", kind="link", text=EDITED_LINK)]
    for _ in range(2):
        saved = service.save_facts(db, settings.default_user_id, bank)
        assert service.UNGROUNDED_WARNING.format(fact_id="contact.link1") in saved.parse_warnings


def _without_links(
    read: Callable[[bytes], tuple[str, list[str]]],
) -> Callable[[bytes], tuple[str, list[str]]]:
    def text_only(content: bytes) -> tuple[str, list[str]]:
        text, _links = read(content)
        return text, []

    return text_only


# --- overlapping requests -----------------------------------------------------------------


def test_edit_that_races_a_parse_is_409_and_leaves_the_retired_row_alone(
    client: TestClient,
    engine: Engine,
    master_pdf: Path,
    monkeypatch: pytest.MonkeyPatch,
    resume_rows: Callable[[], list[tuple[int, bool]]],
) -> None:
    first = _parse(client)
    edited = copy.deepcopy(first["facts"])
    edited["experience"][0]["bullets"].pop()
    original = service._require_master

    def read_then_parse(db: Session, user_id: int, expected: datetime | None = None) -> Resume:
        row = original(db, user_id, expected)
        with SessionLocal(bind=engine) as other:
            service.parse_and_store(other, user_id, master_pdf)
        return row

    monkeypatch.setattr(service, "_require_master", read_then_parse)
    body = {"facts": edited, "expected_updated_at": first["updated_at"]}
    response = client.put("/api/resume/facts", json=body)
    assert response.status_code == 409
    assert response.json() == CHANGED
    rows = resume_rows()
    assert [m for _i, m in rows] == [False, True]
    assert _stored(engine, first["id"]).facts == first["facts"]


def test_confirm_that_races_an_edit_is_409_and_writes_no_json(
    client: TestClient,
    engine: Engine,
    settings: Settings,
    master_pdf: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = _parse(client)
    edited = copy.deepcopy(body["facts"])
    edited["experience"][0]["bullets"].pop()
    original = service._require_master
    state = {"edited": False}

    def read_then_edit(db: Session, user_id: int, expected: datetime | None = None) -> Resume:
        row = original(db, user_id, expected)
        if not state["edited"]:
            state["edited"] = True
            with SessionLocal(bind=engine) as other:
                service.save_facts(other, user_id, FactsBank.model_validate(edited))
        return row

    monkeypatch.setattr(service, "_require_master", read_then_edit)
    response = client.post("/api/resume/confirm", json={"expected_updated_at": body["updated_at"]})
    assert response.status_code == 409
    assert response.json() == CHANGED
    stored = _stored(engine, body["id"])
    assert (stored.status, stored.confirmed_at, stored.facts) == ("parsed", None, edited)
    assert not (settings.data_dir / "resume" / service.MASTER_JSON_NAME).exists()


def test_confirm_that_races_the_same_confirm_succeeds(
    client: TestClient, engine: Engine, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A double click on Confirm: the second request sees the first one's write and is fine."""
    body = _parse(client)
    original = service._require_master
    state = {"confirmed": False}

    def read_then_confirm(db: Session, user_id: int, expected: datetime | None = None) -> Resume:
        row = original(db, user_id, expected)
        if not state["confirmed"]:
            state["confirmed"] = True
            with SessionLocal(bind=engine) as other:
                service.confirm(other, user_id)
        return row

    monkeypatch.setattr(service, "_require_master", read_then_confirm)
    response = client.post("/api/resume/confirm", json={"expected_updated_at": body["updated_at"]})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "confirmed"
    assert response.json()["id"] == body["id"]


def test_two_saves_in_the_same_clock_tick_still_conflict(
    db: Session, settings: Settings, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stamp written by a save is always later than the one it read, even if the clock
    does not move, so a request holding the older stamp can never overwrite the newer save."""
    ensure_default_user(db, settings.default_user_id)
    row = service.parse_and_store(db, settings.default_user_id, master_pdf)
    frozen = row.updated_at
    monkeypatch.setattr(service, "utcnow", lambda: frozen)
    bank = FactsBank.model_validate(row.facts)
    saved = service.save_facts(db, settings.default_user_id, bank)
    assert saved.updated_at.replace(tzinfo=None) > frozen.replace(tzinfo=None)
    with pytest.raises(service.ResumeConflict):
        service._update_if_current(db, _stale_copy(row.id, frozen), status="confirmed")


def _stale_copy(row_id: int, stamp: Any) -> Resume:
    stale = Resume(id=row_id)
    stale.updated_at = stamp
    return stale


def test_parse_that_loses_twice_is_409_with_one_master(
    engine: Engine, settings: Settings, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with SessionLocal(bind=engine) as setup:
        ensure_default_user(setup, settings.default_user_id)
    original = service._retire_masters
    state = {"inner": False}

    def retire_then_let_another_parse_win(db: Session, user_id: int) -> None:
        original(db, user_id)
        if not state["inner"]:
            state["inner"] = True
            with SessionLocal(bind=engine) as other:
                service.parse_and_store(other, user_id, master_pdf)
            state["inner"] = False

    monkeypatch.setattr(service, "_retire_masters", retire_then_let_another_parse_win)
    with SessionLocal(bind=engine) as first, pytest.raises(service.ResumeConflict):
        service.parse_and_store(first, settings.default_user_id, master_pdf)
    with SessionLocal(bind=engine) as check:
        assert check.query(Resume).filter(Resume.is_master.is_(True)).count() == 1


def test_parse_api_maps_a_conflict_to_409(
    client: TestClient, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def always_conflict(*_args: Any) -> Resume:
        raise service.ResumeConflict("Another resume was saved at the same moment.")

    monkeypatch.setattr(service, "parse_and_store", always_conflict)
    response = client.post("/api/resume/parse")
    assert response.status_code == 409
    assert response.json() == {"detail": "Another resume was saved at the same moment."}


def test_other_integrity_errors_are_not_retried_and_hide_the_resume_text(
    db: Session, master_pdf: Path
) -> None:
    """An unknown user breaks the foreign key, not the one-master rule: it is a real bug."""
    with pytest.raises(IntegrityError) as caught:
        service.parse_and_store(db, 999, master_pdf)
    assert "Asha" not in str(caught.value)
    assert "parameters hidden" in str(caught.value)
    db.rollback()
    assert db.scalars(select(Resume)).all() == []


# --- uploads read their own bytes ---------------------------------------------------------


def test_upload_is_parsed_from_its_own_bytes(
    client: TestClient,
    settings: Settings,
    engine: Engine,
    pdf_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another upload replacing uploaded_resume.pdf mid-request cannot change this row."""
    upload = settings.data_dir / "resume" / service.UPLOAD_PDF_NAME
    original = service.read_pdf_bytes

    def overwrite_then_read(content: bytes) -> tuple[str, list[str]]:
        upload.parent.mkdir(parents=True, exist_ok=True)
        upload.write_bytes(b"%PDF-1.4 another upload")
        return original(content)

    monkeypatch.setattr(service, "read_pdf_bytes", overwrite_then_read)
    response = client.post("/api/resume/parse", files={"file": ("cv.pdf", pdf_bytes, PDF)})
    assert response.status_code == 200, response.text
    row = _stored(engine, response.json()["id"])
    assert row.source_sha256 == hashlib.sha256(pdf_bytes).hexdigest()
    assert row.source_links == FIXTURE_LINKS
    assert upload.read_bytes() == pdf_bytes


def test_failed_upload_keeps_the_previous_copy(
    client: TestClient, settings: Settings, pdf_bytes: bytes
) -> None:
    assert client.post("/api/resume/parse", files={"file": ("a.pdf", pdf_bytes, PDF)}).is_success
    bad = client.post("/api/resume/parse", files={"file": ("b.pdf", b"%PDF-1.7 broken", PDF)})
    assert bad.status_code == 422
    saved = settings.data_dir / "resume" / service.UPLOAD_PDF_NAME
    assert saved.read_bytes() == pdf_bytes
    assert [p.name for p in saved.parent.iterdir() if p.suffix == ".tmp"] == []


# --- error paths never leak text, paths or pypdf messages ---------------------------------


def _fail_replace(*_args: Any) -> None:
    raise PermissionError(13, "Access is denied", r"C:\Users\someone\secret\target.pdf")


def test_upload_copy_that_cannot_be_written_is_a_clean_500(
    client: TestClient,
    settings: Settings,
    pdf_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    resume_rows: Callable[[], list[tuple[int, bool]]],
) -> None:
    monkeypatch.setattr(service.os, "replace", _fail_replace)
    response = client.post("/api/resume/parse", files={"file": ("a.pdf", pdf_bytes, PDF)})
    assert response.status_code == 500
    assert response.json() == {
        "detail": "A resume file could not be saved in the data folder (PermissionError)."
    }
    assert "Users" not in response.text
    assert resume_rows() == []
    assert list((settings.data_dir / "resume").iterdir()) == []


def test_confirm_whose_json_cannot_be_written_stays_parsed(
    client: TestClient, engine: Engine, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _parse(client)
    monkeypatch.setattr(service.os, "replace", _fail_replace)
    response = confirm(client)
    assert response.status_code == 500
    assert "secret" not in response.text
    assert _stored(engine, body["id"]).status == "parsed"


def test_confirm_writes_the_json_atomically(
    client: TestClient, settings: Settings, master_pdf: Path
) -> None:
    body = _parse(client)
    assert confirm(client).status_code == 200
    folder = settings.data_dir / "resume"
    assert json.loads((folder / service.MASTER_JSON_NAME).read_text("utf-8")) == body["facts"]
    assert [p.name for p in folder.iterdir() if p.suffix == ".tmp"] == []


def _stamped(stamp: str) -> dict[str, str]:
    return {"expected_updated_at": stamp}


def test_stored_facts_that_no_longer_validate_give_a_clean_422(
    client: TestClient, engine: Engine, master_pdf: Path
) -> None:
    body = _parse(client)
    with SessionLocal(bind=engine) as session:
        row = session.get(Resume, body["id"])
        assert row is not None
        broken = copy.deepcopy(row.facts)
        broken["experience"][0]["bullets"][0]["numbers"] = "Asha secret text"
        row.facts = broken
        session.commit()
        stamp = row.updated_at.isoformat()
    for path, response in (
        (
            "/api/resume/confirm",
            client.post("/api/resume/confirm", json={"expected_updated_at": stamp}),
        ),
        ("/api/resume", client.get("/api/resume")),
    ):
        assert response.status_code == 422, path
        assert "Asha" not in response.text
        assert "Parse the PDF again" in response.json()["detail"]


def test_master_pdf_that_cannot_be_opened_gives_a_message_without_the_path(
    client: TestClient, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(_self: Path) -> bytes:
        raise PermissionError(13, "Access is denied", str(_self))

    monkeypatch.setattr(Path, "read_bytes", denied)
    response = client.post("/api/resume/parse")
    assert response.status_code == 422
    assert response.json() == {"detail": "The resume file could not be opened (PermissionError)."}


def test_master_pdf_that_vanishes_after_the_check_is_404(
    client: TestClient, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone(_self: Path) -> bytes:
        raise FileNotFoundError(2, "No such file", str(_self))

    monkeypatch.setattr(Path, "read_bytes", gone)
    response = client.post("/api/resume/parse")
    assert response.status_code == 404
    assert str(master_pdf.parent) not in response.text


def test_pypdf_never_logs_bytes_of_a_bad_upload(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    client = app_client(app)
    caplog.set_level(logging.DEBUG)
    response = client.post(
        "/api/resume/parse", files={"file": ("cv.pdf", b"Asha Mehta, data analyst", PDF)}
    )
    assert response.status_code == 422
    assert "Asha" not in response.text
    assert not [r for r in caplog.records if r.name.startswith("pypdf")]
    assert all("Asha" not in r.getMessage() for r in caplog.records)
