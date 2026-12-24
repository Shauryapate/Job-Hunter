"""The one list of hiring-system adapters (design 2026-12-23 section 2.2 D, ARCHITECTURE 12.2).

Detection, manual add, the feed size limit and the registry all read ``ADAPTERS`` at call time,
so adding a system is one new module with its ``INFO`` and one line here.

Import rule (no cycles): adapter modules import only base, urls, html_text, pipeline.config, the
standard library, pydantic and lxml; never detect, http, registry, careers_page or this module
(checked by tests/sources/test_adapter_imports.py).
"""

from __future__ import annotations

from typing import Final
from urllib.parse import urlsplit

from jobhunter.sources import ashby, greenhouse, lever, pinpoint, teamtailor, workable
from jobhunter.sources.base import AdapterInfo, AtsKind

ADAPTERS: Final[tuple[AdapterInfo, ...]] = (
    greenhouse.INFO,
    lever.INFO,
    ashby.INFO,
    pinpoint.INFO,
    teamtailor.INFO,
    workable.INFO,
)
BY_KIND: Final[dict[AtsKind, AdapterInfo]] = {info.kind: info for info in ADAPTERS}


def is_feed_url(url: str) -> bool:
    """True when an adapter says url is its official feed (it gets http.max_feed_mb)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False
    return any(info.is_feed_url(host, parts.path) for info in ADAPTERS)
