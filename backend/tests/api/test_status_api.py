"""Status API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from jobhunter.config import get_settings
from jobhunter.db.models.llm import LlmCall
from jobhunter.llm import load_llm_config
from tests.api.app_client import confirm


def test_status_without_keys_or_resume(client: TestClient) -> None:
    body = client.get("/api/status").json()
    config = load_llm_config()
    for name in ("groq", "gemini"):
        assert body["providers"][name] == {
            "configured": False,
            "calls_today": 0,
            "daily_call_limit": config.providers[name].daily_call_limit,
        }
    assert body["resume"] == {"exists": False, "confirmed": False}
    assert body["version"]


def test_status_with_keys_calls_and_resume(
    client: TestClient, db: Session, master_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key-value")
    get_settings.cache_clear()
    db.add(LlmCall(user_id=1, provider="groq", model="m", task="extract", purpose="t", status="ok"))
    db.commit()
    assert client.post("/api/resume/parse").status_code == 200
    body = client.get("/api/status").json()
    assert body["providers"]["groq"]["configured"] is True
    assert body["providers"]["groq"]["calls_today"] == 1
    assert body["providers"]["gemini"]["configured"] is False
    assert body["resume"] == {"exists": True, "confirmed": False}
    response = confirm(client)
    assert response.status_code == 200
    status = client.get("/api/status")
    assert status.json()["resume"]["confirmed"] is True
    assert "test-key-value" not in status.text
