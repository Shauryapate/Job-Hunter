"""create_app: API docs only outside prod, and 422 answers that never echo the input."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI, Request

from jobhunter.config import Settings, get_settings
from jobhunter.main import create_app, validation_error
from tests.api.app_client import app_client

DOC_PATHS = ("/docs", "/redoc", "/openapi.json")
SECRET = "Asha Mehta secret text"


@pytest.mark.parametrize("path", DOC_PATHS)
def test_docs_are_off_in_prod(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("JH_ENV", "prod")
    get_settings.cache_clear()
    assert app_client(create_app()).get(path).status_code == 404


@pytest.mark.parametrize("path", DOC_PATHS)
def test_docs_are_on_outside_prod(app: FastAPI, path: str) -> None:
    assert app_client(app).get(path).status_code == 200


def _put(app: FastAPI, body: object) -> dict[str, Any]:
    response = app_client(app).put("/api/resume/facts", json=body)
    assert response.status_code == 422
    assert SECRET not in response.text
    return dict(response.json())


def test_422_lists_field_paths_and_messages_only(app: FastAPI) -> None:
    body = {"facts": {"version": SECRET, "contact": {"links": SECRET}}, "expected_updated_at": 7.5}
    detail = _put(app, body)["detail"]
    assert isinstance(detail, list) and detail
    assert all(set(item) == {"loc", "msg"} for item in detail)
    paths = [item["loc"] for item in detail]
    assert ["body", "facts", "version"] in paths
    assert ["body", "facts", "contact", "links"] in paths
    assert all(isinstance(item["msg"], str) and item["msg"] for item in detail)


def test_422_for_a_missing_field_and_for_broken_json(app: FastAPI) -> None:
    detail = _put(app, {"facts": SECRET})["detail"]
    assert ["body", "expected_updated_at"] in [item["loc"] for item in detail]
    response = app_client(app).put(
        "/api/resume/facts",
        content=f'{{"facts": "{SECRET}'.encode(),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert SECRET not in response.text


def test_handler_copes_with_an_unexpected_exception_type() -> None:
    request = Request({"type": "http", "method": "PUT", "path": "/", "headers": []})
    response = asyncio.run(validation_error(request, ValueError(SECRET)))
    assert response.status_code == 422
    assert bytes(response.body) == b'{"detail":[]}'
