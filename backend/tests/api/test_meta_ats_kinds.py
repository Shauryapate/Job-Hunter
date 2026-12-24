"""GET /api/meta ats_kinds: the hiring systems we read, from the one adapter list (design 2.2).

The Companies page builds its system select and its labels from this list, so a new adapter
shows up there without a frontend change. Each item also carries may_close from the feeds rules
in config/sources.yaml (design 4.8): the page warns before "Use this board" that old jobs may
close later, with no list of its own.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunter.config import Settings, get_settings
from jobhunter.pipeline.run import load_sources
from jobhunter.sources import adapters
from jobhunter.sources.base import ATS_KINDS, AdapterInfo
from tests.pipeline.test_run import write_config_dir


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", None)
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


def test_ats_kinds_are_the_six_systems_with_their_labels_in_registry_order(
    client: TestClient, config_dir: Path
) -> None:
    answer = client.get("/api/meta")
    assert answer.status_code == 200
    assert answer.json()["ats_kinds"] == [
        {"key": "greenhouse", "label": "Greenhouse", "may_close": True},
        {"key": "lever", "label": "Lever", "may_close": True},
        {"key": "ashby", "label": "Ashby", "may_close": True},
        {"key": "pinpoint", "label": "Pinpoint", "may_close": False},
        {"key": "teamtailor", "label": "Teamtailor", "may_close": False},
        {"key": "workable", "label": "Workable", "may_close": False},
    ]
    assert [item["key"] for item in answer.json()["ats_kinds"]] == list(ATS_KINDS)


def test_ats_kinds_come_from_the_adapter_list(
    client: TestClient, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read at call time from ADAPTERS: a changed list changes the answer, no second list."""
    first = adapters.ADAPTERS[0]
    renamed = AdapterInfo(**{**first.__dict__, "label": "Made-up Label"})
    monkeypatch.setattr(adapters, "ADAPTERS", (adapters.ADAPTERS[1], renamed))

    kinds = client.get("/api/meta").json()["ats_kinds"]

    assert kinds == [
        {"key": "lever", "label": "Lever", "may_close": True},
        {"key": "greenhouse", "label": "Made-up Label", "may_close": True},
    ]


def test_may_close_comes_from_the_feeds_rules_in_config(
    client: TestClient, config_dir: Path
) -> None:
    """Read from sources.yaml feeds at call time (the same value confirm-feed answers): flipping
    two rules in the file flips the answer, so the page never needs a list of its own."""
    path = config_dir / "sources.yaml"
    text = path.read_text(encoding="utf-8")
    for old, new in (
        (
            "greenhouse: {empty_is_proof: true,  may_close: true}",
            "greenhouse: {empty_is_proof: true,  may_close: false}",
        ),
        (
            "pinpoint:   {empty_is_proof: false, may_close: false}",
            "pinpoint:   {empty_is_proof: false, may_close: true}",
        ),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")

    kinds = client.get("/api/meta").json()["ats_kinds"]

    assert {item["key"]: item["may_close"] for item in kinds} == {
        "greenhouse": False,
        "lever": True,
        "ashby": True,
        "pinpoint": True,
        "teamtailor": False,
        "workable": False,
    }
    assert {kind: rule.may_close for kind, rule in load_sources().feeds.items()} == {
        item["key"]: item["may_close"] for item in kinds
    }


def test_a_broken_sources_file_is_500_with_the_file_name_only(
    client: TestClient, config_dir: Path
) -> None:
    (config_dir / "sources.yaml").write_text("feeds: [made-up\n", encoding="utf-8")
    answer = client.get("/api/meta")
    assert (answer.status_code, answer.json()) == (
        500,
        {"detail": "config/sources.yaml is missing or invalid."},
    )
