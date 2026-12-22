"""CLI run-pipeline and sync-companies (ARCHITECTURE 12.6): exit codes, and output that holds
counts and codes, never page text. The feeds are made up and read through a FakeGetter."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from jobhunter import cli
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, PipelineRun
from jobhunter.db.session import ensure_default_user
from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.run import start_run
from tests.pipeline.test_run import (
    ACME,
    GH,
    GLOBEX,
    LEVER,
    SECRET_TEXT,
    FakeGetter,
    gh_job,
    lever_job,
    write_config_dir,
)


@pytest.fixture
def getter(
    settings: Settings,
    engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> FakeGetter:
    folder = write_config_dir(tmp_path / "config", [ACME, GLOBEX])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    fake = FakeGetter()
    fake.json(GH.format("acme"), {"jobs": [gh_job(1, "Data Scientist"), gh_job(2, "Sales Lead")]})
    fake.json(LEVER.format("globex", 0, 100), [lever_job("g-1", "Data Analyst")])

    def make(_cfg: PipelineConfig) -> FakeGetter:
        return fake

    monkeypatch.setattr(cli, "make_client", make)
    return fake


def count(db: Session, model: type[Job] | type[Company] | type[PipelineRun]) -> int:
    db.expire_all()
    return int(db.scalar(select(func.count(model.id))) or 0)


def test_run_pipeline_prints_counts_and_exits_0(
    getter: FakeGetter, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["run-pipeline"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Run 1: ok\n")
    assert "Companies: 2 (2 ok, 0 need a manual check, 0 failed)" in out
    assert "  greenhouse: companies 1, fetched 2, kept 1, new 1" in out
    assert "  lever: companies 1, fetched 1, kept 1, new 1" in out
    assert "Total: fetched 3, kept 2, skipped 1, new 2, closed 0" in out
    assert "Errors" not in out
    assert SECRET_TEXT not in out and "Data Scientist" not in out
    assert getter.closed and count(db, Job) == 2
    assert db.scalar(select(PipelineRun.trigger)) == "cli"


def test_partial_exits_0_and_lists_errors_by_kind(
    getter: FakeGetter, capsys: pytest.CaptureFixture[str]
) -> None:
    getter.fail(LEVER.format("globex", 0, 100), "http_5xx")
    assert cli.main(["run-pipeline"]) == 0
    out = capsys.readouterr().out
    assert "Run 1: partial" in out and "Errors: http_5xx 1" in out


def test_a_company_that_needs_a_manual_check_is_counted_apart_and_the_run_is_ok(
    getter: FakeGetter, capsys: pytest.CaptureFixture[str]
) -> None:
    getter.fail(LEVER.format("globex", 0, 100), "too_large")
    assert cli.main(["run-pipeline"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Run 1: ok\n")
    assert "Companies: 2 (1 ok, 1 need a manual check, 0 failed)" in out


def test_failed_exits_1(getter: FakeGetter, capsys: pytest.CaptureFixture[str]) -> None:
    getter.fail(GH.format("acme"), "timeout")
    getter.fail(LEVER.format("globex", 0, 100), "timeout")
    assert cli.main(["run-pipeline"]) == 1
    assert "Errors: timeout 2" in capsys.readouterr().out


def test_a_run_in_progress_exits_2(
    getter: FakeGetter, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    ensure_default_user(db, 1)
    start_run(db, 1, "manual", False, None, datetime.now(UTC))
    assert cli.main(["run-pipeline"]) == 2
    assert capsys.readouterr().out == "A run is already in progress.\n"
    assert getter.calls == []


def test_dry_run_and_only(
    getter: FakeGetter, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["run-pipeline", "--dry-run", "--only", "globex-labs"]) == 0
    out = capsys.readouterr().out
    assert "(dry run, nothing stored)" in out and "new 1" in out
    assert getter.calls == [LEVER.format("globex", 0, 100)]
    assert count(db, Job) == 0 and count(db, Company) == 0 and count(db, PipelineRun) == 1


@pytest.mark.parametrize(
    "only",
    [
        ["acme-analytics,globex-labs"],
        ["acme-analytics", "globex-labs"],
        ["ACME-analytics, globex-labs"],
    ],
)
def test_only_takes_commas_or_spaces(getter: FakeGetter, db: Session, only: list[str]) -> None:
    assert cli.main(["run-pipeline", "--only", *only]) == 0
    db.expire_all()
    assert db.scalar(select(PipelineRun.only)) == ["acme-analytics", "globex-labs"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--only", "nope"], "Unknown company: nope\n"),
        (["--only", ","], "--only needs at least one company slug.\n"),
    ],
)
def test_bad_only_exits_1(
    getter: FakeGetter, capsys: pytest.CaptureFixture[str], args: list[str], message: str
) -> None:
    assert cli.main(["run-pipeline", *args]) == 1
    assert capsys.readouterr().out == message
    assert getter.calls == []


def test_a_broken_config_exits_1_with_the_file_name(
    getter: FakeGetter, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    (get_settings().config_dir / "companies.yaml").write_text("companies: [", encoding="utf-8")
    assert cli.main(["run-pipeline"]) == 1
    assert cli.main(["sync-companies"]) == 1
    out = capsys.readouterr().out
    assert out.count("config/companies.yaml") == 2 and getter.calls == []


def test_sync_companies_prints_how_many(
    getter: FakeGetter, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["sync-companies"]) == 0
    assert cli.main(["sync-companies"]) == 0
    assert capsys.readouterr().out == "Added 2 new companies.\nAdded 0 new companies.\n"
    assert count(db, Company) == 2 and getter.calls == []


def test_the_real_client_factory_makes_a_polite_client(settings: Settings) -> None:
    from jobhunter.pipeline.run import load_run_config
    from jobhunter.sources.http import PoliteClient

    client = cli.make_client(load_run_config())  # the real config/ folder
    try:
        assert isinstance(client, PoliteClient)
    finally:
        client.close()  # type: ignore[attr-defined]
