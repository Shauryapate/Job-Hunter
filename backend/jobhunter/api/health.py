"""GET /api/health."""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_db
from jobhunter.config import get_version

router = APIRouter()
logger = logging.getLogger(__name__)


class HealthOut(BaseModel):
    """Health response."""

    status: Literal["ok"]
    db: Literal["ok", "error"]
    version: str


@router.get("/health", response_model=HealthOut)
def health(db: Annotated[Session, Depends(get_db)]) -> HealthOut:
    """Report liveness and whether the database answers. Never raises."""
    try:
        db.execute(text("SELECT 1"))
        db_state: Literal["ok", "error"] = "ok"
    except Exception:
        logger.warning("health check: database not reachable")
        db_state = "error"
    return HealthOut(status="ok", db=db_state, version=get_version())
