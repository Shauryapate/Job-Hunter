"""Tests for sources/ashby.py (fake HttpGetter, no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources.ashby import INFO, AshbySource
from jobhunter.sources.base import CompanySpec, FetchError, FetchResult, SourceResult
from jobhunter.sources.detect import board_from_job_url, detect_board
from jobhunter.sources.urls import split_url
from tests.sources.conftest import FakeSite, MakeClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
URL = "https://api.ashbyhq.com/posting-api/job-board/NorthwindData?includeCompensation=false"
SPEC = CompanySpec(
    slug="northwind-data", name="Northwind Data", ats="ashby", ats_token="NorthwindData"
)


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


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


@pytest.fixture
def board() -> Any:
    return json.loads((FIXTURES / "ashby_board.json").read_text(encoding="utf-8"))


def run(cfg: SourcesConfig, response: FetchResult | Exception) -> SourceResult:
    return AshbySource(cfg).fetch(SPEC, FakeGetter({URL: response}))


def test_normal_board(cfg: SourcesConfig, board: Any) -> None:
    result = run(cfg, ok(board))
    assert result.error_kind is None and result.complete and result.pages_fetched == 1
    assert [j.external_id for j in result.jobs] == [
        "7f3e0000-0001",
        "7f3e0000-0002",
        "7f3e0000-0005",
    ]
    assert result.skipped_invalid == 1
    # the unlisted job is absent from the public list, so it is not "seen"
    assert result.seen_external_ids == {
        "7f3e0000-0001",
        "7f3e0000-0002",
        "7f3e0000-0004",
        "7f3e0000-0005",
    }


def test_first_job_fields(cfg: SourcesConfig, board: Any) -> None:
    job = run(cfg, ok(board)).jobs[0]
    assert job.source_key == "northwinddata" and job.source_kind == "ashby"
    assert job.company_name == "Northwind Data"
    assert job.location_raw == "Hyderabad; Chennai"
    assert job.workplace_hint == "hybrid"  # workplaceType wins over isRemote
    assert job.departments == ["Data", "Platform"] and job.employment_type == "FullTime"
    assert job.posted_at == datetime(2026, 11, 15, 8, 0, tzinfo=UTC)  # publishedAt, not updatedAt
    assert job.description_text == "Model the warehouse for Northwind Data."
    assert job.apply_url == "https://jobs.ashbyhq.com/northwinddata/7f3e0000-0001/application"


def test_html_fallback_remote_hint_and_id_from_url(cfg: SourcesConfig, board: Any) -> None:
    jobs = run(cfg, ok(board)).jobs
    assert jobs[1].description_text == "Help customers & teams.\n• Triage"
    assert jobs[1].workplace_hint == "remote" and jobs[1].posted_at is None
    assert jobs[2].external_id == "7f3e0000-0005" and jobs[2].workplace_hint == "unknown"


def test_empty_board(cfg: SourcesConfig) -> None:
    result = run(cfg, ok({"apiVersion": "1", "jobs": []}))
    assert result.complete and result.jobs == []


def test_404(cfg: SourcesConfig) -> None:
    result = run(cfg, FetchError("http_404", 404))
    assert result.error_kind == "board_not_found" and not result.complete


@pytest.mark.parametrize("body", [[], {"jobs": {}}, {"x": 1}])
def test_wrong_shape(cfg: SourcesConfig, body: Any) -> None:
    result = run(cfg, ok(body))
    assert result.error_kind == "schema" and not result.complete


def test_unexpected_exception_becomes_internal(cfg: SourcesConfig) -> None:
    assert run(cfg, KeyError("x")).error_kind == "internal"


def test_bad_entries(cfg: SourcesConfig) -> None:
    body = {"jobs": ["junk", {"id": "a"}, {"title": "T", "jobUrl": "https://e.test/"},
                     {"id": "b", "title": "T", "jobUrl": "nope"}]}  # fmt: skip
    result = run(cfg, ok(body))
    assert result.skipped_invalid == 4 and result.jobs == []
    assert result.seen_external_ids == {"a", "b"}


@pytest.mark.parametrize("bad_id", [7, "", None, ["a"]])
def test_an_invalid_entry_without_a_readable_id_is_skipped_and_not_seen(
    cfg: SourcesConfig, bad_id: Any
) -> None:
    result = run(cfg, ok({"jobs": [{"id": bad_id, "title": "Data Analyst"}]}))
    assert result.skipped_invalid == 1 and result.jobs == []
    assert result.seen_external_ids == set() and result.complete


@pytest.mark.parametrize(("token", "kind"), [(None, "board_not_found"), ("a/b", "bad_url")])
def test_bad_name(cfg: SourcesConfig, token: str | None, kind: str) -> None:
    getter = FakeGetter({})
    result = AshbySource(cfg).fetch(SPEC.model_copy(update={"ats_token": token}), getter)
    assert result.error_kind == kind and getter.calls == []


def test_description_is_cut(cfg: SourcesConfig, board: Any) -> None:
    small = cfg.model_copy(
        update={"jobs": cfg.jobs.model_copy(update={"max_description_chars": 12})}
    )
    job = run(small, ok(board)).jobs[0]
    assert len(job.description_text) <= 12


def test_naive_and_bad_published_time(cfg: SourcesConfig) -> None:
    entry = {"id": "a", "title": "T", "jobUrl": "https://e.test/a"}
    naive = {**entry, "publishedAt": "2026-01-02T03:04:05"}
    bad = {**entry, "id": "b", "publishedAt": "soon", "workplaceType": "OnSite"}
    body = {"jobs": [naive, bad]}
    jobs = run(cfg, ok(body)).jobs
    assert jobs[0].posted_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert jobs[1].posted_at is None and jobs[1].workplace_hint == "onsite"


def test_fetch_one(cfg: SourcesConfig, board: Any) -> None:
    source = AshbySource(cfg)
    getter = FakeGetter({URL: ok(board)})
    job = source.fetch_one("NorthwindData", "7f3e0000-0001", getter)
    assert job is not None and job.title == "Analytics Engineer"
    assert job.company_name == "Northwinddata"
    named = source.fetch_one(
        "NorthwindData", "7f3e0000-0005", getter, company_name="Northwind Data"
    )
    assert named is not None and named.company_name == "Northwind Data"


def test_fetch_one_not_found_unlisted_broken(cfg: SourcesConfig, board: Any) -> None:
    source = AshbySource(cfg)
    getter = FakeGetter({URL: ok(board)})
    assert source.fetch_one("NorthwindData", "nope", getter) is None
    assert source.fetch_one("NorthwindData", "7f3e0000-0003", getter) is None  # unlisted
    assert source.fetch_one("NorthwindData", "7f3e0000-0004", getter) is None  # broken entry
    bad_url = {"jobs": [{"id": "z", "title": "T", "jobUrl": "nope"}]}
    assert source.fetch_one("NorthwindData", "z", FakeGetter({URL: ok(bad_url)})) is None


def test_fetch_one_errors(cfg: SourcesConfig) -> None:
    source = AshbySource(cfg)
    assert (
        source.fetch_one("NorthwindData", "a", FakeGetter({URL: FetchError("http_404", 404)}))
        is None
    )
    with pytest.raises(FetchError) as info:
        source.fetch_one("NorthwindData", "a", FakeGetter({URL: ok([])}))
    assert info.value.kind == "schema"
    with pytest.raises(FetchError) as info2:
        source.fetch_one("NorthwindData", "a", FakeGetter({URL: FetchError("timeout")}))
    assert info2.value.kind == "timeout"


# ------------------------------------------- B3, B3-a: one bad link never costs the board

# Every link shape that RawJob refuses. Shared by the Lever and Greenhouse tests.
BAD_LINKS: list[Any] = [
    "http://[::1",  # urlsplit: Invalid IPv6 URL
    "https://x.example.test]/y",
    "https://jobs.ashbyhq.com]/x",
    "https://[not-an-ip]/x",
    "https://x.example.test＃/y",  # NFKC changes the host: urlsplit raises
    "https://x.example.test:99999/",  # port out of range
    "https://x.example.test:abc/",
    "https://[::1]:0x50/",
    "https://" + "a" * 995,  # 1003 characters: over RawJob's limit
    "",
    "   ",
    "javascript:alert(1)",
    "//x.example.test/y",
    "x.example.test/y",
    5,
    True,
    None,
    {"href": "https://x.example.test/y"},
    ["https://x.example.test/y"],
]
# Links that the cleaning at the door (ADR-012 point 8, 2026-12-21) repairs: control characters
# and lone surrogates are removed, so the job is kept with the cleaned link.
CLEANED_LINKS: list[tuple[str, str]] = [
    ("https://x.example.test/a\nb", "https://x.example.test/ab"),
    ("https://x.example.test/ok\n", "https://x.example.test/ok"),
    ("https://x.example.test/ok\t", "https://x.example.test/ok"),
    ("https://x.example.test/a\x00b", "https://x.example.test/ab"),
    ("https://x.example.test/a\x85b", "https://x.example.test/ab"),
    ("https://x.example.test/a\ud800b", "https://x.example.test/ab"),
]
# Any value in any field: the board is still read and only that entry is lost.
JUNK: list[Any] = [*BAD_LINKS, 0, -1, 1e308, float("nan"), float("inf"), [], {}, "\ud800",
                   "x" * 5000, "<![CDATA[x", "<p><b>", "0001-01-01T00:00:00+05:00"]  # fmt: skip


def set_path(entry: dict[str, Any], path: tuple[str | int, ...], value: Any) -> dict[str, Any]:
    """A deep copy of entry with the value at path replaced."""
    copy: dict[str, Any] = json.loads(json.dumps(entry))
    node: Any = copy
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return copy


GOOD = {"id": "g1", "title": "Data Analyst", "jobUrl": "https://jobs.ashbyhq.com/n/g1"}
FULL = {
    "id": "b2",
    "title": "Data Engineer",
    "jobUrl": "https://jobs.ashbyhq.com/n/b2",
    "applyUrl": "https://jobs.ashbyhq.com/n/b2/application",
    "location": "Pune",
    "secondaryLocations": [{"location": "Delhi"}],
    "department": "Data",
    "team": "Platform",
    "isListed": True,
    "isRemote": False,
    "workplaceType": "Hybrid",
    "employmentType": "FullTime",
    "descriptionPlain": "",
    "descriptionHtml": "<p>Build pipelines.</p>",
    "publishedAt": "2026-11-15T08:00:00Z",
}


@pytest.mark.parametrize("with_id", [True, False])
@pytest.mark.parametrize("link", BAD_LINKS)
def test_one_entry_with_a_bad_job_link_is_skipped_and_the_board_read(
    cfg: SourcesConfig, link: Any, with_id: bool
) -> None:
    bad = {"title": "Data Engineer", "jobUrl": link, **({"id": "b2"} if with_id else {})}
    result = run(cfg, ok({"jobs": [GOOD, bad, {**GOOD, "id": "g3"}]}))
    assert result.error_kind is None and result.complete
    assert [j.external_id for j in result.jobs] == ["g1", "g3"] and result.skipped_invalid == 1
    assert {"g1", "g3"} <= result.seen_external_ids
    if with_id:
        assert "b2" in result.seen_external_ids


@pytest.mark.parametrize(("link", "cleaned"), CLEANED_LINKS)
def test_a_job_link_with_control_characters_is_cleaned_and_kept(
    cfg: SourcesConfig, link: str, cleaned: str
) -> None:
    result = run(cfg, ok({"jobs": [GOOD, {**FULL, "jobUrl": link, "applyUrl": link}]}))
    assert result.error_kind is None and result.complete and result.skipped_invalid == 0
    assert [(j.url, j.apply_url) for j in result.jobs][1] == (cleaned, cleaned)


@pytest.mark.parametrize("link", ["http://[::1", "https://x.example.test]/y", "https://x.test＃/y"])
def test_an_unreadable_job_link_without_id_gives_no_seen_id(cfg: SourcesConfig, link: str) -> None:
    result = run(cfg, ok({"jobs": [GOOD, {"title": "Data Engineer", "jobUrl": link}]}))
    assert result.complete and result.skipped_invalid == 1 and result.seen_external_ids == {"g1"}


def test_a_skipped_entry_without_id_is_seen_by_its_job_link(cfg: SourcesConfig) -> None:
    # no title, so it is skipped; the id from its link keeps the stored job open
    entry = {"jobUrl": "https://jobs.ashbyhq.com/n/7f3e0000-0009/"}
    result = run(cfg, ok({"jobs": [entry]}))
    assert result.skipped_invalid == 1 and result.seen_external_ids == {"7f3e0000-0009"}


@pytest.mark.parametrize("link", BAD_LINKS)
def test_a_bad_apply_link_is_dropped_and_the_job_kept(cfg: SourcesConfig, link: Any) -> None:
    result = run(cfg, ok({"jobs": [GOOD, {**FULL, "applyUrl": link}]}))
    assert result.error_kind is None and result.complete and result.skipped_invalid == 0
    assert [(j.external_id, j.apply_url) for j in result.jobs] == [("g1", None), ("b2", None)]


def test_an_apply_link_at_the_length_limit_is_kept(cfg: SourcesConfig) -> None:
    link = "https://x.example.test/" + "a" * 977
    assert len(link) == 1000
    job = run(cfg, ok({"jobs": [{**FULL, "applyUrl": link}]})).jobs[0]
    assert job.apply_url == link


@pytest.mark.parametrize("when", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"])
def test_a_publish_time_outside_utc_range_gives_no_date(cfg: SourcesConfig, when: str) -> None:
    body = {"jobs": [GOOD, {**FULL, "publishedAt": when}]}
    result = run(cfg, ok(body))
    assert result.error_kind is None and result.complete
    assert [(j.external_id, j.posted_at) for j in result.jobs] == [("g1", None), ("b2", None)]
    one = AshbySource(cfg).fetch_one("NorthwindData", "b2", FakeGetter({URL: ok(body)}))
    assert one is not None and one.posted_at is None


def test_a_publish_time_with_an_offset_is_kept_in_utc(cfg: SourcesConfig) -> None:
    job = run(cfg, ok({"jobs": [{**FULL, "publishedAt": "2026-11-15T13:30:00+05:30"}]})).jobs[0]
    assert job.posted_at == datetime(2026, 11, 15, 8, 0, tzinfo=UTC)


def test_fetch_one_passes_over_an_entry_with_an_unreadable_link(cfg: SourcesConfig) -> None:
    body = {"jobs": [{"title": "Data Engineer", "jobUrl": "http://[::1"}, FULL]}
    job = AshbySource(cfg).fetch_one("NorthwindData", "b2", FakeGetter({URL: ok(body)}))
    assert job is not None and job.external_id == "b2"


@pytest.mark.parametrize("listed", [0, "false", "no", None])
def test_is_listed_must_be_true_or_false(cfg: SourcesConfig, listed: Any) -> None:
    # pydantic would read 0 or "false" as False, and the unlisted job would be listed
    result = run(cfg, ok({"jobs": [GOOD, {**FULL, "isListed": listed}]}))
    assert [j.external_id for j in result.jobs] == ["g1"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"g1", "b2"} and result.complete


FIELDS: list[tuple[str | int, ...]] = [
    *((name,) for name in FULL),
    ("secondaryLocations", 0),
    ("secondaryLocations", 0, "location"),
]


@pytest.mark.filterwarnings("ignore::bs4.MarkupResemblesLocatorWarning")
@pytest.mark.parametrize("path", FIELDS, ids=lambda p: ".".join(map(str, p)))
def test_any_value_in_any_field_never_fails_the_board(
    cfg: SourcesConfig, path: tuple[str | int, ...]
) -> None:
    for value in JUNK:
        result = run(cfg, ok({"jobs": [GOOD, set_path(FULL, path, value)]}))
        assert result.error_kind is None and result.complete, value
        assert result.jobs[0].external_id == "g1", value
        listed = value is not False or path != ("isListed",)
        assert len(result.jobs) + result.skipped_invalid == (2 if listed else 1), value


# ---------------------------------------------------------------- feed size (ADR-012 point 8)


def big_board(jobs: int) -> dict[str, Any]:
    """An Ashby answer of about jobs * 40 KB: each job sends its text twice, as Ashby does."""
    text = "Made-up role text. " * 1050

    def job(i: int) -> dict[str, Any]:
        link = f"https://jobs.ashbyhq.com/n/j{i}"
        return {**FULL, "id": f"j{i}", "jobUrl": link, "descriptionPlain": text,
                "descriptionHtml": f"<p>{text}</p>"}  # fmt: skip

    return {"jobs": [job(i) for i in range(jobs)]}


def test_a_big_board_over_the_page_limit_is_read_as_a_feed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """The real run: OpenAI's board was over the 5 MB page limit. Feeds may be bigger."""
    body = json.dumps(big_board(260)).encode()
    assert 10 * 1024 * 1024 < len(body) < cfg.http.max_feed_mb * 1024 * 1024
    fake_site.add(URL, content=body, headers={"content-type": "application/json"})
    result = AshbySource(cfg).fetch(SPEC, make_client())
    assert result.error_kind is None and result.complete and len(result.jobs) == 260


def test_a_board_over_the_feed_limit_is_too_large(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    body = json.dumps(big_board(60)).encode()
    fake_site.add(URL, content=body, headers={"content-type": "application/json"})
    result = AshbySource(cfg).fetch(SPEC, make_client(max_feed_mb=1))
    assert result.error_kind == "too_large" and not result.complete and result.jobs == []


# ------------------------------------------------- probe and host rules (design 2.2 C, 4.2)


def test_probe_counts_only_listed_jobs(cfg: SourcesConfig, board: Any) -> None:
    getter = FakeGetter({URL: ok(board)})
    probe = AshbySource(cfg).probe("NorthwindData", getter)
    assert probe.status == "found" and probe.system == "ashby" and probe.token == "NorthwindData"
    assert probe.job_count == 4  # the unlisted job is not part of the public list
    assert not probe.more and probe.board_name is None and probe.error_kind is None
    assert probe.sample_titles == ["Analytics Engineer", "Support Analyst", "Reporting Analyst"]
    assert "Hidden Role" not in probe.sample_titles
    assert probe.board_url == "https://jobs.ashbyhq.com/NorthwindData"
    assert getter.calls == [URL]  # the same call as a full read, so the cache serves both


def test_probe_keeps_at_most_the_configured_sample_titles(cfg: SourcesConfig, board: Any) -> None:
    few = cfg.model_copy(update={"finder": cfg.finder.model_copy(update={"sample_titles": 1})})
    probe = AshbySource(few).probe("NorthwindData", FakeGetter({URL: ok(board)}))
    assert probe.sample_titles == ["Analytics Engineer"]


@pytest.mark.parametrize("body", [{"jobs": []}, {"jobs": [{"title": "Hidden", "isListed": False}]}])
def test_probe_without_listed_jobs_is_empty(cfg: SourcesConfig, body: Any) -> None:
    probe = AshbySource(cfg).probe("NorthwindData", FakeGetter({URL: ok(body)}))
    assert probe.status == "empty" and probe.job_count == 0 and probe.sample_titles == []


@pytest.mark.parametrize(
    ("answer", "status", "kind"),
    [
        (FetchError("http_404", 404), "not_found", "board_not_found"),
        (FetchError("timeout"), "unsure", "timeout"),
        (FetchError("login_required", 403), "unsure", "login_required"),
        (ok([]), "unsure", "schema"),
        (ok({"jobs": {}}), "unsure", "schema"),
        (ok(b"<html>"), "unsure", "bad_json"),
    ],
)
def test_probe_errors(
    cfg: SourcesConfig, answer: FetchResult | Exception, status: str, kind: str
) -> None:
    probe = AshbySource(cfg).probe("NorthwindData", FakeGetter({URL: answer}))
    assert probe.status == status and probe.error_kind == kind and probe.job_count is None


@pytest.mark.parametrize(("token", "kind"), [("", "board_not_found"), ("a/b", "bad_url")])
def test_probe_with_a_bad_name_is_unsure_and_asks_nothing(
    cfg: SourcesConfig, token: str, kind: str
) -> None:
    getter = FakeGetter({})
    probe = AshbySource(cfg).probe(token, getter)
    assert probe.status == "unsure" and probe.error_kind == kind and getter.calls == []


def test_probe_never_raises(cfg: SourcesConfig, caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
            raise RuntimeError("secret page text")

    probe = AshbySource(cfg).probe("NorthwindData", Broken())
    assert probe.status == "unsure" and probe.error_kind == "internal"
    assert "secret" not in caplog.text and "http" not in caplog.text


def test_fetch_one_takes_the_common_region_keyword_and_ignores_it(
    cfg: SourcesConfig, board: Any
) -> None:
    getter = FakeGetter({URL: ok(board)})
    job = AshbySource(cfg).fetch_one("NorthwindData", "7f3e0000-0001", getter, region="eu")
    assert job is not None and job.external_id == "7f3e0000-0001"
    assert getter.calls == [URL]


def test_info_names_the_adapter(cfg: SourcesConfig, board: Any) -> None:
    assert INFO.kind == "ashby" and INFO.label == "Ashby"
    source = INFO.make(cfg, lambda title: False)
    assert isinstance(source, AshbySource) and source.kind == "ashby"
    assert len(source.fetch(SPEC, FakeGetter({URL: ok(board)})).jobs) == 3  # no title filter
    assert INFO.board_page_url("acme", "eu") == "https://jobs.ashbyhq.com/acme"
    assert INFO.candidates("northwind-data") == ["northwind-data", "northwinddata"]
    assert INFO.candidates("northwind") == ["northwind"]


ASHBY_BOARD_LINKS: list[tuple[str, str | None]] = [
    ("https://jobs.ashbyhq.com/acme", "acme"),
    ("https://jobs.ashbyhq.com/acme/7f3e0000-0001", "acme"),
    ("https://JOBS.ashbyhq.com/Acme", "Acme"),
    ("https://api.ashbyhq.com/posting-api/job-board/acme?includeCompensation=true", "acme"),
    ("https://api.ashbyhq.com/posting-api/job-board/a%20b", None),
    ("https://api.ashbyhq.com/posting-api/other", None),
    ("https://jobs.ashbyhq.com/", None),
    ("https://jobs.ashbyhq.com/assets/x.js", None),
    ("https://ashbyhq.com/acme", None),
]


@pytest.mark.parametrize(("url", "token"), ASHBY_BOARD_LINKS)
def test_board_from_url(url: str, token: str | None) -> None:
    parts = split_url(url)
    assert parts is not None
    found = INFO.board_from_url(parts)
    assert (found.token if found else None) == token
    assert found is None or (found.system == "ashby" and found.region == "global")
    detected = detect_board(url, "")  # the same answer as the careers-page detector
    assert (detected.token if detected and detected.system == "ashby" else None) == token


ASHBY_JOB_LINKS: list[tuple[str, tuple[str, str, str] | None]] = [
    ("https://jobs.ashbyhq.com/acme/7f3e0000-0001", ("acme", "7f3e0000-0001", "global")),
    (
        "https://jobs.ashbyhq.com/acme/7f3e0000-0001/application",
        ("acme", "7f3e0000-0001", "global"),
    ),
    ("https://jobs.ashbyhq.com/acme", None),
    ("https://jobs.ashbyhq.com/acme/a_b", None),
    ("https://api.ashbyhq.com/acme/7f3e0000-0001", None),
]


@pytest.mark.parametrize(("url", "expected"), ASHBY_JOB_LINKS)
def test_job_from_url(url: str, expected: tuple[str, str, str] | None) -> None:
    parts = split_url(url)
    assert parts is not None
    assert INFO.job_from_url(parts) == expected
    found = board_from_job_url(url)
    assert (found[1:] if found else None) == expected


@pytest.mark.parametrize(
    ("host", "path", "feed"),
    [
        ("api.ashbyhq.com", "/posting-api/job-board/acme", True),
        ("jobs.ashbyhq.com", "/acme", False),
        ("ashby.example.test", "/posting-api/job-board/acme", False),
    ],
)
def test_is_feed_url(host: str, path: str, feed: bool) -> None:
    assert INFO.is_feed_url(host, path) is feed
