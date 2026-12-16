"""CLI parse-resume prints counts only."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import Engine

from jobhunter.cli import main
from jobhunter.config import Settings


def test_parse_resume_prints_counts_only(
    engine: Engine,
    master_pdf: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("jobhunter.cli.get_engine", lambda: engine)
    assert main(["parse-resume"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Parsed resume: 2 education")
    assert "Asha" not in out


def test_parse_resume_missing_file(
    engine: Engine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("jobhunter.cli.get_engine", lambda: engine)
    assert main(["parse-resume"]) == 1
    assert "master_resume.pdf" in capsys.readouterr().out
