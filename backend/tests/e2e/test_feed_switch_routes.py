"""End to end through the app routes: find a board, confirm it, then run the real pipeline.

Acceptance 21 (design 4.6, ADR-013 point 3) for each of the six hiring systems. The routes keep
their own get_feed_finder (the real adapter list and PoliteClient with the finder's settings);
the runs use the real registry, adapters and pipeline on a SQLite database. Only the web
(FakeSite), DNS and the clock are fakes. Every company, board and job is made up.

Before the switch, a real careers-page run stores two jobs of Umbrella Insights (Data Scientist
and Data Analyst, in Ahmedabad). The new board lists Data Scientist too (the duplicate check
matches it to the stored job) and a new Machine Learning Engineer job, never Data Analyst.
- Greenhouse, Lever, Ashby: the Data Analyst job closes after exactly 2 complete reads of the
  new board; the matched Data Scientist job never closes.
- Pinpoint, Teamtailor, Workable (may_close false in this build): nothing closes in 3 runs.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jobhunter.api import companies as companies_api
from jobhunter.config import get_settings
from jobhunter.db.models import Company
from jobhunter.db.session import SessionLocal
from jobhunter.pipeline.config import HttpConfig, PipelineConfig
from jobhunter.pipeline.run import RunSummary, run_pipeline
from jobhunter.sources import pinpoint, teamtailor
from jobhunter.sources.base import AtsKind
from jobhunter.sources.http import PoliteClient
from tests.api.app_client import app_client
from tests.pipeline.conftest import USER_ID
from tests.pipeline.test_run import (
    T0,
    UMBRELLA,
    factory,
    job_of,
    jsonld_page,
    line,
    make_cfg,
    posting,
    sources_of,
    write_config_dir,
)
from tests.sources.conftest import ClientFactory, FakeClock, FakeSite, public_resolve

SLUG = UMBRELLA["slug"]  # every finder candidate starts with the slug: the token is the slug
TT_HOST = f"{SLUG}.teamtailor.com"
TOKENS: dict[AtsKind, str] = {
    "greenhouse": SLUG,
    "lever": SLUG,
    "ashby": SLUG,
    "pinpoint": SLUG,
    "teamtailor": TT_HOST,
    "workable": SLUG,
}
MAY_CLOSE: tuple[AtsKind, ...] = ("greenhouse", "lever", "ashby")
MAY_NOT_CLOSE: tuple[AtsKind, ...] = ("pinpoint", "teamtailor", "workable")
MATCHED, DROPPED, NEW = "Data Scientist", "Data Analyst", "Machine Learning Engineer"
CITY = "Ahmedabad"
BETWEEN_RUNS = 2 * 3600  # more than http.cache_ttl_minutes: each run reads the web again
JSON = {"content-type": "application/json"}
RSS = {"content-type": "application/rss+xml"}
NEW_IDS: dict[
    AtsKind, tuple[str, str]
] = {  # (the matched job, the new job) as each feed names them
    "greenhouse": ("501", "502"),
    "lever": ("lv-501", "lv-502"),
    "ashby": ("ab-501", "ab-502"),
    "pinpoint": ("501", "502"),
    "teamtailor": ("501", "502"),
    "workable": ("UMB0501X", "UMB0502X"),
}


# ---------------------------------------------------------------- the new boards


def _greenhouse(site: FakeSite, ids: tuple[str, str]) -> None:
    base = f"https://boards-api.greenhouse.io/v1/boards/{SLUG}"
    jobs = [
        {
            "id": int(ident),
            "title": title,
            "location": {"name": f"{CITY}, India"},
            "absolute_url": f"https://boards.greenhouse.io/{SLUG}/jobs/{ident}",
        }
        for ident, title in zip(ids, (MATCHED, NEW), strict=True)
    ]
    site.add(base, json={"name": "Umbrella Insights"}, headers=JSON)
    site.add(f"{base}/jobs", json={"jobs": jobs}, headers=JSON)
    for job in jobs:
        full = {**job, "content": f"&lt;p&gt;Made-up role {job['id']}.&lt;/p&gt;"}
        site.add(f"{base}/jobs/{job['id']}?content=true", json=full, headers=JSON)


def _lever(site: FakeSite, ids: tuple[str, str], cfg: PipelineConfig) -> None:
    size = cfg.sources.lists.lever_page_size
    url = f"https://api.lever.co/v0/postings/{SLUG}?mode=json&skip=0&limit={size}"
    jobs = [
        {
            "id": ident,
            "text": title,
            "hostedUrl": f"https://jobs.lever.co/{SLUG}/{ident}",
            "categories": {"location": CITY},
            "descriptionPlain": f"Made-up role {ident}.",
        }
        for ident, title in zip(ids, (MATCHED, NEW), strict=True)
    ]
    site.add(url, json=jobs, headers=JSON)


def _ashby(site: FakeSite, ids: tuple[str, str]) -> None:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{SLUG}?includeCompensation=false"
    jobs = [
        {
            "id": ident,
            "title": title,
            "location": CITY,
            "isListed": True,
            "jobUrl": f"https://jobs.ashbyhq.com/{SLUG}/{ident}",
            "descriptionPlain": f"Made-up role {ident}.",
        }
        for ident, title in zip(ids, (MATCHED, NEW), strict=True)
    ]
    site.add(url, json={"jobs": jobs}, headers=JSON)


def _pinpoint(site: FakeSite, ids: tuple[str, str]) -> None:
    entries = [
        {
            "id": ident,
            "title": title,
            "url": f"https://{SLUG}.pinpointhq.com/en/postings/{ident}",
            "path": f"/en/postings/{ident}",
            "description": f"<p>Made-up role {ident}.</p>",
            "location": {"name": f"{CITY}, India", "city": CITY},
        }
        for ident, title in zip(ids, (MATCHED, NEW), strict=True)
    ]
    site.add(pinpoint.feed_url(SLUG), json={"data": entries}, headers=JSON)


def _teamtailor(site: FakeSite, ids: tuple[str, str], cfg: PipelineConfig) -> None:
    items = "".join(
        f"<item><title>{title}</title>"
        f"<description>&lt;p&gt;Made-up role {ident}.&lt;/p&gt;</description>"
        f"<link>https://{TT_HOST}/jobs/{ident}-made-up-role</link>"
        f"<guid>made-up-guid-{ident}</guid><remoteStatus>onsite</remoteStatus>"
        f"<tt:locations><tt:location><tt:city>{CITY}</tt:city>"
        "<tt:country>India</tt:country></tt:location></tt:locations></item>"
        for ident, title in zip(ids, (MATCHED, NEW), strict=True)
    )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>'
        f"<title>Umbrella Insights</title>{items}</channel></rss>"
    )
    url = teamtailor.feed_url(TT_HOST, cfg.sources.lists.teamtailor_page_size, 0)
    site.add(url, content=body.encode(), headers=RSS)


def _workable(site: FakeSite, ids: tuple[str, str]) -> None:
    jobs = [
        {
            "title": title,
            "shortcode": code,
            "url": f"https://apply.workable.com/j/{code}",
            "telecommuting": False,
            "description": f"<p>Made-up role {code}.</p>",
            "locations": [{"country": "India", "city": CITY, "hidden": False}],
        }
        for code, title in zip(ids, (MATCHED, NEW), strict=True)
    ]
    account = f"https://www.workable.com/api/accounts/{SLUG}"
    for url in (account, f"{account}?details=true"):  # the probe, then a full read
        site.add(url, json={"name": "Umbrella Insights", "jobs": jobs}, headers=JSON)


def serve_board(site: FakeSite, kind: AtsKind, cfg: PipelineConfig) -> None:
    ids = NEW_IDS[kind]
    if kind == "greenhouse":
        _greenhouse(site, ids)
    elif kind == "lever":
        _lever(site, ids, cfg)
    elif kind == "ashby":
        _ashby(site, ids)
    elif kind == "pinpoint":
        _pinpoint(site, ids)
    elif kind == "teamtailor":
        _teamtailor(site, ids, cfg)
    else:
        _workable(site, ids)


# ---------------------------------------------------------------- the app on a fake web


@dataclass
class Web:
    api: TestClient
    site: FakeSite
    engine: Engine
    clock: FakeClock
    cfg: PipelineConfig
    runner: PoliteClient
    company_id: int

    def run(self) -> RunSummary:
        """One real pipeline run; then time passes beyond the cache age."""
        summary = run_pipeline(
            factory(self.engine), self.cfg, self.runner, self.clock, user_id=USER_ID
        )
        self.clock.advance(BETWEEN_RUNS)
        return summary

    def post(self, route: str, body: dict[str, Any]) -> Any:
        return self.api.post(f"/api/companies/{self.company_id}/{route}", json=body).json()


@pytest.fixture
def web(
    app: FastAPI, engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Web]:
    """The app with its own feed finder on the fake web, after one careers-page run that stored
    the two old jobs (read for this company, so a later board read may count them)."""
    folder = write_config_dir(tmp_path / "config", [UMBRELLA])
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    clock = FakeClock(T0)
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
    runners = ClientFactory(clock, site, tmp_path / "run-cache")
    cfg = make_cfg([UMBRELLA])
    page = [posting(MATCHED, "U-1", "/c/1"), posting(DROPPED, "U-2", "/c/2")]
    site.add(
        UMBRELLA["careers_url"], text=jsonld_page(*page), headers={"content-type": "text/html"}
    )
    web = Web(app_client(app), site, engine, clock, cfg, runners(), 0)
    assert web.run().totals["new"] == 2
    with SessionLocal(bind=engine) as session:
        row = session.scalar(select(Company).where(Company.slug == SLUG))
        assert row is not None
        web.company_id = row.id
    yield web
    for each in made:
        each.close()
    runners.close_all()


def find_and_confirm(web: Web, kind: AtsKind) -> dict[str, Any]:
    """The owner presses "Find feed" (the row hints at this system, so it is tried first), sees
    the board, and presses "Use this board" with the probe as it came back."""
    with SessionLocal(bind=web.engine) as session:
        row = session.get(Company, web.company_id)
        assert row is not None
        row.detected_system = kind
        session.commit()
    serve_board(web.site, kind, web.cfg)
    probes = web.post("find-feed", {})["probes"]
    found = probes[-1]
    assert (found["system"], found["token"], found["status"]) == (kind, TOKENS[kind], "found")
    assert found["job_count"] == 2
    body = {key: found[key] for key in ("system", "token", "region")}
    confirmed: dict[str, Any] = web.post("confirm-feed", body)
    assert (confirmed["ats"], confirmed["ats_token"]) == (kind, TOKENS[kind])
    assert confirmed["old_open_jobs"] == 2
    return confirmed


def matched_job_sources(session: Session, kind: AtsKind) -> dict[str, tuple[int, bool]]:
    """The sources of the one Data Scientist job: the duplicate check put the board's job on
    the stored row (job_of fails if there are two Data Scientist jobs)."""
    job = job_of(session, MATCHED)
    assert job.id == job_of(session, NEW_IDS[kind][0]).id
    return sources_of(session, MATCHED)


@pytest.mark.parametrize("kind", MAY_CLOSE)
def test_after_a_confirmed_switch_the_dropped_old_job_closes_after_exactly_two_reads(
    web: Web, kind: AtsKind
) -> None:
    confirmed = find_and_confirm(web, kind)
    assert confirmed["may_close"] is True

    first = web.run()
    assert line(first, SLUG)["kind"] == kind and first.totals["closed"] == 0
    with SessionLocal(bind=web.engine) as session:
        assert sources_of(session, DROPPED) == {"careers_page": (1, False)}  # one read: open
        assert job_of(session, DROPPED).status == "open"

    second = web.run()
    assert second.totals["closed"] == 1
    with SessionLocal(bind=web.engine) as session:
        assert sources_of(session, DROPPED) == {"careers_page": (2, True)}
        assert job_of(session, DROPPED).status == "closed"

    assert web.run().totals["closed"] == 0
    with SessionLocal(bind=web.engine) as session:
        assert matched_job_sources(session, kind) == {
            "careers_page": (0, False),
            kind: (0, False),
        }
        assert job_of(session, MATCHED).status == "open"
        assert job_of(session, NEW).status == "open"


@pytest.mark.parametrize("kind", MAY_NOT_CLOSE)
def test_after_a_confirmed_switch_to_a_feed_that_may_not_close_nothing_closes(
    web: Web, kind: AtsKind
) -> None:
    confirmed = find_and_confirm(web, kind)
    assert confirmed["may_close"] is False

    summaries = [web.run() for _ in range(3)]

    assert [s.totals["closed"] for s in summaries] == [0, 0, 0]
    assert all(line(s, SLUG)["kind"] == kind for s in summaries)
    with SessionLocal(bind=web.engine) as session:
        assert sources_of(session, DROPPED) == {"careers_page": (0, False)}
        assert matched_job_sources(session, kind) == {
            "careers_page": (0, False),
            kind: (0, False),
        }
        assert {job_of(session, title).status for title in (MATCHED, DROPPED, NEW)} == {"open"}
