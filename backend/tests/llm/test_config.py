"""config/llm.yaml loading and clear validation errors."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from jobhunter.config import Settings, get_settings
from jobhunter.llm.config import LLMConfigError, load_llm_config, parse_llm_config
from tests.llm.helpers import config_data


def test_real_config_file_is_valid(settings: Settings) -> None:
    config = load_llm_config()
    assert config.order == ["groq", "gemini"]
    assert config.providers["groq"].allow_personal is True
    assert config.providers["gemini"].allow_personal is False
    assert config.providers["groq"].models.for_task("write")


def test_for_task_picks_the_model() -> None:
    models = parse_llm_config(config_data()).providers["groq"].models
    assert models.for_task("extract") == "groq-small"
    assert models.for_task("write") == "groq-large"


def test_trailing_slash_is_removed() -> None:
    data = config_data()
    data["providers"]["groq"]["base_url"] = "https://api.groq.test/openai/v1/"
    assert parse_llm_config(data).providers["groq"].base_url.endswith("/v1")


def test_cache_defaults_to_enabled() -> None:
    data = config_data()
    del data["cache"]
    assert parse_llm_config(data).cache.enabled is True


def _break(path: list[str], value: Any) -> dict[str, Any]:
    data = config_data()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (_break(["providers", "groq", "base_url"], "http://x.test"), "providers.groq.base_url"),
        (_break(["providers", "groq", "daily_call_limit"], -1), "daily_call_limit"),
        (_break(["providers", "gemini", "timeout_seconds"], 0), "timeout_seconds"),
        (_break(["providers", "groq", "models"], {"extract": "m"}), "models.write"),
        (_break(["providers", "groq", "colour"], "blue"), "colour"),
        (_break(["providers", "openai"], config_data()["providers"]["groq"]), "openai"),
        (_break(["order"], ["groq", "groq"]), "more than once"),
        (_break(["order"], []), "order"),
        (_break(["retries"], "many"), "retries"),
        (_break(["backoff_seconds"], -2), "backoff_seconds"),
        (_break(["max_wait_seconds"], 0), "max_wait_seconds"),
        (_break(["max_wait_seconds"], 301), "max_wait_seconds"),
    ],
)
def test_invalid_config_names_the_problem(data: dict[str, Any], expected: str) -> None:
    with pytest.raises(LLMConfigError) as caught:
        parse_llm_config(data)
    assert "config/llm.yaml is invalid" in str(caught.value)
    assert expected in str(caught.value)


def test_max_wait_seconds_is_required() -> None:
    data = config_data()
    del data["max_wait_seconds"]
    with pytest.raises(LLMConfigError, match="max_wait_seconds: Field required"):
        parse_llm_config(data)


def test_real_config_caps_waits_at_30_seconds(settings: Settings) -> None:
    assert load_llm_config().max_wait_seconds == 30


def test_order_with_provider_missing_settings() -> None:
    data = config_data()
    del data["providers"]["gemini"]
    with pytest.raises(LLMConfigError, match="no settings: gemini"):
        parse_llm_config(data)


def test_missing_section_is_listed() -> None:
    data = config_data()
    del data["providers"]
    with pytest.raises(LLMConfigError, match="providers: Field required"):
        parse_llm_config(data)


def _use_config_dir(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JH_CONFIG_DIR", str(path))
    get_settings.cache_clear()


def test_missing_file_gives_clear_error(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_config_dir(tmp_path, monkeypatch)
    with pytest.raises(LLMConfigError, match="could not be read"):
        load_llm_config()


def test_file_that_is_not_a_mapping(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "llm.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    _use_config_dir(tmp_path, monkeypatch)
    with pytest.raises(LLMConfigError, match="could not be read"):
        load_llm_config()
