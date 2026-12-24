"""find-feed after a press that stopped at its time or request limit (the page's "Look further").

The contract the Companies page relies on: a board left untried at a limit is listed as `unsure`
with the note "time limit" or "request limit"; a second press whose `skip` holds only the boards
really tried goes on with the rest; a second press whose `skip` holds every board shown (the
untried ones too) leaves those out for good and returns no probes. So the page must never skip
an untried board. Made-up company and boards only; no request leaves the test (the fake client
and fake clock of test_companies_feed.py).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jobhunter.api.companies import get_feed_finder
from jobhunter.db.models import Company
from tests.api.test_companies_feed import (  # noqa: F401  (fixtures)
    SLUG,
    Finder,
    config_dir,
    find,
    finder,
    kestrel,
)

TT = ".teamtailor.com"
ALL_PAIRS = [
    (kind, token + (TT if kind == "teamtailor" else ""))
    for kind in ("greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable")
    for token in (SLUG, SLUG.replace("-", ""))
]


@pytest.fixture
def boards(app: FastAPI, finder: Finder) -> Iterator[Finder]:  # noqa: F811
    """The fake finder, with Teamtailor names in the form the real finder shows
    ({name}.teamtailor.com), so the route takes them back in `skip`."""
    infos = app.dependency_overrides[get_feed_finder]().infos
    assert isinstance(infos, dict)
    infos["teamtailor"] = dataclasses.replace(
        infos["teamtailor"],
        candidates=lambda slug: [slug + TT, slug.replace("-", "") + TT],
    )
    yield finder


def slow_site(state: Finder, seconds: float) -> None:
    """Every request takes `seconds` on the fake clock."""
    state.client.on_get = lambda _url: state.clock.advance(seconds)


def set_finder(config_dir: Path, **values: Any) -> None:  # noqa: F811
    path = config_dir / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["finder"].update(values)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def pairs(probes: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(p["system"], p["token"]) for p in probes]


def tried(probes: list[dict[str, Any]], note: str) -> list[dict[str, Any]]:
    return [p for p in probes if p["note"] != note]


def untried(probes: list[dict[str, Any]], note: str) -> list[dict[str, Any]]:
    return [p for p in probes if p["note"] == note]


def skip_of(probes: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"system": p["system"], "token": p["token"]} for p in probes]


def test_a_press_on_a_slow_site_lists_the_untried_boards_as_time_limit(
    client: TestClient,
    boards: Finder,
    kestrel: Company,  # noqa: F811
) -> None:
    """60 seconds a press, 25 seconds a request: 3 boards are asked, the other 9 are not."""
    slow_site(boards, 25)

    probes = find(client, kestrel.id).json()["probes"]

    assert pairs(probes) == ALL_PAIRS
    assert [p["status"] for p in tried(probes, "time limit")] == ["not_found"] * 3
    rest = untried(probes, "time limit")
    assert len(rest) == 9
    assert {(p["status"], p["error_kind"]) for p in rest} == {("unsure", None)}
    assert len(boards.client.calls) == 3


def test_skipping_only_the_tried_boards_tries_the_rest(
    client: TestClient,
    boards: Finder,
    kestrel: Company,  # noqa: F811
) -> None:
    slow_site(boards, 25)
    first = find(client, kestrel.id).json()["probes"]
    done = tried(first, "time limit")

    second = find(client, kestrel.id, skip=skip_of(done)).json()["probes"]

    assert pairs(second) == pairs(untried(first, "time limit"))
    assert [p["status"] for p in tried(second, "time limit")] == ["not_found"] * 3
    assert boards.client.calls[3:] == [
        f"https://{token}.{kind}.example/feed" for kind, token in ALL_PAIRS[3:6]
    ]


def test_skipping_every_shown_board_leaves_nothing_to_try(
    client: TestClient,
    boards: Finder,
    kestrel: Company,  # noqa: F811
) -> None:
    """The backend side of the page bug: untried boards sent in skip are never tried again."""
    slow_site(boards, 25)
    first = find(client, kestrel.id).json()["probes"]
    assert untried(first, "time limit")

    second = find(client, kestrel.id, skip=skip_of(first))

    assert second.status_code == 200
    assert second.json()["probes"] == []
    assert len(boards.client.calls) == 3


def test_a_press_at_its_request_limit_goes_on_after_the_tried_boards(
    client: TestClient,
    boards: Finder,
    config_dir: Path,  # noqa: F811
    kestrel: Company,  # noqa: F811
) -> None:
    """max_requests 10: no hop starts once one more could pass it (4 requests a hop with the
    finder's 2 redirects), so 7 boards are asked and 5 are left as "request limit"."""
    set_finder(config_dir, max_requests=10)

    first = find(client, kestrel.id).json()["probes"]
    done = tried(first, "request limit")
    rest = untried(first, "request limit")
    assert (len(done), len(rest)) == (7, 5)

    second = find(client, kestrel.id, skip=skip_of(done)).json()["probes"]
    assert pairs(second) == pairs(rest)
    assert all(p["status"] == "not_found" for p in second)

    third = find(client, kestrel.id, skip=skip_of(first)).json()["probes"]
    assert third == []
