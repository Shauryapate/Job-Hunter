"""CLI find-feeds and seed-fixes (design 4.8 and 5.2, T9).

find-feeds prints one line per probe, writes nothing to companies, jobs or job sources, holds
the run lock while it fetches (exit 2 when a run is going) and keeps the request cap per
company. seed-fixes prints the plan without a lock; --apply holds the run lock while it writes
and exits 2 during a run. Feeds and companies are made up; no request leaves the test.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from jobhunter import cli
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, JobSource, PipelineRun
from jobhunter.db.session import SessionLocal, ensure_default_user
from jobhunter.pipeline import seed_fixes
from jobhunter.pipeline.companies import sync_seeds
from jobhunter.pipeline.config import PipelineConfig, worst_press_seconds
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.run import RunInProgress, load_companies, load_run_config, start_run
from jobhunter.sources.base import (
    ATS_KINDS,
    AdapterInfo,
    AtsKind,
    CompanySpec,
    FeedAdapter,
    FeedProbe,
    FetchError,
    FetchResult,
    HttpGetter,
    Region,
)
from jobhunter.sources.http import PoliteClient
from tests.api.test_jobs_api import add_job
from tests.pipeline.test_run import write_config_dir
from tests.sources.conftest import FakeClock

KESTREL = {
    "name": "Kestrel Labs",
    "slug": "kestrel-labs",
    "careers_url": "https://kestrel.example/jobs",
}
ORION = {"name": "Orion Data", "slug": "orion-data", "careers_url": "https://orion.example/careers"}
TITLES = ["Senior Data Scientist at Kestrel", "ML Engineer at Kestrel", "Analyst at Kestrel"]


def feed_url(kind: str, token: str) -> str:
    return f"https://{token}.{kind}.example/feed"


@dataclass
class CountingFake:
    """A client with stats(): URL -> job count; an unknown URL raises http_404."""

    jobs: dict[str, int] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    closed: bool = False
    on_get: Callable[[str], None] | None = None

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if self.on_get is not None:
            self.on_get(url)
        if url not in self.jobs:
            raise FetchError("http_404", 404)
        return FetchResult(url=url, status=200, content_type="application/json", body=b"{}")

    def stats(self) -> Mapping[str, int]:
        return {"requests": len(self.calls)}

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeFeed:
    """A feed adapter whose probe makes `requests` requests to its one feed URL."""

    system: AtsKind
    jobs: dict[str, int]
    requests: int = 1

    @property
    def kind(self) -> AtsKind:
        return self.system

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        url = feed_url(self.system, token)
        try:
            for _ in range(self.requests):
                client.get(url)
        except FetchError as exc:
            if exc.kind == "http_404":
                return FeedProbe(
                    system=self.system,
                    token=token,
                    status="not_found",
                    error_kind="board_not_found",
                )
            return FeedProbe(system=self.system, token=token, status="unsure", error_kind=exc.kind)
        count = self.jobs[url]
        return FeedProbe(
            system=self.system,
            token=token,
            status="found" if count else "empty",
            job_count=count,
            board_name="Kestrel Labs" if count else None,
            sample_titles=TITLES if count else [],
        )


def _info(kind: AtsKind) -> AdapterInfo:
    def unused(*_args: Any) -> Any:
        raise AssertionError("not used by the feed check")

    return AdapterInfo(
        kind=kind,
        label=kind.title(),
        make=unused,
        board_from_url=unused,
        job_from_url=unused,
        is_feed_url=unused,
        board_page_url=lambda token, _region: f"https://{token}.{kind}.example/",
        candidates=lambda slug: list(dict.fromkeys((slug, slug.replace("-", "")))),
    )


@dataclass
class Finder:
    """What the CLI got instead of the real adapters and client."""

    client: CountingFake
    feeds: dict[AtsKind, FakeFeed]
    made_clients: int = 0


@pytest.fixture
def finder(
    settings: Settings, engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Finder:
    folder = write_config_dir(tmp_path / "config", [KESTREL, ORION])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    client = CountingFake()
    state = Finder(client=client, feeds={kind: FakeFeed(kind, client.jobs) for kind in ATS_KINDS})
    infos = [_info(kind) for kind in ATS_KINDS]

    def parts(_cfg: PipelineConfig) -> tuple[Sequence[AdapterInfo], dict[AtsKind, FeedAdapter]]:
        return infos, dict(state.feeds)  # type: ignore[arg-type]

    def make(_cfg: PipelineConfig) -> CountingFake:
        state.made_clients += 1
        return state.client

    monkeypatch.setattr(cli, "finder_parts", parts)
    monkeypatch.setattr(cli, "make_finder_client", make)
    return state


def runs(db: Session) -> list[PipelineRun]:
    db.expire_all()
    return list(db.scalars(select(PipelineRun).order_by(PipelineRun.id)))


def snapshot(db: Session) -> list[dict[str, Any]]:
    """Every column of every company row, plus the job and job-source counts."""
    db.expire_all()
    rows = [
        {column.key: getattr(row, column.key) for column in inspect(Company).column_attrs}
        for row in db.scalars(select(Company).order_by(Company.id))
    ]
    jobs = db.scalar(select(func.count(Job.id)))
    sources = db.scalar(select(func.count(JobSource.id)))
    return [*rows, {"jobs": jobs, "job_sources": sources}]


def store_seeds(db: Session) -> None:
    ensure_default_user(db, 1)
    sync_seeds(db, 1, load_companies())
    db.commit()


def company(db: Session, slug: str) -> Company:
    db.expire_all()
    row = db.scalar(select(Company).where(Company.slug == slug))
    assert row is not None
    return row


# ---------------------------------------------------------------- find-feeds


def test_find_feeds_prints_one_line_per_probe_and_stops_at_the_first_found(
    finder: Finder, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    finder.client.jobs[feed_url("lever", "kestrel-labs")] = 3
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "kestrel-labs  greenhouse  kestrel-labs  not_found",
        "kestrel-labs  greenhouse  kestrellabs  not_found",
        'kestrel-labs  lever  kestrel-labs  found  3 jobs  board "Kestrel Labs"',
    ]
    assert finder.client.calls == [
        feed_url("greenhouse", "kestrel-labs"),
        feed_url("greenhouse", "kestrellabs"),
        feed_url("lever", "kestrel-labs"),
    ]
    assert finder.client.closed


def test_find_feeds_leaves_one_finished_dry_cli_run_row(finder: Finder, db: Session) -> None:
    assert cli.main(["find-feeds", "--only", "kestrel-labs", "orion-data"]) == 0
    [run] = runs(db)
    assert (run.trigger, run.dry_run, run.status) == ("cli", True, "ok")
    assert run.only == ["kestrel-labs", "orion-data"] and run.finished_at is not None


def every_column(db: Session) -> dict[str, list[dict[str, Any]]]:
    """Every column of every row of companies, jobs and job_sources."""
    db.expire_all()
    return {
        model.__tablename__: [
            {column.key: getattr(row, column.key) for column in inspect(model).column_attrs}
            for row in db.scalars(select(model).order_by(model.id))
        ]
        for model in (Company, Job, JobSource)
    }


def test_find_feeds_writes_nothing_to_companies_jobs_or_job_sources(
    finder: Finder, db: Session
) -> None:
    """Hard rule 7 (H1, CLI entry): a found board is only shown; the owner confirms it in the
    app. The database holds companies, open jobs and their sources (one read by a run for the
    company), so "unchanged" covers every column of the three tables."""
    store_seeds(db)
    kestrel = company(db, "kestrel-labs")
    kestrel.detected_system = "custom"
    kestrel.check_status = "needs_manual_check"
    kestrel.last_error_kind = "no_jobs_found"
    db.commit()
    for n in (1, 2):
        add_job(
            db,
            kind="careers_page",
            company_id=kestrel.id,
            company_name="Kestrel Labs",
            url=f"https://kestrel.example/jobs/{n}",
            canonical_url=f"https://kestrel.example/jobs/{n}",
        )
    add_job(db, company_id=company(db, "orion-data").id)
    sources = db.scalars(select(JobSource)).all()
    sources[0].meta = {"read_for": kestrel.id}
    db.commit()
    finder.client.jobs[feed_url("greenhouse", "kestrel-labs")] = 5
    before = every_column(db)
    assert [len(rows) for rows in before.values()] == [2, 3, 3]

    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0

    assert finder.client.calls == [feed_url("greenhouse", "kestrel-labs")]  # it found a board
    assert every_column(db) == before


def test_the_hinted_system_is_tried_first(
    finder: Finder, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    store_seeds(db)
    row = company(db, "orion-data")
    row.detected_system = "teamtailor"
    db.commit()
    finder.client.jobs[feed_url("teamtailor", "orion-data")] = 2
    assert cli.main(["find-feeds", "--only", "orion-data"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        'orion-data  teamtailor  orion-data  found  2 jobs  board "Kestrel Labs"'
    ]


def test_several_companies_each_get_their_own_lines(
    finder: Finder, capsys: pytest.CaptureFixture[str]
) -> None:
    finder.client.jobs[feed_url("greenhouse", "kestrel-labs")] = 1
    finder.client.jobs[feed_url("greenhouse", "orion-data")] = 0
    finder.client.jobs[feed_url("greenhouse", "oriondata")] = 4
    assert cli.main(["find-feeds", "--only", "kestrel-labs,orion-data"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        'kestrel-labs  greenhouse  kestrel-labs  found  1 jobs  board "Kestrel Labs"',
        "orion-data  greenhouse  orion-data  empty  0 jobs",
        'orion-data  greenhouse  oriondata  found  4 jobs  board "Kestrel Labs"',
    ]


def test_a_run_in_progress_exits_2_and_sends_no_request(
    finder: Finder, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    """Hard rule 5 (H7, CLI entry): one fetcher at a time."""
    ensure_default_user(db, 1)
    start_run(db, 1, "manual", False, None, datetime.now(UTC))
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 2
    assert capsys.readouterr().out == "A run is already in progress.\n"
    assert finder.client.calls == [] and finder.made_clients == 0
    assert len(runs(db)) == 1


def test_find_feeds_holds_the_run_lock_while_it_fetches(
    finder: Finder, engine: Engine, db: Session
) -> None:
    """Hard rule 5 (H7, CLI entry): no run can start while a probe is fetching."""
    refused: list[bool] = []

    def try_to_start(_url: str) -> None:
        with SessionLocal(bind=engine) as other:
            try:
                start_run(other, 1, "manual", False, None, datetime.now(UTC))
            except RunInProgress:
                refused.append(True)
            else:
                refused.append(False)

    finder.client.on_get = try_to_start
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0
    assert refused and all(refused)
    assert [run.status for run in runs(db)] == ["ok"]


def test_the_lock_never_goes_stale_during_a_call_with_several_slow_companies(
    finder: Finder, engine: Engine, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hard rule 5: one fetcher at a time. Config only makes sure that the check of one company
    ends before its lock is stale, so the call refreshes the heartbeat before each company.
    Three companies each take a little less than the longest press: when the third is checked,
    the call is older than run.stale_minutes, and still no run can start."""
    aster = {"name": "Aster Labs", "slug": "aster-labs", "careers_url": "https://aster.example/j"}
    write_config_dir(get_settings().config_dir, [KESTREL, ORION, aster])
    cfg = load_run_config().sources
    stale = timedelta(minutes=cfg.run.stale_minutes)
    slow = worst_press_seconds(cfg.http, cfg.finder) - 5
    clock = FakeClock()
    monkeypatch.setattr(cli, "SystemClock", lambda: clock)
    started = clock.now()
    ages: list[timedelta] = []

    def expect_lock_held() -> None:
        with SessionLocal(bind=engine) as other:
            lock = other.scalar(select(PipelineRun).where(PipelineRun.status == "running"))
            assert lock is not None and clock.now() - lock.heartbeat_at < stale
            with pytest.raises(RunInProgress):
                start_run(
                    other,
                    1,
                    "manual",
                    False,
                    None,
                    clock.now(),
                    stale_minutes=cfg.run.stale_minutes,
                )

    def slow_answer(_url: str) -> None:
        ages.append(clock.now() - started)
        expect_lock_held()
        clock.advance(slow)  # past finder.max_seconds, so each company sends one request
        expect_lock_held()

    finder.client.on_get = slow_answer
    assert cli.main(["find-feeds", "--only", "kestrel-labs", "orion-data", "aster-labs"]) == 0

    assert len(ages) == 3 and ages[-1] > stale
    [run] = runs(db)
    assert (run.status, run.finished_at) == ("ok", clock.now())


def test_the_lock_is_released_when_the_finder_fails(
    finder: Finder, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unexpected error during the feed check still ends the lock row (the lock is free
    again) and marks it "failed", as the app routes do; the error still ends the command."""

    def broken(_cfg: PipelineConfig) -> CountingFake:
        raise RuntimeError("client could not be made")

    working = cli.make_finder_client
    monkeypatch.setattr(cli, "make_finder_client", broken)
    with pytest.raises(RuntimeError):
        cli.main(["find-feeds", "--only", "kestrel-labs"])
    assert [run.status for run in runs(db)] == ["failed"]
    assert all(run.finished_at is not None for run in runs(db))
    monkeypatch.setattr(cli, "make_finder_client", working)
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0  # the lock was released
    assert [run.status for run in runs(db)] == ["failed", "ok"]


def test_the_request_cap_holds_per_company(
    finder: Finder, capsys: pytest.CaptureFixture[str]
) -> None:
    """Design 4.2: at most finder.max_requests (30) requests per company, robots and hops
    included; each company gets its own budget, and the rest is "request limit"."""
    for feed in finder.feeds.values():
        feed.requests = 4  # the most one probe may use
    for kind in ATS_KINDS:  # every board answers empty, so no probe stops the press
        for token in ("kestrel-labs", "kestrellabs", "orion-data", "oriondata"):
            finder.client.jobs[feed_url(kind, token)] = 0
    assert cli.main(["find-feeds", "--only", "kestrel-labs", "orion-data"]) == 0
    lines = capsys.readouterr().out.splitlines()
    limits = load_run_config().sources.finder
    cap = limits.max_requests
    for slug in ("kestrel-labs", "orion-data"):
        own = [line for line in lines if line.startswith(f"{slug}  ")]
        tokens = (slug, slug.replace("-", ""))
        sent = [url for url in finder.client.calls if url.split("//")[1].split(".")[0] in tokens]
        assert len(own) == limits.max_probes == 12
        assert len(sent) <= cap
        assert own[-1].endswith("unsure  (request limit)")
        assert sum("request limit" in line for line in own) == limits.max_probes - cap // 4
    assert len(finder.client.calls) == 2 * 4 * (cap // 4)


@pytest.mark.parametrize(
    ("only", "message"),
    [
        ([","], "--only needs 1 to 10 company slugs.\n"),
        ([f"co-{n}" for n in range(11)], "--only needs 1 to 10 company slugs.\n"),
        (["nope"], "Unknown company: nope\n"),
    ],
)
def test_bad_only_exits_1_and_sends_no_request(
    finder: Finder,
    db: Session,
    capsys: pytest.CaptureFixture[str],
    only: list[str],
    message: str,
) -> None:
    assert cli.main(["find-feeds", "--only", *only]) == 1
    assert capsys.readouterr().out == message
    assert finder.client.calls == [] and runs(db) == []


def set_finder_limit(key: str, value: int) -> None:
    """Change one finder limit in the test's own config/sources.yaml."""
    path = get_settings().config_dir / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["finder"][key] = value
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_the_slug_limit_comes_from_finder_max_slugs(
    finder: Finder, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    """Design 4.8: at most finder.max_slugs companies per call (10 in the shipped file)."""
    assert load_run_config().sources.finder.max_slugs == 10
    set_finder_limit("max_slugs", 1)
    assert cli.main(["find-feeds", "--only", "kestrel-labs", "orion-data"]) == 1
    assert capsys.readouterr().out == "--only needs 1 to 1 company slugs.\n"
    assert finder.client.calls == [] and runs(db) == []
    assert cli.main(["find-feeds", "--only", "orion-data"]) == 0


def test_the_client_is_closed_after_a_failing_company(
    finder: Finder, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The finder client is closed in a finally: an error on the second company still closes
    it, and the lock row is finished, as "failed" (an unexpected error)."""
    real_find = cli.find_feeds

    def find_or_fail(slug: str, *args: Any, **kwargs: Any) -> list[Any]:
        if slug == "orion-data":
            raise RuntimeError("made-up failure")
        return real_find(slug, *args, **kwargs)

    monkeypatch.setattr(cli, "find_feeds", find_or_fail)
    with pytest.raises(RuntimeError):
        cli.main(["find-feeds", "--only", "kestrel-labs", "orion-data"])
    assert finder.client.calls and finder.client.closed
    assert [run.status for run in runs(db)] == ["failed"]


def test_only_is_required(finder: Finder) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(["find-feeds"])
    assert raised.value.code == 2


def test_find_feeds_prints_no_titles_and_no_links(
    finder: Finder, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    finder.client.jobs[feed_url("greenhouse", "kestrel-labs")] = 3
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 0
    text = capsys.readouterr().out + caplog.text
    assert not any(title in text for title in TITLES)
    assert "http" not in text


def test_a_broken_config_exits_1(finder: Finder, capsys: pytest.CaptureFixture[str]) -> None:
    (get_settings().config_dir / "sources.yaml").write_text("feeds: [", encoding="utf-8")
    assert cli.main(["find-feeds", "--only", "kestrel-labs"]) == 1
    assert "config/sources.yaml" in capsys.readouterr().out
    assert finder.client.calls == []


def test_the_real_finder_parts_list_every_feed_kind_in_registry_order(
    settings: Settings,
) -> None:
    cfg = load_run_config()  # the real config/ folder
    infos, adapters = cli.finder_parts(cfg)
    assert tuple(info.kind for info in infos) == ATS_KINDS
    assert tuple(adapters) == ATS_KINDS
    assert all(callable(getattr(adapter, "probe", None)) for adapter in adapters.values())


GH_BOARD = "https://boards-api.greenhouse.io/v1/boards/kestrel-labs"


class JsonWeb:
    """A fake web: URL -> JSON body; an unknown URL answers 404. Records every URL."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if url not in self.routes:
            raise FetchError("http_404", 404)
        body = json.dumps(self.routes[url]).encode()
        return FetchResult(url=url, status=200, content_type="application/json", body=body)


def test_the_real_finder_parts_check_titles_against_the_roles(settings: Settings) -> None:
    """The adapters from the real finder_parts get the real role check (roles.yaml): a
    Greenhouse read opens only the job whose title is in a role family."""
    cfg = load_run_config()
    wanted, other = "Senior Data Scientist", "Office Manager"
    assert role_family(wanted, cfg.roles) is not None
    assert role_family(other, cfg.roles) is None
    jobs = [
        {"id": n, "title": title, "absolute_url": f"https://kestrel.example/jobs/{n}"}
        for n, title in ((1, wanted), (2, other))
    ]
    web = JsonWeb(
        {f"{GH_BOARD}/jobs": {"jobs": jobs}}
        | {f"{GH_BOARD}/jobs/{job['id']}?content=true": job for job in jobs}
    )
    _infos, adapters = cli.finder_parts(cfg)
    spec = CompanySpec(
        slug="kestrel-labs", name="Kestrel Labs", ats="greenhouse", ats_token="kestrel-labs"
    )

    result = adapters["greenhouse"].fetch(spec, web)

    assert sorted(job.title for job in result.jobs) == [other, wanted]
    assert f"{GH_BOARD}/jobs/1?content=true" in web.calls
    assert f"{GH_BOARD}/jobs/2?content=true" not in web.calls


def test_the_real_finder_client_uses_the_finder_limits(settings: Settings) -> None:
    cfg = load_run_config()
    client = cli.make_finder_client(cfg)
    assert isinstance(client, PoliteClient)
    try:
        assert client._cfg.max_redirects == cfg.sources.finder.max_redirects
        assert client._cfg.max_retries == cfg.sources.finder.max_retries
    finally:
        client.close()


# ---------------------------------------------------------------- seed-fixes


def write_fixes(fixes: list[dict[str, Any]]) -> None:
    text = yaml.safe_dump({"fixes": fixes}, sort_keys=False)
    (get_settings().config_dir / "seed_fixes.yaml").write_text(text, encoding="utf-8")


FIXES = [
    {
        "slug": "kestrel-labs",
        "field": "careers_url",
        "was": "https://kestrel.example/jobs",
        "now": "https://kestrel.example/jobs/open",
        "why": "made-up test fix",
    },
    {
        "slug": "orion-data",
        "field": "careers_url",
        "was": "https://orion.example/careers",
        "now": "https://orion.example/careers/all",
        "why": "made-up test fix",
    },
    {"slug": "nova-ghost", "field": "ats", "was": "oracle", "now": "oraclecloud", "why": "test"},
]


@pytest.fixture
def seeded(finder: Finder, db: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    """Stored seeds, the owner's own edit of orion-data, and no network at all."""
    store_seeds(db)
    orion = company(db, "orion-data")
    orion.careers_url = "https://orion.example/my-own-link"
    db.commit()
    write_fixes(FIXES)

    def no_client(_cfg: PipelineConfig) -> CountingFake:
        raise AssertionError("seed-fixes never makes a client")

    monkeypatch.setattr(cli, "make_client", no_client)
    monkeypatch.setattr(cli, "make_finder_client", no_client)
    return db


PLAN_LINES = [
    "apply         kestrel-labs careers_url",
    "owner_changed orion-data careers_url",
    "missing       nova-ghost ats",
    "Fixes: 3 (apply 1, missing 1, owner_changed 1)",
]


def test_seed_fixes_prints_the_plan_and_writes_nothing_without_a_lock(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(seeded)
    assert cli.main(["seed-fixes"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        *PLAN_LINES,
        "Nothing written. Run with --apply to write the fixes marked apply.",
    ]
    assert snapshot(seeded) == before and runs(seeded) == []


def test_the_plan_alone_works_during_a_run(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    start_run(seeded, 1, "manual", False, None, datetime.now(UTC))
    assert cli.main(["seed-fixes"]) == 0
    assert capsys.readouterr().out.splitlines()[:4] == PLAN_LINES


def test_apply_writes_only_the_apply_fixes_and_finishes_its_lock_row(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    kestrel = company(seeded, "kestrel-labs")
    kestrel.check_status = "ok"
    kestrel.detected_system = "custom"
    seeded.commit()
    assert cli.main(["seed-fixes", "--apply"]) == 0
    assert capsys.readouterr().out.splitlines() == [*PLAN_LINES, "Fixes written: 1."]
    kestrel = company(seeded, "kestrel-labs")
    assert kestrel.careers_url == "https://kestrel.example/jobs/open"
    assert (kestrel.check_status, kestrel.detected_system) == ("unverified", None)
    assert company(seeded, "orion-data").careers_url == "https://orion.example/my-own-link"
    [run] = runs(seeded)
    assert (run.trigger, run.dry_run, run.status) == ("cli", True, "ok")


def test_apply_twice_writes_nothing_the_second_time(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["seed-fixes", "--apply"]) == 0
    assert cli.main(["seed-fixes", "--apply"]) == 0
    out = capsys.readouterr().out
    assert "done          kestrel-labs careers_url" in out
    assert out.rstrip().endswith("Fixes written: 0.")


def test_apply_during_a_run_exits_2_and_writes_nothing(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    """H7, seed-fixes entry: a run writes the same rows, so --apply waits for it."""
    start_run(seeded, 1, "manual", False, None, datetime.now(UTC))
    before = snapshot(seeded)
    assert cli.main(["seed-fixes", "--apply"]) == 2
    assert capsys.readouterr().out == "A run is already in progress.\n"
    assert snapshot(seeded) == before and len(runs(seeded)) == 1


def test_apply_holds_the_run_lock_while_it_writes(
    seeded: Session, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused: list[bool] = []
    real_apply = seed_fixes.apply

    def apply(session: Session, planned: Sequence[seed_fixes.PlannedFix]) -> int:
        with SessionLocal(bind=engine) as other:
            try:
                start_run(other, 1, "manual", False, None, datetime.now(UTC))
            except RunInProgress:
                refused.append(True)
            else:
                refused.append(False)
        return real_apply(session, planned)

    monkeypatch.setattr(seed_fixes, "apply", apply)
    assert cli.main(["seed-fixes", "--apply"]) == 0
    assert refused == [True]


def test_a_failed_apply_writes_nothing_and_releases_the_lock(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(session: Session, planned: Sequence[seed_fixes.PlannedFix]) -> int:
        company(session, "kestrel-labs").careers_url = "https://kestrel.example/half-written"
        session.flush()
        raise RuntimeError("disk full")

    monkeypatch.setattr(seed_fixes, "apply", broken)
    with pytest.raises(RuntimeError):
        cli.main(["seed-fixes", "--apply"])
    assert company(seeded, "kestrel-labs").careers_url == "https://kestrel.example/jobs"
    assert [run.status for run in runs(seeded)] == ["failed"]


def test_a_broken_fixes_file_exits_1_with_the_file_name(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    (get_settings().config_dir / "seed_fixes.yaml").write_text("fixes: [", encoding="utf-8")
    assert cli.main(["seed-fixes", "--apply"]) == 1
    assert "config/seed_fixes.yaml" in capsys.readouterr().out
    assert runs(seeded) == []


def test_the_shipped_fixes_file_plans_27_fixes(
    finder: Finder, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    """config/seed_fixes.yaml as shipped loads through the CLI; no made-up row matches it."""
    shipped = Path(__file__).resolve().parents[3] / "config" / "seed_fixes.yaml"
    target = get_settings().config_dir / "seed_fixes.yaml"
    target.write_text(shipped.read_text(encoding="utf-8"), encoding="utf-8")
    assert cli.main(["seed-fixes"]) == 0
    assert "Fixes: 27 (missing 27)" in capsys.readouterr().out


# ---------------------------------------------------------------- lock age from config


def stale_config(minutes: int) -> None:
    path = get_settings().config_dir / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["run"]["stale_minutes"] = minutes
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def live_run(db: Session, minutes_old: int) -> PipelineRun:
    ensure_default_user(db, 1)
    then = datetime.now(UTC) - timedelta(minutes=minutes_old)
    return start_run(db, 1, "schedule", False, None, then, stale_minutes=60)


COMMANDS = {
    "find-feeds": ["find-feeds", "--only", "kestrel-labs"],
    "seed-fixes --apply": ["seed-fixes", "--apply"],
}


def database_for(command: str, request: pytest.FixtureRequest) -> Session:
    """seed-fixes needs its fix list and stored seeds (the `seeded` fixture, which also forbids
    any client); find-feeds needs only the finder fakes."""
    fixture = "seeded" if command.startswith("seed-fixes") else "db"
    session: Session = request.getfixturevalue(fixture)
    return session


@pytest.mark.parametrize("command", COMMANDS)
def test_a_run_younger_than_the_configured_stale_minutes_keeps_the_lock(
    finder: Finder,
    capsys: pytest.CaptureFixture[str],
    request: pytest.FixtureRequest,
    command: str,
) -> None:
    """With run.stale_minutes 60, a live run whose heartbeat is 20
    minutes old still holds the lock: exit 2, no request, nothing written, the run untouched
    (the old code age of 15 minutes marked it abandoned)."""
    seeded = database_for(command, request)
    stale_config(60)
    live = live_run(seeded, 20)
    before = snapshot(seeded)

    assert cli.main(COMMANDS[command]) == 2

    assert capsys.readouterr().out == "A run is already in progress.\n"
    assert finder.client.calls == [] and snapshot(seeded) == before
    assert [(run.id, run.status) for run in runs(seeded)] == [(live.id, "running")]


@pytest.mark.parametrize("command", COMMANDS)
def test_a_run_older_than_the_configured_stale_minutes_is_abandoned(
    finder: Finder, request: pytest.FixtureRequest, command: str
) -> None:
    """Control: at 61 minutes the run is past run.stale_minutes (60), so the command marks it
    abandoned, takes the lock and finishes its own row."""
    seeded = database_for(command, request)
    stale_config(60)
    live = live_run(seeded, 61)

    assert cli.main(COMMANDS[command]) == 0

    assert [(run.id, run.status) for run in runs(seeded)] == [(live.id, "abandoned"), (2, "ok")]


def test_apply_with_a_broken_sources_file_exits_1_and_writes_nothing(
    seeded: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    """--apply needs run.stale_minutes for its lock; a broken config/sources.yaml stops it
    before the lock, naming the file. The plan alone does not need that file."""
    (get_settings().config_dir / "sources.yaml").write_text("- not a mapping\n", encoding="utf-8")
    before = snapshot(seeded)

    assert cli.main(["seed-fixes", "--apply"]) == 1

    assert capsys.readouterr().out.startswith("config/sources.yaml could not be read")
    assert snapshot(seeded) == before and runs(seeded) == []
    assert cli.main(["seed-fixes"]) == 0
