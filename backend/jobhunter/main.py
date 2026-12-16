"""FastAPI app factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from jobhunter.api import health, resume, status
from jobhunter.config import get_settings, get_version
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.logging_setup import setup_logging

# Add new routers here: one line each.
ROUTERS: list[APIRouter] = [health.router, status.router, resume.router]

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """On startup make sure the default user exists."""
    try:
        with SessionLocal(bind=get_engine()) as session:
            ensure_default_user(session, get_settings().default_user_id)
    except SQLAlchemyError:
        logger.warning("could not ensure default user; run 'python -m jobhunter.cli migrate'")
    yield


def create_app() -> FastAPI:
    """Build the API application."""
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title="JobHunter", version=get_version(), lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for router in ROUTERS:
        app.include_router(router, prefix="/api")
    return app
