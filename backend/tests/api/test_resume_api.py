"""Resume API: parse, read, edit, confirm."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from jobhunter.config import Settings

PDF = "application/pdf"


def _parse(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/resume/parse")
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_get_before_parse_is_404(client: TestClient) -> None:
    response = client.get("/api/resume")
    assert response.status_code == 404
    assert "detail" in response.json()


def test_parse_from_disk(client: TestClient, master_pdf: Path) -> None:
    body = _parse(client)
    assert body["status"] == "parsed"
    assert body["is_master"] is True
    assert body["source_filename"] == "master_resume.pdf"
    assert body["confirmed_at"] is None
    assert len(body["facts"]["education"]) == 2
    assert len(body["facts"]["projects"]) == 3
    assert "raw_text" not in body
    assert client.get("/api/resume").json()["id"] == body["id"]


def test_parse_missing_file_is_404_with_hint(client: TestClient, settings: Settings) -> None:
    response = client.post("/api/resume/parse")
    assert response.status_code == 404
    assert "data/resume/master_resume.pdf" in response.json()["detail"]


def test_parse_upload(client: TestClient, settings: Settings, pdf_bytes: bytes) -> None:
    response = client.post(
        "/api/resume/parse", files={"file": ("../../evil name.pdf", pdf_bytes, PDF)}
    )
    assert response.status_code == 200
    assert response.json()["source_filename"] == "evil name.pdf"
    saved = settings.data_dir / "resume" / "uploaded_resume.pdf"
    assert saved.read_bytes() == pdf_bytes
    assert not (settings.data_dir.parent / "evil name.pdf").exists()


def test_upload_accepts_pdf_name_with_other_type(client: TestClient, pdf_bytes: bytes) -> None:
    files = {"file": ("cv.PDF", pdf_bytes, "application/octet-stream")}
    assert client.post("/api/resume/parse", files=files).status_code == 200


def test_upload_rejects_non_pdf(client: TestClient) -> None:
    files = {"file": ("notes.txt", b"hello", "text/plain")}
    response = client.post("/api/resume/parse", files=files)
    assert response.status_code == 400
    assert "PDF" in response.json()["detail"]


def test_upload_rejects_oversize(client: TestClient) -> None:
    files = {"file": ("big.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024), PDF)}
    response = client.post("/api/resume/parse", files=files)
    assert response.status_code == 400
    assert "5 MB" in response.json()["detail"]


def test_upload_not_really_a_pdf_is_422(client: TestClient) -> None:
    response = client.post("/api/resume/parse", files={"file": ("a.pdf", b"not a pdf", PDF)})
    assert response.status_code == 422
    assert "not a pdf" not in response.text


def test_pdf_without_text_is_422(client: TestClient, tmp_path: Path) -> None:
    blank = tmp_path / "blank.pdf"
    canvas = Canvas(str(blank))
    canvas.showPage()
    canvas.save()
    response = client.post("/api/resume/parse", files={"file": ("b.pdf", blank.read_bytes(), PDF)})
    assert response.status_code == 422
    assert "no text" in response.json()["detail"]


def test_reparse_replaces_master_and_keeps_old_rows(
    client: TestClient, master_pdf: Path, resume_rows: Callable[[], list[tuple[int, bool]]]
) -> None:
    first = _parse(client)
    second = _parse(client)
    assert second["id"] != first["id"]
    assert client.get("/api/resume").json()["id"] == second["id"]
    assert resume_rows() == [(first["id"], False), (second["id"], True)]


def test_save_facts_round_trip_resets_status(client: TestClient, master_pdf: Path) -> None:
    facts = _parse(client)["facts"]
    assert client.post("/api/resume/confirm").json()["status"] == "confirmed"
    del facts["experience"][0]["bullets"][1]
    response = client.put("/api/resume/facts", json={"facts": facts})
    assert response.status_code == 200
    saved = response.json()
    assert saved["status"] == "parsed"
    assert saved["confirmed_at"] is None
    assert saved["facts"] == facts
    assert client.get("/api/resume").json()["facts"] == facts


def test_edited_text_not_in_pdf_is_flagged(client: TestClient, master_pdf: Path) -> None:
    facts = _parse(client)["facts"]
    bullet = facts["experience"][0]["bullets"][0]
    bullet["text"] = "Invented sentence that is not in the PDF."
    response = client.put("/api/resume/facts", json={"facts": facts})
    assert response.status_code == 200
    warnings = response.json()["parse_warnings"]
    assert any(bullet["id"] in w for w in warnings)
    assert not any("Invented" in w for w in warnings)


def test_ungrounded_flag_clears_after_fix(client: TestClient, master_pdf: Path) -> None:
    body = _parse(client)
    facts = body["facts"]
    bullet = facts["experience"][0]["bullets"][0]
    original = bullet["text"]
    bullet["text"] = "Something else entirely."
    client.put("/api/resume/facts", json={"facts": facts})
    bullet["text"] = original
    warnings = client.put("/api/resume/facts", json={"facts": facts}).json()["parse_warnings"]
    assert warnings == body["parse_warnings"]


def test_invalid_facts_is_422(client: TestClient, master_pdf: Path) -> None:
    _parse(client)
    bad = {"facts": {"version": 1, "contact": {"links": "nope"}}}
    assert client.put("/api/resume/facts", json=bad).status_code == 422


def test_save_facts_without_resume_is_404(client: TestClient) -> None:
    empty = {"version": 1, "contact": {}, "education": [], "experience": [], "projects": []}
    empty["skills"] = []
    assert client.put("/api/resume/facts", json={"facts": empty}).status_code == 404


def test_confirm_without_resume_is_404(client: TestClient) -> None:
    assert client.post("/api/resume/confirm").status_code == 404


def test_confirm_writes_json_in_temp_data_dir(
    client: TestClient, master_pdf: Path, settings: Settings
) -> None:
    body = _parse(client)
    response = client.post("/api/resume/confirm")
    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"
    assert response.json()["confirmed_at"] is not None
    target = settings.data_dir / "resume" / "master_resume.json"
    assert json.loads(target.read_text(encoding="utf-8")) == body["facts"]
    assert target.resolve().is_relative_to(settings.data_dir.resolve())
