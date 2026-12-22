"""Request safety (ARCHITECTURE section 12.5): Host, app header and Origin checks."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jobhunter.config import PROJECT_ROOT, Settings, get_settings
from jobhunter.main import create_app
from tests.api.app_client import APP_HEADERS, app_client

MISSING = {"detail": "Missing app header."}
EVIL = "http://evil.example"
UI = "http://localhost:5173"


def _bare(app: FastAPI, base_url: str = "http://localhost") -> TestClient:
    """A client with no app header, like a hostile page or a plain HTML form."""
    return TestClient(app, base_url=base_url)


# --- Host header ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "host", ["rebind.attacker.example", "testserver", "localhost.evil.example"]
)
def test_foreign_host_is_400(app: FastAPI, host: str) -> None:
    response = _bare(app).get("/api/health", headers={"Host": host})
    assert response.status_code == 400


@pytest.mark.parametrize("host", ["localhost", "localhost:8100", "127.0.0.1:8000", "backend:8000"])
def test_allowed_hosts_answer(app: FastAPI, host: str) -> None:
    response = _bare(app).get("/api/health", headers={"Host": host})
    assert response.status_code == 200


def test_allowed_hosts_come_from_the_environment(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_ALLOWED_HOSTS", '["jobhunter.lan"]')
    get_settings.cache_clear()
    assert get_settings().allowed_hosts == ["jobhunter.lan"]
    app = create_app()
    assert _bare(app, "http://jobhunter.lan").get("/api/health").status_code == 200
    assert _bare(app).get("/api/health").status_code == 400


def test_default_allowed_hosts(settings: Settings) -> None:
    assert settings.allowed_hosts == ["localhost", "127.0.0.1", "backend"]


def test_compose_health_check_uses_an_allowed_host(settings: Settings) -> None:
    compose = yaml.safe_load((PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    check = " ".join(compose["services"]["backend"]["healthcheck"]["test"])
    match = re.search(r"https?://([^/:'\"]+)(?::\d+)?/api/health", check)
    assert match is not None, check
    assert match.group(1) in settings.allowed_hosts


def test_nginx_passes_the_browser_host_and_the_web_app_origin_is_allowed(
    settings: Settings,
) -> None:
    """nginx forwards Host as the browser sent it (localhost or 127.0.0.1), and the browser
    sends the web app's own Origin on writes, so both must be allowed for Docker to work."""
    nginx = (PROJECT_ROOT / "docker" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_set_header Host $host;" in nginx
    for origin in ("http://localhost:8180", "http://127.0.0.1:8180"):
        assert origin in settings.cors_origins


# --- app header on writes -------------------------------------------------------------


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_write_without_app_header_is_403(app: FastAPI, method: str) -> None:
    response = getattr(_bare(app), method)("/api/resume/confirm")
    assert response.status_code == 403
    assert response.json() == MISSING


def test_write_with_a_wrong_header_value_is_403(app: FastAPI) -> None:
    response = _bare(app).post("/api/resume/parse", headers={"X-JobHunter": "0"})
    assert response.status_code == 403
    assert response.json() == MISSING


def test_upload_without_app_header_changes_nothing(
    app: FastAPI, pdf_bytes: bytes, settings: Settings
) -> None:
    files = {"file": ("cv.pdf", pdf_bytes, "application/pdf")}
    response = _bare(app).post("/api/resume/parse", files=files)
    assert response.status_code == 403
    assert not (settings.data_dir / "resume" / "uploaded_resume.pdf").exists()
    assert app_client(app).get("/api/resume").status_code == 404


def test_write_with_app_header_is_200(app: FastAPI, master_pdf: Path) -> None:
    response = _bare(app).post("/api/resume/parse", headers=APP_HEADERS)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("method", ["get", "head", "options"])
def test_reads_need_no_app_header(app: FastAPI, method: str) -> None:
    response = getattr(_bare(app), method)("/api/health")
    assert response.status_code != 403


# --- Origin ---------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["get", "post"])
def test_foreign_origin_is_403(app: FastAPI, master_pdf: Path, method: str) -> None:
    path = "/api/resume/parse" if method == "post" else "/api/resume"
    response = getattr(app_client(app), method)(path, headers={"Origin": EVIL})
    assert response.status_code == 403
    assert "detail" in response.json()


def test_null_origin_is_403(app: FastAPI) -> None:
    response = app_client(app).get("/api/health", headers={"Origin": "null"})
    assert response.status_code == 403


def test_allowed_origin_write_works_and_gets_cors_headers(app: FastAPI, master_pdf: Path) -> None:
    response = app_client(app).post("/api/resume/parse", headers={"Origin": UI})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == UI


def test_missing_header_answer_is_readable_by_the_app_origin(app: FastAPI) -> None:
    response = _bare(app).post("/api/resume/confirm", headers={"Origin": UI})
    assert response.status_code == 403
    assert response.json() == MISSING
    assert response.headers["access-control-allow-origin"] == UI


def _preflight(client: TestClient, origin: str) -> httpx.Response:
    return client.options(
        "/api/resume/facts",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type,x-jobhunter",
        },
    )


def test_preflight_from_the_allowed_origin_works(app: FastAPI) -> None:
    response = _preflight(_bare(app), UI)
    assert response.status_code == 200
    headers = response.headers
    assert headers["access-control-allow-origin"] == UI
    assert "x-jobhunter" in headers["access-control-allow-headers"].lower()
    assert "PUT" in headers["access-control-allow-methods"]


def test_preflight_from_a_foreign_origin_is_403(app: FastAPI) -> None:
    response = _preflight(_bare(app), EVIL)
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers
