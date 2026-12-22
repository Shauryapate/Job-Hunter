"""A duplicate fact id cannot hide an invented fact (QC phase 0, B2b). Made-up resume only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.resume import service
from jobhunter.resume.schema import Bullet, FactsBank
from tests.api.app_client import put_facts

INVENTED = "Led a team of 40 engineers across 3 countries."


def _parse(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/resume/parse")
    assert response.status_code == 200, response.text
    return dict(response.json())


def _fact_texts(facts: dict[str, Any]) -> list[str]:
    bank = FactsBank.model_validate(facts)
    return [fact.text for fact in bank.iter_facts()]


def test_put_with_duplicate_fact_id_is_422_naming_only_the_id(
    client: TestClient, master_pdf: Path
) -> None:
    before = _parse(client)
    facts = json.loads(json.dumps(before["facts"]))
    bullets = facts["experience"][0]["bullets"]
    bullets.insert(0, {**bullets[0], "text": INVENTED, "numbers": [], "terms": []})
    response = put_facts(client, facts)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert [d["msg"] for d in detail] == [f"duplicate fact id: {bullets[0]['id']}"]
    assert all(set(d) == {"loc", "msg"} for d in detail)
    assert INVENTED not in response.text
    assert not [text for text in _fact_texts(before["facts"]) if text in response.text]
    assert client.get("/api/resume").json()["facts"] == before["facts"]


def test_save_facts_checks_every_fact_not_the_last_of_each_id(
    client: TestClient, master_pdf: Path, db: Session, settings: Settings
) -> None:
    """A bank that skipped validation still has its hidden invented bullet flagged."""
    _parse(client)
    row = service.get_master(db, settings.default_user_id)
    assert row is not None
    bank = FactsBank.model_validate(row.facts)
    real = bank.experience[0].bullets[0]
    invented = Bullet(id=real.id, kind="bullet", text=INVENTED)
    bank.experience[0].bullets.insert(0, invented)  # list edits are not re-validated
    saved = service.save_facts(db, settings.default_user_id, bank)
    assert service.UNGROUNDED_WARNING.format(fact_id=real.id) in saved.parse_warnings
