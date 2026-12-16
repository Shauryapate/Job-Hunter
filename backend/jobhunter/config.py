"""Application settings (.env, prefix JH_) and YAML config loaders."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from jobhunter import __version__

_SQLITE_PREFIX = "sqlite:///"


def find_project_root() -> Path:
    """Return the folder that holds pyproject.toml (searching upward from this file)."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = find_project_root()


def get_version() -> str:
    """The app version (jobhunter.__version__, kept equal to pyproject.toml by a test)."""
    return __version__


def _absolute(path: Path) -> Path:
    return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _is_relative_sqlite_file(url: str) -> bool:
    if not url.startswith(_SQLITE_PREFIX):
        return False
    target = url[len(_SQLITE_PREFIX) :]
    return bool(target) and not target.startswith(":memory:") and not Path(target).is_absolute()


class Settings(BaseSettings):
    """Runtime settings. Secrets are SecretStr and never appear in repr."""

    model_config = SettingsConfigDict(
        env_prefix="JH_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///data/jobhunter.db"
    data_dir: Path = Path("data")
    config_dir: Path = Path("config")
    groq_api_key: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY")
    gemini_api_key: SecretStr | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]
    default_user_id: int = 1

    @model_validator(mode="after")
    def _resolve_paths(self) -> Settings:
        """Make paths absolute (against the project root) and create the data folder."""
        self.data_dir = _absolute(self.data_dir)
        self.config_dir = _absolute(self.config_dir)
        if "database_url" not in self.model_fields_set:
            self.database_url = _SQLITE_PREFIX + (self.data_dir / "jobhunter.db").as_posix()
        elif _is_relative_sqlite_file(self.database_url):
            relative = Path(self.database_url[len(_SQLITE_PREFIX) :])
            self.database_url = _SQLITE_PREFIX + _absolute(relative).as_posix()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings (cached)."""
    return Settings()


class ConfigFileError(ValueError):
    """A config file exists but cannot be used. The message names the file, never its content."""


def _yaml_position(error: yaml.YAMLError) -> str:
    mark = getattr(error, "problem_mark", None)
    if mark is None:
        return ""
    return f" (line {mark.line + 1}, column {mark.column + 1})"


def load_yaml_config(name: str) -> dict[str, Any]:
    """Read config/<name>.yaml from the configured config folder."""
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError(f"Invalid config name: {name!r}")
    path = get_settings().config_dir / f"{name}.yaml"
    try:
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except UnicodeDecodeError:
        raise ConfigFileError(f"Config file {path.name} is not UTF-8 text") from None
    except yaml.YAMLError as exc:
        raise ConfigFileError(
            f"Config file {path.name} is not valid YAML{_yaml_position(exc)}"
        ) from None
    if not isinstance(data, dict):
        raise ConfigFileError(f"Config file {path.name} must contain a mapping")
    return data
