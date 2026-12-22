"""GroqProvider over mocked HTTP."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
import respx
from pydantic import SecretStr

from jobhunter.llm.config import LLMConfig
from jobhunter.llm.groq import GroqProvider
from jobhunter.llm.provider import parse_retry_after
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest
from tests.llm.helpers import GROQ_CHAT, make_request

KEY = "gsk_test_fake_key_0001"


def _reply(text: str, usage: dict[str, int] | None = None) -> httpx.Response:
    body: dict[str, object] = {"choices": [{"message": {"role": "assistant", "content": text}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


@pytest.fixture
def groq(llm_config: LLMConfig) -> GroqProvider:
    return GroqProvider(llm_config.providers["groq"], SecretStr(KEY), httpx.Client())


def test_happy_path(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    route = http_mock.post(GROQ_CHAT).mock(
        return_value=_reply('{"ok": true}', {"prompt_tokens": 12, "completion_tokens": 5})
    )
    response = groq.complete(make_request(max_tokens=300, temperature=0.2))
    assert response.text == '{"ok": true}'
    assert (response.provider, response.model) == ("groq", "groq-small")
    assert (response.prompt_tokens, response.completion_tokens) == (12, 5)
    sent = route.calls.last.request
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(sent.content)
    assert body["model"] == "groq-small"
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_completion_tokens"] == 300
    assert body["temperature"] == 0.2
    assert body["messages"] == [{"role": "user", "content": "Extract the job as JSON."}]
    assert KEY not in str(sent.url)


def test_write_task_uses_write_model(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GROQ_CHAT).mock(return_value=_reply("text"))
    request = LLMRequest(
        task="write", messages=[LLMMessage(role="user", content="hi")], json_mode=False
    )
    assert groq.complete(request).model == "groq-large"


def test_missing_usage_gives_zero_tokens(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GROQ_CHAT).mock(return_value=_reply("{}", {"prompt_tokens": "x"}))  # type: ignore[dict-item]
    response = groq.complete(make_request())
    assert (response.prompt_tokens, response.completion_tokens) == (0, 0)


def test_json_hint_added_when_prompt_lacks_json(groq: GroqProvider) -> None:
    body = groq.build_body(make_request("Summarise this role."))
    assert body["messages"][0]["role"] == "system"
    assert "JSON" in body["messages"][0]["content"]


def test_no_hint_and_no_format_without_json_mode(groq: GroqProvider) -> None:
    body = groq.build_body(make_request("Summarise this role.", json_mode=False))
    assert "response_format" not in body
    assert len(body["messages"]) == 1


@pytest.mark.parametrize(
    ("response", "kind", "status"),
    [
        (httpx.Response(429, headers={"retry-after": "7"}), "rate_limit", 429),
        (httpx.Response(500), "http", 500),
        (httpx.Response(503), "http", 503),
        (httpx.Response(400, json={"error": "bad"}), "http", 400),
        (httpx.Response(401), "http", 401),
        (httpx.Response(200, text="<html>not json</html>"), "http", 200),
        (httpx.Response(200, json=[1, 2]), "http", 200),
        (_reply(""), "http", 200),
        (httpx.Response(200, json={"choices": []}), "http", 200),
        (httpx.Response(200, json={"choices": [{"message": None}]}), "http", 200),
    ],
)
def test_error_mapping(
    groq: GroqProvider,
    http_mock: respx.MockRouter,
    response: httpx.Response,
    kind: str,
    status: int,
) -> None:
    http_mock.post(GROQ_CHAT).mock(return_value=response)
    with pytest.raises(LLMError) as caught:
        groq.complete(make_request())
    assert caught.value.kind == kind
    assert caught.value.status_code == status


def test_rate_limit_carries_retry_after(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GROQ_CHAT).mock(return_value=httpx.Response(429, headers={"retry-after": "7"}))
    with pytest.raises(LLMError) as caught:
        groq.complete(make_request())
    assert caught.value.retry_after == 7.0
    assert caught.value.retryable


def test_timeout(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GROQ_CHAT).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(LLMError) as caught:
        groq.complete(make_request())
    assert caught.value.kind == "timeout"
    assert caught.value.retryable


def test_network_error(groq: GroqProvider, http_mock: respx.MockRouter) -> None:
    http_mock.post(GROQ_CHAT).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(LLMError) as caught:
        groq.complete(make_request())
    assert (caught.value.kind, caught.value.status_code) == ("http", None)
    assert caught.value.retryable


def test_unexpected_send_error_is_not_retryable(
    groq: GroqProvider, http_mock: respx.MockRouter
) -> None:
    http_mock.post(GROQ_CHAT).mock(side_effect=RuntimeError("odd"))
    with pytest.raises(LLMError) as caught:
        groq.complete(make_request())
    assert caught.value.kind == "http"
    assert not caught.value.retryable


def test_no_key(llm_config: LLMConfig) -> None:
    for key in (None, SecretStr(""), SecretStr("   ")):
        provider = GroqProvider(llm_config.providers["groq"], key, httpx.Client())
        assert not provider.is_configured()
        with pytest.raises(LLMError) as caught:
            provider.complete(make_request())
        assert caught.value.kind == "no_key"


def test_default_client_is_created(llm_config: LLMConfig) -> None:
    assert GroqProvider(llm_config.providers["groq"], SecretStr(KEY)).is_configured()


def test_retryable_rules() -> None:
    assert not LLMError("bad_json").retryable
    assert not LLMError("http", status_code=404).retryable
    assert LLMError("http", status_code=502).retryable
    assert str(LLMError("budget")) == "budget"
    assert str(LLMError("http", "groq returned HTTP 500")) == "http: groq returned HTTP 500"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), ("", None), ("3", 3.0), ("2.5", 2.5), ("-4", 0.0), ("soon", None)],
)
def test_parse_retry_after_numbers(value: str | None, expected: float | None) -> None:
    assert parse_retry_after(value) == expected


def test_parse_retry_after_http_date() -> None:
    later = datetime.now(UTC) + timedelta(seconds=20)
    seconds = parse_retry_after(format_datetime(later, usegmt=True))
    assert seconds is not None
    assert 15 <= seconds <= 21
    past = datetime.now(UTC) - timedelta(hours=1)
    assert parse_retry_after(format_datetime(past, usegmt=True)) == 0.0
    assert parse_retry_after("Wed, 13 Dec 2026 10:00:00") is not None


BAD_KEYS = [
    "gsk_line_one\ngsk_line_two",
    "gsk with space",
    "gsk_tab\tinside",
    "gsk_smart“quote”",
    "gsk_été",
    "gsk_nul\x00",
]


@pytest.mark.parametrize("bad", BAD_KEYS)
def test_unusable_key_counts_as_not_configured(
    llm_config: LLMConfig, http_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture, bad: str
) -> None:
    route = http_mock.post(GROQ_CHAT).mock(return_value=_reply("{}"))
    provider = GroqProvider(llm_config.providers["groq"], SecretStr(bad), httpx.Client())
    assert not provider.is_configured()
    with pytest.raises(LLMError) as caught:
        provider.complete(make_request())
    assert caught.value.kind == "no_key"
    assert not route.called
    assert "groq API key ignored: it must be printable ASCII without spaces" in caplog.text
    assert bad not in caplog.text
    assert "gsk_" not in caplog.text


def test_key_with_only_outer_whitespace_is_usable(
    llm_config: LLMConfig, caplog: pytest.LogCaptureFixture
) -> None:
    provider = GroqProvider(llm_config.providers["groq"], SecretStr(f" {KEY}\r\n"), httpx.Client())
    assert provider.is_configured()
    assert "ignored" not in caplog.text
