"""Turn LLM reply text into a validated Pydantic model."""

from __future__ import annotations

import json
import re
from typing import Any

import json_repair
from pydantic import BaseModel, ValidationError

_FENCE = re.compile(r"^\s*```[A-Za-z0-9_-]*[ \t]*\n?(.*?)\n?```\s*$", re.DOTALL)
_MAX_ERRORS = 10


class SchemaMismatch(ValueError):
    """The reply could not be turned into the schema. detail says why (no input values)."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def strip_code_fences(text: str) -> str:
    """Remove a surrounding ```json ... ``` fence, if there is one."""
    match = _FENCE.match(text)
    return match.group(1).strip() if match else text.strip()


def loads_lenient(text: str) -> Any:
    """Parse JSON; on failure fall back to json_repair. Garbage becomes "" or None."""
    cleaned = strip_code_fences(text)
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    try:
        return json_repair.loads(cleaned)
    except Exception:  # the repair library must never crash a run
        return None


def describe_errors(error: ValidationError) -> str:
    """Field paths and messages only. Input values are left out on purpose."""
    parts = []
    for item in error.errors()[:_MAX_ERRORS]:
        location = ".".join(str(piece) for piece in item["loc"]) or "<root>"
        parts.append(f"{location}: {item['msg']}")
    return "; ".join(parts)


def parse_model[T: BaseModel](text: str, schema: type[T]) -> T:
    """Parse, repair if needed, and validate. Raises SchemaMismatch."""
    data = loads_lenient(text)
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise SchemaMismatch(describe_errors(exc)) from None
