"""POST /api/companies/{id}/find-feed and /confirm-feed (design 4.4 to 4.8, ARCHITECTURE 12.5).

The contract: find-feed shows what each official feed answered and writes nothing to companies,
jobs or job sources (hard rule 7, H1); its only write is its own finished dry "manual" run row.
confirm-feed probes the posted board again and writes only the 5 fields (H2), refuses a board
without jobs (H3), and both hold the run lock while they fetch (H7). Every company, board and
job here is made up; no request leaves the test (fake adapters and a fake client).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from jobhunter.api import companies as companies_api
from jobhunter.api.companies import FeedFinder, get_feed_finder
from jobhunter.api.runs import get_run_worker
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Company, Job, JobSource, PipelineRun, User
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline.config import HttpConfig, SourcesConfig
from jobhunter.pipeline.feed_finder import finder_http_config
from jobhunter.pipeline.run import (
    RunInProgress,
    RunWorker,
    abandon_stale_runs,
    load_sources,
    start_run,
)
from jobhunter.pipeline.store import READ_FOR
from jobhunter.sources.adapters import BY_KIND
from jobhunter.sources.base import (
    ATS_KINDS,
    AdapterInfo,
    AtsKind,
    FeedAdapter,
    FeedProbe,
    FetchError,
    FetchResult,
    HttpGetter,
    OffFeedRedirect,
    Region,
    SystemClock,
)
from jobhunter.sources.http import PoliteClient
from tests.api.app_client import APP_BASE_URL, app_client
from tests.api.test_jobs_api import add_job
from tests.pipeline.test_run import write_config_dir
from tests.sources.conftest import FakeClock, FakeSite, public_resolve

SLUG = "kestrel-labs"
TITLES = ["Senior Data Scientist at Kestrel", "ML Engineer at Kestrel", "Analyst at Kestrel"]
IN_PROGRESS = "A run is already in progress."
BAD_TOKEN = "This board name is not valid for this hiring system."
NOT_CONFIRMABLE = "This board lists no jobs, so it cannot be confirmed."
FIVE = {"ats", "ats_token", "ats_region", "check_status", "last_error_kind"}


def feed_url(kind: str, token: str) -> str:
    return f"https://{token}.{kind}.example/feed"


# ---------------------------------------------------------------- fakes


@dataclass
class CountingFake:
    """The finder's client: URL -> job count; an unknown URL raises http_404."""

    jobs: dict[str, int] = field(default_factory=dict)
    moved: dict[str, str] = field(default_factory=dict)  # URL -> host of a refused hop
    calls: list[str] = field(default_factory=list)
    closed: int = 0
    on_get: Callable[[str], None] | None = None

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if self.on_get is not None:
            self.on_get(url)
        if url in self.moved:
            raise OffFeedRedirect(self.moved[url])
        if url not in self.jobs:
            raise FetchError("http_404", 404)
        return FetchResult(url=url, status=200, content_type="application/json", body=b"{}")

    def stats(self) -> Mapping[str, int]:
        return {"requests": len(self.calls)}

    def close(self) -> None:
        self.closed += 1


@dataclass
class FakeFeed:
    """A feed adapter whose probe asks its one feed URL. A token with "/" is a bad name."""

    system: AtsKind
    jobs: dict[str, int]

    @property
    def kind(self) -> AtsKind:
        return self.system

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        base: dict[str, Any] = {"system": self.system, "token": token, "region": region}
        if "/" in token:  # the adapter's token rule: refused before any request
            return FeedProbe(**base, status="unsure", error_kind="bad_url")
        url = feed_url(self.system, token)
        try:
            client.get(url)
        except FetchError as exc:
            if exc.kind == "http_404":
                return FeedProbe(**base, status="not_found", error_kind="board_not_found")
            return FeedProbe(**base, status="unsure", error_kind=exc.kind)
        count = self.jobs[url]
        return FeedProbe(
            **base,
            status="found" if count else "empty",
            job_count=count,
            board_name="Kestrel Labs" if count else None,
            sample_titles=TITLES if count else [],
        )


MATCHES: dict[AtsKind, Callable[[str], bool]] = {}  # the title rule each adapter was made with


def fake_info(kind: AtsKind, feeds: dict[AtsKind, FakeFeed]) -> AdapterInfo:
    def unused(*_args: Any) -> Any:
        raise AssertionError("not used by the feed check")

    def make(_cfg: SourcesConfig, matches: Callable[[str], bool]) -> FeedAdapter:
        MATCHES[kind] = matches
        return feeds[kind]  # type: ignore[return-value]

    return AdapterInfo(
        kind=kind,
        label=kind.title(),
        make=make,
        board_from_url=unused,
        job_from_url=unused,
        is_feed_url=unused,
        board_page_url=lambda token, _region: f"https://{token}.{kind}.example/",
        candidates=lambda slug: list(dict.fromkeys((slug, slug.replace("-", "")))),
    )


class FakeWorker(RunWorker):
    """The app's run worker with a chosen busy flag."""

    def __init__(self, busy: bool) -> None:
        super().__init__()
        self._fake_busy = busy

    @property
    def busy(self) -> bool:
        return self._fake_busy


@dataclass
class Finder:
    """What the routes got instead of the real adapters, client and clock."""

    client: CountingFake
    feeds: dict[AtsKind, FakeFeed]
    clock: FakeClock = field(default_factory=FakeClock)
    made: int = 0
    fail_make: bool = False
    http: list[HttpConfig] = field(default_factory=list)  # the settings of each client made


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = write_config_dir(tmp_path / "config", [])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def finder(app: FastAPI, config_dir: Path) -> Iterator[Finder]:
    client = CountingFake()
    state = Finder(client=client, feeds={kind: FakeFeed(kind, client.jobs) for kind in ATS_KINDS})
    infos = {kind: fake_info(kind, state.feeds) for kind in ATS_KINDS}

    def make(http: HttpConfig) -> CountingFake:
        if state.fail_make:
            raise RuntimeError("made-up client failure")
        state.made += 1
        state.http.append(http)
        return state.client

    app.dependency_overrides[get_feed_finder] = lambda: FeedFinder(
        infos=infos, make_client=make, clock=state.clock
    )
    yield state


@pytest.fixture
def kestrel(db: Session) -> Company:
    company = Company(
        user_id=1,
        name="Kestrel Labs",
        slug=SLUG,
        careers_url="https://kestrel.example/careers",
        ats="workday",
        ats_region="eu",
        detected_system="workday",
        check_status="needs_manual_check",
        last_error_kind="no_jobs_found",
        origin="seed",
    )
    db.add(company)
    db.commit()
    return company


def find(client: TestClient, company_id: int, **body: Any) -> Any:
    return client.post(f"/api/companies/{company_id}/find-feed", json=body)


def confirm(client: TestClient, company_id: int, **body: Any) -> Any:
    data = {"system": "greenhouse", "token": "kestrellabs", "region": "global"} | body
    return client.post(f"/api/companies/{company_id}/confirm-feed", json=data)


def runs(db: Session) -> list[PipelineRun]:
    db.expire_all()
    return list(db.scalars(select(PipelineRun).order_by(PipelineRun.id)))


def columns(db: Session, company_id: int) -> dict[str, Any]:
    db.expire_all()
    row = db.get(Company, company_id)
    assert row is not None
    return {attr.key: getattr(row, attr.key) for attr in inspect(Company).column_attrs}


def snapshot(db: Session) -> list[Any]:
    """Every column of every company row, plus every job and job-source row."""
    db.expire_all()
    companies = [
        {attr.key: getattr(row, attr.key) for attr in inspect(Company).column_attrs}
        for row in db.scalars(select(Company).order_by(Company.id))
    ]
    jobs = db.execute(select(Job.id, Job.status, Job.closed_at, Job.company_id)).all()
    sources = db.execute(
        select(JobSource.id, JobSource.closed_at, JobSource.missing_count, JobSource.meta)
    ).all()
    return [companies, [tuple(r) for r in jobs], [tuple(r) for r in sources]]


def other_users_company(db: Session) -> Company:
    db.add(User(id=2, display_name="Ravi Iyer"))
    db.flush()
    company = Company(user_id=2, name="Orion Data", slug="orion")
    db.add(company)
    db.commit()
    return company


def running_row(db: Session) -> PipelineRun:
    return start_run(db, 1, "manual", False, None, SystemClock().now())


def old_job(db: Session, company: Company, n: int, *, read_for: bool = True) -> Job:
    """An open careers-page job of this company that a run read for it."""
    job = add_job(
        db,
        kind="careers_page",
        company_id=company.id,
        url=f"https://kestrel.example/careers/{n}",
        canonical_url=f"https://kestrel.example/careers/{n}",
    )
    source = db.scalars(select(JobSource).where(JobSource.job_id == job.id)).one()
    source.meta = {READ_FOR: company.id} if read_for else {}
    db.commit()
    return job


# ---------------------------------------------------------------- find-feed


def test_find_feed_lists_the_probes_in_order_and_stops_at_the_first_found(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    finder.client.jobs[feed_url("lever", SLUG)] = 3

    answer = find(client, kestrel.id)

    assert answer.status_code == 200
    probes = answer.json()["probes"]
    assert [(p["system"], p["token"], p["status"]) for p in probes] == [
        ("greenhouse", SLUG, "not_found"),
        ("greenhouse", "kestrellabs", "not_found"),
        ("lever", SLUG, "found"),
    ]
    assert probes[2] == {
        "system": "lever",
        "token": SLUG,
        "region": "global",
        "status": "found",
        "job_count": 3,
        "more": False,
        "board_name": "Kestrel Labs",
        "sample_titles": TITLES,
        "board_url": f"https://{SLUG}.lever.example/",
        "error_kind": None,
        "note": None,
    }
    assert probes[0]["error_kind"] == "board_not_found" and probes[0]["job_count"] is None
    assert finder.client.calls == [
        feed_url("greenhouse", SLUG),
        feed_url("greenhouse", "kestrellabs"),
        feed_url("lever", SLUG),
    ]
    assert (finder.made, finder.client.closed) == (1, 1)


def test_find_feed_with_body_omitted_skip_is_the_same_as_an_empty_skip(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    answer = client.post(f"/api/companies/{kestrel.id}/find-feed", json={})
    assert answer.status_code == 200
    assert len(answer.json()["probes"]) == 12  # nothing found: every probe of the press


def test_look_further_skips_what_was_shown(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    finder.client.jobs[feed_url("greenhouse", SLUG)] = 2
    finder.client.jobs[feed_url("ashby", "kestrellabs")] = 1
    skip = [{"system": "greenhouse", "token": SLUG}]

    probes = find(client, kestrel.id, skip=skip).json()["probes"]

    assert [(p["system"], p["token"]) for p in probes] == [
        ("greenhouse", "kestrellabs"),
        ("lever", SLUG),
        ("lever", "kestrellabs"),
        ("ashby", SLUG),
        ("ashby", "kestrellabs"),
    ]
    assert feed_url("greenhouse", SLUG) not in finder.client.calls


def test_the_system_the_row_hints_at_is_tried_first(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    kestrel.detected_system = "workable"
    db.commit()
    finder.client.jobs[feed_url("workable", SLUG)] = 2

    probes = find(client, kestrel.id).json()["probes"]

    assert [(p["system"], p["status"]) for p in probes] == [("workable", "found")]


def test_a_redirect_off_the_feed_shows_its_note(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    finder.client.moved[feed_url("greenhouse", SLUG)] = "www.kestrel.example"

    probe = find(client, kestrel.id).json()["probes"][0]

    assert (probe["status"], probe["note"]) == ("unsure", "moved to www.kestrel.example")
    assert probe["error_kind"] == "board_not_found"


def test_find_feed_writes_nothing_but_its_own_finished_dry_run_row(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    """Hard rule 7 (H1): a found board is only shown. The owner confirms it, or not."""
    old_job(db, kestrel, 1)
    finder.client.jobs[feed_url("greenhouse", SLUG)] = 5
    before = snapshot(db)

    answer = find(client, kestrel.id)

    assert answer.json()["probes"][0]["status"] == "found"
    assert snapshot(db) == before
    [run] = runs(db)
    assert (run.trigger, run.dry_run, run.status, run.only) == ("manual", True, "ok", [SLUG])
    assert run.finished_at is not None and run.duration_ms is not None


def test_each_press_leaves_one_finished_row(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    assert find(client, kestrel.id).status_code == 200
    assert find(client, kestrel.id).status_code == 200
    assert [run.status for run in runs(db)] == ["ok", "ok"]


def test_find_feed_on_another_users_company_is_404(
    client: TestClient, finder: Finder, db: Session
) -> None:
    other = other_users_company(db)

    for company_id in (other.id, 9999):
        answer = find(client, company_id)
        assert answer.status_code == 404
        assert answer.json() == {"detail": "Company not found."}
    assert finder.client.calls == [] and runs(db) == []


def test_find_feed_on_a_removed_company_is_422(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    kestrel.watch = "removed"
    db.commit()

    answer = find(client, kestrel.id)

    assert answer.status_code == 422
    assert answer.json() == {"detail": "This company was removed. Add it back first."}
    assert finder.client.calls == [] and runs(db) == []


def test_find_feed_while_the_worker_runs_is_409(
    app: FastAPI, client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    """H7: the cheap check first (runner.busy is a property); no request, no row."""
    app.dependency_overrides[get_run_worker] = lambda: FakeWorker(busy=True)

    answer = find(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert finder.client.calls == [] and runs(db) == []


def test_find_feed_while_a_run_row_is_running_is_409(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    """H7: another process's run (the CLI) holds the lock: no request, the row untouched."""
    running = running_row(db)

    answer = find(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert finder.client.calls == []
    assert [(run.id, run.status) for run in runs(db)] == [(running.id, "running")]


def test_find_feed_holds_the_run_lock_while_it_fetches(
    client: TestClient, finder: Finder, engine: Engine, db: Session, kestrel: Company
) -> None:
    """H7: during a probe a run cannot start and a second press gets 409."""
    seen: list[Any] = []

    def during_probe(_url: str) -> None:
        if seen:
            return
        with SessionLocal(bind=engine) as other, pytest.raises(RunInProgress):
            start_run(other, 1, "schedule", False, None, finder.clock.now())
        second = app_client(client.app)  # type: ignore[arg-type]
        seen.append(find(second, kestrel.id))
        seen.append(confirm(second, kestrel.id))

    finder.client.on_get = during_probe

    assert find(client, kestrel.id).status_code == 200

    assert [(r.status_code, r.json()) for r in seen[:2]] == [(409, {"detail": IN_PROGRESS})] * 2
    assert [run.status for run in runs(db)] == ["ok"]


def test_the_lock_row_is_finished_when_the_press_fails(
    app: FastAPI, finder: Finder, db: Session, kestrel: Company
) -> None:
    finder.fail_make = True
    answer = find(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert answer.status_code == 500
    assert "made-up" not in answer.text
    [run] = runs(db)
    assert run.status != "running" and run.finished_at is not None


def test_find_feed_needs_the_app_header(
    app: FastAPI, finder: Finder, db: Session, kestrel: Company
) -> None:
    bare = TestClient(app, base_url=APP_BASE_URL)

    answer = bare.post(f"/api/companies/{kestrel.id}/find-feed", json={})

    assert (answer.status_code, answer.json()) == (403, {"detail": "Missing app header."})
    assert finder.client.calls == [] and runs(db) == []


@pytest.mark.parametrize(
    "body",
    [
        {"skip": [{"system": "workday", "token": SLUG}]},
        {"skip": [{"system": "lever", "token": ""}]},
        {"skip": [{"system": "lever"}]},
        {"skip": [{"system": "lever", "token": SLUG}] * 51},
        {"skip": [], "save": True},
    ],
)
def test_a_bad_find_feed_body_is_422(
    client: TestClient, finder: Finder, db: Session, kestrel: Company, body: dict[str, Any]
) -> None:
    answer = client.post(f"/api/companies/{kestrel.id}/find-feed", json=body)
    assert answer.status_code == 422
    assert finder.client.calls == [] and runs(db) == []


def test_a_broken_config_file_is_500_before_the_lock(
    client: TestClient, finder: Finder, config_dir: Path, db: Session, kestrel: Company
) -> None:
    (config_dir / "sources.yaml").write_text("- not a mapping\n", encoding="utf-8")

    for answer in (find(client, kestrel.id), confirm(client, kestrel.id)):
        assert answer.status_code == 500
        assert answer.json() == {"detail": "config/sources.yaml is missing or invalid."}
    assert finder.client.calls == [] and runs(db) == []


def test_the_feed_routes_log_no_titles_and_no_links(
    client: TestClient,
    finder: Finder,
    kestrel: Company,
    caplog: pytest.LogCaptureFixture,
) -> None:
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 3
    with caplog.at_level(logging.DEBUG):
        assert find(client, kestrel.id).status_code == 200
        assert confirm(client, kestrel.id).status_code == 200
    assert caplog.records
    for title in TITLES:
        assert title not in caplog.text
    assert "http" not in caplog.text and ".example/" not in caplog.text


# ---------------------------------------------------------------- confirm-feed


def test_confirm_writes_exactly_the_five_fields_and_answers_the_company(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    """H2: only ats, ats_token, ats_region, check_status, last_error_kind (updated_at aside)."""
    old_job(db, kestrel, 1)
    old_job(db, kestrel, 2)
    old_job(db, kestrel, 3, read_for=False)  # not read by a run for this company: not counted
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before, rows_before = columns(db, kestrel.id), snapshot(db)[1:]

    answer = confirm(client, kestrel.id)

    assert answer.status_code == 200
    after = columns(db, kestrel.id)
    assert {key for key in before if before[key] != after[key]} - {"updated_at"} == FIVE
    assert (after["ats"], after["ats_token"], after["ats_region"]) == (
        "greenhouse",
        "kestrellabs",
        "global",
    )
    assert (after["check_status"], after["last_error_kind"]) == ("unverified", None)
    assert snapshot(db)[1:] == rows_before  # jobs and job sources untouched, nothing closed
    body = answer.json()
    assert set(body) == {
        *("id", "name", "slug", "careers_url", "ats", "ats_token", "ats_region", "category"),
        *("cities", "origin", "watch", "check_status", "last_checked_at", "last_error_kind"),
        *("detected_system", "open_jobs", "old_open_jobs", "may_close"),
    }
    assert (body["ats"], body["ats_token"], body["detected_system"]) == (
        "greenhouse",
        "kestrellabs",
        "workday",
    )
    assert (body["open_jobs"], body["old_open_jobs"], body["may_close"]) == (3, 2, True)
    [run] = runs(db)
    assert (run.trigger, run.dry_run, run.status, run.only) == ("manual", True, "ok", [SLUG])


def finder_token(system: AtsKind) -> str:
    """The board name in the form the finder shows (Teamtailor is a teamtailor.com host)."""
    return "kestrellabs.teamtailor.com" if system == "teamtailor" else "kestrellabs"


@pytest.mark.parametrize("system", ATS_KINDS)
def test_confirm_answers_the_new_systems_close_rule(
    client: TestClient, finder: Finder, kestrel: Company, system: AtsKind
) -> None:
    token = finder_token(system)
    finder.client.jobs[feed_url(system, token)] = 1
    answer = confirm(client, kestrel.id, system=system, token=token)
    may_close = load_sources().feeds[system].may_close
    assert answer.status_code == 200 and answer.json()["may_close"] is may_close


def test_confirm_probes_again_exactly_the_posted_board(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    """It never trusts the browser's copy: one fresh probe of (system, token), nothing else."""
    finder.client.jobs[feed_url("ashby", "kestrel")] = 2

    assert confirm(client, kestrel.id, system="ashby", token="kestrel").status_code == 200

    assert finder.client.calls == [feed_url("ashby", "kestrel")]
    assert (finder.made, finder.client.closed) == (1, 1)


@pytest.mark.parametrize("answer_jobs", [0, None])
def test_a_board_without_jobs_is_never_confirmed(
    client: TestClient, finder: Finder, db: Session, kestrel: Company, answer_jobs: int | None
) -> None:
    """H3: an empty board (0) or one not there (no answer) is refused; the row is unchanged."""
    if answer_jobs is not None:
        finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = answer_jobs
    before = snapshot(db)

    answer = confirm(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert snapshot(db) == before
    assert [run.status for run in runs(db)] == ["ok"]


def test_an_unsure_board_is_never_confirmed(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    finder.client.moved[feed_url("greenhouse", "kestrellabs")] = "www.kestrel.example"
    before = snapshot(db)

    answer = confirm(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert snapshot(db) == before


def test_a_bad_board_name_is_422_without_a_request(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    before = snapshot(db)

    answer = confirm(client, kestrel.id, token="kestrel/labs")

    assert answer.status_code == 422
    assert answer.json() == {"detail": "This board name is not valid for this hiring system."}
    assert finder.client.calls == [] and snapshot(db) == before
    assert [run.status for run in runs(db)] == ["ok"]


@pytest.mark.parametrize(
    "body",
    [
        {"region": "eu"},  # the feed check reads global hosts only
        {"system": "workday"},
        {"system": "careers_page"},
        {"token": ""},
        {"token": "k" * 201},
        {"job_count": 4},
    ],
)
def test_a_bad_confirm_body_is_422(
    client: TestClient, finder: Finder, db: Session, kestrel: Company, body: dict[str, Any]
) -> None:
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    assert confirm(client, kestrel.id, **body).status_code == 422
    assert finder.client.calls == [] and runs(db) == []


def test_confirm_on_another_users_or_a_missing_company_is_404(
    client: TestClient, finder: Finder, db: Session
) -> None:
    other = other_users_company(db)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)

    for company_id in (other.id, 9999):
        assert confirm(client, company_id).status_code == 404
    assert snapshot(db) == before and finder.client.calls == [] and runs(db) == []


def test_confirm_on_a_removed_company_is_422(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    kestrel.watch = "removed"
    db.commit()
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)

    answer = confirm(client, kestrel.id)

    assert answer.status_code == 422
    assert snapshot(db) == before and finder.client.calls == [] and runs(db) == []


def test_confirm_while_the_worker_runs_is_409(
    app: FastAPI, client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    app.dependency_overrides[get_run_worker] = lambda: FakeWorker(busy=True)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)

    answer = confirm(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert snapshot(db) == before and finder.client.calls == [] and runs(db) == []


def test_confirm_while_a_run_row_is_running_is_409(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    running = running_row(db)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)

    answer = confirm(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert snapshot(db) == before and finder.client.calls == []
    assert [(run.id, run.status) for run in runs(db)] == [(running.id, "running")]


def test_confirm_holds_the_run_lock_while_it_probes(
    client: TestClient, finder: Finder, engine: Engine, db: Session, kestrel: Company
) -> None:
    seen: list[Any] = []

    def during_probe(_url: str) -> None:
        with SessionLocal(bind=engine) as other, pytest.raises(RunInProgress):
            start_run(other, 1, "schedule", False, None, finder.clock.now())
        seen.append(confirm(app_client(client.app), kestrel.id))  # type: ignore[arg-type]

    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    finder.client.on_get = during_probe

    assert confirm(client, kestrel.id).status_code == 200

    assert [(r.status_code, r.json()) for r in seen] == [(409, {"detail": IN_PROGRESS})]
    assert [run.status for run in runs(db)] == ["ok"]


def test_an_error_after_the_write_commits_nothing_and_finishes_the_lock_row(
    app: FastAPI,
    finder: Finder,
    db: Session,
    kestrel: Company,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = companies_api.confirm_feed

    def breaks_after_the_write(*args: Any) -> Any:
        real(*args)  # flushes the 5 fields
        raise RuntimeError("made-up failure after the write")

    monkeypatch.setattr(companies_api, "confirm_feed", breaks_after_the_write)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)

    answer = confirm(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert answer.status_code == 500 and "made-up" not in answer.text
    assert snapshot(db) == before
    [run] = runs(db)
    assert run.status == "failed" and run.finished_at is not None


def finish_fails(*_args: Any) -> None:
    raise OperationalError("UPDATE pipeline_runs", {}, Exception("made-up: database is locked"))


def test_a_failed_lock_finish_keeps_the_confirmed_board_and_answers_it(
    app: FastAPI,
    finder: Finder,
    db: Session,
    kestrel: Company,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The route commits the owner's board once it is known good, before the lock row's own
    write. If finishing the lock row then fails, the board is stored and the answer says so
    (200 with the saved board, not a 500 for a save that happened); the lock row stays running
    and is marked abandoned after run.stale_minutes."""
    monkeypatch.setattr(companies_api, "finish_lock_run", finish_fails)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = columns(db, kestrel.id)

    with caplog.at_level(logging.WARNING, logger="jobhunter.api.companies"):
        answer = confirm(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert answer.status_code == 200
    assert (answer.json()["ats"], answer.json()["ats_token"]) == ("greenhouse", "kestrellabs")
    after = columns(db, kestrel.id)
    assert {key for key in before if before[key] != after[key]} - {"updated_at"} == FIVE
    assert (after["ats"], after["ats_token"], after["ats_region"]) == (
        "greenhouse",
        "kestrellabs",
        "global",
    )
    assert (after["check_status"], after["last_error_kind"]) == ("unverified", None)
    assert [run.status for run in runs(db)] == ["running"]
    assert "lock row not finished (OperationalError)" in caplog.text
    assert "made-up" not in caplog.text  # the exception type only, never its text


def test_a_failed_lock_finish_never_hides_a_refusal(
    app: FastAPI,
    finder: Finder,
    db: Session,
    kestrel: Company,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """H3 still answers 409 and saves nothing when the lock row cannot be finished after it."""
    monkeypatch.setattr(companies_api, "finish_lock_run", finish_fails)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 0
    before = snapshot(db)

    answer = confirm(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert snapshot(db) == before


def test_a_lock_row_abandoned_during_the_confirm_stays_abandoned(
    client: TestClient, finder: Finder, engine: Engine, db: Session, kestrel: Company
) -> None:
    """Another process marks the press's lock row abandoned while it probes. The route's
    session still holds a copy that says running; the row must stay abandoned (never "ok"),
    and the owner's board is still saved."""

    def abandon_meanwhile(_url: str) -> None:
        with SessionLocal(bind=engine) as other:
            later = finder.clock.now() + timedelta(minutes=31)
            assert abandon_stale_runs(other, later, stale_minutes=30) == 1

    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    finder.client.on_get = abandon_meanwhile

    assert confirm(client, kestrel.id).status_code == 200

    assert [run.status for run in runs(db)] == ["abandoned"]
    after = columns(db, kestrel.id)
    assert (after["ats"], after["ats_token"], after["check_status"]) == (
        "greenhouse",
        "kestrellabs",
        "unverified",
    )


def test_confirm_needs_the_app_header(
    app: FastAPI, finder: Finder, db: Session, kestrel: Company
) -> None:
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    before = snapshot(db)
    bare = TestClient(app, base_url=APP_BASE_URL)

    answer = bare.post(
        f"/api/companies/{kestrel.id}/confirm-feed",
        json={"system": "greenhouse", "token": "kestrellabs"},
    )

    assert (answer.status_code, answer.json()) == (403, {"detail": "Missing app header."})
    assert snapshot(db) == before and finder.client.calls == [] and runs(db) == []


def test_a_find_then_confirm_flow_uses_the_found_probe_as_sent(
    client: TestClient, finder: Finder, db: Session, kestrel: Company
) -> None:
    """The page posts system, token and region of the found probe as it came back."""
    finder.client.jobs[feed_url("lever", "kestrellabs")] = 2
    found = find(client, kestrel.id).json()["probes"][-1]
    assert found["status"] == "found"

    answer = confirm(
        client,
        kestrel.id,
        system=found["system"],
        token=found["token"],
        region=found["region"],
    )

    assert answer.status_code == 200
    assert (answer.json()["ats"], answer.json()["ats_token"]) == ("lever", "kestrellabs")
    assert [run.status for run in runs(db)] == ["ok", "ok"]
    assert db.scalar(select(func.count(JobSource.id))) == 0


def test_the_adapters_get_the_role_title_rule(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    MATCHES.clear()
    assert find(client, kestrel.id).status_code == 200
    assert set(MATCHES) == set(ATS_KINDS)
    assert MATCHES["lever"]("Senior Data Scientist") is True
    assert MATCHES["lever"]("Office Manager") is False


# ---------------------------------------------------------------- default parts


def test_the_default_finder_uses_the_one_adapter_list_and_the_finder_client(
    settings: Settings, config_dir: Path
) -> None:
    default = get_feed_finder()
    cfg = load_sources()

    assert default.infos is BY_KIND
    assert list(default.infos) == list(ATS_KINDS)
    assert isinstance(default.clock, SystemClock)
    made = default.make_client(finder_http_config(cfg))
    try:
        assert isinstance(made, PoliteClient)
        assert made.stats()["requests"] == 0
    finally:
        made.close()


# ------------------------------------------- board names in another letter case

TT_HOST = "kestrellabs.teamtailor.com"
ATS_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
# system: (the posted token in mixed case, the adapter's normal form, its feed, the body)
REAL_FEEDS: dict[str, tuple[str, str, str, bytes]] = {
    "pinpoint": (
        "KestrelLabs",
        "kestrellabs",
        "https://kestrellabs.pinpointhq.com/postings.json",
        b'{"data": [{"id": "1", "title": "Data Engineer", "path": "/postings/1-x"}]}',
    ),
    "teamtailor": (
        "KestrelLabs.TeamTailor.com",
        TT_HOST,
        f"https://{TT_HOST}/jobs.rss?per_page=100&offset=0",
        (ATS_FIXTURES / "teamtailor_board.xml")
        .read_bytes()
        .replace(b"kestrel.teamtailor.com", TT_HOST.encode()),
    ),
    "workable": (
        "KestrelLabs",
        "kestrellabs",
        "https://www.workable.com/api/accounts/kestrellabs",
        b'{"name": "Kestrel Labs", "jobs": [{"shortcode": "KLAAAA1111", "title": "Data"}]}',
    ),
}


@dataclass
class FeedSite:
    """The finder's client for the real adapters: URL -> body, answered as that URL."""

    bodies: dict[str, bytes] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if stay is not None and not stay(url):
            raise OffFeedRedirect("elsewhere.example")
        if url not in self.bodies:
            raise FetchError("http_404", 404)
        return FetchResult(url=url, status=200, content_type="text/xml", body=self.bodies[url])

    def stats(self) -> Mapping[str, int]:
        return {"requests": len(self.calls)}


@pytest.fixture
def real_feeds(app: FastAPI, config_dir: Path) -> FeedSite:
    site = FeedSite({url: body for _m, _n, url, body in REAL_FEEDS.values()})
    app.dependency_overrides[get_feed_finder] = lambda: FeedFinder(
        infos=BY_KIND, make_client=lambda _cfg: site, clock=FakeClock()
    )
    return site


@pytest.mark.parametrize("system", REAL_FEEDS)
def test_confirm_in_any_letter_case_stores_the_adapters_form_once(
    client: TestClient, real_feeds: FeedSite, db: Session, kestrel: Company, system: str
) -> None:
    """The real adapter lower-cases the name, the finder compares names without letter case:
    "KestrelLabs" and "kestrellabs" both confirm the same board, stored once in lower case."""
    mixed, normal, url, _body = REAL_FEEDS[system]

    first = confirm(client, kestrel.id, system=system, token=mixed)
    second = confirm(client, kestrel.id, system=system, token=normal)

    for answer in (first, second):
        assert answer.status_code == 200, answer.json()
        assert (answer.json()["ats"], answer.json()["ats_token"]) == (system, normal)
    assert first.json() == second.json()
    assert columns(db, kestrel.id)["ats_token"] == normal
    assert db.scalar(select(func.count(Company.id))) == 1
    assert set(real_feeds.calls) == {url}  # one board, the lower-case feed address only


@pytest.mark.parametrize("system", REAL_FEEDS)
def test_look_further_in_any_letter_case_skips_the_same_board(
    client: TestClient, real_feeds: FeedSite, kestrel: Company, system: str
) -> None:
    """find-feed with a shown board posted back in another letter case skips it all the same.
    The slug kestrel-labs plans kestrellabs (without hyphens) on each system. Only this
    system's board is served, so the press reaches it (control: without skip it is found)."""
    mixed, normal, url, _body = REAL_FEEDS[system]
    real_feeds.bodies = {url: real_feeds.bodies[url]}
    found = find(client, kestrel.id).json()["probes"][-1]
    assert (found["system"], found["token"], found["status"]) == (system, normal, "found")
    for token in (mixed, normal):
        skip = [{"system": system, "token": token}]
        probes = find(client, kestrel.id, skip=skip).json()["probes"]
        shown = {(p["system"], p["token"].lower()) for p in probes}
        assert (system, normal) not in shown, token


# ------------------------------- a fresh confirm, the lock age from config,
# ------------------------------- find-feed keeps its answer, the Teamtailor form


def test_find_uses_the_finder_client_and_confirm_the_same_without_the_page_cache(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    """At the route: find-feed's client has the finder's settings (page cache on, as a
    run); confirm-feed's client is the same with no page from the cache."""
    finder.client.jobs[feed_url("greenhouse", SLUG)] = 2
    cfg = load_sources()

    assert find(client, kestrel.id).status_code == 200
    assert confirm(client, kestrel.id, token=SLUG).status_code == 200

    finder_http, confirm_http = finder.http
    assert finder_http == finder_http_config(cfg)
    assert finder_http.cache_ttl_minutes == cfg.http.cache_ttl_minutes > 0
    assert confirm_http == finder_http.model_copy(update={"cache_ttl_minutes": 0})


GH_BOARDS = "https://boards-api.greenhouse.io/v1/boards"
GH_JSON = {"content-type": "application/json"}


def gh_jobs(*titles: str) -> httpx.Response:
    listed = [
        {
            "id": n,
            "title": title,
            "location": {"name": "Pune, India"},
            "absolute_url": f"https://boards.greenhouse.io/{SLUG}/jobs/{n}",
        }
        for n, title in enumerate(titles, start=1)
    ]
    return httpx.Response(200, json={"jobs": listed}, headers=GH_JSON)


@dataclass
class LiveWeb:
    """The routes with their own get_feed_finder, real adapters (BY_KIND) and real
    PoliteClients; only the transport, DNS and clock are fakes."""

    site: FakeSite
    clock: FakeClock

    def board(self, *answers: httpx.Response) -> None:
        """Kestrel's Greenhouse board under the slug; its job list answers `answers` in turn."""
        self.site.add(f"{GH_BOARDS}/{SLUG}", json={"name": "Kestrel Labs"}, headers=GH_JSON)
        self.site.add(f"{GH_BOARDS}/{SLUG}/jobs", *answers)

    def since(self, start: int) -> list[str]:
        return self.site.urls()[start:]


@pytest.fixture
def live_web(app: FastAPI, config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LiveWeb]:
    clock = FakeClock()
    site = FakeSite(clock)
    made: list[PoliteClient] = []

    def polite(http: HttpConfig, cache_dir: Path, _clock: Any) -> PoliteClient:
        made.append(
            PoliteClient(
                http,
                cache_dir,
                clock,
                transport=httpx.MockTransport(site.handler),
                resolve=public_resolve,
            )
        )
        return made[-1]

    monkeypatch.setattr(companies_api, "PoliteClient", polite)
    monkeypatch.setattr(companies_api, "SystemClock", lambda: clock)
    yield LiveWeb(site, clock)
    for each in made:
        each.close()


def test_a_board_emptied_after_the_find_press_is_never_confirmed(
    client: TestClient, live_web: LiveWeb, db: Session, kestrel: Company
) -> None:
    """The press finds 2 jobs; the board is then emptied. One minute
    later, inside the 60-minute page cache, the confirm reads the board as it is now (no page
    from the cache) and refuses it: 409, nothing saved."""
    live_web.board(gh_jobs(*TITLES[:2]), gh_jobs())
    found = find(client, kestrel.id).json()["probes"]
    assert [(p["system"], p["token"], p["status"], p["job_count"]) for p in found] == [
        ("greenhouse", SLUG, "found", 2)
    ]
    live_web.clock.advance(60)
    before = snapshot(db)
    sent = len(live_web.site.calls)

    answer = confirm(client, kestrel.id, token=SLUG)

    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert snapshot(db) == before
    assert live_web.since(sent) == [f"{GH_BOARDS}/{SLUG}", f"{GH_BOARDS}/{SLUG}/jobs"]
    assert [run.status for run in runs(db)] == ["ok", "ok"]


def test_a_board_that_still_lists_jobs_is_confirmed_after_two_fresh_requests(
    client: TestClient, live_web: LiveWeb, db: Session, kestrel: Company
) -> None:
    """The confirm still saves a board that lists jobs. It makes 2 requests (the board and its
    job list), both after the 2-second gap; robots.txt comes from its own cache (read by the
    find press), so it is not asked again."""
    live_web.board(gh_jobs(*TITLES))
    assert find(client, kestrel.id).status_code == 200
    live_web.clock.advance(60)
    sent = len(live_web.site.calls)
    asked_at = live_web.clock.monotonic()

    answer = confirm(client, kestrel.id, token=SLUG)

    assert answer.status_code == 200
    assert (answer.json()["ats"], answer.json()["ats_token"]) == ("greenhouse", SLUG)
    assert live_web.since(sent) == [f"{GH_BOARDS}/{SLUG}", f"{GH_BOARDS}/{SLUG}/jobs"]
    times = live_web.site.times()[sent:]
    assert times[0] >= asked_at and times[1] - times[0] >= 2.0
    assert "https://boards-api.greenhouse.io/robots.txt" in live_web.site.urls()[:sent]


def test_a_second_find_press_inside_the_cache_time_sends_no_request(
    client: TestClient, live_web: LiveWeb, kestrel: Company
) -> None:
    """find-feed keeps the page cache (only the confirm reads fresh): a second press within
    http.cache_ttl_minutes answers the same from the cache and sends nothing."""
    live_web.board(gh_jobs(*TITLES))
    first = find(client, kestrel.id).json()
    sent = len(live_web.site.calls)
    assert sent == 3  # robots.txt, the board, its job list
    live_web.clock.advance(60)

    second = find(client, kestrel.id).json()

    assert second == first
    assert live_web.since(sent) == []


def stale_config(config_dir: Path, minutes: int) -> None:
    path = config_dir / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["run"]["stale_minutes"] = minutes
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize("route", ["find-feed", "confirm-feed"])
def test_a_run_younger_than_the_configured_stale_minutes_keeps_the_lock(
    client: TestClient,
    finder: Finder,
    config_dir: Path,
    db: Session,
    kestrel: Company,
    route: str,
) -> None:
    """With run.stale_minutes 60 in config, a live run whose heartbeat
    is 20 minutes old still holds the lock. The press is 409, sends nothing, and the run stays
    running (the old code age of 15 minutes marked it abandoned)."""
    stale_config(config_dir, 60)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    live = start_run(
        db, 1, "schedule", False, None, finder.clock.now() - timedelta(minutes=20), stale_minutes=60
    )

    answer = find(client, kestrel.id) if route == "find-feed" else confirm(client, kestrel.id)

    assert (answer.status_code, answer.json()) == (409, {"detail": IN_PROGRESS})
    assert finder.client.calls == []
    assert [(run.id, run.status) for run in runs(db)] == [(live.id, "running")]


@pytest.mark.parametrize("route", ["find-feed", "confirm-feed"])
def test_a_run_older_than_the_configured_stale_minutes_is_abandoned_by_a_press(
    client: TestClient,
    finder: Finder,
    config_dir: Path,
    db: Session,
    kestrel: Company,
    route: str,
) -> None:
    """Control for the test above: the same live run at 61 minutes is past run.stale_minutes
    (60), so the press marks it abandoned and takes the lock."""
    stale_config(config_dir, 60)
    finder.client.jobs[feed_url("greenhouse", "kestrellabs")] = 4
    live = start_run(
        db, 1, "schedule", False, None, finder.clock.now() - timedelta(minutes=61), stale_minutes=60
    )

    answer = find(client, kestrel.id) if route == "find-feed" else confirm(client, kestrel.id)

    assert answer.status_code == 200
    first, press = runs(db)
    assert (first.id, first.status) == (live.id, "abandoned")
    assert (press.dry_run, press.status) == (True, "ok")


def test_a_failed_lock_finish_keeps_the_find_answer(
    app: FastAPI,
    finder: Finder,
    db: Session,
    kestrel: Company,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Find-feed wrote nothing and its probes are good, so a failure to
    finish its lock row never turns the answer into a 500. The failure is logged by exception
    type only; the row stays running and is marked abandoned after run.stale_minutes."""
    monkeypatch.setattr(companies_api, "finish_lock_run", finish_fails)
    finder.client.jobs[feed_url("lever", SLUG)] = 3
    before = snapshot(db)

    with caplog.at_level(logging.WARNING, logger="jobhunter.api.companies"):
        answer = find(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert answer.status_code == 200
    probes = answer.json()["probes"]
    assert [(p["system"], p["status"], p["job_count"]) for p in probes][-1] == ("lever", "found", 3)
    assert snapshot(db) == before
    assert [run.status for run in runs(db)] == ["running"]
    assert "lock row not finished (OperationalError)" in caplog.text
    assert "made-up" not in caplog.text


def test_a_find_press_that_fails_is_still_a_500_with_a_failed_lock_row(
    app: FastAPI,
    finder: Finder,
    db: Session,
    kestrel: Company,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A press that fails (the client cannot be made) is still a 500, not hidden by the lock
    helper; its lock row would be finished as failed."""
    finished: list[str] = []

    def record(_db: Session, _run: PipelineRun, _now: Any, status: str = "ok") -> None:
        finished.append(status)
        finish_fails()

    monkeypatch.setattr(companies_api, "finish_lock_run", record)
    finder.fail_make = True

    answer = find(app_client(app, raise_server_exceptions=False), kestrel.id)

    assert answer.status_code == 500 and "made-up" not in answer.text
    assert finished == ["failed"]


TT_FORMS = ["kestrellabs.teamtailor.com", "KestrelLabs.TeamTailor.COM"]
TT_REFUSED = [
    "jobs.kestrel.example",  # a custom careers host: only through careers-page detection
    "careers.kestrellabs.com",
    "kestrellabs.teamtailor.com.evil.example",
    "a.kestrellabs.teamtailor.com",
    "teamtailor.com",
    ".teamtailor.com",
    "kestrellabs",
]


@pytest.mark.parametrize("token", TT_REFUSED)
def test_confirm_refuses_a_teamtailor_board_not_in_the_finders_form(
    client: TestClient, finder: Finder, db: Session, kestrel: Company, token: str
) -> None:
    """The finder only suggests {name}.teamtailor.com, so confirm-feed
    takes a Teamtailor board only in that form. Any other host is 422 with no request, no lock
    row and nothing saved."""
    finder.client.jobs[feed_url("teamtailor", token)] = 3
    before = snapshot(db)

    answer = confirm(client, kestrel.id, system="teamtailor", token=token)

    assert (answer.status_code, answer.json()) == (422, {"detail": BAD_TOKEN})
    assert finder.client.calls == [] and finder.made == 0
    assert snapshot(db) == before and runs(db) == []


@pytest.mark.parametrize("token", TT_REFUSED)
def test_look_further_refuses_a_teamtailor_skip_not_in_the_finders_form(
    client: TestClient, finder: Finder, db: Session, kestrel: Company, token: str
) -> None:
    answer = find(client, kestrel.id, skip=[{"system": "teamtailor", "token": token}])

    assert (answer.status_code, answer.json()) == (422, {"detail": BAD_TOKEN})
    assert finder.client.calls == [] and runs(db) == []


@pytest.mark.parametrize("token", TT_FORMS)
def test_the_finders_teamtailor_form_is_taken_in_any_letter_case(
    client: TestClient, real_feeds: FeedSite, kestrel: Company, token: str
) -> None:
    """The real adapter keeps its lower-case form; skip in the finder's form is accepted."""
    answer = confirm(client, kestrel.id, system="teamtailor", token=token)
    assert answer.status_code == 200, answer.json()
    assert answer.json()["ats_token"] == TT_HOST
    skip = [{"system": "teamtailor", "token": token}]
    assert find(client, kestrel.id, skip=skip).status_code == 200


def test_other_systems_keep_their_own_token_rule(
    client: TestClient, finder: Finder, kestrel: Company
) -> None:
    """The Teamtailor form rule touches no other system: a Workable name with a dot is the
    adapter's to judge (the fake one here accepts it)."""
    finder.client.jobs[feed_url("workable", "kestrel.labs")] = 1
    answer = confirm(client, kestrel.id, system="workable", token="kestrel.labs")
    assert answer.status_code == 200


# ------------------------------- Greenhouse, Lever and Ashby off their feed host

OLD_OFF_HOST = {
    "greenhouse": (f"{GH_BOARDS}/{SLUG}", {"name": "Kestrel Labs"}),
    "lever": (
        f"https://api.lever.co/v0/postings/{SLUG}?mode=json&skip=0&limit=100",
        [{"id": "x1", "text": "Data Engineer", "hostedUrl": "https://jobs.lever.co/k/x1"}],
    ),
    "ashby": (
        f"https://api.ashbyhq.com/posting-api/job-board/{SLUG}?includeCompensation=false",
        {"jobs": [{"id": "a1", "title": "Data Engineer", "isListed": True}]},
    ),
}
MIRROR = "https://evil-mirror.example/board"


@pytest.mark.parametrize("system", OLD_OFF_HOST)
def test_an_older_board_that_moved_to_another_host_is_unsure_and_never_confirmed(
    client: TestClient, live_web: LiveWeb, db: Session, kestrel: Company, system: str
) -> None:
    """At the routes, with real adapters and real clients: the feed of Greenhouse, Lever or Ashby
    answers 302 to another host that would list a job. find-feed shows the pair as unsure,
    "moved to evil-mirror.example"; confirm-feed refuses it with 409 and saves nothing; the
    other host is never asked (not even its robots.txt)."""
    feed, body = OLD_OFF_HOST[system]
    live_web.site.add(feed, status_code=302, headers={"location": MIRROR})
    live_web.site.add(MIRROR, json=body)
    if system == "greenhouse":
        live_web.site.add(f"{feed}/jobs", gh_jobs("Data Engineer"))
    before = snapshot(db)

    probes = find(client, kestrel.id).json()["probes"]
    live_web.clock.advance(60)
    answer = confirm(client, kestrel.id, system=system, token=SLUG)

    [probe] = [p for p in probes if (p["system"], p["token"]) == (system, SLUG)]
    assert (probe["status"], probe["note"]) == ("unsure", "moved to evil-mirror.example")
    assert probe["job_count"] is None
    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_CONFIRMABLE})
    assert snapshot(db) == before
    assert not [url for url in live_web.site.urls() if "evil-mirror" in url]
