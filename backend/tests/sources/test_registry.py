"""Tests for sources/registry.py."""

from __future__ import annotations

import json

from jobhunter.pipeline.config import load_sources_config
from jobhunter.sources.ashby import AshbySource
from jobhunter.sources.base import CompanySpec, FetchResult
from jobhunter.sources.careers_page import CareersPageSource
from jobhunter.sources.greenhouse import GreenhouseSource
from jobhunter.sources.lever import LeverSource
from jobhunter.sources.registry import build_sources


def test_build_sources() -> None:
    sources = build_sources(load_sources_config(), lambda title: True)
    assert set(sources) == {"greenhouse", "lever", "ashby", "careers_page"}
    assert isinstance(sources["greenhouse"], GreenhouseSource)
    assert isinstance(sources["lever"], LeverSource)
    assert isinstance(sources["ashby"], AshbySource)
    assert isinstance(sources["careers_page"], CareersPageSource)
    for kind, source in sources.items():
        assert source.kind == kind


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
