"""GET /api/meta: filter values from the config files (ARCHITECTURE 12.5)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from jobhunter.config import Settings, get_settings
from tests.pipeline.test_run import CONFIG, write_config_dir


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", None)  # no companies.yaml: not needed here
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


def test_meta_comes_from_the_config_files(client: TestClient, config_dir: Path) -> None:
    answer = client.get("/api/meta")
    assert answer.status_code == 200
    body = answer.json()
    assert set(body) == {"families", "cities", "source_kinds", "categories", "ats_kinds"}
    roles = yaml.safe_load((CONFIG / "roles.yaml").read_text(encoding="utf-8"))
    assert body["families"] == [
        {"key": key, "label": family["label"]} for key, family in roles["families"].items()
    ]
    locations = yaml.safe_load((CONFIG / "locations.yaml").read_text(encoding="utf-8"))
    assert set(body["cities"]) == set(locations["aliases"])
    assert body["cities"] == sorted(body["cities"], key=str.lower)
    assert {"Pune", "Bangalore", "GIFT City"} <= set(body["cities"])
    # Contract change 2026-12-23 (design 7.1, Q18): the 8 kinds, in source_priority order.
    assert body["source_kinds"] == [
        "greenhouse",
        "lever",
        "ashby",
        "pinpoint",
        "teamtailor",
        "workable",
        "careers_page",
        "manual",
    ]
    assert "gift_city_fintech" in body["categories"] and len(body["categories"]) == 8


@pytest.mark.parametrize("name", ["roles", "locations"])
def test_a_broken_file_gives_500_with_its_name(
    client: TestClient, config_dir: Path, name: str
) -> None:
    (config_dir / f"{name}.yaml").write_text("- not a mapping\n", encoding="utf-8")
    answer = client.get("/api/meta")
    assert answer.status_code == 500
    assert answer.json() == {"detail": f"config/{name}.yaml is missing or invalid."}
