"""Tests for sources/lever.py (fake HttpGetter, no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources.base import CompanySpec, FetchError, FetchResult, SourceResult
from jobhunter.sources.lever import LeverSource
from tests.sources.test_ashby import BAD_LINKS, JUNK, set_path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
GLOBAL = "https://api.lever.co/v0/postings/zenithlabs"
EU = "https://api.eu.lever.co/v0/postings/zenithlabs"
SPEC = CompanySpec(slug="zenith-labs", name="Zenith Labs", ats="lever", ats_token="ZenithLabs")


class FakeGetter:
    """A dict from URL to a FetchResult or an exception to raise."""

    def __init__(self, responses: dict[str, FetchResult | Exception]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        self.calls.append(url)
        item = self.responses[url]
        if isinstance(item, Exception):
            raise item
        return item


def ok(body: Any) -> FetchResult:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return FetchResult(url="https://x.test/", status=200, content_type="application/json", body=raw)


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def page_url(base: str, skip: int, limit: int) -> str:
    return f"{base.replace('zenithlabs', 'ZenithLabs')}?mode=json&skip={skip}&limit={limit}"


def small(pages: int = 20, size: int = 2) -> SourcesConfig:
    cfg = load_sources_config()
    lists = cfg.lists.model_copy(update={"lever_page_size": size, "max_list_pages": pages})
    return cfg.model_copy(update={"lists": lists})


def run(cfg: SourcesConfig, responses: dict[str, FetchResult | Exception]) -> SourceResult:
    return LeverSource(cfg).fetch(SPEC, FakeGetter(responses))


def two_pages() -> dict[str, FetchResult | Exception]:
    return {
        page_url(GLOBAL, 0, 2): ok(fixture("lever_page1.json")),
        page_url(GLOBAL, 2, 2): ok(fixture("lever_page2.json")),
    }


def test_two_pages_complete() -> None:
    getter = FakeGetter(two_pages())
    result = LeverSource(small()).fetch(SPEC, getter)
    assert result.error_kind is None and result.complete
    assert result.pages_fetched == 2 and len(getter.calls) == 2
    assert [j.external_id for j in result.jobs] == ["a1b2c3d4-0001", "a1b2c3d4-0003"]
    assert result.skipped_invalid == 1
    assert result.seen_external_ids == {"a1b2c3d4-0001", "a1b2c3d4-0002", "a1b2c3d4-0003"}


def test_fields_of_a_full_posting() -> None:
    job = run(small(), two_pages()).jobs[0]
    assert job.source_key == "zenithlabs" and job.source_kind == "lever"
    assert job.title == "Data Scientist" and job.company_name == "Zenith Labs"
    assert job.location_raw == "Pune; Mumbai"
    assert job.workplace_hint == "hybrid"
    assert job.departments == ["Data", "Insights"]
    assert job.employment_type == "Full-time"
    assert job.apply_url == "https://jobs.lever.co/zenithlabs/a1b2c3d4-0001/apply"
    assert job.posted_at == datetime.fromtimestamp(1765000000, UTC)
    assert job.description_text == (
        "We turn data into decisions.\n"
        "What you will do\n• Build models\n• Present results\n"
        "What you bring\n• Statistics\n"
        "We welcome all applicants."
    )


def test_remote_posting_with_bad_apply_link_and_no_created_time() -> None:
    job = run(small(), two_pages()).jobs[1]
    assert job.workplace_hint == "remote" and job.apply_url is None
    assert job.posted_at is None and job.location_raw == "Remote"
    assert job.description_text == "Keep the platform running."


def test_max_list_pages_cut_is_incomplete() -> None:
    getter = FakeGetter(two_pages())
    result = LeverSource(small(pages=1)).fetch(SPEC, getter)
    assert not result.complete and result.error_kind is None
    assert result.pages_fetched == 1 and len(getter.calls) == 1
    assert len(result.jobs) == 1


def test_exactly_full_last_page_then_empty_page_is_complete() -> None:
    responses = two_pages()
    responses[page_url(GLOBAL, 2, 2)] = ok(fixture("lever_page1.json"))
    responses[page_url(GLOBAL, 4, 2)] = ok([])
    result = LeverSource(small()).fetch(SPEC, FakeGetter(responses))
    assert result.complete and result.pages_fetched == 3


def test_eu_region_uses_eu_host() -> None:
    spec = SPEC.model_copy(update={"ats_region": "eu"})
    getter = FakeGetter({page_url(EU, 0, 2): ok([])})
    result = LeverSource(small()).fetch(spec, getter)
    assert result.complete and getter.calls == [page_url(EU, 0, 2)]


def test_empty_board() -> None:
    result = run(small(), {page_url(GLOBAL, 0, 2): ok([])})
    assert result.complete and result.jobs == [] and result.pages_fetched == 1


def test_404_is_board_not_found() -> None:
    result = run(small(), {page_url(GLOBAL, 0, 2): FetchError("http_404", 404)})
    assert result.error_kind == "board_not_found" and not result.complete


def test_error_on_second_page_keeps_first_jobs_but_not_complete() -> None:
    responses = two_pages()
    responses[page_url(GLOBAL, 2, 2)] = FetchError("http_5xx", 503)
    result = run(small(), responses)
    assert result.error_kind == "http_5xx" and not result.complete
    assert len(result.jobs) == 1


@pytest.mark.parametrize("body", [{"ok": False}, "text", 5])
def test_wrong_top_level_shape(body: Any) -> None:
    result = run(small(), {page_url(GLOBAL, 0, 2): ok(body)})
    assert result.error_kind == "schema" and not result.complete


def test_unexpected_exception_becomes_internal() -> None:
    result = run(small(), {page_url(GLOBAL, 0, 2): ValueError("boom")})
    assert result.error_kind == "internal"


def test_bad_entries_and_odd_times() -> None:
    body = [
        "junk",
        {"id": 5},
        {"id": "x1", "text": "Job", "hostedUrl": "https://e.test/x1", "createdAt": 1e30},
        {"id": "x2", "text": "Job", "hostedUrl": "https://e.test/x2", "createdAt": True,
         "workplaceType": "on-site", "categories": {"location": " Delhi  NCR ", "team": " "}},
    ]  # fmt: skip
    result = run(small(size=10), {page_url(GLOBAL, 0, 10): ok(body)})
    assert result.skipped_invalid == 2 and len(result.jobs) == 2
    assert result.jobs[0].posted_at is None and result.jobs[1].posted_at is None
    assert result.jobs[1].location_raw == "Delhi NCR" and result.jobs[1].workplace_hint == "onsite"
    assert result.jobs[1].departments == []
    assert result.seen_external_ids == {"x1", "x2"}


@pytest.mark.parametrize(("token", "kind"), [(None, "board_not_found"), ("a b", "bad_url")])
def test_bad_site(token: str | None, kind: str) -> None:
    getter = FakeGetter({})
    result = LeverSource(small()).fetch(SPEC.model_copy(update={"ats_token": token}), getter)
    assert result.error_kind == kind and getter.calls == []


def test_description_is_cut() -> None:
    cfg = small()
    cfg = cfg.model_copy(update={"jobs": cfg.jobs.model_copy(update={"max_description_chars": 25})})
    job = run(cfg, two_pages()).jobs[0]
    assert len(job.description_text) <= 25


def test_fetch_one_global_and_eu() -> None:
    posting = fixture("lever_page1.json")[0]
    source = LeverSource(small())
    url = f"{GLOBAL.replace('zenithlabs', 'ZenithLabs')}/a1b2c3d4-0001?mode=json"
    job = source.fetch_one("ZenithLabs", "a1b2c3d4-0001", FakeGetter({url: ok(posting)}))
    assert job is not None and job.company_name == "Zenithlabs"  # no spec: guessed from the site
    eu_url = f"{EU.replace('zenithlabs', 'ZenithLabs')}/a1b2c3d4-0001?mode=json"
    eu = source.fetch_one(
        "ZenithLabs", "a1b2c3d4-0001", FakeGetter({eu_url: ok(posting)}), region="eu",
        company_name="Zenith Labs",
    )  # fmt: skip
    assert eu is not None and eu.company_name == "Zenith Labs"


def test_fetch_one_missing_and_errors() -> None:
    source = LeverSource(small())
    url = f"{GLOBAL}/abc?mode=json"
    assert (
        source.fetch_one("zenithlabs", "abc", FakeGetter({url: FetchError("http_404", 404)}))
        is None
    )
    assert source.fetch_one("zenithlabs", "a/b", FakeGetter({})) is None
    assert source.fetch_one("zenithlabs", "abc", FakeGetter({url: ok({"id": "abc"})})) is None
    with pytest.raises(FetchError) as info:
        source.fetch_one("zenithlabs", "abc", FakeGetter({url: ok([])}))
    assert info.value.kind == "schema"
    with pytest.raises(FetchError) as info2:
        source.fetch_one("zenithlabs", "abc", FakeGetter({url: FetchError("network")}))
    assert info2.value.kind == "network"


# ------------------------------------------- B3, B3-a: one bad link never costs the board

GOOD = {"id": "g1", "text": "Data Analyst", "hostedUrl": "https://jobs.lever.co/zenithlabs/g1"}
CATEGORIES = {
    "location": "Pune",
    "commitment": "Full-time",
    "department": "Data",
    "team": "Platform",
    "allLocations": ["Pune", "Delhi"],
}
FULL = {
    "id": "b2",
    "text": "Data Engineer",
    "hostedUrl": "https://jobs.lever.co/zenithlabs/b2",
    "applyUrl": "https://jobs.lever.co/zenithlabs/b2/apply",
    "categories": CATEGORIES,
    "workplaceType": "hybrid",
    "createdAt": 1765000000000,
    "descriptionPlain": "Build pipelines.",
    "lists": [{"text": "What you will do", "content": "<li>Model data</li>"}],
    "additionalPlain": "All welcome.",
}
ONE = f"{GLOBAL}/b2?mode=json"


def board(*entries: Any) -> dict[str, FetchResult | Exception]:
    return {page_url(GLOBAL, 0, 10): ok(list(entries))}


@pytest.mark.parametrize("link", BAD_LINKS)
def test_one_entry_with_a_bad_posting_link_is_skipped_and_the_board_read(link: Any) -> None:
    result = run(small(size=10), board(GOOD, {**FULL, "hostedUrl": link}, {**GOOD, "id": "g3"}))
    assert result.error_kind is None and result.complete
    assert [j.external_id for j in result.jobs] == ["g1", "g3"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"g1", "b2", "g3"}


@pytest.mark.parametrize("link", BAD_LINKS)
def test_a_bad_apply_link_is_dropped_and_the_job_kept(link: Any) -> None:
    result = run(small(size=10), board(GOOD, {**FULL, "applyUrl": link}))
    assert result.error_kind is None and result.complete and result.skipped_invalid == 0
    assert [(j.external_id, j.apply_url) for j in result.jobs] == [("g1", None), ("b2", None)]
    one = LeverSource(small()).fetch_one(
        "zenithlabs", "b2", FakeGetter({ONE: ok({**FULL, "applyUrl": link})})
    )
    assert one is not None and one.apply_url is None


def test_an_apply_link_at_the_length_limit_is_kept() -> None:
    link = "https://x.example.test/" + "a" * 977
    assert len(link) == 1000
    job = run(small(size=10), board({**FULL, "applyUrl": link})).jobs[0]
    assert job.apply_url == link


FIELDS: list[tuple[str | int, ...]] = [
    *((name,) for name in FULL),
    *(("categories", name) for name in CATEGORIES),
    ("categories", "allLocations", 0),
    ("lists", 0),
    ("lists", 0, "text"),
    ("lists", 0, "content"),
]


@pytest.mark.filterwarnings("ignore::bs4.MarkupResemblesLocatorWarning")
@pytest.mark.parametrize("path", FIELDS, ids=lambda p: ".".join(map(str, p)))
def test_any_value_in_any_field_never_fails_the_board(path: tuple[str | int, ...]) -> None:
    for value in JUNK:
        result = run(small(size=10), board(GOOD, set_path(FULL, path, value)))
        assert result.error_kind is None and result.complete, value
        assert result.jobs[0].external_id == "g1", value
        assert len(result.jobs) + result.skipped_invalid == 2, value
        assert "b2" in result.seen_external_ids or path == ("id",), value
