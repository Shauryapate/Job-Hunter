"""Tests for sources/greenhouse.py (fake HttpGetter, no network).

The adapter reads the short list /v1/boards/{token}/jobs (no text), then the full job
/jobs/{id}?content=true only for a job whose title passes the role filter (ADR-012 point 8,
"Feed size"). The fake getter serves both, built from one set of made-up entries: the list gets
each entry without its text, the per-job URL gets the whole entry, as the real API does.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_roles_config, load_sources_config
from jobhunter.pipeline.intake import role_family
from jobhunter.sources.base import CompanySpec, FetchError, FetchResult, SourceResult
from jobhunter.sources.detect import board_from_job_url, detect_board
from jobhunter.sources.greenhouse import INFO, GreenhouseSource
from jobhunter.sources.urls import split_url
from tests.sources.test_ashby import BAD_LINKS, CLEANED_LINKS, JUNK, set_path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
API = "https://boards-api.greenhouse.io/v1/boards"
TOKEN = "AcmeAnalytics"
LIST_URL = f"{API}/{TOKEN}/jobs"
ONE_URL = f"{API}/acmeanalytics/jobs/4001?content=true"
FULL_ONLY = ("content", "departments", "offices")  # not in the short list
ROLES = load_roles_config()


def one_url(job_id: Any, token: str = TOKEN) -> str:
    return f"{API}/{token}/jobs/{job_id}?content=true"


def wanted(title: str) -> bool:
    """The filter the pipeline passes: role_family(...) is not None."""
    return role_family(title, ROLES) is not None


class FakeGetter:
    """A dict from URL to a FetchResult or an exception to raise. Unknown URLs answer 404."""

    def __init__(self, responses: dict[str, FetchResult | Exception]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        self.calls.append(url)
        item = self.responses.get(url, FetchError("http_404", 404))
        if isinstance(item, Exception):
            raise item
        return item


def ok(body: Any) -> FetchResult:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return FetchResult(url="https://x.test/", status=200, content_type="application/json", body=raw)


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def short(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return entry
    return {key: value for key, value in entry.items() if key not in FULL_ONLY}


def board(*entries: Any, token: str = TOKEN) -> dict[str, FetchResult | Exception]:
    """The short list of the entries, and each entry in full at its per-job URL."""
    routes: dict[str, FetchResult | Exception] = {
        f"{API}/{token}/jobs": ok({"jobs": [short(e) for e in entries]})
    }
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("id"), int | str):
            routes[one_url(entry["id"], token)] = ok(entry)
    return routes


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


SPEC = CompanySpec(slug="acme-analytics", name="Acme Analytics", ats="greenhouse",
                   ats_token=TOKEN)  # fmt: skip


def run(
    cfg: SourcesConfig,
    responses: dict[str, FetchResult | Exception],
    spec: CompanySpec = SPEC,
    matches: Callable[[str], bool] | None = None,
) -> tuple[SourceResult, FakeGetter]:
    getter = FakeGetter(responses)
    source = GreenhouseSource(cfg) if matches is None else GreenhouseSource(cfg, matches)
    return source.fetch(spec, getter), getter


def gh(job_id: int, title: str, location: str = "Bengaluru, Karnataka, India") -> dict[str, Any]:
    return {
        "id": job_id,
        "title": title,
        "location": {"name": location},
        "absolute_url": f"https://job-boards.greenhouse.io/acmeanalytics/jobs/{job_id}",
        "first_published": "2026-12-01T09:00:00-05:00",
        "content": f"&lt;p&gt;Made-up role {job_id}.&lt;/p&gt;",
        "departments": [{"name": "Data"}],
    }


# ---------------------------------------------------------------- the short list and full jobs


def test_normal_board(cfg: SourcesConfig) -> None:
    entries = fixture("greenhouse_board.json")["jobs"]
    result, getter = run(cfg, board(*entries))
    assert result.error_kind is None and result.complete
    # the list, then the three valid entries in full; 4004 has no link: no call for it
    assert getter.calls == [LIST_URL, one_url(4001), one_url(4002), one_url(4003)]
    assert result.pages_fetched == 4
    assert [j.external_id for j in result.jobs] == ["4001", "4002", "4003"]
    assert result.skipped_invalid == 1
    assert result.seen_external_ids == {"4001", "4002", "4003", "4004"}
    first = result.jobs[0]
    assert first.title == "Data Analyst"
    assert first.company_name == "Acme Analytics"
    assert first.source_key == "acmeanalytics" and first.source_kind == "greenhouse"
    assert first.location_raw == "Bengaluru, India"
    assert first.departments == ["Analytics"]
    assert first.posted_at is None  # updated_at is never used as the posted date
    assert first.description_text == (
        "About the role\nBuild dashboards & models for Acme Analytics.\n• SQL\n• Python"
    )
    assert result.jobs[1].location_raw == "Remote - India"
    assert result.jobs[2].description_text == "" and result.jobs[2].departments == ["Research"]


def test_the_list_is_asked_without_text(cfg: SourcesConfig) -> None:
    _, getter = run(cfg, board(gh(1, "Data Analyst")), matches=lambda title: False)
    assert getter.calls == [LIST_URL]
    assert "content" not in getter.calls[0]


def test_a_big_board_reads_the_short_list_and_only_matching_jobs_in_full(
    cfg: SourcesConfig,
) -> None:
    """The real-run case (Databricks, Stripe, ...): 600 jobs, 12 with a target title."""
    others = ["Account Executive, Enterprise", "Senior Software Engineer, Payments",
              "Technical Recruiter", "Solutions Architect", "Product Designer",
              "Staff Site Reliability Engineer"]  # fmt: skip
    targets = ["Data Scientist", "Senior Data Engineer", "Machine Learning Engineer",
               "Data Analyst - Growth", "Analytics Engineer", "Applied Scientist, LLM",
               "GenAI Engineer", "Business Intelligence Developer", "Data Scientist II",
               "ML Engineer (R-2290)", "Product Analyst", "AI Engineer, Agents"]  # fmt: skip
    entries = [gh(10_000 + i, others[i % len(others)]) for i in range(588)]
    entries += [gh(20_000 + i, title) for i, title in enumerate(targets)]
    result, getter = run(cfg, board(*entries), matches=wanted)
    assert len(getter.calls) == 1 + 12 and result.pages_fetched == 13
    assert getter.calls[0] == LIST_URL
    assert sorted(getter.calls[1:]) == sorted(one_url(20_000 + i) for i in range(12))
    assert result.error_kind is None and result.complete
    assert len(result.seen_external_ids) == 600
    full = [job for job in result.jobs if job.description_text]
    assert sorted(job.title for job in full) == sorted(targets)
    assert all(job.posted_at is not None and job.departments == ["Data"] for job in full)
    # The other 588 are kept from the list, without text, so the run counts them as skipped.
    assert len(result.jobs) == 600
    assert not any(wanted(job.title) for job in result.jobs if not job.description_text)


def test_the_filter_sees_the_title_as_the_pipeline_does(cfg: SourcesConfig) -> None:
    seen: list[str] = []

    def matches(title: str) -> bool:
        seen.append(title)
        return True

    run(cfg, board(gh(1, "  Data \n  Analyst ")), matches=matches)
    assert seen == ["Data Analyst"]


def test_a_failed_full_job_call_skips_that_job_and_the_read_is_incomplete(
    cfg: SourcesConfig,
) -> None:
    routes = board(gh(1, "Data Analyst"), gh(2, "Data Scientist"), gh(3, "Data Engineer"),
                   gh(4, "Recruiter"))  # fmt: skip
    routes[one_url(2)] = FetchError("timeout")
    result, getter = run(cfg, routes, matches=wanted)
    assert [j.external_id for j in result.jobs] == ["1", "3", "4"]
    assert result.error_kind == "timeout" and not result.complete
    assert result.seen_external_ids == {"1", "2", "3", "4"}
    assert one_url(3) in getter.calls  # one failure does not stop the others


def test_the_first_failure_kind_is_kept(cfg: SourcesConfig) -> None:
    routes = board(gh(1, "Data Analyst"), gh(2, "Data Scientist"), gh(3, "Data Engineer"))
    routes[one_url(1)] = FetchError("http_5xx", 503)
    routes[one_url(2)] = FetchError("host_circuit_open")
    result, _ = run(cfg, routes, matches=wanted)
    assert result.error_kind == "http_5xx" and not result.complete
    assert [j.external_id for j in result.jobs] == ["3"]


def test_a_full_job_that_is_gone_is_not_board_not_found(cfg: SourcesConfig) -> None:
    """A job closed between the list and its own call: 404 there is not a wrong board."""
    routes = board(gh(1, "Data Analyst"), gh(2, "Data Scientist"))
    del routes[one_url(2)]
    result, _ = run(cfg, routes, matches=wanted)
    assert result.error_kind == "http_404" and not result.complete
    assert [j.external_id for j in result.jobs] == ["1"]


def test_a_full_job_answer_that_is_not_a_job_is_one_bad_entry(cfg: SourcesConfig) -> None:
    routes = board(gh(1, "Data Analyst"), gh(2, "Data Scientist"))
    routes[one_url(2)] = ok({"id": 2})
    result, _ = run(cfg, routes, matches=wanted)
    assert result.error_kind is None and result.complete
    assert [j.external_id for j in result.jobs] == ["1"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"1", "2"}


@pytest.mark.parametrize(("answer", "kind"), [(ok([1]), "schema"), (ok(b"<html>"), "bad_json")])
def test_a_full_job_answer_of_the_wrong_shape_makes_the_read_incomplete(
    cfg: SourcesConfig, answer: FetchResult, kind: str
) -> None:
    routes = board(gh(1, "Data Analyst"), gh(2, "Data Scientist"))
    routes[one_url(2)] = answer
    result, _ = run(cfg, routes, matches=wanted)
    assert result.error_kind == kind and not result.complete
    assert [j.external_id for j in result.jobs] == ["1"]


def test_a_text_id_that_is_not_a_number_is_never_put_in_a_url(cfg: SourcesConfig) -> None:
    entry = {**gh(1, "Data Analyst"), "id": "../../other/jobs/1"}
    result, getter = run(cfg, board(entry), matches=wanted)
    assert getter.calls == [LIST_URL]
    assert result.jobs == [] and result.skipped_invalid == 1 and result.complete
    assert result.seen_external_ids == {"../../other/jobs/1"}


def test_a_text_id_that_is_a_number_is_read_in_full(cfg: SourcesConfig) -> None:
    entry = {**gh(1, "Data Analyst"), "id": "4417"}
    result, getter = run(cfg, board(entry), matches=wanted)
    assert getter.calls == [LIST_URL, one_url("4417")]
    assert result.jobs[0].description_text == "Made-up role 1."


# ---------------------------------------------------------------- the list itself


def test_empty_board_is_complete(cfg: SourcesConfig) -> None:
    result, _ = run(cfg, {LIST_URL: ok({"jobs": []})})
    assert result.complete and result.jobs == [] and result.error_kind is None


def test_404_is_board_not_found(cfg: SourcesConfig) -> None:
    result, _ = run(cfg, {LIST_URL: FetchError("http_404", 404)})
    assert result.error_kind == "board_not_found" and not result.complete


@pytest.mark.parametrize("kind", ["timeout", "too_large"])
def test_other_fetch_error_is_kept(cfg: SourcesConfig, kind: Any) -> None:
    result, _ = run(cfg, {LIST_URL: FetchError(kind)})
    assert result.error_kind == kind and not result.complete


@pytest.mark.parametrize("body", [[1, 2], {"jobs": "no"}, {"other": []}, "text"])
def test_wrong_top_level_shape(cfg: SourcesConfig, body: Any) -> None:
    result, _ = run(cfg, {LIST_URL: ok(body)})
    assert result.error_kind == "schema" and not result.complete


def test_bad_json(cfg: SourcesConfig) -> None:
    result, _ = run(cfg, {LIST_URL: ok(b"<html>")})
    assert result.error_kind == "bad_json"


def test_unexpected_exception_becomes_internal(cfg: SourcesConfig) -> None:
    result, _ = run(cfg, {LIST_URL: RuntimeError("secret detail")})
    assert result.error_kind == "internal" and not result.complete


def test_bad_entries_are_counted_and_ids_seen(cfg: SourcesConfig) -> None:
    body = {"jobs": ["junk", {"id": True}, {"id": 7, "title": "T"}, {"id": "8", "title": ""}]}
    result, getter = run(cfg, {LIST_URL: ok(body)})
    assert result.skipped_invalid == 4 and result.jobs == []
    assert result.seen_external_ids == {"7", "8"} and result.complete
    assert getter.calls == [LIST_URL]


@pytest.mark.parametrize("token", [None, ""])
def test_missing_token(cfg: SourcesConfig, token: str | None) -> None:
    spec = SPEC.model_copy(update={"ats_token": token})
    result, getter = run(cfg, {}, spec)
    assert result.error_kind == "board_not_found" and getter.calls == []


def test_unsafe_token(cfg: SourcesConfig) -> None:
    spec = SPEC.model_copy(update={"ats_token": "a/../b"})
    result, getter = run(cfg, {}, spec)
    assert result.error_kind == "bad_url" and getter.calls == []


def test_description_is_cut(cfg: SourcesConfig) -> None:
    small = cfg.model_copy(
        update={"jobs": cfg.jobs.model_copy(update={"max_description_chars": 30})}
    )
    result, _ = run(small, board(*fixture("greenhouse_board.json")["jobs"]))
    assert len(result.jobs[0].description_text) <= 30


def test_unescaped_content_and_bad_date_and_odd_fields(cfg: SourcesConfig) -> None:
    entry = {"id": 1, "title": "T", "absolute_url": "https://e.test/1",
             "content": "<p>Plain html</p>"}  # fmt: skip
    result, _ = run(cfg, board(entry))
    assert result.jobs[0].description_text == "Plain html"
    assert result.jobs[0].location_raw == ""


# ---------------------------------------------------------------- one pasted link


def test_fetch_one(cfg: SourcesConfig) -> None:
    url = ONE_URL
    source = GreenhouseSource(cfg)
    job = source.fetch_one(
        "acmeanalytics", "4001", FakeGetter({url: ok(fixture("greenhouse_job.json"))})
    )
    assert job is not None
    assert job.company_name == "Acme Analytics Pvt Ltd"
    assert job.description_text == "Single job text."
    assert job.posted_at is not None and job.posted_at.year == 2026
    named = source.fetch_one(
        "acmeanalytics",
        "4001",
        FakeGetter({url: ok(fixture("greenhouse_job.json"))}),
        company_name="Mine",
    )
    assert named is not None and named.company_name == "Mine"


def test_fetch_one_does_not_use_the_role_filter(cfg: SourcesConfig) -> None:
    source = GreenhouseSource(cfg, lambda title: False)
    job = source.fetch_one("acmeanalytics", "4001", FakeGetter({ONE_URL: ok(gh(4001, "Chef"))}))
    assert job is not None and job.title == "Chef"


def test_fetch_one_guesses_company_and_handles_naive_and_bad_time(cfg: SourcesConfig) -> None:
    source = GreenhouseSource(cfg)
    base = {"id": 4001, "title": "T", "absolute_url": "https://e.test/1"}
    naive = source.fetch_one("acme-analytics", "4001", FakeGetter({
        "https://boards-api.greenhouse.io/v1/boards/acme-analytics/jobs/4001?content=true":
            ok({**base, "first_published": "2026-01-02T03:04:05"})}))  # fmt: skip
    assert naive is not None and naive.company_name == "Acme Analytics"
    assert naive.posted_at is not None and naive.posted_at.utcoffset() is not None
    bad = source.fetch_one("acme-analytics", "4001", FakeGetter({
        "https://boards-api.greenhouse.io/v1/boards/acme-analytics/jobs/4001?content=true":
            ok({**base, "first_published": "yesterday"})}))  # fmt: skip
    assert bad is not None and bad.posted_at is None


def test_fetch_one_missing_and_errors(cfg: SourcesConfig) -> None:
    source = GreenhouseSource(cfg)
    assert (
        source.fetch_one(
            "acmeanalytics", "4001", FakeGetter({ONE_URL: FetchError("http_404", 404)})
        )
        is None
    )
    assert source.fetch_one("acmeanalytics", "abc", FakeGetter({})) is None
    assert source.fetch_one("acmeanalytics", "4001", FakeGetter({ONE_URL: ok({"id": 1})})) is None
    with pytest.raises(FetchError) as info:
        source.fetch_one("acmeanalytics", "4001", FakeGetter({ONE_URL: ok([1])}))
    assert info.value.kind == "schema"
    with pytest.raises(FetchError) as info2:
        source.fetch_one("acmeanalytics", "4001", FakeGetter({ONE_URL: FetchError("timeout")}))
    assert info2.value.kind == "timeout"


# ------------------------------------------- B3: one bad link never costs the board

GOOD = {
    "id": 1,
    "title": "Data Analyst",
    "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
}
FULL = {
    "id": 2,
    "title": "Data Engineer",
    "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
    "location": {"name": "Pune"},
    "content": "&lt;p&gt;Build pipelines.&lt;/p&gt;",
    "first_published": "2026-11-15T08:00:00Z",
    "company_name": "Acme Analytics",
    "departments": [{"name": "Data"}],
}


@pytest.mark.parametrize("link", BAD_LINKS)
def test_one_entry_with_a_bad_job_link_is_skipped_and_the_board_read(
    cfg: SourcesConfig, link: Any
) -> None:
    result, getter = run(cfg, board(GOOD, {**FULL, "absolute_url": link}, {**GOOD, "id": 3}))
    assert result.error_kind is None and result.complete
    assert [j.external_id for j in result.jobs] == ["1", "3"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"1", "2", "3"}
    assert one_url(2) not in getter.calls  # a listed entry that cannot be a job is not read


@pytest.mark.parametrize("link", BAD_LINKS)
def test_a_bad_link_only_in_the_full_job_is_one_bad_entry(cfg: SourcesConfig, link: Any) -> None:
    routes = board(GOOD, FULL)
    routes[one_url(2)] = ok({**FULL, "absolute_url": link})
    result, _ = run(cfg, routes)
    assert result.error_kind is None and result.complete
    assert [j.external_id for j in result.jobs] == ["1"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"1", "2"}


@pytest.mark.parametrize(("link", "cleaned"), CLEANED_LINKS)
def test_a_job_link_with_control_characters_is_cleaned_and_kept(
    cfg: SourcesConfig, link: str, cleaned: str
) -> None:
    result, _ = run(cfg, board(GOOD, {**FULL, "absolute_url": link}))
    assert result.error_kind is None and result.complete and result.skipped_invalid == 0
    assert result.jobs[1].url == cleaned


@pytest.mark.parametrize("when", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"])
def test_a_publish_time_outside_utc_range_gives_no_date(cfg: SourcesConfig, when: str) -> None:
    result, _ = run(cfg, board(GOOD, {**FULL, "first_published": when}))
    assert result.error_kind is None and result.complete
    assert [(j.external_id, j.posted_at) for j in result.jobs] == [("1", None), ("2", None)]
    one = GreenhouseSource(cfg).fetch_one(
        "acmeanalytics",
        "2",
        FakeGetter({one_url(2, "acmeanalytics"): ok({**FULL, "first_published": when})}),
    )
    assert one is not None and one.posted_at is None


def test_a_publish_time_with_an_offset_is_kept_in_utc(cfg: SourcesConfig) -> None:
    result, _ = run(cfg, board({**FULL, "first_published": "2026-11-15T13:30:00+05:30"}))
    assert result.jobs[0].posted_at == datetime(2026, 11, 15, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize("bad_id", [True, 1.0, 2.5])
def test_an_id_that_is_not_an_int_or_text_is_not_taken_as_a_number(
    cfg: SourcesConfig, bad_id: Any
) -> None:
    # true and 1.0 used to become job "1", a second copy of the real job 1
    result, _ = run(cfg, board(GOOD, {**FULL, "id": bad_id}))
    assert [j.external_id for j in result.jobs] == ["1"] and result.skipped_invalid == 1
    assert result.seen_external_ids == {"1"} and result.complete


FIELDS: list[tuple[str | int, ...]] = [
    *((name,) for name in FULL),
    ("location", "name"),
    ("departments", 0),
    ("departments", 0, "name"),
]


@pytest.mark.filterwarnings("ignore::bs4.MarkupResemblesLocatorWarning")
@pytest.mark.parametrize("path", FIELDS, ids=lambda p: ".".join(map(str, p)))
def test_any_value_in_any_field_never_fails_the_board(
    cfg: SourcesConfig, path: tuple[str | int, ...]
) -> None:
    for value in JUNK:
        result, _ = run(cfg, board(GOOD, set_path(FULL, path, value)))
        assert result.error_kind is None and result.complete, value
        assert result.jobs[0].external_id == "1", value
        assert len(result.jobs) + result.skipped_invalid == 2, value
        assert "2" in result.seen_external_ids or path == ("id",), value


# ------------------------------------------------- probe and host rules (design 2.2 C, 4.2)

BOARD_URL = f"{API}/{TOKEN}"


def probe_routes(*entries: Any, name: Any = "Acme Analytics") -> dict[str, FetchResult | Exception]:
    return {BOARD_URL: ok({"name": name, "content": "<p>About us</p>"}), **board(*entries)}


def test_probe_found_reads_the_board_name_and_the_short_list_only(cfg: SourcesConfig) -> None:
    getter = FakeGetter(probe_routes(gh(1, "Data Analyst"), gh(2, "Chef"), gh(3, "ML Engineer")))
    probe = GreenhouseSource(cfg, wanted).probe(TOKEN, getter)
    assert probe.status == "found" and probe.system == "greenhouse" and probe.token == TOKEN
    assert probe.job_count == 3 and not probe.more and probe.error_kind is None
    assert probe.board_name == "Acme Analytics"
    assert probe.sample_titles == ["Data Analyst", "Chef", "ML Engineer"]
    assert probe.board_url == f"https://job-boards.greenhouse.io/{TOKEN}"
    assert getter.calls == [BOARD_URL, LIST_URL]  # never a full job (GreenhouseSource.fetch)


def test_probe_keeps_at_most_the_configured_sample_titles(cfg: SourcesConfig) -> None:
    few = cfg.model_copy(update={"finder": cfg.finder.model_copy(update={"sample_titles": 1})})
    getter = FakeGetter(probe_routes(gh(1, "Data Analyst"), gh(2, "Chef")))
    probe = GreenhouseSource(few).probe(TOKEN, getter)
    assert probe.sample_titles == ["Data Analyst"] and probe.job_count == 2


def test_probe_of_an_empty_board_is_empty(cfg: SourcesConfig) -> None:
    probe = GreenhouseSource(cfg).probe(TOKEN, FakeGetter(probe_routes(name=None)))
    assert probe.status == "empty" and probe.job_count == 0 and probe.board_name is None


def test_probe_404_on_the_board_call_is_not_found_and_stops(cfg: SourcesConfig) -> None:
    getter = FakeGetter({})
    probe = GreenhouseSource(cfg).probe(TOKEN, getter)
    assert probe.status == "not_found" and probe.error_kind == "board_not_found"
    assert getter.calls == [BOARD_URL]


@pytest.mark.parametrize(
    ("routes", "kind"),
    [
        ({BOARD_URL: FetchError("timeout")}, "timeout"),
        ({BOARD_URL: FetchError("robots_disallowed")}, "robots_disallowed"),
        ({BOARD_URL: ok([1])}, "schema"),
        ({BOARD_URL: ok(b"<html>")}, "bad_json"),
        ({BOARD_URL: ok({"name": "A"}), LIST_URL: ok({"jobs": "no"})}, "schema"),
        ({BOARD_URL: ok({"name": "A"}), LIST_URL: FetchError("http_5xx", 503)}, "http_5xx"),
    ],
)
def test_probe_any_other_answer_is_unsure(
    cfg: SourcesConfig, routes: dict[str, FetchResult | Exception], kind: str
) -> None:
    probe = GreenhouseSource(cfg).probe(TOKEN, FakeGetter(routes))
    assert probe.status == "unsure" and probe.error_kind == kind and probe.job_count is None


@pytest.mark.parametrize(("token", "kind"), [("", "board_not_found"), ("a b", "bad_url")])
def test_probe_with_a_bad_token_is_unsure_and_asks_nothing(
    cfg: SourcesConfig, token: str, kind: str
) -> None:
    getter = FakeGetter({})
    probe = GreenhouseSource(cfg).probe(token, getter)
    assert probe.status == "unsure" and probe.error_kind == kind and getter.calls == []


def test_probe_never_raises(cfg: SourcesConfig, caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
            raise RuntimeError("secret page text")

    probe = GreenhouseSource(cfg).probe(TOKEN, Broken())
    assert probe.status == "unsure" and probe.error_kind == "internal"
    assert "secret" not in caplog.text and "http" not in caplog.text


def test_fetch_one_takes_the_common_region_keyword_and_ignores_it(cfg: SourcesConfig) -> None:
    getter = FakeGetter(board(gh(4001, "Data Analyst"), token="acmeanalytics"))
    job = GreenhouseSource(cfg).fetch_one("acmeanalytics", "4001", getter, region="eu")
    assert job is not None and job.external_id == "4001"
    assert getter.calls == [ONE_URL]


def test_info_names_the_adapter(cfg: SourcesConfig) -> None:
    assert INFO.kind == "greenhouse" and INFO.label == "Greenhouse"
    source = INFO.make(cfg, wanted)
    assert isinstance(source, GreenhouseSource) and source.kind == "greenhouse"
    assert INFO.board_page_url("acme", "eu") == "https://job-boards.greenhouse.io/acme"
    assert INFO.candidates("acme-analytics") == ["acme-analytics", "acmeanalytics"]
    assert INFO.candidates("acme") == ["acme"]


def test_info_hands_the_title_filter_to_the_adapter(cfg: SourcesConfig) -> None:
    calls = FakeGetter(board(gh(1, "Data Analyst"), gh(2, "Chef")))
    INFO.make(cfg, wanted).fetch(SPEC, calls)
    assert one_url(1) in calls.calls and one_url(2) not in calls.calls


BOARD_LINKS: list[tuple[str, str | None]] = [
    ("https://boards.greenhouse.io/acme", "acme"),
    ("https://job-boards.greenhouse.io/acme/jobs/123", "acme"),
    ("https://job-boards.eu.greenhouse.io/acme", "acme"),
    ("https://boards.eu.greenhouse.io/acme", "acme"),
    ("https://BOARDS.greenhouse.io/Acme", "Acme"),
    ("https://boards.greenhouse.io/embed/job_board?for=acme", "acme"),
    ("https://boards.greenhouse.io/embed/job_board?for=a%20b", None),
    ("https://boards.greenhouse.io/embed/job_board", None),
    ("https://boards-api.greenhouse.io/v1/boards/acme/jobs", "acme"),
    ("https://boards-api.greenhouse.io/v1/other/acme", None),
    ("https://boards.greenhouse.io/", None),
    ("https://boards.greenhouse.io/static/x.js", None),
    ("https://greenhouse.io/acme", None),
    ("https://jobs.lever.co/acme", None),
]


@pytest.mark.parametrize(("url", "token"), BOARD_LINKS)
def test_board_from_url(url: str, token: str | None) -> None:
    parts = split_url(url)
    assert parts is not None
    board_found = INFO.board_from_url(parts)
    assert (board_found.token if board_found else None) == token
    if board_found is not None:
        assert board_found.system == "greenhouse" and board_found.region == "global"
    # the same answer as the careers-page detector (the copy is exact, design 2.2 C)
    detected = detect_board(url, "")
    assert (detected.token if detected and detected.system == "greenhouse" else None) == token


JOB_LINKS: list[tuple[str, tuple[str, str, str] | None]] = [
    ("https://boards.greenhouse.io/acme/jobs/4001", ("acme", "4001", "global")),
    ("https://job-boards.eu.greenhouse.io/acme/jobs/4001?gh_src=x", ("acme", "4001", "global")),
    (
        "https://boards.greenhouse.io/embed/job_app?for=acme&token=4001",
        ("acme", "4001", "global"),
    ),
    ("https://boards.greenhouse.io/embed/job_app?for=acme", None),
    ("https://boards.greenhouse.io/embed/job_app?token=4001", None),
    ("https://boards.greenhouse.io/acme/jobs/40%2F01", None),
    ("https://boards.greenhouse.io/acme/jobs", None),
    ("https://boards.greenhouse.io/acme/other/4001", None),
    ("https://boards-api.greenhouse.io/v1/boards/acme/jobs/4001", None),
]


@pytest.mark.parametrize(("url", "expected"), JOB_LINKS)
def test_job_from_url(url: str, expected: tuple[str, str, str] | None) -> None:
    parts = split_url(url)
    assert parts is not None
    assert INFO.job_from_url(parts) == expected
    found = board_from_job_url(url)
    assert (found[1:] if found else None) == expected


@pytest.mark.parametrize(
    ("host", "path", "feed"),
    [
        ("boards-api.greenhouse.io", "/v1/boards/acme/jobs", True),
        ("boards-api.greenhouse.io", "/anything", True),
        ("boards.greenhouse.io", "/acme", False),
        ("job-boards.greenhouse.io", "/v1/boards/acme/jobs", False),
        ("greenhouse.example.test", "/v1/boards/acme/jobs", False),
    ],
)
def test_is_feed_url(host: str, path: str, feed: bool) -> None:
    assert INFO.is_feed_url(host, path) is feed
