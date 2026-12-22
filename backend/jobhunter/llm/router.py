"""The router: cache, provider order, skips, retries, JSON validation, usage log."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from datetime import datetime

import httpx
from pydantic import BaseModel
from sqlalchemy.orm import Session

from jobhunter.config import Settings, get_settings
from jobhunter.db.base import utcnow
from jobhunter.db.session import SessionLocal, get_engine
from jobhunter.llm.cache import ResponseCache, cache_key
from jobhunter.llm.config import LLMConfig, ProviderConfig, load_llm_config
from jobhunter.llm.gemini import GeminiProvider
from jobhunter.llm.groq import GroqProvider
from jobhunter.llm.json_tools import SchemaMismatch, parse_model
from jobhunter.llm.provider import LLMProvider
from jobhunter.llm.scrub import scrub_contact
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest, LLMResponse
from jobhunter.llm.usage import CallRecord, SessionFactory, count_calls_today, record_call

logger = logging.getLogger(__name__)

_PERSONAL_BLOCKED = "personal data is not allowed on the remaining providers"
_CORRECTION = (
    "Your previous reply did not match the required JSON format. Problems: {detail}. "
    "Reply again with only the corrected JSON object."
)

type Check[V] = Callable[[str], V]


class _BadReply(Exception):
    """Internal: a reply arrived but failed the check. Never leaves this module."""

    def __init__(self, text: str, detail: str) -> None:
        super().__init__("bad reply")
        self.text = text
        self.detail = detail


def _accept_any(_text: str) -> None:
    return None


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def scrub_request(request: LLMRequest) -> LLMRequest:
    """A copy of the request with contact details removed from every message."""
    messages = [LLMMessage(role=m.role, content=scrub_contact(m.content)) for m in request.messages]
    return request.model_copy(update={"messages": messages})


def _with_correction(request: LLMRequest, reply: str, detail: str) -> LLMRequest:
    extra = [
        LLMMessage(role="assistant", content=reply),
        LLMMessage(role="user", content=_CORRECTION.format(detail=detail)),
    ]
    return scrub_request(request.model_copy(update={"messages": [*request.messages, *extra]}))


class LLMRouter:
    """Sends a request to the first provider that can take it. See ARCHITECTURE section 5."""

    def __init__(
        self,
        providers: Sequence[LLMProvider],
        config: LLMConfig,
        session_factory: SessionFactory,
        user_id: int,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        by_name = {p.name: p for p in providers}
        self._providers = [by_name[name] for name in config.order if name in by_name]
        self._settings: dict[str, ProviderConfig] = {
            name: value for name, value in config.providers.items()
        }
        self._config = config
        self._session_factory = session_factory
        self._user_id = user_id
        self._sleep = sleep
        self._clock = clock
        self._cache = ResponseCache(session_factory)

    def __repr__(self) -> str:
        return f"LLMRouter(providers={[p.name for p in self._providers]})"

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Reply text from the first provider that answers."""
        response, _ = self._run(request, _accept_any)
        return response

    def complete_json[T: BaseModel](self, request: LLMRequest, schema: type[T]) -> T:
        """A reply parsed and validated against schema. Raises LLMError("bad_json")."""

        def check(text: str) -> T:
            return parse_model(text, schema)

        _, value = self._run(request, check)
        return value

    # --- the main loop -------------------------------------------------------------

    def _run[V](self, request: LLMRequest, check: Check[V]) -> tuple[LLMResponse, V]:
        clean = scrub_request(request)
        key = cache_key(clean)
        hit = self._from_cache(key, clean, check)
        if hit is not None:
            return hit
        failures: list[str] = []
        for provider in self._eligible(clean):
            try:
                response, value = self._try_provider(provider, clean, check)
            except LLMError as exc:
                failures.append(f"{provider.name}={exc.kind}")
                continue
            if self._config.cache.enabled:
                self._cache.put(key, response)
            return response, value
        raise self._final_error(clean, failures)

    def _final_error(self, request: LLMRequest, failures: list[str]) -> LLMError:
        if any(item.endswith("=bad_json") for item in failures):
            return LLMError("bad_json", "no provider returned JSON that fits the schema")
        if failures and all(item.endswith("=budget") for item in failures):
            return LLMError("budget", "every allowed provider reached its daily call limit")
        message = "all providers failed: " + ", ".join(failures)
        if request.personal and self._personal_skipped():
            message += f"; {_PERSONAL_BLOCKED}"
        return LLMError("all_failed", message)

    def _from_cache[V](
        self, key: str, request: LLMRequest, check: Check[V]
    ) -> tuple[LLMResponse, V] | None:
        """A cached reply that passes the check. A reply that fails it counts as a miss."""
        if not self._config.cache.enabled:
            return None
        cached = self._cache.get(key)
        if cached is None:
            return None
        try:
            value = check(cached.text)
        except SchemaMismatch:
            return None
        record = CallRecord(
            cached.provider, cached.model, request.task, request.purpose, "cache_hit"
        )
        record_call(self._session_factory, self._user_id, record)
        return cached, value

    # --- choosing providers --------------------------------------------------------

    def _settings_for(self, provider: LLMProvider) -> ProviderConfig:
        return self._settings[provider.name]

    def _allows_personal(self, provider: LLMProvider) -> bool:
        return self._settings_for(provider).allow_personal

    def _personal_skipped(self) -> bool:
        return any(p.is_configured() and not self._allows_personal(p) for p in self._providers)

    def _eligible(self, request: LLMRequest) -> list[LLMProvider]:
        """Providers to try, in order. Raises no_key, all_failed or budget when none."""
        configured = [p for p in self._providers if p.is_configured()]
        if not configured:
            raise LLMError("no_key", "no LLM provider has an API key")
        allowed = [p for p in configured if not request.personal or self._allows_personal(p)]
        if not allowed:
            raise LLMError("all_failed", _PERSONAL_BLOCKED)
        within = [p for p in allowed if not self._over_budget(p)]
        if not within:
            raise LLMError("budget", "every allowed provider reached its daily call limit")
        return within

    def _over_budget(self, provider: LLMProvider) -> bool:
        limit = self._settings_for(provider).daily_call_limit
        try:
            with self._session_factory() as session:
                used = count_calls_today(session, provider.name, self._clock())
        except Exception as exc:  # cannot count: do not block the call
            logger.warning("llm budget check failed (%s)", type(exc).__name__)
            return False
        if used >= limit:
            logger.info("llm provider %s skipped: daily call limit reached", provider.name)
            return True
        return False

    # --- one provider --------------------------------------------------------------

    def _try_provider[V](
        self, provider: LLMProvider, request: LLMRequest, check: Check[V]
    ) -> tuple[LLMResponse, V]:
        """Retries, then one corrective retry when the reply fails the check.

        Once the provider has answered with a reply that failed the check, its failure is
        bad_json, even when the corrective retry then fails on the network or the budget."""
        try:
            return self._with_retries(provider, request, check)
        except _BadReply as bad:
            corrective = _with_correction(request, bad.text, bad.detail)
        try:
            return self._with_retries(provider, corrective, check)
        except (_BadReply, LLMError):
            pass
        raise LLMError("bad_json", f"{provider.name} reply did not fit the schema")

    def _with_retries[V](
        self, provider: LLMProvider, request: LLMRequest, check: Check[V]
    ) -> tuple[LLMResponse, V]:
        attempt = 0
        while True:
            try:
                return self._attempt(provider, request, check)
            except LLMError as exc:
                if attempt >= self._config.retries or not exc.retryable:
                    raise
                self._sleep(self._wait_seconds(exc, attempt))
                attempt += 1

    def _wait_seconds(self, error: LLMError, attempt: int) -> float:
        cap = self._config.max_wait_seconds
        if error.retry_after is not None:
            return min(error.retry_after, cap)
        return min(self._config.backoff_seconds * 2.0**attempt, cap)

    def _attempt[V](
        self, provider: LLMProvider, request: LLMRequest, check: Check[V]
    ) -> tuple[LLMResponse, V]:
        """One provider call and one usage row. The daily limit is checked before every call,
        so retries and the corrective retry can never pass it."""
        if self._over_budget(provider):
            raise LLMError("budget", f"{provider.name} reached its daily call limit")
        model = self._settings_for(provider).models.for_task(request.task)
        started = time.monotonic()
        try:
            response = provider.complete(request)
        except LLMError as exc:
            self._record_error(request, provider.name, model, exc.kind, started)
            logger.info("llm attempt failed: provider=%s kind=%s", provider.name, exc.kind)
            raise
        except Exception as exc:  # a provider bug must not crash the run
            self._record_error(request, provider.name, model, "http", started)
            logger.warning("llm provider %s raised %s", provider.name, type(exc).__name__)
            raise LLMError(
                "http", f"{provider.name} failed unexpectedly", retryable=False
            ) from None
        response = response.model_copy(update={"latency_ms": _elapsed_ms(started)})
        try:
            value = check(response.text)
        except SchemaMismatch as exc:
            self._record_reply(request, response, "error", "bad_json")
            logger.info("llm reply failed the schema: provider=%s", provider.name)
            raise _BadReply(response.text, exc.detail) from None
        self._record_reply(request, response, "ok", None)
        return response, value

    # --- usage rows ----------------------------------------------------------------

    def _record_error(
        self, request: LLMRequest, provider: str, model: str, kind: str, started: float
    ) -> None:
        record = CallRecord(
            provider,
            model,
            request.task,
            request.purpose,
            "error",
            kind,
            latency_ms=_elapsed_ms(started),
        )
        record_call(self._session_factory, self._user_id, record)

    def _record_reply(
        self, request: LLMRequest, response: LLMResponse, status: str, kind: str | None
    ) -> None:
        record = CallRecord(
            response.provider,
            response.model,
            request.task,
            request.purpose,
            status,
            kind,
            response.prompt_tokens,
            response.completion_tokens,
            response.latency_ms,
        )
        record_call(self._session_factory, self._user_id, record)


# --- building the router from settings -------------------------------------------

_PROVIDER_CLASSES: dict[str, type[GroqProvider] | type[GeminiProvider]] = {
    "groq": GroqProvider,
    "gemini": GeminiProvider,
}


def build_providers(
    config: LLMConfig, settings: Settings, client: httpx.Client
) -> list[LLMProvider]:
    """One provider per configured name, each with its key from settings."""
    keys = {"groq": settings.groq_api_key, "gemini": settings.gemini_api_key}
    return [
        _PROVIDER_CLASSES[name](provider_config, keys[name], client)
        for name, provider_config in config.providers.items()
    ]


def get_llm_router(client: httpx.Client | None = None) -> LLMRouter:
    """The router for this app. Builds even with no keys; calls then raise no_key."""
    settings = get_settings()
    config = load_llm_config()
    engine = get_engine()
    http = client if client is not None else httpx.Client()

    def session_factory() -> Session:
        return SessionLocal(bind=engine)

    providers = build_providers(config, settings, http)
    return LLMRouter(providers, config, session_factory, settings.default_user_id)
