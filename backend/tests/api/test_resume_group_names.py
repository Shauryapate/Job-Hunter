"""A skill group name is a fact and is grounded on save (QC phase 0, N1). Made-up resume only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from jobhunter.resume import service
from tests.api.app_client import put_facts

INVENTED = "Kubernetes Certified Administrator"


def _parse(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/resume/parse")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _put(client: TestClient, facts: dict[str, Any]) -> dict[str, Any]:
    response = put_facts(client, facts)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_an_invented_group_name_is_flagged_like_an_invented_bullet(
    client: TestClient, master_pdf: Path
) -> None:
    before = _parse(client)
    assert before["parse_warnings"] == []
    facts = json.loads(json.dumps(before["facts"]))
    group = facts["skills"][0]
    original = group["name"]
    group["name"] = INVENTED
    saved = _put(client, facts)
    warning = service.UNGROUNDED_WARNING.format(fact_id=f"{group['id']}.name")
    assert saved["parse_warnings"] == [warning]
    assert "not found in the PDF" in warning
    assert saved["facts"]["skills"][0]["name"] == INVENTED  # saved but flagged, as for bullets

    group["name"] = original
    assert _put(client, facts)["parse_warnings"] == []


def test_a_group_name_made_of_two_source_lines_is_flagged(
    client: TestClient, master_pdf: Path
) -> None:
    facts = json.loads(json.dumps(_parse(client)["facts"]))
    first, second = facts["skills"][0], facts["skills"][1]
    first["name"] = f"{first['name']} {second['name']}"
    warning = service.UNGROUNDED_WARNING.format(fact_id=f"{first['id']}.name")
    assert _put(client, facts)["parse_warnings"] == [warning]


def test_the_skill_group_json_shape_is_unchanged(client: TestClient, master_pdf: Path) -> None:
    """ARCHITECTURE 7.1: skills: [ { id, name, items: [Fact] } ]; the name stays a string."""
    groups = _parse(client)["facts"]["skills"]
    assert groups
    for group in groups:
        assert set(group) == {"id", "name", "items"}
        assert isinstance(group["name"], str) and group["name"]
        assert all(set(item) == {"id", "kind", "text"} for item in group["items"])
