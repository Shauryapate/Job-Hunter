"""Reply text to validated model: fences, repair, clear errors."""

from __future__ import annotations

import pytest

from jobhunter.llm.json_tools import SchemaMismatch, loads_lenient, parse_model, strip_code_fences
from tests.llm.helpers import Job


@pytest.mark.parametrize(
    "text",
    [
        '{"title": "ML Engineer", "years": 2}',
        '```json\n{"title": "ML Engineer", "years": 2}\n```',
        '```\n{"title": "ML Engineer", "years": 2}\n```',
        '  ```JSON\n{"title": "ML Engineer", "years": 2}```  ',
        '{"title": "ML Engineer", "years": 2,',
        "{'title': 'ML Engineer', 'years': 2}",
        'Here it is: {"title": "ML Engineer", "years": 2}',
    ],
)
def test_parse_model_accepts_clean_fenced_and_repairable(text: str) -> None:
    assert parse_model(text, Job) == Job(title="ML Engineer", years=2)


def test_strip_code_fences_leaves_plain_text() -> None:
    assert strip_code_fences('  {"a": 1} ') == '{"a": 1}'


def test_garbage_becomes_empty() -> None:
    assert loads_lenient("not json at all") in ("", None)


def test_repair_library_crash_is_contained(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(_text: str) -> object:
        raise RecursionError("deep")

    monkeypatch.setattr("jobhunter.llm.json_tools.json_repair.loads", explode)
    assert loads_lenient("{bad") is None


def test_schema_mismatch_names_fields_but_not_values() -> None:
    secret_value = "SECRET-VALUE-42"
    with pytest.raises(SchemaMismatch) as caught:
        parse_model(f'{{"title": 5, "years": "{secret_value}"}}', Job)
    detail = caught.value.detail
    assert "title" in detail
    assert "years" in detail
    assert secret_value not in detail


def test_schema_mismatch_on_garbage() -> None:
    with pytest.raises(SchemaMismatch, match="<root>"):
        parse_model("total nonsense", Job)
