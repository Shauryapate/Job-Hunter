"""complete_json: parse, repair, validate, one corrective retry, then the next provider."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session

from jobhunter.llm.types import LLMError
from tests.llm.conftest import RouterFactory
from tests.llm.helpers import (
    FakeProvider,
    Job,
    cache_rows,
    http_error,
    make_request,
    rate_limited,
    statuses,
)

Factory = Callable[[], Session]
GOOD = '{"title": "Data Scientist", "years": 3}'
WRONG_TYPE = '{"title": "Data Scientist", "years": "three"}'


@pytest.mark.parametrize(
    "reply",
    [
        GOOD,
        f"```json\n{GOOD}\n```",
        '{"title": "Data Scientist", "years": 3',
        "{'title': 'Data Scientist', 'years': 3,}",
    ],
)
def test_clean_fenced_and_repairable(make_router: RouterFactory, reply: str) -> None:
    groq = FakeProvider("groq", [reply])
    job = make_router(groq).complete_json(make_request(), Job)
    assert job == Job(title="Data Scientist", years=3)
    assert len(groq.requests) == 1


def test_invalid_then_corrected_on_retry(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    groq = FakeProvider("groq", [WRONG_TYPE, GOOD])
    job = make_router(groq).complete_json(make_request(), Job)
    assert job.years == 3
    corrective = groq.requests[1].messages
    assert [m.role for m in corrective] == ["user", "assistant", "user"]
    assert corrective[1].content == WRONG_TYPE
    assert "years" in corrective[2].content
    assert "three" not in corrective[2].content
    assert statuses(session_factory) == [("groq", "error", "bad_json"), ("groq", "ok", None)]


def test_corrected_reply_is_cached_under_the_original_request(
    make_router: RouterFactory,
) -> None:
    router = make_router(FakeProvider("groq", [WRONG_TYPE, GOOD]))
    router.complete_json(make_request(), Job)
    again = make_router(FakeProvider("groq")).complete_json(make_request(), Job)
    assert again.title == "Data Scientist"


def test_corrective_message_is_scrubbed(make_router: RouterFactory) -> None:
    leaky = '{"title": "Mail asha.mehta@example.com", "years": "x"}'
    groq = FakeProvider("groq", [leaky, GOOD])
    make_router(groq).complete_json(make_request(), Job)
    assert "asha.mehta@example.com" not in groq.requests[1].messages[1].content


def test_invalid_twice_moves_to_next_provider(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", ["nope", WRONG_TYPE])
    gemini = FakeProvider("gemini", [GOOD])
    assert make_router(groq, gemini).complete_json(make_request(), Job).years == 3
    assert len(groq.requests) == 2


def test_corrective_retry_can_hit_transport_error(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", [WRONG_TYPE, http_error(400)])
    gemini = FakeProvider("gemini", [GOOD])
    assert make_router(groq, gemini).complete_json(make_request(), Job).years == 3


def test_invalid_everywhere_is_bad_json_and_nothing_cached(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    groq = FakeProvider("groq", ["nope", WRONG_TYPE])
    gemini = FakeProvider("gemini", ['{"title": 1}', "[]"])
    with pytest.raises(LLMError) as caught:
        make_router(groq, gemini).complete_json(make_request(), Job)
    assert caught.value.kind == "bad_json"
    assert cache_rows(session_factory) == []
    assert [s[1:] for s in statuses(session_factory)] == [("error", "bad_json")] * 4


def test_bad_json_wins_over_other_failures(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", ["nope", "nope"])
    gemini = FakeProvider("gemini", [http_error(400)])
    with pytest.raises(LLMError) as caught:
        make_router(groq, gemini).complete_json(make_request(), Job)
    assert caught.value.kind == "bad_json"


def test_transport_failures_only_give_all_failed(make_router: RouterFactory) -> None:
    groq = FakeProvider("groq", [rate_limited()] * 3)
    with pytest.raises(LLMError) as caught:
        make_router(groq).complete_json(make_request(), Job)
    assert caught.value.kind == "all_failed"


def test_cached_text_that_fails_the_schema_is_ignored(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    make_router(FakeProvider("groq", ["plain words"])).complete(make_request())
    groq = FakeProvider("groq", [GOOD])
    assert make_router(groq).complete_json(make_request(), Job).years == 3
    assert len(groq.requests) == 1
    [row] = cache_rows(session_factory)
    assert row.response_text == GOOD


def test_cached_valid_json_is_a_hit(make_router: RouterFactory, session_factory: Factory) -> None:
    make_router(FakeProvider("groq", [GOOD])).complete_json(make_request(), Job)
    job = make_router(FakeProvider("groq")).complete_json(make_request(), Job)
    assert job.years == 3
    assert statuses(session_factory)[-1] == ("groq", "cache_hit", None)


def test_bad_json_then_network_errors_everywhere_is_still_bad_json(
    make_router: RouterFactory, session_factory: Factory
) -> None:
    """QC 24: groq answered with JSON that failed the schema; its corrective retry and every
    gemini attempt then failed on the network. The caller must hear bad_json."""
    groq = FakeProvider("groq", [WRONG_TYPE, *[LLMError("timeout")] * 3])
    gemini = FakeProvider("gemini", [rate_limited()] * 3)
    with pytest.raises(LLMError) as caught:
        make_router(groq, gemini).complete_json(make_request(), Job)
    assert caught.value.kind == "bad_json"
    assert len(groq.requests) == 4
    assert len(gemini.requests) == 3


def test_bad_json_then_a_4xx_on_the_corrective_retry_is_bad_json(
    make_router: RouterFactory,
) -> None:
    groq = FakeProvider("groq", ["nope", http_error(400)])
    with pytest.raises(LLMError) as caught:
        make_router(groq).complete_json(make_request(), Job)
    assert caught.value.kind == "bad_json"
