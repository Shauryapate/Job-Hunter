"""The sources of a run, built once (ARCHITECTURE section 12.2)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TypeGuard

from jobhunter.pipeline.config import SourcesConfig
from jobhunter.sources import adapters
from jobhunter.sources.base import AtsKind, FeedAdapter, Source, SourceKind
from jobhunter.sources.careers_page import CareersPageSource


def build_sources(
    cfg: SourcesConfig, title_matches: Callable[[str], bool]
) -> dict[SourceKind, Source]:
    """One adapter per hiring system (sources/adapters.py ADAPTERS) and the careers page reader.

    ``title_matches`` says whether a title or link text looks like a job we want (the pipeline
    passes ``role_family(...) is not None``). The careers page reader uses it for job links, and
    Greenhouse to read in full only the jobs that pass it (ADR-012 point 8 "Feed size"); the
    careers reader delegates to these same adapters. Manual add is not a source of a run, so it
    is not listed.
    """
    feeds = {info.kind: info.make(cfg, title_matches) for info in adapters.ADAPTERS}
    sources: dict[SourceKind, Source] = {kind: feed for kind, feed in feeds.items()}
    sources["careers_page"] = CareersPageSource(cfg, feeds, title_matches)
    return sources


def feed_adapters(sources: Mapping[SourceKind, Source]) -> dict[AtsKind, FeedAdapter]:
    """The hiring-system adapters of build_sources, in registry order (for manual add)."""
    found: dict[AtsKind, FeedAdapter] = {}
    for info in adapters.ADAPTERS:
        source = sources.get(info.kind)
        if source is not None and _is_feed_adapter(source):
            found[info.kind] = source
    return found


def _is_feed_adapter(source: Source) -> TypeGuard[FeedAdapter]:
    """Every adapter made by AdapterInfo.make is one; a stand-in without fetch_one is not."""
    return callable(getattr(source, "fetch_one", None)) and callable(getattr(source, "probe", None))
