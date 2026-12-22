"""The provider interface and a shared httpx base for real providers."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx
from pydantic import SecretStr

from jobhunter.config import is_usable_key
from jobhunter.llm.config import ProviderConfig
from jobhunter.llm.types import LLMError, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)


class LLMProvider(Protocol):
    """Anything that can answer an LLMRequest."""

    name: str

    def is_configured(self) -> bool: ...

    def complete(self, request: LLMRequest) -> LLMResponse: ...


def parse_retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (number or HTTP date). None when absent or bad."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _status_error(provider: str, response: httpx.Response) -> LLMError:
    status = response.status_code
    if status == 429:
        retry_after = parse_retry_after(response.headers.get("retry-after"))
        return LLMError(
            "rate_limit", f"{provider} rate limited", status_code=status, retry_after=retry_after
        )
    return LLMError("http", f"{provider} returned HTTP {status}", status_code=status)


def _checked_key(provider: str, api_key: SecretStr | None) -> SecretStr | None:
    """The key, or None when it holds characters that a header must not carry."""
    if api_key is None:
        return None
    if is_usable_key(api_key.get_secret_value().strip()):
        return api_key
    if api_key.get_secret_value().strip():
        logger.warning(
            "%s API key ignored: it must be printable ASCII without spaces; "
            "the provider counts as not configured",
            provider,
        )
    return None


class HttpProvider:
    """Common plumbing: key handling, model lookup, POST with error mapping.

    The key is kept as SecretStr and only turned into text inside request headers.
    Errors are rebuilt from scratch (no exception chaining) so nothing from httpx,
    such as a header value, can leak into a message or traceback.
    """

    name = "base"

    def __init__(
        self,
        config: ProviderConfig,
        api_key: SecretStr | None,
        client: httpx.Client | None = None,
    ) -> None:
        self._config = config
        self._api_key = _checked_key(self.name, api_key)
        self._client = client if client is not None else httpx.Client()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(configured={self.is_configured()})"

    def is_configured(self) -> bool:
        """True when a usable API key is set (see is_usable_key)."""
        return bool(self._key())

    def model_for(self, request: LLMRequest) -> str:
        """Model name for the request's task."""
        return self._config.models.for_task(request.task)

    def _key(self) -> str:
        return self._api_key.get_secret_value().strip() if self._api_key else ""

    def _require_key(self) -> str:
        key = self._key()
        if not key:
            raise LLMError("no_key", f"{self.name} has no API key")
        return key

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        """POST JSON and return the decoded JSON object, or raise LLMError."""
        response = self._post_once(url, headers, body)
        if response.status_code != 200:
            raise _status_error(self.name, response)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise LLMError("http", f"{self.name} sent a reply that is not JSON", status_code=200)
        return payload

    def _post_once(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> httpx.Response:
        error: LLMError
        try:
            return self._client.post(
                url, headers=headers, json=body, timeout=self._config.timeout_seconds
            )
        except httpx.TimeoutException:
            error = LLMError("timeout", f"{self.name} request timed out")
        except httpx.HTTPError:
            error = LLMError("http", f"{self.name} network error")
        except Exception:  # bad header value and similar: never echo the cause
            error = LLMError("http", f"{self.name} request could not be sent", retryable=False)
        raise error


def empty_reply(provider: str) -> LLMError:
    """A 200 reply that holds no usable text."""
    return LLMError("http", f"{provider} reply was empty or blocked", status_code=200)


def as_int(value: Any) -> int:
    """Token counts arrive as ints; anything else counts as 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
