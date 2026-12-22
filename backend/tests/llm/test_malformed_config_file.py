"""A broken config/llm.yaml must give a clear LLMConfigError, never a raw parser crash."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunter.config import ConfigFileError, Settings, get_settings, load_yaml_config
from jobhunter.llm import LLMConfigError, get_llm_router, load_llm_config
from tests.api.app_client import app_client

BAD_FILES = {
    "tab-indent": "providers:\n\tgroq: {}\n",
    "unclosed-bracket": "order: [groq, gemini\nretries: 2\n",
    "mismatched-brackets": "providers: {groq: [}\n",
    "binary-noise": "\x00\x01\x02: : :\n",
    "empty": "",
    "scalar": "just text\n",
}


def _write_bad_config(tmp_path: Path, text: str, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "llm.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(tmp_path))
    get_settings.cache_clear()


@pytest.mark.parametrize("name", ["empty", "scalar"])
def test_non_mapping_file_gives_config_error(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _write_bad_config(tmp_path, BAD_FILES[name], monkeypatch)
    with pytest.raises(LLMConfigError):
        load_llm_config()
    with pytest.raises(LLMConfigError):
        get_llm_router()


@pytest.mark.parametrize(
    "name", ["tab-indent", "unclosed-bracket", "mismatched-brackets", "binary-noise"]
)
def test_yaml_syntax_error_gives_config_error(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _write_bad_config(tmp_path, BAD_FILES[name], monkeypatch)
    with pytest.raises(LLMConfigError):
        load_llm_config()


def test_status_api_with_yaml_syntax_error_returns_clean_500(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_bad_config(tmp_path, BAD_FILES["unclosed-bracket"], monkeypatch)
    quiet = app_client(client.app, raise_server_exceptions=False)
    response = quiet.get("/api/status")
    assert response.status_code == 500
    assert response.json() == {"detail": "config/llm.yaml is missing or invalid."}


def test_status_api_with_invalid_values_returns_clean_500(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_bad_config(tmp_path, "providers: {}\norder: [groq]\nretries: 2\n", monkeypatch)
    response = client.get("/api/status")
    assert response.status_code == 500
    assert response.json() == {"detail": "config/llm.yaml is missing or invalid."}


@pytest.mark.parametrize("name", ["tab-indent", "unclosed-bracket", "mismatched-brackets"])
def test_yaml_syntax_error_names_the_file_and_line_but_not_the_content(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _write_bad_config(tmp_path, BAD_FILES[name], monkeypatch)
    with pytest.raises(ConfigFileError) as caught:
        load_yaml_config("llm")
    message = str(caught.value)
    assert "llm.yaml is not valid YAML (line " in message
    assert "groq" not in message
    assert str(tmp_path) not in message
    with pytest.raises(LLMConfigError) as wrapped:
        get_llm_router()
    assert "groq" not in str(wrapped.value)


def test_non_utf8_file_gives_config_error(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "llm.yaml").write_bytes(b"retries: \xff\xfe\n")
    monkeypatch.setenv("JH_CONFIG_DIR", str(tmp_path))
    get_settings.cache_clear()
    with pytest.raises(LLMConfigError, match="not UTF-8"):
        load_llm_config()


def test_missing_file_message_has_no_path(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JH_CONFIG_DIR", str(tmp_path / "nowhere"))
    get_settings.cache_clear()
    with pytest.raises(LLMConfigError) as caught:
        load_llm_config()
    assert str(caught.value) == "config/llm.yaml could not be read (FileNotFoundError)"
