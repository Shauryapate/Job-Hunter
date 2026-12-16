"""Content-addressed response cache in the llm_cache table."""

from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy import select

from jobhunter.db.models.llm import LlmCache
from jobhunter.llm.types import LLMRequest, LLMResponse
from jobhunter.llm.usage import SessionFactory

logger = logging.getLogger(__name__)


def cache_key(request: LLMRequest) -> str:
    """sha256 of everything that shapes the reply, but not provider or model.

    Callers pass the request after scrub_contact, so contact details never shape the key.
    """
    material = {
        "task": request.task,
        "messages": [[m.role, m.content] for m in request.messages],
        "temperature": request.temperature,
        "json_mode": request.json_mode,
        "max_tokens": request.max_tokens,
    }
    encoded = json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class ResponseCache:
    """Read and write cached replies. Any database error counts as a miss."""

    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    def get(self, key: str) -> LLMResponse | None:
        """The cached reply for a key, or None."""
        try:
            with self._session_factory() as session:
                row = session.scalar(select(LlmCache).where(LlmCache.cache_key == key))
                if row is None:
                    return None
                return LLMResponse(
                    text=row.response_text, provider=row.provider, model=row.model, cached=True
                )
        except Exception as exc:  # a broken cache must never break a call
            logger.warning("llm cache read failed (%s)", type(exc).__name__)
            return None

    def put(self, key: str, response: LLMResponse) -> None:
        """Store or replace the reply for a key."""
        try:
            with self._session_factory() as session:
                row = session.scalar(select(LlmCache).where(LlmCache.cache_key == key))
                if row is None:
                    row = LlmCache(cache_key=key)
                    session.add(row)
                row.provider = response.provider
                row.model = response.model
                row.response_text = response.text
                session.commit()
        except Exception as exc:
            logger.warning("llm cache write failed (%s)", type(exc).__name__)
