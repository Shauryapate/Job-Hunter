"""Code rule: model names live in config/llm.yaml, never as string literals in code."""

from __future__ import annotations

import ast
from typing import Any

import yaml

from tests.hard_rules.common import BACKEND_SRC, ROOT, source_files


def model_ids(config: dict[str, Any]) -> set[str]:
    """Every model name in the providers section of the llm config."""
    names: set[str] = set()
    for provider in config.get("providers", {}).values():
        names.update(str(value) for value in provider.get("models", {}).values())
    return names


def literals_with_models(source: str, models: set[str]) -> list[str]:
    """Model names found inside string literals of python source."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found += [m for m in models if m in node.value]
    return sorted(set(found))


def test_scanner_self_test() -> None:
    models = {"vendor/model-a", "tiny-model"}
    assert literals_with_models("x = 'vendor/model-a'", models) == ["vendor/model-a"]
    assert literals_with_models("x = f'use tiny-model now'", models) == ["tiny-model"]
    assert literals_with_models("def f(): return 'groq'", models) == []
    assert literals_with_models("tiny_model = 1", models) == []


def test_model_ids_are_read_from_config() -> None:
    config = yaml.safe_load((ROOT / "config" / "llm.yaml").read_text(encoding="utf-8"))
    assert len(model_ids(config)) >= 3


def test_no_model_name_in_source_literals() -> None:
    config = yaml.safe_load((ROOT / "config" / "llm.yaml").read_text(encoding="utf-8"))
    models = model_ids(config)
    problems = {}
    for path in source_files(BACKEND_SRC, (".py",)):
        found = literals_with_models(path.read_text(encoding="utf-8"), models)
        if found:
            problems[str(path.relative_to(BACKEND_SRC))] = found
    assert problems == {}
