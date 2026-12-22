from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunter.config import PROJECT_ROOT, Settings, get_settings, load_yaml_config


def test_test_settings_are_isolated(settings: Settings, tmp_path: Path) -> None:
    assert settings.env == "test"
    assert settings.database_url == "sqlite://"
    assert settings.groq_api_key is None
    assert settings.gemini_api_key is None
    assert settings.data_dir == tmp_path / "data"
    assert settings.data_dir.is_dir()
    assert get_settings() is settings


def test_env_override(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JH_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("JH_DEFAULT_USER_ID", "7")
    get_settings.cache_clear()
    assert get_settings().log_level == "DEBUG"
    assert get_settings().default_user_id == 7


def test_api_keys_read_without_prefix(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake_value")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_fake_value")
    get_settings.cache_clear()
    loaded = get_settings()
    assert loaded.groq_api_key is not None
    assert loaded.groq_api_key.get_secret_value() == "gsk_fake_value"
    assert loaded.gemini_api_key is not None
    assert loaded.gemini_api_key.get_secret_value() == "gem_fake_value"


def test_secrets_never_in_repr_or_str(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_super_secret")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_super_secret")
    get_settings.cache_clear()
    loaded = get_settings()
    for text in (repr(loaded), str(loaded), loaded.model_dump_json()):
        assert "super_secret" not in text


def test_relative_paths_resolve_against_project_root(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("JH_DATA_DIR")
    monkeypatch.delenv("JH_DATABASE_URL")
    monkeypatch.chdir(tmp_path)
    loaded = Settings(_env_file=None)
    assert loaded.config_dir == PROJECT_ROOT / "config"
    assert loaded.data_dir == PROJECT_ROOT / "data"
    assert loaded.database_url == "sqlite:///" + (PROJECT_ROOT / "data" / "jobhunter.db").as_posix()


def test_default_sqlite_url_follows_data_dir_and_dir_is_created(tmp_path: Path) -> None:
    target = tmp_path / "new" / "place"
    loaded = Settings(_env_file=None, data_dir=target)
    assert target.is_dir()
    assert loaded.database_url == "sqlite:///" + (target / "jobhunter.db").as_posix()


def test_relative_sqlite_url_resolves_against_project_root(tmp_path: Path) -> None:
    loaded = Settings(_env_file=None, data_dir=tmp_path, database_url="sqlite:///data/x.db")
    assert loaded.database_url == "sqlite:///" + (PROJECT_ROOT / "data" / "x.db").as_posix()


def test_memory_and_other_urls_are_untouched(tmp_path: Path) -> None:
    assert Settings(_env_file=None, data_dir=tmp_path, database_url="sqlite://").database_url == (
        "sqlite://"
    )
    url = "postgresql+psycopg://u:p@db:5432/jh"
    assert Settings(_env_file=None, data_dir=tmp_path, database_url=url).database_url == url


def test_load_yaml_config(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    (config_dir / "demo.yaml").write_text("a: 1\nb: [x, y]\n", encoding="utf-8")
    (config_dir / "bad.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(config_dir))
    get_settings.cache_clear()
    assert load_yaml_config("demo") == {"a": 1, "b": ["x", "y"]}
    with pytest.raises(ValueError, match="mapping"):
        load_yaml_config("bad")
    with pytest.raises(FileNotFoundError):
        load_yaml_config("missing")
    with pytest.raises(ValueError, match="Invalid"):
        load_yaml_config("../secret")


def test_real_llm_yaml_loads() -> None:
    assert "providers" in load_yaml_config("llm")


@pytest.mark.parametrize("bad", ["gsk_one\ngsk_two", "gsk with space", "gsk_été", "gsk_\x7f"])
def test_unusable_api_key_counts_as_not_set(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, bad: str
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", bad)
    monkeypatch.setenv("GEMINI_API_KEY", "gem_fine_value")
    get_settings.cache_clear()
    loaded = get_settings()
    assert loaded.groq_api_key is None
    assert loaded.gemini_api_key is not None
    assert "GROQ_API_KEY ignored: an API key must be printable ASCII without spaces" in caplog.text
    assert "gsk" not in caplog.text


def test_blank_api_key_is_not_set_and_not_logged(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    get_settings.cache_clear()
    assert get_settings().groq_api_key is None
    assert "ignored" not in caplog.text


def test_status_reports_an_unusable_key_as_not_configured(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_two\nlines")
    get_settings.cache_clear()
    body = client.get("/api/status").json()
    assert body["providers"]["groq"]["configured"] is False
