"""Tests for sources/pinpoint.py (design 3.0 and 3.1). Fake site and polite client, no network.

Every read goes through the real PoliteClient on a FakeSite, so the client's ``stay`` check is
part of each test. Companies are made up (Lumenridge, Kestrel).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources import pinpoint
from jobhunter.sources.base import (
    CompanySpec,
    FeedAdapter,
    FetchError,
    FetchResult,
    HttpGetter,
    SourceResult,
)
from jobhunter.sources.pinpoint import INFO, PinpointSource
from jobhunter.sources.urls import split_url
from tests.sources.conftest import FakeSite, MakeClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
FEED = "https://lumenridge.pinpointhq.com/postings.json"
ROBOTS = "https://lumenridge.pinpointhq.com/robots.txt"
SPEC = CompanySpec(slug="lumenridge", name="Lumenridge", ats="pinpoint", ats_token="lumenridge")
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
UUID1 = "1b2c3d4e-0001-4a5b-8c9d-000000000001"
UUID2 = "1b2c3d4e-0002-4a5b-8c9d-000000000002"
UUID3 = "1b2c3d4e-0003-4a5b-8c9d-000000000003"


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


@pytest.fixture
def board() -> Any:
    return json.loads((FIXTURES / "pinpoint_board.json").read_text(encoding="utf-8"))


def source(cfg: SourcesConfig) -> PinpointSource:
    return PinpointSource(cfg, now=lambda: NOW)


def serve(site: FakeSite, body: Any, url: str = FEED) -> None:
    site.add(url, json=body)


def read(cfg: SourcesConfig, client: HttpGetter, spec: CompanySpec = SPEC) -> SourceResult:
    return source(cfg).fetch(spec, client)


def entry(ident: Any, **fields: Any) -> dict[str, Any]:
    return {"id": ident, "title": "Data Engineer", "path": f"/postings/{ident}-x", **fields}


def requested(site: FakeSite) -> list[str]:
    """Every URL asked for, robots.txt left out."""
    return [url for url in site.urls() if not url.endswith("/robots.txt")]


# ------------------------------------------------------------------ the fixture board


def test_the_fixture_board(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    result = read(cfg, make_client())
    assert result.error_kind is None and result.complete and result.pages_fetched == 1
    assert [job.external_id for job in result.jobs] == ["410001", "410002"]
    assert result.seen_external_ids == {"410001", "410002", "410003", "410004"}
    assert result.skipped_expired == 1  # 410003: deadline passed, id still seen
    assert result.skipped_invalid == 1  # 410004: no title, id still seen
    assert requested(fake_site) == [FEED]  # never a posting page


def test_the_first_posting_fields(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    job = read(cfg, make_client()).jobs[0]
    assert (job.source_kind, job.source_key, job.company_name) == (
        "pinpoint",
        "lumenridge",
        "Lumenridge",
    )
    assert job.title == "Senior Data Engineer" and job.location_raw == "Pune, India"
    assert job.workplace_hint == "remote" and job.employment_type == "Full Time"
    assert job.departments == ["Data", "Platform"]
    assert job.url == f"https://lumenridge.pinpointhq.com/en/postings/{UUID1}"
    assert job.apply_url is None and job.posted_at is None
    assert job.description_text == (
        "Build the data platform for Lumenridge.\n\nWhat you'll do\n\n• Own pipelines\n"
        "• Review designs\n\nWhat you'll bring\n\nSQL & Python."
    )  # the empty benefits section and its header are left out


def test_a_numeric_id_a_path_link_and_the_fallbacks(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    job = read(cfg, make_client()).jobs[1]
    assert job.external_id == "410002"  # a JSON number becomes a string
    assert job.url == f"https://lumenridge.pinpointhq.com/en/postings/{UUID2}"
    assert job.departments == ["Analytics"]  # department outside job, job.department null
    assert job.employment_type == "part_time" and job.workplace_hint == "hybrid"
    assert job.location_raw == "Remote"


def test_the_posting_id_is_used_never_job_id(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"data": [entry("700001", job={"id": "800001"})]})
    result = read(cfg, make_client())
    assert [j.external_id for j in result.jobs] == ["700001"]
    assert result.seen_external_ids == {"700001"}


@pytest.mark.parametrize(
    ("kind", "hint"),
    [("remote", "remote"), ("Hybrid", "hybrid"), ("onsite", "onsite"), ("on_site", "onsite"),
     ("office", "onsite"), ("flexible", "unknown"), (None, "unknown"), (3, "unknown")],
)  # fmt: skip
def test_workplace_type(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, kind: Any, hint: str
) -> None:
    serve(fake_site, {"data": [entry("1", workplace_type=kind)]})
    assert read(cfg, make_client()).jobs[0].workplace_hint == hint


def test_the_spec_name_is_the_company_and_the_token_only_a_fallback(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(
        fake_site, {"data": [entry("1")]}, url="https://kestrel-data.pinpointhq.com/postings.json"
    )
    spec = CompanySpec(slug="kestrel-data", name="", ats="pinpoint", ats_token="Kestrel-Data")
    job = read(cfg, make_client(), spec).jobs[0]
    assert job.company_name == "Kestrel Data" and job.source_key == "kestrel-data"


def test_the_description_is_cut_once(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = cfg.model_copy(
        update={"jobs": cfg.jobs.model_copy(update={"max_description_chars": 1000})}
    )
    long = {**board["data"][0], "description": "<p>" + "word " * 400 + "</p>"}
    serve(fake_site, {"data": [long]})
    job = read(small, make_client()).jobs[0]
    assert len(job.description_text) <= 1000


# ------------------------------------------------------------------ deadlines


@pytest.mark.parametrize(
    ("deadline", "expired"),
    [("2026-12-16", False), ("2026-12-15", True), ("2026-12-16T11:59:00Z", True),
     ("2026-12-16T12:01:00+00:00", False), ("soon", False), (None, False), (5, False),
     ("9999-12-31T23:59:59-05:00", False)],
)  # fmt: skip
def test_a_past_deadline_skips_the_job_and_keeps_its_id(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, deadline: Any, expired: bool
) -> None:
    serve(fake_site, {"data": [entry("1", deadline_at=deadline)]})
    result = read(cfg, make_client())
    assert result.complete and result.seen_external_ids == {"1"}
    assert (result.skipped_expired, len(result.jobs)) == ((1, 0) if expired else (0, 1))


# ------------------------------------------------------------------ errors and shapes


def test_an_empty_board_is_a_complete_read_with_no_jobs(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"data": []})
    result = read(cfg, make_client())
    assert result.complete and result.jobs == [] and result.error_kind is None


def test_404_is_board_not_found(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(FEED, status_code=404)
    result = read(cfg, make_client())
    assert result.error_kind == "board_not_found" and not result.complete


def test_an_html_body_is_schema(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(
        FEED, text="<html><body>Jobs</body></html>", headers={"content-type": "text/html"}
    )
    result = read(cfg, make_client())
    assert result.error_kind == "schema" and not result.complete and result.jobs == []


@pytest.mark.parametrize("body", [[], {"data": {}}, {"x": 1}, {"data": None}, "data"])
def test_a_wrong_shape_is_schema(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, body: Any
) -> None:
    serve(fake_site, body)
    result = read(cfg, make_client())
    assert result.error_kind == "schema" and not result.complete and result.jobs == []


def test_a_server_error_is_kept(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(FEED, status_code=503)
    result = read(cfg, make_client(max_retries=0))
    assert result.error_kind == "http_5xx" and not result.complete


def test_an_unexpected_exception_becomes_internal(cfg: SourcesConfig) -> None:
    class Broken:
        def get(
            self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
        ) -> FetchResult:
            raise KeyError("x")

    assert read(cfg, Broken()).error_kind == "internal"


def test_a_feed_over_the_size_limit_is_too_large(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    # Both limits small: the feed limit (max_feed_mb) applies to this host once T5 wires
    # adapters.is_feed_url into the client; until then the page limit does.
    serve(fake_site, {"data": [entry(str(i), description="x" * 2000) for i in range(800)]})
    result = read(cfg, make_client(max_feed_mb=1, max_response_mb=1))
    assert result.error_kind == "too_large" and not result.complete and result.jobs == []


# ------------------------------------------------------------------ strict ids (design 3.0)


@pytest.mark.parametrize("bad_id", [None, "", True, 1.5, ["1"], {"id": "1"}, "a b", "x" * 101])
def test_an_entry_without_a_readable_id_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, bad_id: Any
) -> None:
    serve(fake_site, {"data": [entry("1"), {**entry("2"), "id": bad_id}, entry("3")]})
    result = read(cfg, make_client())
    assert not result.complete and result.error_kind is None
    assert [j.external_id for j in result.jobs] == ["1", "3"]  # the others are still stored
    assert result.skipped_invalid == 1


@pytest.mark.parametrize("junk", ["junk", 5, None, []])
def test_an_entry_that_is_not_an_object_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, junk: Any
) -> None:
    serve(fake_site, {"data": [entry("1"), junk]})
    result = read(cfg, make_client())
    assert not result.complete and [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.parametrize("second", ["1", 1])
def test_a_repeated_id_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, second: Any
) -> None:
    serve(fake_site, {"data": [entry("1"), {**entry("2"), "id": second}]})
    result = read(cfg, make_client())
    assert not result.complete and [j.external_id for j in result.jobs] == ["1"]


@pytest.mark.parametrize(
    "fields",
    [{"title": ""}, {"title": None}, {"title": 7}, {"url": "nope", "path": "postings/1"},
     {"url": "https://other.pinpointhq.com/postings/1", "path": None},
     {"url": None, "path": "//evil.example/postings/1"}],
)  # fmt: skip
def test_an_entry_with_a_readable_id_and_a_bad_field_is_skipped_and_seen(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, fields: dict[str, Any]
) -> None:
    serve(fake_site, {"data": [entry("1"), {**entry("2"), **fields}]})
    result = read(cfg, make_client())
    assert result.complete and result.skipped_invalid == 1
    assert [j.external_id for j in result.jobs] == ["1"] and result.seen_external_ids == {"1", "2"}


def test_a_link_on_another_host_falls_back_to_the_path(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fields = {"url": "https://other.example/postings/9", "path": "/en/postings/9"}
    serve(fake_site, {"data": [{**entry("9"), **fields}]})
    job = read(cfg, make_client()).jobs[0]
    assert job.url == "https://lumenridge.pinpointhq.com/en/postings/9"


def test_a_link_that_cannot_be_split_falls_back_to_the_path(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fields = {"url": "https://[lumenridge/postings/9", "path": "/en/postings/9"}
    serve(fake_site, {"data": [{**entry("9"), **fields}]})
    job = read(cfg, make_client()).jobs[0]
    assert job.url == "https://lumenridge.pinpointhq.com/en/postings/9"


def test_a_bad_port_is_never_on_the_feed() -> None:
    on_feed = pinpoint._on_feed("lumenridge")
    assert on_feed(FEED)
    assert not on_feed("https://lumenridge.pinpointhq.com:99999/postings.json")
    assert not on_feed("https://lumenridge.pinpointhq.com:x/postings.json")


JUNK: list[Any] = [None, 0, -1, 1e308, True, [], {}, "\ud800", "x" * 5000, "<p><b>",
                   {"name": 5}, {"name": "\ud800"}, "0001-01-01T00:00:00+05:00"]  # fmt: skip
FIELDS = ["title", "url", "path", "description", "key_responsibilities",
          "key_responsibilities_header", "benefits", "employment_type", "employment_type_text",
          "workplace_type", "deadline_at", "job", "location", "department", "division"]  # fmt: skip


@pytest.mark.filterwarnings("ignore::bs4.MarkupResemblesLocatorWarning")
@pytest.mark.parametrize("field", FIELDS)
def test_any_value_in_any_field_never_fails_the_board(
    cfg: SourcesConfig, board: Any, field: str
) -> None:
    for value in JUNK:
        site_entry = {**board["data"][0], field: value}
        body = json.dumps({"data": [entry("1"), site_entry]}).encode()
        answer = FetchResult(url=FEED, status=200, content_type="application/json", body=body)
        result = read(cfg, FixedGetter(answer))
        assert result.error_kind is None and result.complete, (field, value)
        assert result.jobs[0].external_id == "1", (field, value)
        assert len(result.jobs) + result.skipped_invalid + result.skipped_expired == 2


class FixedGetter:
    """Gives one answer for every URL, as a client whose final URL is ``answer.url``. It takes
    ``stay`` like the real client, but cannot follow a redirect: it is used only where the final
    URL itself is under test (the second guard) or to repeat one body many times."""

    def __init__(self, answer: FetchResult) -> None:
        self.answer = answer
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        assert stay is not None and stay(url)  # every adapter request carries its stay rule
        self.calls.append(url)
        return self.answer


# ------------------------------------------------------------------ tokens


@pytest.mark.parametrize(
    "token",
    ["lumen.ridge", "lumen/ridge", "lumen ridge", "a" * 64, "-lumen", "lumen_ridge", "www", "app",
     "api", "developers", "help", "support", "status", "WWW"],
)  # fmt: skip
def test_a_bad_or_reserved_token_is_bad_url_and_nothing_is_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str
) -> None:
    result = read(cfg, make_client(), SPEC.model_copy(update={"ats_token": token}))
    assert result.error_kind == "bad_url" and not result.complete and fake_site.urls() == []


@pytest.mark.parametrize("token", [None, ""])
def test_a_missing_token_is_board_not_found(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str | None
) -> None:
    result = read(cfg, make_client(), SPEC.model_copy(update={"ats_token": token}))
    assert result.error_kind == "board_not_found" and fake_site.urls() == []


def test_a_63_character_token_is_read(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    token = "a" * 63
    serve(fake_site, {"data": [entry("1")]}, url=f"https://{token}.pinpointhq.com/postings.json")
    result = read(cfg, make_client(), SPEC.model_copy(update={"ats_token": token}))
    assert result.complete and len(result.jobs) == 1


# ------------------------------------------------------------------ redirects (H11, 3.0)

OFF_FEED = [
    "https://www.pinpointhq.com/",  # a wrong name sent to the marketing site
    "https://kestrel.pinpointhq.com/postings.json",  # another company's board
    "https://lumenridge.pinpointhq.com/en/postings",  # the board page, not the feed
    "https://lumenridge.pinpointhq.com/postings.json?department=data",  # a filtered list
    "http://lumenridge.pinpointhq.com/postings.json",  # no longer https
    "https://jobs.kestrel.example/postings.json",
]


@pytest.mark.parametrize("target", OFF_FEED)
def test_a_redirect_off_the_feed_is_never_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, target: str
) -> None:
    fake_site.add(FEED, status_code=302, headers={"location": target})
    serve(fake_site, {"data": [entry("1")]}, url=target)
    result = read(cfg, make_client())
    assert result.error_kind == "board_not_found" and not result.complete and result.jobs == []
    assert result.seen_external_ids == set()
    assert fake_site.urls() == [ROBOTS, FEED]  # no hop and no robots.txt of the hop


@pytest.mark.parametrize("target", OFF_FEED)
def test_a_probe_never_requests_a_redirect_off_the_feed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, target: str
) -> None:
    fake_site.add(FEED, status_code=302, headers={"location": target})
    serve(fake_site, {"data": [entry("1")]}, url=target)
    probe = source(cfg).probe("lumenridge", make_client())
    assert (probe.status, probe.error_kind, probe.job_count) == ("unsure", "board_not_found", None)
    assert fake_site.urls() == [ROBOTS, FEED]


@pytest.mark.parametrize("target", OFF_FEED)
def test_fetch_one_never_requests_a_redirect_off_the_feed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, target: str
) -> None:
    fake_site.add(FEED, status_code=302, headers={"location": target})
    with pytest.raises(FetchError) as caught:
        source(cfg).fetch_one("lumenridge", UUID1, make_client())
    assert caught.value.kind == "board_not_found"
    assert fake_site.urls() == [ROBOTS, FEED]


def test_a_redirect_to_a_not_read_system_names_it_and_is_never_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    workday = "https://lumenridge.wd3.myworkdayjobs.com/External"
    fake_site.add(FEED, status_code=302, headers={"location": workday})
    result = read(cfg, make_client())
    assert result.error_kind == "not_read_system" and not result.complete and result.jobs == []
    assert result.detected is not None and result.detected.system == "workday"
    assert fake_site.urls() == [ROBOTS, FEED]


@pytest.mark.parametrize("final", OFF_FEED)
def test_a_final_url_that_is_not_this_feed_stores_nothing(cfg: SourcesConfig, final: str) -> None:
    """The second guard: even when a client hands back an answer from elsewhere, its jobs
    (perhaps another company's) are never stored and the read is not complete."""
    body = json.dumps({"data": [entry("1"), entry("2")]}).encode()
    answer = FetchResult(url=final, status=200, content_type="application/json", body=body)
    result = read(cfg, FixedGetter(answer))
    assert result.error_kind == "board_not_found" and not result.complete
    assert result.jobs == [] and result.seen_external_ids == set()
    probe = source(cfg).probe("lumenridge", FixedGetter(answer))
    assert (probe.status, probe.error_kind) == ("unsure", "board_not_found")


def test_robots_that_disallow_the_feed_mean_no_feed_request(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /\n")
    result = read(cfg, make_client())
    assert result.error_kind == "robots_disallowed" and not result.complete
    assert fake_site.urls() == [ROBOTS]


def test_a_cached_answer_is_used_with_stay(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"data": [entry("1")]})
    client = make_client()
    assert read(cfg, client).complete and read(cfg, client).complete
    assert requested(fake_site) == [FEED]


# ------------------------------------------------------------------ fetch_one


def test_fetch_one_picks_the_posting_by_its_link(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    client = make_client()
    job = source(cfg).fetch_one("lumenridge", UUID2, client, company_name="Lumenridge")
    assert job is not None and job.external_id == "410002" and job.company_name == "Lumenridge"
    first = source(cfg).fetch_one("Lumenridge", UUID1, client)
    assert first is not None and first.external_id == "410001"
    assert first.company_name == "Lumenridge"  # guessed from the token
    assert requested(fake_site) == [FEED]  # one feed read, then the cache


def test_fetch_one_gives_none_for_a_posting_not_listed_or_expired(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    client = make_client()
    assert source(cfg).fetch_one("lumenridge", "1b2c3d4e-9999", client) is None
    assert source(cfg).fetch_one("lumenridge", UUID3, client) is None  # deadline passed
    no_title = "1b2c3d4e-0004-4a5b-8c9d-000000000004"
    assert source(cfg).fetch_one("lumenridge", no_title, client) is None


def test_fetch_one_never_picks_an_entry_without_a_readable_id(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    link = f"/postings/{UUID1}"
    no_id = {"title": "Ghost", "path": link}
    serve(fake_site, {"data": ["junk", no_id, entry("410009", path=link)]})
    job = source(cfg).fetch_one("lumenridge", UUID1, make_client())
    assert job is not None and job.external_id == "410009" and job.title == "Data Engineer"


def test_fetch_one_errors(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(FEED, status_code=404)
    assert source(cfg).fetch_one("lumenridge", UUID1, make_client()) is None
    serve(fake_site, {"x": 1}, url="https://kestrel.pinpointhq.com/postings.json")
    with pytest.raises(FetchError) as caught:
        source(cfg).fetch_one("kestrel", UUID1, make_client())
    assert caught.value.kind == "schema"
    with pytest.raises(FetchError) as bad:
        source(cfg).fetch_one("a.b", UUID1, make_client())
    assert bad.value.kind == "bad_url"


# ------------------------------------------------------------------ probe


def test_a_probe_of_a_board_with_jobs_is_found(
    cfg: SourcesConfig, board: Any, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, board)
    probe = source(cfg).probe("Lumenridge", make_client())
    assert probe.system == "pinpoint" and probe.token == "lumenridge" and probe.status == "found"
    assert probe.job_count == 4 and not probe.more and probe.board_name is None
    assert probe.sample_titles == ["Senior Data Engineer", "Analytics Engineer", "Data Analyst"]
    assert probe.board_url == "https://lumenridge.pinpointhq.com/" and probe.error_kind is None
    assert requested(fake_site) == [FEED]


def test_a_probe_of_an_empty_board_is_empty(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"data": ["junk", {"title": "No id"}]})
    probe = source(cfg).probe("lumenridge", make_client())
    assert (probe.status, probe.job_count, probe.sample_titles) == ("empty", 0, [])


@pytest.mark.parametrize(
    ("answer", "status", "kind"),
    [(httpx.Response(404), "not_found", "board_not_found"),
     (httpx.Response(503), "unsure", "http_5xx"),
     (httpx.Response(403), "unsure", "login_required"),
     (httpx.Response(200, text="<html></html>"), "unsure", "schema"),
     (httpx.Response(200, json=[]), "unsure", "schema")],
)  # fmt: skip
def test_a_probe_error_is_not_found_only_for_a_404(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    answer: httpx.Response,
    status: str,
    kind: str,
) -> None:
    fake_site.add(FEED, answer)
    probe = source(cfg).probe("lumenridge", make_client(max_retries=0))
    assert (probe.status, probe.error_kind, probe.job_count) == (status, kind, None)


def test_a_probe_that_meets_an_unexpected_exception_is_unsure(
    cfg: SourcesConfig, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def get(
            self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
        ) -> FetchResult:
            raise KeyError(url)

    with caplog.at_level(logging.DEBUG):
        probe = source(cfg).probe("lumenridge", Broken())
    assert (probe.status, probe.error_kind, probe.token) == ("unsure", "internal", "lumenridge")
    assert probe.board_url == "https://lumenridge.pinpointhq.com/"
    assert "KeyError" in caplog.text and "pinpointhq" not in caplog.text


def test_a_probe_with_a_bad_token_is_unsure_and_asks_nothing(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    probe = source(cfg).probe("www", make_client())
    assert (probe.status, probe.error_kind) == ("unsure", "bad_url") and fake_site.urls() == []


def test_a_probe_where_robots_say_no_is_unsure(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /\n")
    probe = source(cfg).probe("lumenridge", make_client())
    assert (probe.status, probe.error_kind) == ("unsure", "robots_disallowed")
    assert fake_site.urls() == [ROBOTS]


def test_unicode_titles_are_cleaned_and_kept(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A Hindi word and an emoji are kept; a lone surrogate (in the middle, with text after it)
    is removed and the rest of the title kept. The job is stored and the read stays complete."""
    title = '"\\u0921\\u0947\\u091f\\u093e Analyst \\ud83d\\ude80 \\udfff end"'
    body = '{"data": [{"id": "u1", "path": "/postings/u1-x", "title": ' + title + "}]}"
    fake_site.add(FEED, content=body.encode(), headers={"content-type": "application/json"})

    result = read(cfg, make_client())

    assert result.complete and result.error_kind is None
    assert len(result.jobs) == 1 and result.skipped_invalid == 0
    assert result.jobs[0].title == "डेटा Analyst 🚀 end"
    assert result.jobs[0].external_id == "u1"


def test_a_probe_keeps_at_most_the_configured_sample_titles(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    one = cfg.model_copy(update={"finder": cfg.finder.model_copy(update={"sample_titles": 1})})
    serve(fake_site, {"data": [entry("1"), entry("2")]})
    probe = PinpointSource(one).probe("lumenridge", make_client())
    assert probe.job_count == 2 and probe.sample_titles == ["Data Engineer"]


# ------------------------------------------------------------------ registry info


def parts(url: str) -> Any:
    parsed = split_url(url)
    assert parsed is not None
    return parsed


def test_info_names_the_adapter(cfg: SourcesConfig) -> None:
    assert INFO.kind == "pinpoint" and INFO.label == "Pinpoint"
    made: FeedAdapter = INFO.make(cfg, lambda title: True)
    assert isinstance(made, PinpointSource) and made.kind == "pinpoint"


@pytest.mark.parametrize(
    ("url", "token"),
    [("https://lumenridge.pinpointhq.com/", "lumenridge"),
     ("https://Lumenridge.PinpointHQ.com/en/postings", "lumenridge"),
     ("//kestrel-data.pinpointhq.com/postings.json", "kestrel-data"),
     ("https://www.pinpointhq.com/", None), ("https://app.pinpointhq.com/jobs", None),
     ("https://pinpointhq.com/", None), ("https://a.b.pinpointhq.com/", None),
     ("https://lumenridge.pinpointhq.com.evil.example/", None),
     ("https://lumenridge.example/postings.json", None)],
)  # fmt: skip
def test_board_from_url(url: str, token: str | None) -> None:
    board = INFO.board_from_url(parts(url))
    assert (board.token if board else None) == token
    if board:
        assert board.system == "pinpoint" and board.region == "global"


@pytest.mark.parametrize(
    ("url", "found"),
    [(f"https://lumenridge.pinpointhq.com/en/postings/{UUID1}", ("lumenridge", UUID1, "global")),
     (f"https://lumenridge.pinpointhq.com/postings/{UUID1}", ("lumenridge", UUID1, "global")),
     ("https://lumenridge.pinpointhq.com/postings", None),
     ("https://lumenridge.pinpointhq.com/en/jobs/1", None),
     ("https://lumenridge.pinpointhq.com/en/postings/a%20b", None),
     (f"https://www.pinpointhq.com/postings/{UUID1}", None)],
)  # fmt: skip
def test_job_from_url(url: str, found: tuple[str, str, str] | None) -> None:
    assert INFO.job_from_url(parts(url)) == found


@pytest.mark.parametrize(
    ("host", "path", "feed"),
    [("lumenridge.pinpointhq.com", "/postings.json", True),
     ("lumenridge.pinpointhq.com", "/jobs.json", False),
     ("lumenridge.pinpointhq.com", "/", False), ("pinpointhq.com", "/postings.json", False),
     ("pinpointhq.com.evil.example", "/postings.json", False)],
)  # fmt: skip
def test_is_feed_url(host: str, path: str, feed: bool) -> None:
    assert INFO.is_feed_url(host, path) is feed


def test_board_page_and_candidates() -> None:
    assert INFO.board_page_url("lumenridge", "global") == "https://lumenridge.pinpointhq.com/"
    assert INFO.candidates("kestrel-data") == ["kestrel-data", "kestreldata"]
    assert INFO.candidates("lumenridge") == ["lumenridge"]


def test_the_module_reads_the_feed_address_only() -> None:
    assert pinpoint.feed_url("lumenridge") == FEED


# ------------------------------------------------------------------ privacy of logs


def test_logs_hold_no_titles_descriptions_or_links(
    cfg: SourcesConfig,
    board: Any,
    fake_site: FakeSite,
    make_client: MakeClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    serve(fake_site, board)
    client = make_client()
    read(cfg, client)
    source(cfg).probe("lumenridge", client)
    source(cfg).fetch_one("lumenridge", UUID1, client)
    fake_site.add("https://kestrel.pinpointhq.com/postings.json", status_code=302,
                  headers={"location": "https://www.pinpointhq.com/x?y=1"})  # fmt: skip
    read(cfg, client, SPEC.model_copy(update={"ats_token": "kestrel"}))
    # Our own log lines only (the httpx library logs its own request lines).
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("jobhunter"))
    assert "host=lumenridge.pinpointhq.com" in text  # the hosts are logged, so the check is live
    titles = [posting["title"] for posting in board["data"] if "title" in posting]
    assert titles and not any(title in text for title in titles)
    assert "Build the data platform" not in text and "Own pipelines" not in text
    assert "http" not in text and "postings" not in text


# ------------------------------------------------- a usable link, else the path


@pytest.mark.parametrize(
    "url",
    [
        "https://lumenridge.pinpointhq.com:99999/en/postings/9",  # a port no URL can have
        "https://lumenridge.pinpointhq.com:x/en/postings/9",  # a port that is not a number
        "https://lumenridge.pinpointhq.com/en/postings/9\x00",  # a control character
        "https://lumenridge .pinpointhq.com/en/postings/9",  # white space in the host
    ],
)
def test_an_unusable_link_on_the_board_host_falls_back_to_the_path(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, url: str
) -> None:
    """A link RawJob would refuse never drops the job when ``path`` gives a good link."""
    serve(fake_site, {"data": [{**entry("9"), "url": url, "path": "/en/postings/9"}]})
    result = read(cfg, make_client())
    assert result.complete and result.skipped_invalid == 0
    [job] = result.jobs
    assert job.url == "https://lumenridge.pinpointhq.com/en/postings/9"


def test_a_usable_link_on_the_board_host_is_kept_as_it_is(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    url = "https://lumenridge.pinpointhq.com/en/postings/9?utm=x"
    serve(fake_site, {"data": [{**entry("9"), "url": url, "path": "/other"}]})
    assert read(cfg, make_client()).jobs[0].url == url


# ------------------------------------------------- board names in another letter case


@pytest.mark.parametrize("token", ["LumenRidge", "LUMENRIDGE", "lumenridge"])
def test_a_board_name_in_another_letter_case_is_the_same_board(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str
) -> None:
    serve(fake_site, {"data": [entry("1")]})
    probe = source(cfg).probe(token, make_client())
    assert (probe.token, probe.status, probe.job_count) == ("lumenridge", "found", 1)
    result = read(cfg, make_client(), SPEC.model_copy(update={"ats_token": token}))
    assert result.complete and [job.source_key for job in result.jobs] == ["lumenridge"]
    assert set(requested(fake_site)) == {FEED}


def test_candidates_are_in_the_token_rules_lower_case() -> None:
    assert INFO.candidates("Kestrel-Data") == ["kestrel-data", "kestreldata"]
