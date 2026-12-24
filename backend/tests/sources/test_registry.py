"""Tests for sources/registry.py."""

from __future__ import annotations

import json
from collections.abc import Callable

from jobhunter.pipeline.config import load_sources_config
from jobhunter.sources.ashby import AshbySource
from jobhunter.sources.base import (
    ATS_KINDS,
    CompanySpec,
    FetchResult,
    HttpGetter,
    SourceKind,
    SourceResult,
)
from jobhunter.sources.careers_page import CareersPageSource
from jobhunter.sources.greenhouse import GreenhouseSource
from jobhunter.sources.lever import LeverSource
from jobhunter.sources.pinpoint import PinpointSource
from jobhunter.sources.registry import build_sources, feed_adapters
from jobhunter.sources.teamtailor import TeamtailorSource
from jobhunter.sources.workable import WorkableSource


def test_build_sources() -> None:
    """Contract change (T5): every hiring system of ADAPTERS, then the careers page reader."""
    sources = build_sources(load_sources_config(), lambda title: True)
    assert tuple(sources) == (*ATS_KINDS, "careers_page")
    assert isinstance(sources["greenhouse"], GreenhouseSource)
    assert isinstance(sources["lever"], LeverSource)
    assert isinstance(sources["ashby"], AshbySource)
    assert isinstance(sources["pinpoint"], PinpointSource)
    assert isinstance(sources["teamtailor"], TeamtailorSource)
    assert isinstance(sources["workable"], WorkableSource)
    assert isinstance(sources["careers_page"], CareersPageSource)
    for kind, source in sources.items():
        assert source.kind == kind


def test_the_careers_reader_delegates_to_the_same_six_adapters() -> None:
    sources = build_sources(load_sources_config(), lambda title: True)
    careers = sources["careers_page"]
    assert isinstance(careers, CareersPageSource)
    assert careers._adapters == {kind: sources[kind] for kind in ATS_KINDS}


def test_feed_adapters_are_the_hiring_system_sources_in_registry_order() -> None:
    sources = build_sources(load_sources_config(), lambda title: True)
    adapters = feed_adapters(sources)
    assert tuple(adapters) == ATS_KINDS
    assert all(adapters[kind] is sources[kind] for kind in ATS_KINDS)


class NoFetchOne:
    """A stand-in source of a test run: it reads a board but cannot read one job or probe."""

    def __init__(self, kind: SourceKind) -> None:
        self.kind: SourceKind = kind

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        return SourceResult()


class OnlyFetchOne(NoFetchOne):
    def fetch_one(self, *args: object, **kwargs: object) -> None:
        return None


def test_feed_adapters_leave_out_what_is_not_a_feed_adapter() -> None:
    """A missing kind, a source without fetch_one or without probe: not a feed adapter."""
    sources = build_sources(load_sources_config(), lambda title: True)
    fakes: dict[str, Callable[[SourceKind], NoFetchOne]] = {
        "lever": NoFetchOne,
        "ashby": OnlyFetchOne,
    }
    mixed = {kind: fakes[kind](kind) if kind in fakes else item for kind, item in sources.items()}
    del mixed["workable"]
    assert tuple(feed_adapters(mixed)) == ("greenhouse", "pinpoint", "teamtailor")


def test_careers_page_uses_the_same_adapters_and_the_matcher() -> None:
    calls: list[str] = []

    def matcher(title: str) -> bool:
        calls.append(title)
        return False

    sources = build_sources(load_sources_config(), matcher)
    careers = sources["careers_page"]
    assert isinstance(careers, CareersPageSource)
    assert careers._adapters["greenhouse"] is sources["greenhouse"]
    assert careers._title_matches is matcher


class ListOnlyBoard:
    """A Greenhouse board: the short list answers; a call for one job in full is recorded."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        self.calls.append(url)
        jobs = [
            {"id": 1, "title": "Sales Manager", "absolute_url": "https://zenith.example/jobs/1"},
            {"id": 2, "title": "Data Engineer", "absolute_url": "https://zenith.example/jobs/2"},
        ]
        found = next((job for job in jobs if url.split("?")[0].endswith(f"/{job['id']}")), None)
        body = found | {"content": "&lt;p&gt;Build.&lt;/p&gt;"} if found else {"jobs": jobs}
        return FetchResult(
            url=url, status=200, content_type="application/json", body=json.dumps(body).encode()
        )


def test_greenhouse_reads_in_full_only_the_jobs_the_role_filter_wants() -> None:
    """ADR-012 point 8 "Feed size": the run's Greenhouse adapter gets the role filter, so a big
    board costs one list call plus one call per wanted job (more-sources-2026-12-20 a1)."""
    sources = build_sources(load_sources_config(), lambda title: "Data" in title)
    spec = CompanySpec(slug="zenith", name="Zenith", ats="greenhouse", ats_token="zenith")
    board = ListOnlyBoard()
    result = sources["greenhouse"].fetch(spec, board)
    assert result.complete and result.error_kind is None
    full = [url for url in board.calls if "/jobs/" in url]
    assert full == ["https://boards-api.greenhouse.io/v1/boards/zenith/jobs/2?content=true"]
    assert {job.external_id: job.description_text for job in result.jobs} == {
        "1": "",  # not wanted: kept from the short list, without text
        "2": "Build.",
    }
