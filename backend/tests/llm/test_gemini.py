"""GeminiProvider over mocked HTTP."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from pydantic import SecretStr

from jobhunter.llm.config import LLMConfig
from jobhunter.llm.gemini import GeminiProvider
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest
from tests.llm.helpers import GEMINI_EXTRACT, make_request

KEY = "AIza_test_fake_key_0002"


def _reply(parts: list[dict[str, Any]], **extra: Any) -> httpx.Response:
    candidate: dict[str, Any] = {"content": {"role": "model", "parts": parts}}
    candidate.update(extra)
    body = {
        "candidates": [candidate],
        "usageMetadata": {"promptTokenCount": 21, "candidatesTokenCount": 9},
    }
    return httpx.Response(200, json=body)


@pytest.fixture
def gemini(llm_config: LLMConfig) -> GeminiProvider:
    return GeminiProvider(llm_config.providers["gemini"], SecretStr(KEY), httpx.Client())


def test_happy_path(gemini: GeminiProvider, http_mock: respx.MockRouter) -> None:
    route = http_mock.post(GEMINI_EXTRACT).mock(return_value=_reply([{"text": '{"a": 1}'}]))
    response = gemini.complete(make_request(max_tokens=256))
    assert response.text == '{"a": 1}'
    assert (response.provider, response.model) == ("gemini", "gemini-lite")
    assert (response.prompt_tokens, response.completion_tokens) == (21, 9)
    sent = route.calls.last.request
    assert sent.headers["x-goog-api-key"] == KEY
    assert KEY not in str(sent.url)
    assert "key=" not in str(sent.url)
    body = json.loads(sent.content)
    assert body["generationConfig"] == {
        "temperature": 0.0,
        "maxOutputTokens": 256,
        "responseMimeType": "application/json",
    }
    assert "systemInstruction" not in body


def test_role_mapping_and_system_instruction(gemini: GeminiProvider) -> None:
    request = LLMRequest(
        task="extract",
        messages=[
            LLMMessage(role="system", content="Be exact."),
            LLMMessage(role="system", content="Use JSON."),
            LLMMessage(role="user", content="Q1"),
            LLMMessage(role="assistant", content="A1"),
            LLMMessage(role="user", content="Q2"),
        ],
    )
    body = gemini.build_body(request)
    assert body["systemInstruction"] == {"parts": [{"text": "Be exact.\n\nUse JSON."}]}
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": "Q1"}]},
        {"role": "model", "parts": [{"text": "A1"}]},
        {"role": "user", "parts": [{"text": "Q2"}]},
    ]


def test_no_mime_type_without_json_mode(gemini: GeminiProvider) -> None:
    body = gemini.build_body(make_request(json_mode=False))
    assert "responseMimeType" not in body["generationConfig"]


def test_thought_parts_are_skipped(gemini: GeminiProvider, http_mock: respx.MockRouter) -> None:
    parts: list[dict[str, Any]] = [
        {"text": "thinking...", "thought": True},
        {"text": '{"a"'},
        {"text": ": 1}"},
    ]
    http_mock.post(GEMINI_EXTRACT).mock(return_value=_reply(parts, finishReason="STOP"))
    assert gemini.complete(make_request()).text == '{"a": 1}'


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
        httpx.Response(200, json={"candidates": []}),
        httpx.Response(200, json={"candidates": ["odd"]}),
        _reply([{"text": "partial"}], finishReason="SAFETY"),
        _reply([{"text": "quoted"}], finishReason="RECITATION"),
        _reply([]),
        _reply([{"text": "   "}]),
        httpx.Response(200, json={"candidates": [{"content": {"parts": "x"}}]}),
        httpx.Response(200, json={"candidates": [{"finishReason": "STOP"}]}),
    ],
)
def test_blocked_or_empty_candidate_is_http(
    gemini: GeminiProvider, http_mock: respx.MockRouter, response: httpx.Response
) -> None:
    http_mock.post(GEMINI_EXTRACT).mock(return_value=response)
    with pytest.raises(LLMError) as caught:
        gemini.complete(make_request())
    assert (caught.value.kind, caught.value.status_code) == ("http", 200)
    assert not caught.value.retryable


@pytest.mark.parametrize(
    ("response", "kind"),
    [
        (httpx.Response(429), "rate_limit"),
        (httpx.Response(500), "http"),
        (httpx.Response(403), "http"),
    ],
)
def test_status_mapping(
    gemini: GeminiProvider, http_mock: respx.MockRouter, response: httpx.Response, kind: str
) -> None:
    http_mock.post(GEMINI_EXTRACT).mock(return_value=response)
    with pytest.raises(LLMError) as caught:
        gemini.complete(make_request())
    assert caught.value.kind == kind
    assert caught.value.retry_after is None


def test_timeout(gemini: GeminiProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GEMINI_EXTRACT).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(LLMError) as caught:
        gemini.complete(make_request())
    assert caught.value.kind == "timeout"


def test_missing_usage_metadata(gemini: GeminiProvider, http_mock: respx.MockRouter) -> None:
    body = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
    http_mock.post(GEMINI_EXTRACT).mock(return_value=httpx.Response(200, json=body))
    response = gemini.complete(make_request())
    assert (response.prompt_tokens, response.completion_tokens) == (0, 0)
