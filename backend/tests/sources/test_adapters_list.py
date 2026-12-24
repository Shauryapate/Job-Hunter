"""Tests for sources/adapters.py: the one adapter list (design 2026-12-23 section 2.2 D, AC 1-2).

The fake system "Kestrel ATS" is made up: hosts under kestrelats.example, which never resolves.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources import adapters
from jobhunter.sources.adapters import ADAPTERS, BY_KIND, is_feed_url
from jobhunter.sources.base import (
    ATS_KINDS,
    SOURCE_KINDS,
    AdapterInfo,
    CompanySpec,
    DetectedBoard,
    FeedProbe,
    HttpGetter,
    RawJob,
    Region,
    SourceKind,
    SourceResult,
    UrlParts,
)
from jobhunter.sources.careers_page import CareersPageSource
from jobhunter.sources.detect import board_from_job_url, detect_board
from jobhunter.sources.manual import raw_job_from_url
from jobhunter.sources.registry import build_sources, feed_adapters
from tests.sources.conftest import FakeSite, MakeClient


def test_the_list_holds_every_hiring_system_once_in_registry_order() -> None:
    """AC 1."""
    assert ATS_KINDS == ("greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable")
    assert tuple(info.kind for info in ADAPTERS) == ATS_KINDS
    assert {info.kind for info in ADAPTERS} == set(ATS_KINDS)
    assert (*ATS_KINDS, "careers_page", "manual") == SOURCE_KINDS
    assert {info.kind: info for info in ADAPTERS} == BY_KIND


def test_every_adapter_has_a_label_for_the_owner() -> None:
    assert [info.label for info in ADAPTERS] == [
        "Greenhouse", "Lever", "Ashby", "Pinpoint", "Teamtailor", "Workable",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("url", "feed"),
    [
        ("https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true", True),
        ("https://api.lever.co/v0/postings/acme?mode=json", True),
        ("https://api.eu.lever.co/v0/postings/acme", True),
        ("https://api.ashbyhq.com/posting-api/job-board/acme", True),
        ("https://kestrel.pinpointhq.com/postings.json", True),
        ("https://kestrel.teamtailor.com/jobs.rss?per_page=100&offset=0", True),
        ("https://www.workable.com/api/accounts/kestrel?details=true", True),
        ("https://apply.workable.com/api/v1/widget/accounts/kestrel", True),
        ("https://boards.greenhouse.io/acme", False),
        ("https://kestrel.pinpointhq.com/postings/7", False),
        ("https://jobs.kestrel.example/jobs.rss", False),  # a custom domain: only through stay
        ("https://www.workable.com/", False),
        ("https://apply.workable.com/kestrel/", False),
        ("https://www.kestrel.example/careers", False),
        ("not a url", False),
        ("https://[bad/postings.json", False),  # urlsplit raises: not a feed
    ],
)
def test_is_feed_url(url: str, feed: bool) -> None:
    assert is_feed_url(url) is feed


# ------------------------------------------------- AC 2: one new AdapterInfo is all it takes

FAKE_BOARD = "jobs.kestrelats.example"
FAKE_API = "api.kestrelats.example"


class FakeAts:
    """The adapter of the made-up system: records what it is asked."""

    kind: SourceKind = "kestrelats"  # type: ignore[assignment]

    def __init__(self) -> None:
        self.read: list[str | None] = []
        self.one: list[tuple[str, str, Region]] = []

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        self.read.append(spec.ats_token)
        return SourceResult(complete=True, pages_fetched=1)

    def fetch_one(
        self,
        token: str,
        job_id: str,
        client: HttpGetter,
        *,
        region: Region = "global",
        company_name: str | None = None,
    ) -> RawJob | None:
        self.one.append((token, job_id, region))
        return RawJob(
            source_kind="manual",
            source_key=token,
            external_id=job_id,
            title="Data Analyst",
            company_name="Kestrel Labs",
            url=f"https://{FAKE_BOARD}/{token}/{job_id}",
        )

    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe:
        raise AssertionError("not used")


def _board(parts: UrlParts) -> DetectedBoard | None:
    host, segments, _query = parts
    if host == FAKE_BOARD and segments:
        return DetectedBoard(system="kestrelats", token=segments[0])
    return None


def _job(parts: UrlParts) -> tuple[str, str, Region] | None:
    host, segments, _query = parts
    return (
        (segments[0], segments[1], "global") if host == FAKE_BOARD and len(segments) > 1 else None
    )


def fake_info(made: list[FakeAts]) -> AdapterInfo:
    def make(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> Any:
        made.append(FakeAts())
        return made[-1]

    return AdapterInfo(
        kind="kestrelats",  # type: ignore[arg-type]
        label="Kestrel ATS",
        make=make,
        board_from_url=_board,
        job_from_url=_job,
        is_feed_url=lambda host, path: host == FAKE_API,
        board_page_url=lambda token, region: f"https://{FAKE_BOARD}/{token}",
        candidates=lambda slug: [slug],
    )


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> list[FakeAts]:
    """ADAPTERS with the made-up system added: the only change a new system needs in code."""
    found: list[FakeAts] = []
    monkeypatch.setattr(adapters, "ADAPTERS", (*ADAPTERS, fake_info(found)))
    return found


def test_a_new_adapter_info_is_picked_up_by_detect_registry_manual_and_feed_size(
    made: list[FakeAts], fake_site: FakeSite, make_client: MakeClient
) -> None:
    """AC 2: detect, the registry (and so the careers page), manual add and the feed size limit
    all read the one patched list."""
    cfg = load_sources_config()
    board = f"https://{FAKE_BOARD}/kestrel"
    assert detect_board(board, "") == DetectedBoard(system="kestrelats", token="kestrel")
    assert board_from_job_url(f"{board}/77") == ("kestrelats", "kestrel", "77", "global")

    sources = build_sources(cfg, lambda title: True)
    (fake,) = made
    assert tuple(sources)[-2:] == ("kestrelats", "careers_page")
    assert tuple(feed_adapters(sources))[-1] == "kestrelats"
    careers = sources["careers_page"]
    assert isinstance(careers, CareersPageSource)
    page = CompanySpec(slug="kestrel", name="Kestrel Labs", careers_url="https://kestrel.example/")
    fake_site.add(
        page.careers_url or "",
        text=f'<a href="{board}">Jobs</a>',
        headers={"content-type": "text/html"},
    )
    assert careers.fetch(page, make_client()).complete
    assert fake.read == ["kestrel"]  # the careers page delegated to the new adapter

    job = raw_job_from_url(f"{board}/77", make_client(), cfg, feed_adapters(sources))
    assert (job.source_key, job.external_id) == ("kestrel", "77")
    assert fake.one == [("kestrel", "77", "global")]

    feed = f"https://{FAKE_API}/v1/boards/kestrel"
    fake_site.add(feed, content=b"f" * (3 * 1024 * 1024))
    assert len(make_client(max_response_mb=1, max_feed_mb=4).get(feed).body) == 3 * 1024 * 1024


def test_a_job_id_that_breaks_the_shared_job_id_rule_is_never_a_job_link(
    made: list[FakeAts],
) -> None:
    """detect.board_from_job_url keeps its own JOB_ID_RE check after the adapter's answer."""
    assert board_from_job_url(f"https://{FAKE_BOARD}/kestrel/77") is not None
    assert board_from_job_url(f"https://{FAKE_BOARD}/kestrel/a_b") is None
    assert board_from_job_url(f"https://{FAKE_BOARD}/kestrel/a%20b") is None
