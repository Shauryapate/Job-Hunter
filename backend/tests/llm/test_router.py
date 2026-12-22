"""LLMRouter: cache, order, retries, skips, budget, errors and usage rows."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from jobhunter.db.base import utcnow
from jobhunter.db.models.llm import LlmCall
from jobhunter.llm.cache import cache_key
from jobhunter.llm.config import LLMConfig, parse_llm_config
from jobhunter.llm.router import LLMRouter, scrub_request
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest, LLMResponse
from jobhunter.llm.usage import count_calls_today
from tests.llm.conftest import RouterFactory
from tests.llm.helpers import (
    USER_ID,
    FakeProvider,
    FakeSleep,
    Job,
    Outcome,
    cache_rows,
    call_rows,
    config_data,
    http_error,
    make_request,
    rate_limited,
    statuses,
)

Factory = Callable[[], Session]


def _add_calls(factory: Factory, provider: str, count: int, **fields: object) -> None:
    with factory() as session:
        for _ in range(count):
            values: dict[str, object] = {"status": "ok", **fields}
            session.add(
                LlmCall(user_id=USER_ID, provider=provider, model="m", task="extract", **values)
            )
        session.commit()


# --- happy path and cache -----------------------------------------------------------


def test_first_provider_answers(make_router: RouterFactory, session_factory: Factory) -> None:
    groq, gemini = FakeProvider("groq", ["hello"]), FakeProvider("gemini")
    response = make_router(groq, gemini).complete(make_request(purpose="jd-extract"))
    assert (response.text, response.provider, response.cached) == ("hello", "groq", False)
    assert gemini.requests == []
    [row] = call_rows(session_factory)
    assert (row.provider, row.model, row.task, row.purpose) == (
        "groq",
        "groq-model",
        "extract",
        "jd-extract",
    )
    assert (row.status, row.error_kind, row.prompt_tokens, row.completion_tokens) == (
        "ok",
        None,
        11,
        7,
    )
    assert row.latency_ms >= 0
    assert row.user_id == USER_ID


def test_order_follows_config_not_argument_order(
    make_router: RouterFactory, llm_config: LLMConfig
) -> None:
    groq, gemini = FakeProvider("groq", ["g"]), FakeProvider("gemini", ["m"])
    config = parse_llm_config(config_data(order=["gemini", "groq"]))
    assert make_router(groq, gemini, config=config).complete(make_request()).provider == "gemini"
    assert (
        repr(make_router(groq, gemini, config=config)) == "LLMRouter(providers=['gemini', 'groq'])"
    )


def test_cache_hit_skips_providers(make_router: RouterFactory, session_factory: Factory) -> None:
    groq = FakeProvider("groq", ["first"])
    router = make_router(groq)
    router.complete(make_request())
    again = router.complete(make_request())
    assert (again.text, again.cached, again.provider, again.model) == (
        "first",
        True,
        "groq",
        "groq-model",
    )
    assert len(groq.requests) == 1
    assert statuses(session_factory) == [("groq", "ok", None), ("groq", "cache_hit", None)]


def test_cache_is_shared_across_providers(make_router: RouterFactory) -> None:
    make_router(FakeProvider("gemini", ["from gemini"])).complete(make_request())
    groq = FakeProvider("groq")
    assert make_router(groq).complete(make_request()).text == "from gemini"
    assert groq.requests == []


def test_cache_disabled(make_router: RouterFactory, session_factory: Factory) -> None:
    config = parse_llm_config(config_data(cache={"enabled": False}))
    groq = FakeProvider("groq", ["a", "b"])
    router = make_router(groq, config=config)
    assert [router.complete(make_request()).text for _ in range(2)] == ["a", "b"]
    assert cache_rows(session_factory) == []


def test_cache_key_inputs() -> None:
    base = make_request()
    assert cache_key(base) == cache_key(make_request())
    changed = [
        make_request("Other text"),
        make_request(temperature=0.5),
        make_request(json_mode=False),
        make_request(max_tokens=10),
        LLMRequest(task="write", messages=base.messages),
        LLMRequest(
            task="extract", messages=[LLMMessage(role="system", content=base.messages[0].content)]
        ),
    ]
    assert all(cache_key(r) != cache_key(base) for r in changed)
    assert cache_key(make_request(purpose="x", personal=True)) == cache_key(base)


def test_contact_details_are_scrubbed_before_provider_and_cache_key(
    make_router: RouterFactory,
) -> None:
    groq = FakeProvider("groq", ["ok"])
    router = make_router(groq)
    router.complete(make_request("Asha, asha.mehta@example.com, +91 90000 00000, 87% recall"))
    sent = groq.requests[0].messages[0].content
    assert sent == "Asha, [email], [phone], 87% recall"
    other = make_router(FakeProvider("groq")).complete(
        make_request("Asha, other@example.org, 9123456789, 87% recall")
    )
    assert other.cached


def test_scrub_request_keeps_other_fields() -> None:
    request = make_request("x@example.com", personal=True, purpose="p", max_tokens=9)
    clean = scrub_request(request)
    assert clean.messages[0].content == "[email]"
    assert (clean.personal, clean.purpose, clean.max_tokens) == (True, "p", 9)
    assert request.messages[0].content == "x@example.com"


# --- retries and failover -----------------------------------------------------------


def test_failover_on_rate_limit_after_retries(
    make_router: RouterFactory, session_factory: Factory, fake_sleep: FakeSleep
) -> None:
    groq = FakeProvider("groq", [rate_limited(), rate_limited(), rate_limited()])
    gemini = FakeProvider("gemini", ["backup"])
    response = make_router(groq, gemini).complete(make_request())
    assert response.provider == "gemini"
    assert len(groq.requests) == 3
    assert fake_sleep.waits == [2.0, 4.0]
    assert statuses(session_factory) == [
        ("groq", "error", "rate_limit"),
        ("groq", "error", "rate_limit"),
        ("groq", "error", "rate_limit"),
        ("gemini", "ok", None),
    ]


def test_retry_then_success_on_same_provider(
    make_router: RouterFactory, fake_sleep: FakeSleep
) -> None:
    groq = FakeProvider("groq", [LLMError("timeout"), http_error(502), "fine"])
    assert make_router(groq).complete(make_request()).text == "fine"
    assert fake_sleep.waits == [2.0, 4.0]


def test_network_error_is_retried(make_router: RouterFactory, fake_sleep: FakeSleep) -> None:
    groq = FakeProvider("groq", [http_error(None), "fine"])
    assert make_router(groq).complete(make_request()).text == "fine"
    assert fake_sleep.waits == [2.0]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 200])
def test_4xx_is_not_retried(
    make_router: RouterFactory, fake_sleep: FakeSleep, session_factory: Factory, status: int
) -> None:
    groq = FakeProvider("groq", [http_error(status)])
    gemini = FakeProvider("gemini", ["backup"])
    assert make_router(groq, gemini).complete(make_request()).provider == "gemini"
    assert len(groq.requests) == 1
    assert fake_sleep.waits == []
    assert statuses(session_factory)[0] == ("groq", "error", "http")


@pytest.mark.parametrize(("retry_after", "wait"), [(7.0, 7.0), (0.0, 0.0), (120.0, 30.0)])
def test_retry_after_is_honoured_and_capped(
    make_router: RouterFactory, fake_sleep: FakeSleep, retry_after: float, wait: float
) -> None:
    groq = FakeProvider("groq", [rate_limited(retry_after), "ok"])
    make_router(groq).complete(make_request())
    assert fake_sleep.waits == [wait]


def test_backoff_is_capped(make_router: RouterFactory, fake_sleep: FakeSleep) -> None:
    data = config_data(retries=6, backoff_seconds=5)
    data["providers"]["groq"]["daily_call_limit"] = 10
    config = parse_llm_config(data)
    outcomes: list[Outcome] = [*[LLMError("timeout")] * 6, "ok"]
    groq = FakeProvider("groq", outcomes)
    make_router(groq, config=config).complete(make_request())
    assert fake_sleep.waits == [5.0, 10.0, 20.0, 30.0, 30.0, 30.0]


def test_max_wait_comes_from_config(make_router: RouterFactory, fake_sleep: FakeSleep) -> None:
    config = parse_llm_config(config_data(retries=3, backoff_seconds=4, max_wait_seconds=6))
    outcomes: list[Outcome] = [rate_limited(100.0), LLMError("timeout"), LLMError("timeout"), "ok"]
    groq = FakeProvider("groq", outcomes)
    make_router(groq, config=config).complete(make_request())
    assert fake_sleep.waits == [6.0, 6.0, 6.0]


def test_zero_retries(make_router: RouterFactory, fake_sleep: FakeSleep) -> None:
    config = parse_llm_config(config_data(retries=0))
    groq, gemini = FakeProvider("groq", [rate_limited()]), FakeProvider("gemini", ["ok"])
    assert make_router(groq, gemini, config=config).complete(make_request()).provider == "gemini"
    assert fake_sleep.waits == []


def test_unexpected_provider_exception_becomes_http(
    make_router: RouterFactory, session_factory: Factory, fake_sleep: FakeSleep
) -> None:
    groq = FakeProvider("groq", [KeyError("choices")])
    gemini = FakeProvider("gemini", ["ok"])
    assert make_router(groq, gemini).complete(make_request()).provider == "gemini"
    assert statuses(session_factory)[0] == ("groq", "error", "http")
    assert fake_sleep.waits == []


def test_all_failed(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", [http_error(400)])
    gemini = FakeProvider("gemini", [http_error(401)])
    with pytest.raises(LLMError) as caught:
        make_router(groq, gemini).complete(make_request())
    assert caught.value.kind == "all_failed"
    assert "groq=http" in str(caught.value)
    assert "gemini=http" in str(caught.value)
    assert "personal" not in str(caught.value)


def test_failures_are_not_cached(make_router: RouterFactory, session_factory: Factory) -> None:
    with pytest.raises(LLMError):
        make_router(FakeProvider("groq", [http_error(400)])).complete(make_request())
    assert cache_rows(session_factory) == []


# --- keys, personal data and budget -------------------------------------------------


def test_no_key(make_router: RouterFactory, session_factory: Factory) -> None:
    groq = FakeProvider("groq", configured=False)
    gemini = FakeProvider("gemini", configured=False)
    for personal in (False, True):
        with pytest.raises(LLMError) as caught:
            make_router(groq, gemini).complete(make_request(personal=personal))
        assert caught.value.kind == "no_key"
    assert call_rows(session_factory) == []


def test_no_providers_at_all(make_router: RouterFactory) -> None:
    with pytest.raises(LLMError) as caught:
        make_router().complete(make_request())
    assert caught.value.kind == "no_key"


def test_unconfigured_provider_is_skipped(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", configured=False)
    gemini = FakeProvider("gemini", ["ok"])
    assert make_router(groq, gemini).complete(make_request()).provider == "gemini"
    assert groq.requests == []


def test_personal_request_skips_provider_without_permission(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", ["resume answer"])
    gemini = FakeProvider("gemini")
    assert make_router(groq, gemini).complete(make_request(personal=True)).provider == "groq"
    groq_down = FakeProvider("groq", configured=False)
    with pytest.raises(LLMError) as caught:
        make_router(groq_down, gemini).complete(make_request("Resume line", personal=True))
    assert caught.value.kind == "all_failed"
    assert "personal data is not allowed" in str(caught.value)
    assert "Resume line" not in str(caught.value)
    assert gemini.requests == []


def test_personal_request_when_allowed_provider_fails(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", [http_error(400)])
    gemini = FakeProvider("gemini")
    with pytest.raises(LLMError) as caught:
        make_router(groq, gemini).complete(make_request(personal=True))
    assert caught.value.kind == "all_failed"
    assert "groq=http" in str(caught.value)
    assert "personal data is not allowed" in str(caught.value)
    assert gemini.requests == []


def test_personal_allowed_on_gemini_when_config_says_so(make_router: RouterFactory) -> None:
    data = config_data()
    data["providers"]["gemini"]["allow_personal"] = True
    gemini = FakeProvider("gemini", ["ok"])
    router = make_router(
        FakeProvider("groq", configured=False), gemini, config=parse_llm_config(data)
    )
    assert router.complete(make_request(personal=True)).provider == "gemini"


@pytest.mark.usefixtures("frozen_clock")
def test_provider_over_budget_is_skipped(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    _add_calls(session_factory, "groq", 4)
    _add_calls(session_factory, "groq", 1, status="error", error_kind="timeout")
    groq, gemini = FakeProvider("groq"), FakeProvider("gemini", ["ok"])
    assert make_router(groq, gemini).complete(make_request()).provider == "gemini"
    assert groq.requests == []


@pytest.mark.usefixtures("frozen_clock")
def test_cache_hits_and_old_calls_do_not_use_budget(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    yesterday = utcnow() - timedelta(days=1)
    _add_calls(session_factory, "groq", 5, status="cache_hit")
    _add_calls(session_factory, "groq", 5, created_at=yesterday, updated_at=yesterday)
    _add_calls(session_factory, "gemini", 5)
    groq = FakeProvider("groq", ["ok"])
    assert make_router(groq, FakeProvider("gemini")).complete(make_request()).provider == "groq"


@pytest.mark.usefixtures("frozen_clock")
def test_all_over_budget(make_router: RouterFactory, session_factory: Factory) -> None:
    _add_calls(session_factory, "groq", 5)
    _add_calls(session_factory, "gemini", 5)
    with pytest.raises(LLMError) as caught:
        make_router(FakeProvider("groq"), FakeProvider("gemini")).complete(make_request())
    assert caught.value.kind == "budget"


@pytest.mark.usefixtures("frozen_clock")
def test_zero_limit_means_never(make_router: RouterFactory) -> None:
    data = config_data()
    data["providers"]["groq"]["daily_call_limit"] = 0
    groq, gemini = FakeProvider("groq"), FakeProvider("gemini", ["ok"])
    router = make_router(groq, gemini, config=parse_llm_config(data))
    assert router.complete(make_request()).provider == "gemini"


@pytest.mark.usefixtures("frozen_clock")
def test_personal_skip_comes_before_budget(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    _add_calls(session_factory, "groq", 5)
    with pytest.raises(LLMError) as caught:
        make_router(FakeProvider("groq"), FakeProvider("gemini")).complete(
            make_request(personal=True)
        )
    assert caught.value.kind == "budget"


# --- the database failing must not break a call -------------------------------------


def test_broken_database_does_not_break_the_call(
    llm_config: LLMConfig, fake_sleep: FakeSleep, caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> Session:
        raise RuntimeError("database is down")

    groq = FakeProvider("groq", ["still works"])
    router = LLMRouter([groq], llm_config, broken, USER_ID, sleep=fake_sleep)
    assert router.complete(make_request()).text == "still works"
    text = caplog.text
    assert "llm cache read failed (RuntimeError)" in text
    assert "llm budget check failed (RuntimeError)" in text
    assert "llm usage row not written (RuntimeError)" in text
    assert "llm cache write failed (RuntimeError)" in text
    assert "database is down" not in text


def test_usage_row_failure_is_logged_and_swallowed(
    make_router: RouterFactory, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Session) -> None:
        raise RuntimeError("disk full")

    groq = FakeProvider("groq", ["ok"])
    router = make_router(groq)
    monkeypatch.setattr(Session, "commit", refuse)
    assert router.complete(make_request()).text == "ok"
    assert "llm usage row not written" in caplog.text


def test_response_from_provider_keeps_its_fields(make_router: RouterFactory) -> None:
    reply = LLMResponse(text="t", provider="groq", model="custom", prompt_tokens=3)
    response = make_router(FakeProvider("groq", [reply])).complete(make_request())
    assert (response.model, response.prompt_tokens) == ("custom", 3)


# --- the daily limit is checked before every attempt (QC 10) -------------------------------


def _limit(limit: int, **overrides: object) -> LLMConfig:
    data = config_data(**overrides)
    for provider in data["providers"].values():
        provider["daily_call_limit"] = limit
    return parse_llm_config(data)


@pytest.mark.usefixtures("frozen_clock")
def test_retries_never_pass_the_daily_limit(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    groq = FakeProvider("groq", [LLMError("timeout")] * 11)
    router = make_router(groq, config=_limit(5, retries=10))
    with pytest.raises(LLMError) as caught:
        router.complete(make_request())
    assert caught.value.kind == "budget"
    assert len(groq.requests) == 5
    assert len(call_rows(session_factory)) == 5


@pytest.mark.usefixtures("frozen_clock")
def test_limit_counts_earlier_calls_of_the_day(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    _add_calls(session_factory, "groq", 3)
    groq = FakeProvider("groq", [LLMError("timeout")] * 5)
    gemini = FakeProvider("gemini", ["ok"])
    router = make_router(groq, gemini, config=_limit(5, retries=4))
    assert router.complete(make_request()).provider == "gemini"
    assert len(groq.requests) == 2


@pytest.mark.usefixtures("frozen_clock")
def test_corrective_json_retry_never_passes_the_daily_limit(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    _add_calls(session_factory, "groq", 4)
    groq = FakeProvider("groq", ['{"title": 1}', '{"title": "x", "years": 1}'])
    with pytest.raises(LLMError) as caught:
        make_router(groq, config=_limit(5)).complete_json(make_request(), Job)
    assert caught.value.kind == "bad_json"
    assert len(groq.requests) == 1
    assert len(call_rows(session_factory)) == 5


@pytest.mark.usefixtures("frozen_clock")
def test_limit_five_over_both_providers_and_every_retry_kind(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    """Rate limits, timeouts, bad JSON and corrective retries together: at most 5 calls each."""
    many: list[Outcome] = [rate_limited(), LLMError("timeout"), "nope", *[http_error(503)] * 9]
    groq, gemini = FakeProvider("groq", list(many)), FakeProvider("gemini", list(many))
    router = make_router(groq, gemini, config=_limit(5, retries=10))
    with pytest.raises(LLMError):
        router.complete_json(make_request(), Job)
    assert (len(groq.requests), len(gemini.requests)) == (5, 5)
    assert [r.provider for r in call_rows(session_factory)] == ["groq"] * 5 + ["gemini"] * 5


def test_frozen_clock_counts_a_call_just_before_midnight_as_today(
    frozen_clock: datetime, make_router: RouterFactory, session_factory: Factory
) -> None:
    _add_calls(session_factory, "groq", 4)
    with session_factory() as session:
        assert count_calls_today(session, "groq") == 4
    groq = FakeProvider("groq", [LLMError("timeout")] * 3)
    gemini = FakeProvider("gemini", ["ok"])
    assert make_router(groq, gemini).complete(make_request()).provider == "gemini"
    assert len(groq.requests) == 1
    assert utcnow() == frozen_clock
