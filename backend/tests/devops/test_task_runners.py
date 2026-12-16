"""Checks for the task runners, the env example and the Docker files."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]

EXPECTED_ENV_NAMES = [
    "JH_ENV",
    "JH_DATABASE_URL",
    "JH_LOG_LEVEL",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "PYPI_INDEX",
]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _compose() -> dict[str, Any]:
    data = yaml.safe_load(_read("docker-compose.yml"))
    assert isinstance(data, dict)
    return data


def _makefile_tasks() -> set[str]:
    match = re.search(r"^\.PHONY:(.*)$", _read("Makefile"), re.MULTILINE)
    assert match, "Makefile has no .PHONY line"
    return set(match.group(1).split())


def _ps1_tasks() -> set[str]:
    return set(re.findall(r"^    '([a-z-]+)'\s*\{", _read("jh.ps1"), re.MULTILINE))


def test_makefile_and_ps1_have_the_same_tasks() -> None:
    expected = {
        "up",
        "down",
        "dev",
        "test",
        "lint",
        "typecheck",
        "migrate",
        "run-pipeline",
        "backup",
        "help",
    }
    assert _makefile_tasks() == expected
    assert _ps1_tasks() == expected


def test_makefile_defines_every_task_target() -> None:
    text = _read("Makefile")
    for task in _makefile_tasks():
        assert re.search(rf"^{re.escape(task)}:", text, re.MULTILINE), task


def test_ps1_sets_windows_environment() -> None:
    text = _read("jh.ps1")
    assert "$env:UV_LINK_MODE = 'copy'" in text
    assert "$env:PYTHONUTF8 = '1'" in text
    assert "&&" not in text
    assert "||" not in text


@pytest.mark.parametrize("name", EXPECTED_ENV_NAMES)
def test_env_example_mentions_variable(name: str) -> None:
    assert re.search(rf"^#?\s*{name}=", _read(".env.example"), re.MULTILINE)


def test_env_example_has_no_real_secrets() -> None:
    for line in _read(".env.example").splitlines():
        if line.startswith(("GROQ_API_KEY=", "GEMINI_API_KEY=")):
            assert line.split("=", 1)[1] == ""


def test_compose_has_three_services() -> None:
    assert set(_compose()["services"]) == {"db", "backend", "frontend"}


def test_compose_ports_are_localhost_only() -> None:
    services = _compose()["services"]
    assert "ports" not in services["db"]
    for name in ("backend", "frontend"):
        for port in services[name]["ports"]:
            assert str(port).startswith("127.0.0.1:"), (name, port)


def test_compose_never_mounts_env_file() -> None:
    services = _compose()["services"]
    for service in services.values():
        assert "env_file" not in service
        for volume in service.get("volumes", []):
            source = str(volume).split(":", 1)[0]
            assert Path(source).name != ".env"


def test_compose_backend_waits_for_healthy_db() -> None:
    backend = _compose()["services"]["backend"]
    assert backend["depends_on"]["db"]["condition"] == "service_healthy"
    assert "healthcheck" in _compose()["services"]["db"]


def test_dockerignore_excludes_data_and_env() -> None:
    lines = {line.strip() for line in _read(".dockerignore").splitlines()}
    assert "data" in lines
    assert ".env" in lines


def test_compose_default_host_ports_are_free_ones() -> None:
    services = _compose()["services"]
    backend_port = services["backend"]["ports"][0]
    frontend_port = services["frontend"]["ports"][0]
    assert backend_port == "127.0.0.1:${JH_BACKEND_PORT:-8100}:8000"
    assert frontend_port == "127.0.0.1:${JH_FRONTEND_PORT:-8180}:80"
    for port in (backend_port, frontend_port):
        assert ":-8000}" not in port
        assert ":-8080}" not in port


def test_port_variables_are_documented() -> None:
    for name in ("JH_BACKEND_PORT", "JH_FRONTEND_PORT"):
        assert name in _read(".env.example")
        assert name in _read("README.md")


@pytest.mark.parametrize(
    "name",
    ["jh.ps1", "Makefile", "frontend/vite.config.ts", "README.md", "frontend/README.md"],
)
def test_no_busy_ports_in_files(name: str) -> None:
    text = _read(name)
    for bad in ("localhost:8000", "localhost:8080", "--port 8000"):
        assert bad not in text


def test_frontend_service_has_a_healthcheck() -> None:
    assert "healthcheck" in _compose()["services"]["frontend"]


def test_frontend_source_never_mentions_busy_ports() -> None:
    for path in (ROOT / "frontend" / "src").rglob("*"):
        if path.suffix in {".ts", ".tsx", ".css", ".html"}:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"\b(8000|8080)\b", text), path


def test_env_example_password_matches_compose_default() -> None:
    match = re.search(r"^POSTGRES_PASSWORD=(.*)$", _read(".env.example"), re.MULTILINE)
    assert match
    compose = _read("docker-compose.yml")
    defaults = set(re.findall(r"POSTGRES_PASSWORD:-([^}]+)\}", compose))
    assert defaults == {match.group(1).strip()}
    assert "before the first Docker start" in _read(".env.example")
    assert "first Docker start" in _read("README.md")


def test_runners_read_only_the_two_port_names_from_env_file() -> None:
    ps1 = _read("jh.ps1")
    make = _read("Makefile")
    ps1_names = set(re.findall(r"Get-PortSetting -Name '([A-Z_]+)'", ps1))
    assert ps1_names == {"JH_BACKEND_PORT", "JH_FRONTEND_PORT"}
    assert r"'^' + $Name + '=(\d+)\s*$'" in ps1
    assert ps1.count("Get-Content") == 1
    greps = re.findall(r"grep -E '\^([A-Z_]+)=\[0-9\]\+", make)
    assert set(greps) == {"JH_BACKEND_PORT", "JH_FRONTEND_PORT"}
    assert len(greps) == 2


def test_dev_reload_watches_only_backend() -> None:
    assert "'--reload-dir', 'backend'" in _read("jh.ps1")
    assert "--reload --reload-dir backend" in _read("Makefile")


def test_readme_helps_a_beginner() -> None:
    text = _read("README.md")
    for needle in (
        "Set-ExecutionPolicy -Scope CurrentUser RemoteSigned",
        "Copy-Item .env.example .env",
        "New-Item -ItemType Directory -Force data/resume",
        "astral.sh/uv/install.ps1",
        "`run-pipeline` (Phase 1, coming next)",
        "`backup` (Phase 5)",
    ):
        assert needle in text
