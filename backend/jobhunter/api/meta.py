"""GET /api/meta: role families, cities, source kinds, categories and hiring systems.

Each hiring system carries may_close from sources.yaml feeds (the value confirm-feed answers),
so the Companies page can warn before the owner confirms a board that old jobs may close.

Also the config helper of the Phase 1 routers: a broken config file gives 500 with the file
name only, {"detail": "config/<name>.yaml is missing or invalid."}.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import get_args

from fastapi import APIRouter, HTTPException

from jobhunter.api.schemas_jobs import AtsKindOut, FamilyOut, MetaOut
from jobhunter.pipeline.config import Category
from jobhunter.pipeline.run import RunConfigError, load_locations, load_roles, load_sources
from jobhunter.sources import adapters
from jobhunter.sources.base import SOURCE_KINDS

router = APIRouter()
logger = logging.getLogger(__name__)


def config_error(error: RunConfigError) -> HTTPException:
    """The 500 for a broken config file. The log line holds the reason, the answer only the name."""
    logger.warning("%s", error)
    return HTTPException(status_code=500, detail=error.public_message)


def with_config[T](loader: Callable[[], T]) -> T:
    """Call a config loader; a broken file becomes the 500 above."""
    try:
        return loader()
    except RunConfigError as error:
        raise config_error(error) from None


@router.get("/meta", response_model=MetaOut)
def meta() -> MetaOut:
    """Filter values for the screens."""
    roles = with_config(load_roles)
    locations = with_config(load_locations)
    feeds = with_config(load_sources).feeds
    return MetaOut(
        families=[FamilyOut(key=key, label=f.label) for key, f in roles.families.items()],
        cities=sorted(locations.aliases, key=str.lower),
        source_kinds=list(SOURCE_KINDS),
        categories=list(get_args(Category)),
        ats_kinds=[
            AtsKindOut(key=info.kind, label=info.label, may_close=feeds[info.kind].may_close)
            for info in adapters.ADAPTERS
        ],
    )
