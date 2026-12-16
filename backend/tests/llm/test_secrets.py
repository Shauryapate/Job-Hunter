"""API keys, prompts and replies never leak into errors, logs, rows or repr()."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable, Iterator

import httpx
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy.orm import Session

from jobhunter.llm.cache import cache_key
from jobhunter.llm.config import LLMConfig
from jobhunter.llm.gemini import GeminiProvider
from jobhunter.llm.groq import GroqProvider
from jobhunter.llm.provider import LLMProvider
from jobhunter.llm.router import LLMRouter, scrub_request
from jobhunter.llm.types import LLMError
from tests.llm.helpers import (
    GEMINI_EXTRACT,
    GROQ_CHAT,
    USER_ID,
    FakeSleep,
    Job,
    cache_rows,
    call_rows,
    make_request,
)

GROQ_KEY = "gsk_LEAKCHECK_groq_7f3a9c"
GEMINI_KEY = "AIza_LEAKCHECK_gemini_2b8d"
PROMPT_MARK = "PROMPT-MARKER-5521"
REPLY_MARK = "REPLY-MARKER-8813"
Factory = Callable[[], Session]


@pytest.fixture(autouse=True)
def _debug_logs(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    caplog.set_level(logging.DEBUG)
    yield


def _router(config: LLMConfig, factory: Factory) -> LLMRouter:
    client = httpx.Client()
    providers: list[LLMProvider] = [
        GroqProvider(config.providers["groq"], SecretStr(GROQ_KEY), client),
        GeminiProvider(config.providers["gemini"], SecretStr(GEMINI_KEY), client),
    ]
    return LLMRouter(providers, config, factory, USER_ID, sleep=FakeSleep())


def _error_text(error: BaseException) -> str:
    chain = "".join(traceback.format_exception(error))
    return f"{error!s} {error!r} {chain}"


def _db_text(factory: Factory) -> str:
    calls = [vars(row) for row in call_rows(factory)]
    cache = [(row.cache_key, row.provider, row.model) for row in cache_rows(factory)]
    return repr(calls) + repr(cache)


def _assert_clean(text: str, *marks: str) -> None:
    for secret in (GROQ_KEY, GEMINI_KEY, *marks):
        assert secret not in text


FAILURES = [
    httpx.Response(429, headers={"retry-after": "1"}, json={"error": REPLY_MARK}),
    httpx.Response(500, text=REPLY_MARK),
    httpx.Response(401, json={"error": {"message": f"bad key {GROQ_KEY}"}}),
    httpx.Response(200, text=f"<html>{REPLY_MARK}</html>"),
]


@pytest.mark.parametrize("failure", FAILURES)
def test_http_failures_leak_nothing(
    llm_config: LLMConfig,
    session_factory: Factory,
    http_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
    failure: httpx.Response,
) -> None:
    groq = http_mock.post(GROQ_CHAT).mock(return_value=failure)
    gemini = http_mock.post(GEMINI_EXTRACT).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(LLMError) as caught:
        _router(llm_config, session_factory).complete(make_request(f"JSON {PROMPT_MARK}"))
    assert groq.called and gemini.called
    assert groq.calls.last.request.headers["authorization"] == f"Bearer {GROQ_KEY}"
    assert gemini.calls.last.request.headers["x-goog-api-key"] == GEMINI_KEY
    for call in gemini.calls:
        assert GEMINI_KEY not in str(call.request.url)
    _assert_clean(_error_text(caught.value), PROMPT_MARK, REPLY_MARK)
    _assert_clean(caplog.text, PROMPT_MARK, REPLY_MARK)
    _assert_clean(_db_text(session_factory), PROMPT_MARK, REPLY_MARK)


def test_bad_json_leaks_nothing(
    llm_config: LLMConfig,
    session_factory: Factory,
    http_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    groq_reply = {"choices": [{"message": {"content": f'{{"title": "{REPLY_MARK}"}}'}}]}
    http_mock.post(GROQ_CHAT).mock(return_value=httpx.Response(200, json=groq_reply))
    gemini_reply = {"candidates": [{"content": {"parts": [{"text": REPLY_MARK}]}}]}
    http_mock.post(GEMINI_EXTRACT).mock(return_value=httpx.Response(200, json=gemini_reply))
    with pytest.raises(LLMError) as caught:
        _router(llm_config, session_factory).complete_json(make_request(PROMPT_MARK), Job)
    assert caught.value.kind == "bad_json"
    _assert_clean(_error_text(caught.value), PROMPT_MARK, REPLY_MARK)
    _assert_clean(caplog.text, PROMPT_MARK, REPLY_MARK)
    _assert_clean(_db_text(session_factory), PROMPT_MARK, REPLY_MARK)


def test_success_logs_no_prompt_or_reply(
    llm_config: LLMConfig,
    session_factory: Factory,
    http_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    reply = {"choices": [{"message": {"content": f'{{"note": "{REPLY_MARK}"}}'}}]}
    http_mock.post(GROQ_CHAT).mock(return_value=httpx.Response(200, json=reply))
    router = _router(llm_config, session_factory)
    request = make_request(f"JSON {PROMPT_MARK}")
    assert REPLY_MARK in router.complete(request).text
    assert router.complete(request).cached
    _assert_clean(caplog.text, PROMPT_MARK, REPLY_MARK)
    _assert_clean(_db_text(session_factory), PROMPT_MARK, REPLY_MARK)
    [row] = cache_rows(session_factory)
    assert row.cache_key == cache_key(scrub_request(request))


@pytest.mark.parametrize(
    "raised",
    [
        # What h11 raises for a key with a newline: the message holds the header value.
        httpx.LocalProtocolError(f"Illegal header value b'Bearer {GROQ_KEY}'"),
        ValueError(f"bad header {GROQ_KEY}"),
    ],
)
def test_errors_that_quote_the_key_are_not_echoed(
    llm_config: LLMConfig,
    session_factory: Factory,
    http_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
    raised: Exception,
) -> None:
    http_mock.post(GROQ_CHAT).mock(side_effect=raised)
    http_mock.post(GEMINI_EXTRACT).mock(return_value=httpx.Response(429))
    with pytest.raises(LLMError) as caught:
        _router(llm_config, session_factory).complete(make_request())
    assert caught.value.kind == "all_failed"
    _assert_clean(_error_text(caught.value))
    _assert_clean(caplog.text)
    _assert_clean(_db_text(session_factory))


def test_repr_hides_keys(llm_config: LLMConfig, session_factory: Factory) -> None:
    router = _router(llm_config, session_factory)
    text = repr(router) + "".join(repr(p) for p in router._providers)
    _assert_clean(text)
    assert "GroqProvider(configured=True)" in text
    assert vars(router._providers[0])["_api_key"].__repr__() == "SecretStr('**********')"
