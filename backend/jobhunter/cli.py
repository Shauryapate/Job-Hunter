"""Command line: python -m jobhunter.cli <command>."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from alembic.config import Config
from sqlalchemy.orm import Session

from alembic import command
from jobhunter.config import get_settings, get_version
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.pipeline.companies import runnable_slugs, sync_seeds
from jobhunter.pipeline.config import PipelineConfig
from jobhunter.pipeline.run import (
    RunConfigError,
    RunInProgress,
    RunSummary,
    load_companies,
    load_run_config,
    run_pipeline,
)
from jobhunter.resume import service
from jobhunter.resume.schema import FactsBank
from jobhunter.sources.base import HttpGetter, SystemClock
from jobhunter.sources.http import PoliteClient

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def alembic_config(database_url: str | None = None) -> Config:
    """Alembic config. Without a url, env.py reads it from the settings."""
    config = Config(str(ALEMBIC_INI))
    if database_url:
        config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def _cmd_migrate(_args: argparse.Namespace) -> int:
    command.upgrade(alembic_config(get_settings().database_url), "head")
    print("Database is up to date.")
    return 0


def _cmd_version(_args: argparse.Namespace) -> int:
    print(get_version())
    return 0


def _cmd_parse_resume(_args: argparse.Namespace) -> int:
    user_id = get_settings().default_user_id
    with SessionLocal(bind=get_engine()) as session:
        ensure_default_user(session, user_id)
        try:
            row = service.parse_and_store(session, user_id, service.master_pdf_path())
        except service.ResumeError as error:
            print(error)
            return 1
        bank = FactsBank.model_validate(row.facts)
        print(
            f"Parsed resume: {len(bank.education)} education, {len(bank.experience)} experience, "
            f"{len(bank.projects)} projects, {len(bank.skills)} skill groups, "
            f"{len(row.parse_warnings)} warnings."
        )
    return 0


def _session() -> Session:
    return SessionLocal(bind=get_engine())


def make_client(cfg: PipelineConfig) -> HttpGetter:
    """The polite client of one CLI run (tests replace this function)."""
    cache_dir = get_settings().data_dir / "cache" / "http"
    return PoliteClient(cfg.sources.http, cache_dir, SystemClock())


def _slugs(values: Sequence[str] | None) -> list[str] | None:
    """--only a,b c -> ["a", "b", "c"] (None when not given)."""
    if values is None:
        return None
    slugs = [part.strip().lower() for value in values for part in value.split(",")]
    return list(dict.fromkeys(slug for slug in slugs if slug))


def _print_summary(summary: RunSummary) -> None:
    """Counts per source kind and errors by kind. Never page text."""
    totals = summary.totals
    label = " (dry run, nothing stored)" if summary.dry_run else ""
    print(f"Run {summary.run_id}: {summary.status}{label}")
    print(
        f"Companies: {totals['companies']} ({totals['companies_ok']} ok, "
        f"{totals['companies_needs_check']} need a manual check, "
        f"{totals['companies_failed']} failed)"
    )
    for kind, counts in sorted(summary.by_source.items()):
        print(
            f"  {kind}: companies {counts['companies']}, fetched {counts['fetched']}, "
            f"kept {counts['kept']}, new {counts['new']}, updated {counts['updated']}, "
            f"merged {counts['merged']}, closed {counts['closed']}"
        )
    skipped = totals["skipped_role"] + totals["skipped_location"]
    print(
        f"Total: fetched {totals['fetched']}, kept {totals['kept']}, skipped {skipped}, "
        f"new {totals['new']}, closed {totals['closed']}"
    )
    by_kind = Counter(str(error["kind"]) for error in summary.errors)
    if by_kind:
        print("Errors: " + ", ".join(f"{kind} {count}" for kind, count in sorted(by_kind.items())))


def _cmd_run_pipeline(args: argparse.Namespace) -> int:
    try:
        cfg = load_run_config()
    except RunConfigError as error:
        print(error)
        return 1
    only = _slugs(args.only)
    if only == []:
        print("--only needs at least one company slug.")
        return 1
    user_id = get_settings().default_user_id
    with _session() as session:
        ensure_default_user(session, user_id)
        unknown = sorted(set(only or ()) - runnable_slugs(session, user_id, cfg.companies))
    if unknown:
        print(f"Unknown company: {', '.join(unknown)}")
        return 1
    client = make_client(cfg)
    try:
        summary = run_pipeline(
            _session, cfg, client, SystemClock(), user_id=user_id, dry_run=args.dry_run, only=only
        )
    except RunInProgress:
        print("A run is already in progress.")
        return 2
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()
    _print_summary(summary)
    return 1 if summary.status == "failed" else 0


def _cmd_sync_companies(_args: argparse.Namespace) -> int:
    try:
        seeds = load_companies()
    except RunConfigError as error:
        print(error)
        return 1
    user_id = get_settings().default_user_id
    with _session() as session:
        ensure_default_user(session, user_id)
        added = sync_seeds(session, user_id, seeds)
        session.commit()
    print(f"Added {added} new companies.")
    return 0


def _add_run_pipeline_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="read everything, store nothing")
    parser.add_argument(
        "--only", nargs="+", metavar="SLUG", help="only these companies (comma or space separated)"
    )


# To add a command: write a handler and add one line here.
COMMANDS: dict[str, tuple[str, Callable[[argparse.Namespace], int]]] = {
    "migrate": ("Upgrade the database to the latest schema", _cmd_migrate),
    "parse-resume": ("Parse data/resume/master_resume.pdf into the facts bank", _cmd_parse_resume),
    "run-pipeline": ("Fetch jobs from the watchlist now", _cmd_run_pipeline),
    "sync-companies": ("Add new seeds from config/companies.yaml", _cmd_sync_companies),
    "version": ("Print the version", _cmd_version),
}


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with one sub-command per COMMANDS entry."""
    parser = argparse.ArgumentParser(prog="jobhunter")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (help_text, handler) in COMMANDS.items():
        command_parser = sub.add_parser(name, help=help_text)
        command_parser.set_defaults(handler=handler)
        if name == "run-pipeline":
            _add_run_pipeline_options(command_parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit code."""
    args = build_parser().parse_args(argv)
    handler: Callable[[argparse.Namespace], int] = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
