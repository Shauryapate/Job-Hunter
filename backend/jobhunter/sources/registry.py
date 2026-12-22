"""The sources of a run, built once (ARCHITECTURE section 12.2)."""

from __future__ import annotations

from collections.abc import Callable

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources.ashby import AshbySource
from jobhunter.sources.base import AtsKind, Source, SourceKind
from jobhunter.sources.careers_page import CareersPageSource
from jobhunter.sources.greenhouse import GreenhouseSource
from jobhunter.sources.lever import LeverSource


def build_sources(
    cfg: SourcesConfig, title_matches: Callable[[str], bool]
) -> dict[SourceKind, Source]:
    """The three hiring-system adapters and the careers page reader.

    ``title_matches`` says whether a title or link text looks like a job we want (the pipeline
    passes ``role_family(...) is not None``). The careers page reader uses it for job links, and
    Greenhouse to read in full only the jobs that pass it (ADR-012 point 8 "Feed size"); the
    careers reader delegates to that same Greenhouse adapter. Manual add is not a source of a
    run, so it is not listed.
    """
    adapters: dict[AtsKind, Source] = {
        "greenhouse": GreenhouseSource(cfg, title_matches),
        "lever": LeverSource(cfg),
        "ashby": AshbySource(cfg),
    }
    sources: dict[SourceKind, Source] = {
        "greenhouse": adapters["greenhouse"],
        "lever": adapters["lever"],
        "ashby": adapters["ashby"],
    }
    sources["careers_page"] = CareersPageSource(cfg, adapters, title_matches)
    return sources
