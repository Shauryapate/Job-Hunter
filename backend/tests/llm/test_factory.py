"""get_llm_router builds from settings and config/llm.yaml."""

from __future__ import annotations

import httpx
import pytest
import respx

from jobhunter.config import Settings, get_settings
from jobhunter.db.base import Base
from jobhunter.db.session import SessionLocal, ensure_default_user, get_engine
from jobhunter.llm import LLMError, LLMRouter, get_llm_router, load_llm_config
from tests.llm.helpers import make_request


def test_builds_without_keys_and_raises_no_key(settings: Settings) -> None:
    router = get_llm_router()
    assert isinstance(router, LLMRouter)
    assert repr(router) == "LLMRouter(providers=['groq', 'gemini'])"
    with pytest.raises(LLMError) as caught:
        router.complete(make_request())
    assert caught.value.kind == "no_key"


def test_uses_keys_from_settings(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, http_mock: respx.MockRouter
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_factory_fake")
    get_settings.cache_clear()
    engine = get_engine()
    Base.metadata.create_all(engine)
    with SessionLocal(bind=engine) as session:
        ensure_default_user(session, get_settings().default_user_id)
    base_url = load_llm_config().providers["groq"].base_url
    reply = {"choices": [{"message": {"content": "{}"}}]}
    route = http_mock.post(f"{base_url}/chat/completions").mock(
        return_value=httpx.Response(200, json=reply)
    )
    response = get_llm_router(httpx.Client()).complete(make_request())
    assert response.provider == "groq"
    assert route.calls.last.request.headers["authorization"] == "Bearer gsk_factory_fake"
