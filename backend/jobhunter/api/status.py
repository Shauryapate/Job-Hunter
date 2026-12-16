"""GET /api/status: provider keys, LLM calls today, resume state."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import SecretStr
from sqlalchemy.orm import Session

from jobhunter.api.deps import get_current_user_id, get_db
from jobhunter.api.schemas import ProvidersOut, ProviderStatus, ResumeStatus, StatusOut
from jobhunter.config import get_settings, get_version
from jobhunter.llm import LLMConfig, LLMConfigError, count_calls_today, load_llm_config
from jobhunter.llm.config import ProviderName
from jobhunter.resume import service

router = APIRouter()


def _has_key(key: SecretStr | None) -> bool:
    return key is not None and bool(key.get_secret_value().strip())


def _provider(
    db: Session, config: LLMConfig, name: ProviderName, key: SecretStr | None
) -> ProviderStatus:
    settings = config.providers.get(name)
    return ProviderStatus(
        configured=_has_key(key),
        calls_today=count_calls_today(db, name),
        daily_call_limit=settings.daily_call_limit if settings else 0,
    )


@router.get("/status", response_model=StatusOut)
def status(
    db: Annotated[Session, Depends(get_db)], user_id: Annotated[int, Depends(get_current_user_id)]
) -> StatusOut:
    """Which providers have keys, how many calls were used today, and the resume state."""
    try:
        config = load_llm_config()
    except LLMConfigError:
        raise HTTPException(
            status_code=500, detail="config/llm.yaml is missing or invalid."
        ) from None
    settings = get_settings()
    master = service.get_master(db, user_id)
    return StatusOut(
        providers=ProvidersOut(
            groq=_provider(db, config, "groq", settings.groq_api_key),
            gemini=_provider(db, config, "gemini", settings.gemini_api_key),
        ),
        resume=ResumeStatus(
            exists=master is not None,
            confirmed=master is not None and master.status == "confirmed",
        ),
        version=get_version(),
    )
