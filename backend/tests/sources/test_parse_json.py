"""FetchResult.parse_json on hostile bodies, and what each feed reader's fetch_one makes of them.

The contract (base.py): parse_json raises FetchError("bad_json") for any body it cannot parse,
never another exception; fetch_one raises FetchError, never another exception. A body nested
too deep is such a body (found 2026-12-24: it escaped as RecursionError and a pasted link
answered 500). Every company here is made up; no request leaves the test.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources.ashby import AshbySource
from jobhunter.sources.base import FetchError, FetchResult, RawJob
from jobhunter.sources.greenhouse import GreenhouseSource
from jobhunter.sources.lever import LeverSource
from jobhunter.sources.pinpoint import PinpointSource
from jobhunter.sources.teamtailor import TeamtailorSource
from jobhunter.sources.workable import WorkableSource

DEPTH = 100_000  # far past any recursion limit, still a small body (200 KB)
NESTED = b"[" * DEPTH + b"]" * DEPTH
NESTED_OBJECT = b'{"a":' * DEPTH + b"1" + b"}" * DEPTH


def answer(body: bytes, url: str = "https://feed.example/x", kind: str = "json") -> FetchResult:
    content_type = "application/json" if kind == "json" else "application/rss+xml"
    return FetchResult(url=url, status=200, content_type=content_type, body=body)


def test_the_nested_bodies_really_make_the_parser_recurse_too_deep() -> None:
    """Precondition: without the guard these bodies raise RecursionError, so the tests below
    can fail for the reason they test."""
    for body in (NESTED, NESTED_OBJECT):
        with pytest.raises(RecursionError):
            json.loads(body)


@pytest.mark.parametrize(
    "body",
    [
        NESTED,
        NESTED_OBJECT,
        b'{"data": ' + NESTED + b"}",
        b"{not json",
        b"1" * 5000,  # more digits than Python turns into an int: ValueError
        b'"\xff\xfe"',  # not UTF-8
        b"",
    ],
    ids=[
        "nested-list",
        "nested-object",
        "nested-inside",
        "broken",
        "huge-int",
        "bad-utf8",
        "empty",
    ],
)
def test_a_body_that_cannot_be_parsed_is_bad_json(body: bytes) -> None:
    with pytest.raises(FetchError) as error:
        answer(body).parse_json()
    assert error.value.kind == "bad_json"


def test_odd_but_parseable_bodies_are_parsed() -> None:
    """Not errors of the parser: a lone surrogate is cleaned later by RawJob (clean_text), a
    float too big is inf, and each reader's date and number code catches OverflowError."""
    assert answer(b'"\\ud800"').parse_json() == "\ud800"
    assert answer(b"1e999999").parse_json() == float("inf")
    assert answer(b"[" * 50 + b"]" * 50).parse_json() is not None


# ---------------------------------------------------- the six readers' fetch_one


class EchoGetter:
    """Answers every URL with one body, as the feed's own address (the final-URL check passes)."""

    def __init__(self, body: bytes, kind: str = "json") -> None:
        self.body = body
        self.kind = kind
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str = "*/*", stay: Any = None) -> FetchResult:
        self.calls.append(url)
        if stay is not None:
            assert stay(url)
        return answer(self.body, url, self.kind)


FetchOne = Callable[[SourcesConfig, EchoGetter], RawJob | None]
UUID = "11111111-aaaa-4bbb-8ccc-000000000001"
READERS: dict[str, tuple[FetchOne, str]] = {
    # system: (fetch_one call, the kind any other malformed JSON body gives through it)
    "greenhouse": (
        lambda cfg, client: GreenhouseSource(cfg).fetch_one("orbit", "4455", client),
        "bad_json",
    ),
    "lever": (
        lambda cfg, client: LeverSource(cfg).fetch_one("orbit", "ab-12", client),
        "bad_json",
    ),
    "ashby": (
        lambda cfg, client: AshbySource(cfg).fetch_one("orbit", UUID, client),
        "bad_json",
    ),
    "pinpoint": (
        lambda cfg, client: PinpointSource(cfg).fetch_one("orbit", UUID, client),
        "schema",
    ),
    "workable": (
        lambda cfg, client: WorkableSource(cfg).fetch_one("orbit", "ORBIT00001", client),
        "schema",
    ),
}


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


@pytest.mark.parametrize("system", READERS)
def test_a_nested_feed_body_through_fetch_one_is_the_same_fetch_error_as_broken_json(
    cfg: SourcesConfig, system: str
) -> None:
    """The nested body is an unreadable body: the reader raises FetchError with the kind it
    gives any malformed JSON (schema for the three new readers, bad_json for the old three),
    never RecursionError."""
    call, kind = READERS[system]
    for body in (b"{not json", b'{"data": ' + NESTED + b', "jobs": []}', NESTED):
        client = EchoGetter(body)
        with pytest.raises(FetchError) as error:
            call(cfg, client)
        assert error.value.kind == kind, body[:20]
        assert len(client.calls) == 1


def test_a_nested_teamtailor_body_through_fetch_one_is_schema(cfg: SourcesConfig) -> None:
    """The XML reader: lxml refuses a tree deeper than its limit (huge_tree off) with a syntax
    error, which is schema for the whole read."""
    body = (
        b'<?xml version="1.0"?><rss><channel>'
        + b"<a>" * DEPTH
        + b"</a>" * DEPTH
        + b"</channel></rss>"
    )
    client = EchoGetter(body, kind="xml")
    with pytest.raises(FetchError) as error:
        TeamtailorSource(cfg).fetch_one("orbit.teamtailor.com", "1234567", client)
    assert error.value.kind == "schema"
