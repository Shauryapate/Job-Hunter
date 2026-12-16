from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jobhunter.config import get_version
from jobhunter.db.session import get_db
from jobhunter.main import ROUTERS


class _BrokenSession:
    def execute(self, *_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database is down")


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "version": get_version()}


def test_health_reports_db_error_without_raising(app: FastAPI, client: TestClient) -> None:
    def broken() -> Iterator[_BrokenSession]:
        yield _BrokenSession()

    app.dependency_overrides[get_db] = broken
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["db"] == "error"
    assert response.json()["status"] == "ok"


def test_routers_are_listed_in_one_place() -> None:
    assert len(ROUTERS) >= 1


def test_cors_allows_configured_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
