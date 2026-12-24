"""Command line: python -m jobhunter.cli <command>."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from alembic import command
from jobhunter.config import get_settings, get_version
from jobhunter.db.models import Company
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.pipeline import seed_fixes
from jobhunter.pipeline.companies import runnable_slugs, sync_seeds
from jobhunter.pipeline.config import PipelineConfig, PipelineConfigError
from jobhunter.pipeline.feed_finder import (
    FinderProbe,
    feed_hint,
    find_feeds,
    finder_http_config,
)
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.run import (
    LockStatus,
    RunConfigError,
    RunInProgress,
    RunSummary,
    finish_lock_run,
    load_companies,
    load_run_config,
    load_sources,
    refresh_lock_run,
    run_pipeline,
    start_run,
)
from jobhunter.resume import service
from jobhunter.resume.schema import FactsBank
from jobhunter.sources.adapters import ADAPTERS
from jobhunter.sources.base import AdapterInfo, AtsKind, FeedAdapter, HttpGetter, SystemClock
from jobhunter.sources.http import PoliteClient

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
RUN_GOING = "A run is already in progress."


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
        print(RUN_GOING)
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


def make_finder_client(cfg: PipelineConfig) -> PoliteClient:
    """The feed check's polite client: no retries, at most 2 redirects (tests replace this)."""
    cache_dir = get_settings().data_dir / "cache" / "http"
    return PoliteClient(finder_http_config(cfg.sources), cache_dir, SystemClock())


def finder_parts(
    cfg: PipelineConfig,
) -> tuple[Sequence[AdapterInfo], dict[AtsKind, FeedAdapter]]:
    """The adapter list and one adapter per feed kind for the feed check (tests replace this)."""
    roles = cfg.roles

    def title_matches(text: str) -> bool:
        return role_family(text, roles) is not None

    adapters = {info.kind: info.make(cfg.sources, title_matches) for info in ADAPTERS}
    return ADAPTERS, adapters


def _probe_line(slug: str, probe: FinderProbe) -> str:
    """slug, system, token, status, job count, board name and the reason. No titles."""
    parts = [slug, probe.system, probe.token, probe.status]
    if probe.job_count is not None:
        parts.append(f"{probe.job_count}{'+' if probe.more else ''} jobs")
    if probe.board_name:
        parts.append(f'board "{probe.board_name}"')
    reason = probe.note or probe.error_kind
    if probe.status == "unsure" and reason:
        parts.append(f"({reason})")
    return "  ".join(parts)


def _hints(
    session: Session, user_id: int, cfg: PipelineConfig, slugs: list[str]
) -> dict[str, str | None]:
    """The feed kind each company already hints at: its stored row, else its seed."""
    hints = {seed.slug: feed_hint(seed.ats, None) for seed in cfg.companies.companies}
    rows = session.scalars(
        select(Company).where(Company.user_id == user_id, Company.slug.in_(slugs))
    )
    for row in rows:
        hints[row.slug] = feed_hint(row.ats, row.detected_system)
    return {slug: hints.get(slug) for slug in slugs}


def _cmd_find_feeds(args: argparse.Namespace) -> int:
    """Try each company's slug on the official feeds and print what each answered.

    Writes nothing to companies, jobs or job sources (hard rule 7: the owner confirms a board in
    the app). Holds the run lock while it fetches, so no run fetches at the same time.
    """
    try:
        cfg = load_run_config()
    except RunConfigError as error:
        print(error)
        return 1
    slugs = _slugs(args.only) or []
    most = cfg.sources.finder.max_slugs
    if not 1 <= len(slugs) <= most:
        print(f"--only needs 1 to {most} company slugs.")
        return 1
    user_id = get_settings().default_user_id
    with _session() as session:
        ensure_default_user(session, user_id)
        unknown = sorted(set(slugs) - runnable_slugs(session, user_id, cfg.companies))
        if unknown:
            print(f"Unknown company: {', '.join(unknown)}")
            return 1
        hints = _hints(session, user_id, cfg, slugs)
        clock = SystemClock()
        try:
            run = start_run(
                session,
                user_id,
                "cli",
                True,
                slugs,
                clock.now(),
                stale_minutes=cfg.sources.run.stale_minutes,
            )
        except RunInProgress:
            print(RUN_GOING)
            return 2
        status: LockStatus = "ok"  # a crash of the feed check ends it "failed", as the routes do
        try:
            _find_and_print(
                cfg, slugs, hints, clock, lambda: refresh_lock_run(session, run, clock.now())
            )
        except Exception:
            status = "failed"
            raise
        finally:
            finish_lock_run(session, run, clock.now(), status=status)
    return 0


def _find_and_print(
    cfg: PipelineConfig,
    slugs: list[str],
    hints: dict[str, str | None],
    clock: SystemClock,
    keep_lock: Callable[[], None],
) -> None:
    """One find_feeds call per slug, so the request cap holds per company.

    keep_lock refreshes the lock row's heartbeat before each company: the config only makes sure
    that the check of one company ends before the lock is stale.
    """
    infos, adapters = finder_parts(cfg)
    client = make_finder_client(cfg)
    try:
        for slug in slugs:
            keep_lock()
            probes = find_feeds(
                slug, infos, adapters, client, cfg.sources.finder, clock=clock, hint=hints[slug]
            )
            for probe in probes:
                print(_probe_line(slug, probe))
    finally:
        client.close()


def _print_plan(planned: Sequence[seed_fixes.PlannedFix]) -> None:
    """One line per fix (status, slug, field), then the count per status. No values."""
    for item in planned:
        print(f"{item.status:<13} {item.fix.slug} {item.fix.field}")
    counts = Counter(item.status for item in planned)
    summary = ", ".join(f"{status} {count}" for status, count in sorted(counts.items()))
    print(f"Fixes: {len(planned)}" + (f" ({summary})" if summary else ""))


def _cmd_seed_fixes(args: argparse.Namespace) -> int:
    """Print what each seed fix would do; with --apply, write the `apply` ones.

    No network. The plan alone only reads, so it needs no lock. --apply holds the run lock (a
    run writes the same rows) and exits 2 while a run is going, writing nothing.
    """
    try:
        fixes = seed_fixes.load_seed_fixes().fixes
    except PipelineConfigError as error:
        print(error)
        return 1
    user_id = get_settings().default_user_id
    with _session() as session:
        ensure_default_user(session, user_id)
        if not args.apply:
            _print_plan(seed_fixes.plan(session, user_id, fixes))
            print("Nothing written. Run with --apply to write the fixes marked apply.")
            return 0
        try:
            stale_minutes = load_sources().run.stale_minutes  # the lock's age rule, as a run's
        except RunConfigError as error:
            print(error)
            return 1
        clock = SystemClock()
        try:
            run = start_run(
                session, user_id, "cli", True, None, clock.now(), stale_minutes=stale_minutes
            )
        except RunInProgress:
            print(RUN_GOING)
            return 2
        try:
            planned = seed_fixes.plan(session, user_id, fixes)
            _print_plan(planned)
            written = seed_fixes.apply(session, planned)
            session.commit()
        except Exception:
            session.rollback()
            finish_lock_run(session, run, clock.now(), status="failed")
            raise
        finish_lock_run(session, run, clock.now())
    print(f"Fixes written: {written}.")
    return 0


def _add_run_pipeline_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="read everything, store nothing")
    parser.add_argument(
        "--only", nargs="+", metavar="SLUG", help="only these companies (comma or space separated)"
    )


def _add_find_feeds_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="SLUG",
        required=True,
        help="1 to finder.max_slugs companies (comma or space separated)",
    )


def _add_seed_fixes_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--apply", action="store_true", help="write the fixes marked apply (default: only print)"
    )


_OPTIONS: dict[str, Callable[[argparse.ArgumentParser], None]] = {
    "run-pipeline": _add_run_pipeline_options,
    "find-feeds": _add_find_feeds_options,
    "seed-fixes": _add_seed_fixes_options,
}


# To add a command: write a handler and add one line here.
COMMANDS: dict[str, tuple[str, Callable[[argparse.Namespace], int]]] = {
    "find-feeds": ("Look for companies' official job feeds (writes nothing)", _cmd_find_feeds),
    "migrate": ("Upgrade the database to the latest schema", _cmd_migrate),
    "parse-resume": ("Parse data/resume/master_resume.pdf into the facts bank", _cmd_parse_resume),
    "run-pipeline": ("Fetch jobs from the watchlist now", _cmd_run_pipeline),
    "seed-fixes": ("Show (or --apply) the fixes in config/seed_fixes.yaml", _cmd_seed_fixes),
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
        add_options = _OPTIONS.get(name)
        if add_options is not None:
            add_options(command_parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit code."""
    args = build_parser().parse_args(argv)
    handler: Callable[[argparse.Namespace], int] = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
