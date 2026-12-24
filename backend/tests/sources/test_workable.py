"""Tests for sources/workable.py (FakeSite + the real PoliteClient, no network).

Contract: design.md 3.0 and 3.3. Made-up accounts only (Kestrel Labs).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources.base import (
    CompanySpec,
    FetchError,
    FetchResult,
    OffFeedRedirect,
    SourceResult,
)
from jobhunter.sources.urls import split_url
from jobhunter.sources.workable import (
    INFO,
    WorkableSource,
    board_from_url,
    board_page_url,
    candidates,
    is_feed_url,
    job_from_url,
)
from tests.sources.conftest import FakeSite, MakeClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
TOKEN = "kestrel-labs"
WWW = f"https://www.workable.com/api/accounts/{TOKEN}?details=true"
APPLY = f"https://apply.workable.com/api/v1/widget/accounts/{TOKEN}?details=true"
WWW_SHORT = f"https://www.workable.com/api/accounts/{TOKEN}"
APPLY_SHORT = f"https://apply.workable.com/api/v1/widget/accounts/{TOKEN}"
WWW_ROBOTS = "https://www.workable.com/robots.txt"
APPLY_ROBOTS = "https://apply.workable.com/robots.txt"
SPEC = CompanySpec(slug="kestrel-labs", name="Kestrel Labs Pvt", ats="workable", ats_token=TOKEN)
IDS = ["KL1A2B3C4D", "KL5E6F7G8H", "KL9J0K1L2M"]


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


@pytest.fixture
def account() -> Any:
    return json.loads((FIXTURES / "workable_account.json").read_text(encoding="utf-8"))


def redirect(site: FakeSite, url: str, target: str) -> None:
    site.add(url, status_code=302, headers={"location": target})


def serve(site: FakeSite, body: Any, *, short: bool = False) -> None:
    """The real path, as seen on a live board: www answers 302 to the widget address, query kept."""
    redirect(site, WWW_SHORT if short else WWW, APPLY_SHORT if short else APPLY)
    site.add(APPLY_SHORT if short else APPLY, json=body)


def fetch(cfg: SourcesConfig, make_client: MakeClient, spec: CompanySpec = SPEC) -> SourceResult:
    return WorkableSource(cfg).fetch(spec, make_client())


def entry(code: Any, **extra: Any) -> dict[str, Any]:
    return {
        "title": "Data Analyst",
        "shortcode": code,
        "url": f"https://apply.workable.com/j/{code}",
    } | extra


# ------------------------------------------------------------------- the read


def test_reads_the_account_through_the_widget_redirect(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    result = fetch(cfg, make_client)
    assert result.error_kind is None and result.complete and result.pages_fetched == 1
    assert [job.external_id for job in result.jobs] == IDS
    assert result.seen_external_ids == {*IDS, "KLN0LINK99"}
    assert result.skipped_invalid == 1  # the entry with no usable link: id seen, read complete
    # hard rule 3 (H8): only the feed and its one redirect hop, never a /j/ job page
    assert fake_site.urls() == [WWW_ROBOTS, WWW, APPLY_ROBOTS, APPLY]


def test_a_direct_answer_from_www_is_read_too(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    fake_site.add(WWW, json=account)
    result = fetch(cfg, make_client)
    assert result.complete and [job.external_id for job in result.jobs] == IDS


def test_the_redirect_hop_waits_its_two_seconds(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    fetch(cfg, make_client)
    times = dict(zip(fake_site.urls(), fake_site.times(), strict=True))
    assert times[APPLY] - times[WWW] >= 2.0  # www and apply share workable.com


def test_first_job_fields(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    job = fetch(cfg, make_client).jobs[0]
    assert (job.source_kind, job.source_key) == ("workable", TOKEN)
    assert job.title == "Senior Data Scientist"
    assert job.company_name == "Kestrel Labs Pvt"  # spec.name wins over the feed name
    assert job.location_raw == "Pune, Maharashtra, India"
    assert job.workplace_hint == "unknown"  # telecommuting false is never read as onsite
    assert job.url == "https://apply.workable.com/j/KL1A2B3C4D"
    assert job.apply_url == "https://apply.workable.com/j/KL1A2B3C4D/apply"
    assert job.posted_at == datetime(2026, 12, 1, tzinfo=UTC)
    assert job.departments == ["Data Science"]
    assert job.employment_type == "Full-time"


def test_raw_html_description_is_not_unescaped_twice(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    text = fetch(cfg, make_client).jobs[0].description_text
    assert "Build forecasting models & data pipelines." in text
    assert "Use the <b> tag in reports" in text  # literal text, not a tag that is dropped


def test_escaped_html_and_requirements_are_read(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    job = fetch(cfg, make_client).jobs[2]
    assert job.description_text == "Lead the analytics team.\n\nFive years of SQL."
    assert job.url == "https://apply.workable.com/j/KL9J0K1L2M"  # shortlink when url is bad
    assert job.apply_url is None  # not an http link
    assert job.posted_at == datetime(2026, 11, 2, 4, 0, tzinfo=UTC)  # created_at fallback
    assert job.workplace_hint == "hybrid"
    assert job.location_raw == "Bengaluru, Karnataka, India"  # no locations list: top level
    assert job.departments == []


def test_a_hidden_location_never_shows(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    first, second = fetch(cfg, make_client).jobs[:2]
    assert "Nairobi" not in first.location_raw and "Kenya" not in first.location_raw
    # every location hidden: the top-level country repeats it, so it is not used either
    assert second.location_raw == ""
    assert second.workplace_hint == "remote"


@pytest.mark.parametrize(
    ("fields", "hint"),
    [
        ({"telecommuting": False}, "unknown"),
        ({"telecommuting": "true"}, "unknown"),
        ({"telecommuting": True}, "remote"),
        ({"workplace_type": "on_site", "telecommuting": True}, "onsite"),
        ({"workplace_type": "remote"}, "remote"),
        ({"workplace_type": "somewhere"}, "unknown"),
    ],
)
def test_workplace_hint(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, fields: Any, hint: str
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA0001", **fields)]})
    assert fetch(cfg, make_client).jobs[0].workplace_hint == hint


def test_company_name_falls_back_to_the_feed_name(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    spec = SPEC.model_copy(update={"name": ""})
    assert fetch(cfg, make_client, spec).jobs[0].company_name == "Kestrel Labs"


def test_company_name_falls_back_to_the_token_without_a_feed_name(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"name": " ", "jobs": [entry("KLAAAA1111")]})
    spec = SPEC.model_copy(update={"name": ""})
    assert fetch(cfg, make_client, spec).jobs[0].company_name == "Kestrel Labs"


def test_unicode_titles_are_cleaned_and_kept(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """A Hindi word and an emoji are kept; a lone surrogate (here in the middle, with text after
    it) is removed and the rest of the title kept."""
    body = (
        '{"jobs": [{"title": "\\u0921\\u0947\\u091f\\u093e Analyst \\ud83d\\ude80 \\ud800 end",'
        ' "shortcode": "KLUNI00001", "url": "https://apply.workable.com/j/KLUNI00001"}]}'
    )
    redirect(fake_site, WWW, APPLY)
    fake_site.add(APPLY, content=body.encode(), headers={"content-type": "application/json"})
    result = fetch(cfg, make_client)
    assert result.complete and len(result.jobs) == 1 and result.skipped_invalid == 0
    assert result.jobs[0].title == "डेटा Analyst 🚀 end"


def test_an_empty_account_is_a_complete_read_with_no_jobs(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"name": "Kestrel Labs", "jobs": []})
    result = fetch(cfg, make_client)
    # the pipeline (empty_is_proof: false) decides what an empty read means, not the adapter
    assert result.complete and result.jobs == [] and result.error_kind is None


# ----------------------------------------------------------- strict ids


@pytest.mark.parametrize("bad", [None, "", "ab1", "KL-1234", 123456, "K" * 33, "KLAAAA0009\n"])
def test_an_entry_without_a_readable_id_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, bad: Any
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA0001"), entry(bad)]})
    result = fetch(cfg, make_client)
    assert not result.complete and result.skipped_invalid == 1
    assert [job.external_id for job in result.jobs] == ["KLAAAA0001"]


def test_an_entry_that_is_not_an_object_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA0001"), "KLAAAA0002"]})
    assert not fetch(cfg, make_client).complete


def test_a_repeated_id_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA0001"), entry("KLAAAA0001", title="Other")]})
    result = fetch(cfg, make_client)
    assert not result.complete and [job.title for job in result.jobs] == ["Data Analyst"]


def test_a_bad_field_with_a_readable_id_keeps_the_read_complete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA0001", title="   "), entry("KLAAAA0002")]})
    result = fetch(cfg, make_client)
    assert result.complete and result.skipped_invalid == 1
    assert result.seen_external_ids == {"KLAAAA0001", "KLAAAA0002"}


# ------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (httpx.Response(404, text="Not Found"), "board_not_found"),  # a wrong account
        (httpx.Response(401), "login_required"),
        (httpx.Response(403), "login_required"),
        (httpx.Response(200, html="<html><body>Jobs</body></html>"), "schema"),
        (httpx.Response(200, json={"jobs": {"a": 1}}), "schema"),
        (httpx.Response(200, json=[{"shortcode": "KLAAAA0001"}]), "schema"),
        (httpx.Response(200, json={"name": "Kestrel Labs"}), "schema"),
    ],
)
def test_bad_answers(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    answer: httpx.Response,
    kind: str,
) -> None:
    redirect(fake_site, WWW, APPLY)
    fake_site.add(APPLY, answer)
    result = fetch(cfg, make_client)
    assert (result.error_kind, result.complete, result.jobs) == (kind, False, [])


@pytest.mark.parametrize("token", [None, ""])
def test_a_missing_token_is_board_not_found(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str | None
) -> None:
    result = fetch(cfg, make_client, SPEC.model_copy(update={"ats_token": token}))
    assert result.error_kind == "board_not_found" and fake_site.urls() == []


@pytest.mark.parametrize(
    "token",
    ["kestrel.labs", "kestrel/labs", "kestrel labs", "-x", "k" * 64, "kestrel\n", "Kestrel_Labs"],
)
def test_a_bad_token_is_bad_url_and_sends_nothing(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str
) -> None:
    result = fetch(cfg, make_client, SPEC.model_copy(update={"ats_token": token}))
    assert (result.error_kind, result.complete) == ("bad_url", False)
    assert fake_site.urls() == []


def test_an_answer_over_the_size_limit_is_too_large(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    redirect(fake_site, WWW, APPLY)
    fake_site.add(APPLY, content=b'{"jobs": [' + b" " * (2 * 1024 * 1024) + b"]}")
    result = WorkableSource(cfg).fetch(SPEC, make_client(max_response_mb=1, max_feed_mb=1))
    assert (result.error_kind, result.complete) == ("too_large", False)


# -------------------------------------------------- redirect guard (stay)


@pytest.mark.parametrize(
    "target",
    [
        "https://apply.workable.com/kestrel-labs/",  # the JavaScript board page
        "https://apply.workable.com/api/v1/widget/accounts/lumen-ridge?details=true",
        "https://apply.workable.com/api/v1/widget/accounts/kestrel-labs/jobs?details=true",
        "http://apply.workable.com/api/v1/widget/accounts/kestrel-labs?details=true",
        "https://apply.workable.com:8443/api/v1/widget/accounts/kestrel-labs?details=true",
        "https://jobs.kestrel.example/api/v1/widget/accounts/kestrel-labs?details=true",
        "https://www.workable.com/j/KL1A2B3C4D",
    ],
)
def test_a_redirect_off_the_feed_is_never_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, target: str
) -> None:
    redirect(fake_site, WWW, target)
    result = fetch(cfg, make_client)
    assert (result.error_kind, result.complete, result.jobs) == ("board_not_found", False, [])
    assert fake_site.urls() == [WWW_ROBOTS, WWW]  # no hop, and no robots.txt of the hop


def test_a_redirect_onto_a_not_read_system_names_it(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    workday = "https://kestrel.wd3.myworkdayjobs.com/External"
    redirect(fake_site, WWW, workday)
    result = fetch(cfg, make_client)
    assert (result.error_kind, result.complete) == ("not_read_system", False)
    assert result.detected is not None and result.detected.system == "workday"
    assert result.detected.url == workday
    assert fake_site.urls() == [WWW_ROBOTS, WWW]


def test_robots_of_the_apply_host_is_obeyed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    fake_site.add(APPLY_ROBOTS, text="User-agent: *\nDisallow: /api/\n")
    result = fetch(cfg, make_client)
    assert (result.error_kind, result.complete, result.jobs) == ("robots_disallowed", False, [])
    assert APPLY not in fake_site.urls()


class StaticGetter:
    """A client that ignores stay and answers every URL with one fixed final URL and body.

    It stands for a client bug or a cache: the adapter's own final-URL check must still hold.
    """

    def __init__(self, final_url: str, body: Any) -> None:
        self.final_url = final_url
        self.body = json.dumps(body).encode()
        self.calls: list[str] = []

    def get(self, url: str, *, accept: str = "*/*", stay: Any = None) -> FetchResult:
        self.calls.append(url)
        return FetchResult(
            url=self.final_url, status=200, content_type="application/json", body=self.body
        )


@pytest.mark.parametrize(
    "final",
    [
        "https://apply.workable.com/api/v1/widget/accounts/lumen-ridge?details=true",
        "https://apply.workable.com/kestrel-labs/",
        "https://www.workable.com/api/accounts/lumen-ridge?details=true",
        "https://jobs.kestrel.example/api/accounts/kestrel-labs",
        APPLY_SHORT.replace(".com/", ".com:99999/"),  # a port that cannot be read
        WWW.replace(".com/", ".com:x/"),
    ],
)
def test_a_read_that_ends_on_another_address_stores_nothing(
    cfg: SourcesConfig, account: Any, final: str
) -> None:
    result = WorkableSource(cfg).fetch(SPEC, StaticGetter(final, account))
    assert (result.error_kind, result.complete, result.jobs) == ("board_not_found", False, [])
    assert result.seen_external_ids == set()


@pytest.mark.parametrize("final", [APPLY, APPLY_SHORT, WWW, WWW_SHORT])
def test_both_feed_addresses_are_accepted_with_or_without_the_query(
    cfg: SourcesConfig, account: Any, final: str
) -> None:
    result = WorkableSource(cfg).fetch(SPEC, StaticGetter(final, account))
    assert result.complete and len(result.jobs) == 3


# -------------------------------------------------------------- fetch_one


def test_fetch_one_picks_the_shortcode(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    job = WorkableSource(cfg).fetch_one(TOKEN, "KL5E6F7G8H", make_client())
    assert job is not None and job.title == "Machine Learning Engineer - Remote"
    assert job.company_name == "Kestrel Labs"
    assert fake_site.urls() == [WWW_ROBOTS, WWW, APPLY_ROBOTS, APPLY]


def test_fetch_one_gives_none_for_an_unknown_job_or_account(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    source = WorkableSource(cfg)
    assert source.fetch_one(TOKEN, "KLZZZZ9999", make_client()) is None
    redirect(fake_site, WWW.replace(TOKEN, "lumen-ridge"), APPLY.replace(TOKEN, "lumen-ridge"))
    fake_site.add(APPLY.replace(TOKEN, "lumen-ridge"), status_code=404, text="Not Found")
    assert source.fetch_one("lumen-ridge", "KL5E6F7G8H", make_client()) is None


def test_fetch_one_gives_none_for_a_listed_job_without_a_link(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"name": "Kestrel Labs", "jobs": [entry("KLBBBB2222", url=None)]})
    assert WorkableSource(cfg).fetch_one(TOKEN, "KLBBBB2222", make_client()) is None


def test_fetch_one_refuses_a_redirect_off_the_feed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    redirect(fake_site, WWW, "https://apply.workable.com/kestrel-labs/")
    with pytest.raises(OffFeedRedirect) as error:
        WorkableSource(cfg).fetch_one(TOKEN, "KL5E6F7G8H", make_client())
    assert error.value.host == "apply.workable.com"
    assert fake_site.urls() == [WWW_ROBOTS, WWW]


def test_fetch_one_checks_the_token(cfg: SourcesConfig, make_client: MakeClient) -> None:
    with pytest.raises(FetchError) as error:
        WorkableSource(cfg).fetch_one("kestrel.labs", "KL5E6F7G8H", make_client())
    assert error.value.kind == "bad_url"


# ------------------------------------------------------------------ probe


def test_probe_reads_the_short_form_and_finds_the_board(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    short = {
        **account,
        "jobs": [{k: v for k, v in j.items() if k != "description"} for j in account["jobs"]],
    }
    serve(fake_site, short, short=True)
    probe = WorkableSource(cfg).probe(TOKEN, make_client())
    assert (probe.system, probe.token, probe.status, probe.job_count) == (
        "workable",
        TOKEN,
        "found",
        4,
    )
    assert probe.board_name == "Kestrel Labs" and probe.error_kind is None
    assert probe.sample_titles == [
        "Senior Data Scientist",
        "Machine Learning Engineer - Remote",
        "Analytics Lead",
    ]
    assert probe.board_url == "https://apply.workable.com/kestrel-labs/"
    assert fake_site.urls() == [WWW_ROBOTS, WWW_SHORT, APPLY_ROBOTS, APPLY_SHORT]


def test_probe_of_an_empty_account_is_empty(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"name": "Kestrel Labs", "jobs": [{"title": "No id"}]}, short=True)
    probe = WorkableSource(cfg).probe(TOKEN, make_client())
    assert (probe.status, probe.job_count) == ("empty", 0)


def test_probe_of_a_wrong_account_is_not_found(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    redirect(fake_site, WWW_SHORT, APPLY_SHORT)
    fake_site.add(APPLY_SHORT, status_code=404, text="Not Found")
    probe = WorkableSource(cfg).probe(TOKEN, make_client())
    assert (probe.status, probe.error_kind) == ("not_found", "board_not_found")


def test_probe_of_a_moved_board_is_unsure_and_the_hop_is_not_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    redirect(fake_site, WWW_SHORT, "https://apply.workable.com/kestrel-labs/")
    probe = WorkableSource(cfg).probe(TOKEN, make_client())
    assert (probe.status, probe.error_kind, probe.job_count) == ("unsure", "board_not_found", None)
    assert fake_site.urls() == [WWW_ROBOTS, WWW_SHORT]


def test_probe_never_finds_a_board_on_another_address(cfg: SourcesConfig, account: Any) -> None:
    other = "https://apply.workable.com/api/v1/widget/accounts/lumen-ridge"
    probe = WorkableSource(cfg).probe(TOKEN, StaticGetter(other, account))
    assert (probe.status, probe.error_kind) == ("unsure", "board_not_found")


@pytest.mark.parametrize(
    ("robots", "answer", "kind"),
    [
        ("User-agent: *\nDisallow: /api/\n", None, "robots_disallowed"),
        (None, httpx.Response(503), "http_5xx"),
        (None, httpx.Response(200, html="<html></html>"), "schema"),
    ],
)
def test_probe_problems_are_unsure(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    robots: str | None,
    answer: httpx.Response | None,
    kind: str,
) -> None:
    redirect(fake_site, WWW_SHORT, APPLY_SHORT)
    if robots:
        fake_site.add(APPLY_ROBOTS, text=robots)
    if answer is not None:
        fake_site.add(APPLY_SHORT, answer)
    probe = WorkableSource(cfg).probe(TOKEN, make_client(max_retries=0))
    assert (probe.status, probe.error_kind) == ("unsure", kind)


def test_unexpected_exceptions_are_internal(
    cfg: SourcesConfig, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def get(self, url: str, **_: Any) -> FetchResult:
            raise RuntimeError(url)

    with caplog.at_level(logging.DEBUG):
        result = WorkableSource(cfg).fetch(SPEC, Broken())
        probe = WorkableSource(cfg).probe(TOKEN, Broken())
    assert (result.error_kind, result.complete, result.jobs) == ("internal", False, [])
    assert (probe.status, probe.error_kind) == ("unsure", "internal")
    assert "RuntimeError" in caplog.text and "workable.com" not in caplog.text


def test_probe_of_a_bad_token_sends_nothing(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    probe = WorkableSource(cfg).probe("kestrel.labs", make_client())
    assert (probe.status, probe.error_kind, probe.board_url) == ("unsure", "bad_url", None)
    assert fake_site.urls() == []


# ----------------------------------------------------------- registry info


def parts(url: str) -> Any:
    parsed = split_url(url)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize(
    ("url", "token"),
    [
        ("https://apply.workable.com/kestrel-labs/", "kestrel-labs"),
        ("https://apply.workable.com/Kestrel-Labs/j/KL1A2B3C4D/", "kestrel-labs"),
        ("https://www.workable.com/api/accounts/kestrel-labs?details=true", "kestrel-labs"),
        ("https://apply.workable.com/j/KL1A2B3C4D", None),  # no account in the link
        ("https://apply.workable.com/api/v1/widget/accounts/kestrel-labs", None),
        ("https://apply.workable.com/static/app.js", None),
        ("https://apply.workable.com/", None),
        ("https://kestrel-labs.workable.com/", None),  # the old form is not read (design 3.3)
        ("https://www.workable.com/careers", None),
        ("https://apply.workable.com/kestrel.labs/", None),
    ],
)
def test_board_from_url(url: str, token: str | None) -> None:
    board = board_from_url(parts(url))
    assert (board.token if board else None) == token
    if board:
        assert board.system == "workable" and board.region == "global"


@pytest.mark.parametrize(
    ("url", "found"),
    [
        (
            "https://apply.workable.com/kestrel-labs/j/KL1A2B3C4D/",
            ("kestrel-labs", "KL1A2B3C4D", "global"),
        ),
        ("https://apply.workable.com/j/KL1A2B3C4D", None),
        ("https://apply.workable.com/kestrel-labs/j/ab/", None),
        ("https://apply.workable.com/api/j/KL1A2B3C4D", None),
        ("https://www.workable.com/kestrel-labs/j/KL1A2B3C4D", None),
    ],
)
def test_job_from_url(url: str, found: tuple[str, str, str] | None) -> None:
    assert job_from_url(parts(url)) == found


@pytest.mark.parametrize(
    ("host", "path", "feed"),
    [
        ("www.workable.com", "/api/accounts/kestrel-labs", True),
        ("apply.workable.com", "/api/v1/widget/accounts/kestrel-labs", True),
        ("apply.workable.com", "/kestrel-labs/", False),
        ("www.workable.com", "/j/KL1A2B3C4D", False),
        ("www.workable.com", "/api/accounts/kestrel-labs/jobs", False),
        ("apply.workable.com", "/api/accounts/kestrel-labs", False),
        ("jobs.kestrel.example", "/api/accounts/kestrel-labs", False),
    ],
)
def test_is_feed_url(host: str, path: str, feed: bool) -> None:
    assert is_feed_url(host, path) is feed


def test_board_page_and_candidates(cfg: SourcesConfig) -> None:
    assert board_page_url("kestrel-labs") == "https://apply.workable.com/kestrel-labs/"
    assert candidates("kestrel-labs") == ["kestrel-labs", "kestrellabs"]
    assert candidates("kestrel") == ["kestrel"]
    assert (INFO.kind, INFO.label) == ("workable", "Workable")
    source = INFO.make(cfg, lambda _title: True)
    assert isinstance(source, WorkableSource) and source.kind == "workable"


# ------------------------------------------------------------------- logs


def test_logs_hold_no_titles_and_no_links(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    account: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    serve(fake_site, account)
    fetch(cfg, make_client)
    redirect(fake_site, WWW_SHORT, "https://apply.workable.com/kestrel-labs/")
    WorkableSource(cfg).probe(TOKEN, make_client())
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("jobhunter"))
    assert text  # the adapter and the client did log
    assert "http" not in text and "Senior Data Scientist" not in text
    assert "forecasting" not in text


# ------------------------------------------- job links only on Workable's job host

EVIL = "https://evil.example/phish"


@pytest.mark.parametrize(
    ("links", "stored"),
    [
        # the real form: kept as the feed gives it
        ({"url": "https://apply.workable.com/j/KLAAAA1111"}, "https://apply.workable.com/j/KLAAAA1111"),
        # another host: never stored; the job gets the form the real feed uses
        ({"url": EVIL}, "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": EVIL, "shortlink": EVIL}, "https://apply.workable.com/j/KLAAAA1111"),
        # a bad url, a good shortlink on the job host: the shortlink
        ({"url": EVIL, "shortlink": "https://apply.workable.com/j/KLAAAA1111?x=1"},
         "https://apply.workable.com/j/KLAAAA1111?x=1"),
        # look-alikes of the job host are other hosts
        ({"url": "https://apply.workable.com.evil.example/j/KLAAAA1111"},
         "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": "https://evilapply.workable.com/j/KLAAAA1111"},
         "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": "https://www.workable.com/j/KLAAAA1111"}, "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": "http://apply.workable.com/j/KLAAAA1111"}, "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": "https://apply.workable.com:8443/j/KLAAAA1111"},
         "https://apply.workable.com/j/KLAAAA1111"),
        ({"url": "https://user@apply.workable.com/j/KLAAAA1111"},
         "https://apply.workable.com/j/KLAAAA1111"),
    ],
)  # fmt: skip
def test_a_job_link_is_stored_only_on_workables_job_host(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    links: dict[str, str],
    stored: str,
) -> None:
    serve(fake_site, {"name": "Kestrel Labs", "jobs": [entry("KLAAAA1111", url=None) | links]})
    result = fetch(cfg, make_client)
    assert result.complete and result.error_kind is None
    [job] = result.jobs
    assert job.url == stored
    assert "evil" not in job.url and job.external_id == "KLAAAA1111"


def test_a_job_link_on_another_host_is_never_stored_through_fetch_one(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    serve(fake_site, {"name": "Kestrel Labs", "jobs": [entry("KLAAAA1111", url=EVIL)]})
    job = WorkableSource(cfg).fetch_one(TOKEN, "KLAAAA1111", make_client())
    assert job is not None and job.url == "https://apply.workable.com/j/KLAAAA1111"


def test_an_entry_with_no_http_link_at_all_is_still_unusable(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """Unchanged: no link to judge (not an http link at all) is an unusable entry; its id is
    seen, nothing is stored, the read stays complete."""
    serve(fake_site, {"jobs": [entry("KLAAAA1111", url="javascript:alert(1)")]})
    result = fetch(cfg, make_client)
    assert result.jobs == [] and result.seen_external_ids == {"KLAAAA1111"}
    assert result.complete and result.skipped_invalid == 1


@pytest.mark.parametrize(
    ("apply", "stored"),
    [
        ("https://apply.workable.com/j/KLAAAA1111/apply", "https://apply.workable.com/j/KLAAAA1111/apply"),
        (f"{EVIL}/apply", None),  # dropped, never built
        ("http://apply.workable.com/j/KLAAAA1111/apply", None),
        ("https://apply.workable.com.evil.example/j/KLAAAA1111/apply", None),
    ],
)  # fmt: skip
def test_the_apply_link_follows_the_same_host_rule_or_is_dropped(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    apply: str,
    stored: str | None,
) -> None:
    serve(fake_site, {"jobs": [entry("KLAAAA1111", application_url=apply)]})
    [job] = fetch(cfg, make_client).jobs
    assert job.apply_url == stored
    assert job.url == "https://apply.workable.com/j/KLAAAA1111"


# ------------------------------------------------- account names in another letter case


@pytest.mark.parametrize("token", ["Kestrel-Labs", "KESTREL-LABS", "kestrel-labs"])
def test_an_account_name_in_another_letter_case_is_the_same_account(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any, token: str
) -> None:
    """Workable account names are not case sensitive (they began as host names): the token is
    lower-cased, the lower-case feed is read, and the jobs are stored under it."""
    serve(fake_site, account)
    result = fetch(cfg, make_client, SPEC.model_copy(update={"ats_token": token}))
    assert result.complete and [job.external_id for job in result.jobs] == IDS
    assert {job.source_key for job in result.jobs} == {TOKEN}
    assert fake_site.urls() == [WWW_ROBOTS, WWW, APPLY_ROBOTS, APPLY]


def test_probe_in_another_letter_case_gives_the_lower_case_token(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account, short=True)
    probe = WorkableSource(cfg).probe("Kestrel-Labs", make_client())
    assert (probe.token, probe.status, probe.job_count) == (TOKEN, "found", 4)
    assert probe.board_url == "https://apply.workable.com/kestrel-labs/"


def test_fetch_one_in_another_letter_case_reads_the_lower_case_account(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, account: Any
) -> None:
    serve(fake_site, account)
    job = WorkableSource(cfg).fetch_one("KESTREL-LABS", IDS[0], make_client())
    assert job is not None and job.source_key == TOKEN
