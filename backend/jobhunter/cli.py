"""Command line: python -m jobhunter.cli <command>."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

from alembic.config import Config

from alembic import command
from jobhunter.config import get_settings, get_version
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.resume import service
from jobhunter.resume.schema import FactsBank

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


# To add a command: write a handler and add one line here.
COMMANDS: dict[str, tuple[str, Callable[[argparse.Namespace], int]]] = {
    "migrate": ("Upgrade the database to the latest schema", _cmd_migrate),
    "parse-resume": ("Parse data/resume/master_resume.pdf into the facts bank", _cmd_parse_resume),
    "version": ("Print the version", _cmd_version),
}


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with one sub-command per COMMANDS entry."""
    parser = argparse.ArgumentParser(prog="jobhunter")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (help_text, handler) in COMMANDS.items():
        sub.add_parser(name, help=help_text).set_defaults(handler=handler)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit code."""
    args = build_parser().parse_args(argv)
    handler: Callable[[argparse.Namespace], int] = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
