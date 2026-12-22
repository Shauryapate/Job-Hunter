"""Shared helpers for source tests: a fake clock, a fake web site and a polite client factory.

Nothing here touches the network: every client gets an httpx.MockTransport and a fake DNS.

Use in other test files:
    def test_x(fake_clock: FakeClock, fake_site: FakeSite, make_client: MakeClient) -> None:
        fake_site.add("https://boards-api.greenhouse.io/v1/boards/acme/jobs", json={"jobs": []})
        client = make_client()
        client.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs")
        assert fake_clock.slept == []
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from jobhunter.pipeline.config import HttpConfig
from jobhunter.sources.http import PoliteClient

SOURCES_YAML = Path(__file__).resolve().parents[3] / "config" / "sources.yaml"
PUBLIC_IP = "93.184.216.34"  # a global address; never connected to, the transport is mocked
START = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)


class FakeClock:
    """A Clock that never waits: sleep moves time forward and is recorded in .slept."""

    def __init__(self, start: datetime = START) -> None:
        self._start = start
        self._elapsed = 0.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return 1000.0 + self._elapsed

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        if seconds > 0:
            self._elapsed += seconds

    def now(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed)

    def advance(self, seconds: float) -> None:
        """Let time pass without a recorded sleep (time between runs)."""
        self._elapsed += seconds


def http_config(**overrides: Any) -> HttpConfig:
    """The http part of the real config/sources.yaml, with overrides."""
    data = yaml.safe_load(SOURCES_YAML.read_text(encoding="utf-8"))["http"]
    data.update(overrides)
    return HttpConfig.model_validate(data)


def public_resolve(host: str) -> list[str]:
    """Fake DNS: every host is public."""
    return [PUBLIC_IP]


Responder = httpx.Response | Callable[[httpx.Request], httpx.Response]


@dataclass
class Call:
    """One request the fake site received, with the fake time it arrived."""

    at: float
    request: httpx.Request

    @property
    def url(self) -> str:
        return str(self.request.url)


@dataclass
class FakeSite:
    """URL -> answers. Each URL gives its answers in order and then repeats the last one.

    A robots.txt that was not added answers 404 ("no rules"); any other URL answers 200 "ok".
    A responder may be a function of the request; it may raise httpx errors.
    """

    clock: FakeClock
    routes: dict[str, list[Responder]] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)

    def add(self, url: str, *answers: Responder, **response: Any) -> None:
        """add(url, httpx.Response(...), ...) or add(url, status_code=200, text="...")."""
        items = list(answers) or [httpx.Response(**({"status_code": 200} | response))]
        self.routes[url] = items

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(self.clock.monotonic(), request))
        answers = self.routes.get(str(request.url))
        if not answers:
            missing = request.url.path == "/robots.txt"
            return httpx.Response(404) if missing else httpx.Response(200, text="ok")
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        return answer(request) if callable(answer) else answer

    def urls(self) -> list[str]:
        return [call.url for call in self.calls]

    def times(self) -> list[float]:
        return [call.at for call in self.calls]


class ClientFactory:
    """Builds PoliteClients on one fake site, fake clock and temp cache, and closes them all."""

    def __init__(self, clock: FakeClock, site: FakeSite, cache_dir: Path) -> None:
        self._clock = clock
        self._site = site
        self._cache_dir = cache_dir
        self._made: list[PoliteClient] = []

    def __call__(
        self,
        cache_dir: Path | None = None,
        resolve: Callable[[str], list[str]] | None = None,
        **config: Any,
    ) -> PoliteClient:
        """A client; config overrides fields of the http part of config/sources.yaml."""
        client = PoliteClient(
            http_config(**config),
            cache_dir if cache_dir is not None else self._cache_dir,
            self._clock,
            transport=httpx.MockTransport(self._site.handler),
            resolve=resolve if resolve is not None else public_resolve,
        )
        self._made.append(client)
        return client

    def close_all(self) -> None:
        for client in self._made:
            client.close()


MakeClient = ClientFactory


@pytest.fixture
def fake_clock() -> FakeClock:
    """A clock that never waits. fake_clock.slept lists every sleep."""
    return FakeClock()


@pytest.fixture
def fake_site(fake_clock: FakeClock) -> FakeSite:
    """A fake web site that records each request with the fake time."""
    return FakeSite(fake_clock)


@pytest.fixture
def make_client(fake_clock: FakeClock, fake_site: FakeSite, tmp_path: Path) -> Iterator[MakeClient]:
    """Build PoliteClients on the fake site, the fake clock and a temp cache. Closed after."""
    factory = ClientFactory(fake_clock, fake_site, tmp_path / "cache")
    yield factory
    factory.close_all()
