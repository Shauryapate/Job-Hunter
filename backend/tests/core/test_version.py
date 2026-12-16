"""The app version has one home (jobhunter.__version__) and matches pyproject.toml."""

from __future__ import annotations

import tomllib

import jobhunter
from jobhunter.config import PROJECT_ROOT, get_version


def test_version_matches_pyproject() -> None:
    project = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert jobhunter.__version__ == project["project"]["version"]


def test_get_version_returns_the_package_version() -> None:
    assert get_version() == jobhunter.__version__
