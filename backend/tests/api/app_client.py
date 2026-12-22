"""A TestClient that talks to the API the way the real UI does (ARCHITECTURE section 12.5).

The API answers only allowed Host headers (TestClient's default "testserver" is not one), and
every write must carry X-JobHunter: 1. Tests of the refusals build their own clients.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

APP_BASE_URL = "http://localhost"
APP_HEADERS = {"X-JobHunter": "1"}


def app_client(app: FastAPI, **kwargs: Any) -> TestClient:
    """A client with an allowed Host and the app header. Not entered, so no lifespan run."""
    return TestClient(app, base_url=APP_BASE_URL, headers=APP_HEADERS, **kwargs)


# A stamp for requests made when no resume exists yet (the route answers 404 first).
NO_RESUME_STAMP = "2026-01-01T00:00:00+00:00"


def stamp(client: TestClient) -> str:
    """The updated_at of the current master resume, as the UI loaded it."""
    response = client.get("/api/resume")
    return str(response.json()["updated_at"]) if response.status_code == 200 else NO_RESUME_STAMP


def put_facts(client: TestClient, facts: Any) -> httpx.Response:
    """PUT /api/resume/facts with the stamp of the row as it is now."""
    return client.put(
        "/api/resume/facts", json={"facts": facts, "expected_updated_at": stamp(client)}
    )


def confirm(client: TestClient) -> httpx.Response:
    """POST /api/resume/confirm with the stamp of the row as it is now."""
    return client.post("/api/resume/confirm", json={"expected_updated_at": stamp(client)})
