"""Tests for sources/teamtailor.py (FakeSite + PoliteClient, no network).

Made-up boards only: Kestrel Labs (kestrel.teamtailor.com), Lumen Ridge Analytics.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from lxml import etree

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources import teamtailor
from jobhunter.sources.base import CompanySpec, FetchError, FetchResult, SourceResult
from jobhunter.sources.teamtailor import INFO, TeamtailorSource
from jobhunter.sources.urls import split_url
from tests.sources.conftest import FakeSite, MakeClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
HOST = "kestrel.teamtailor.com"
ROBOTS = f"https://{HOST}/robots.txt"
SPEC = CompanySpec(slug="kestrel-labs", name="Kestrel Labs", ats="teamtailor", ats_token=HOST)
RSS_TYPE = "application/rss+xml; charset=utf-8"


def feed(offset: int = 0, size: int = 100, host: str = HOST) -> str:
    return f"https://{host}/jobs.rss?per_page={size}&offset={offset}"


def board() -> bytes:
    return (FIXTURES / "teamtailor_board.xml").read_bytes()


def item(
    job: int, title: str = "Data Analyst", slug: str = "data-analyst", host: str = HOST
) -> str:
    return (
        f"<item><title>{title}</title><description>&lt;p&gt;Work.&lt;/p&gt;</description>"
        f"<link>https://{host}/jobs/{job}-{slug}</link>"
        f"<guid>00000000-0000-4000-8000-{job:012d}</guid></item>"
    )


def rss(*items: str, title: str = "Kestrel Labs") -> bytes:
    body = "".join(items)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">'
        f"<channel><title>{title}</title>{body}</channel></rss>"
    ).encode()


def page(first: int, count: int) -> bytes:
    return rss(*(item(first + n) for n in range(count)))


def answer(body: bytes, status: int = 200, content_type: str = RSS_TYPE) -> httpx.Response:
    return httpx.Response(status, content=body, headers={"content-type": content_type})


def moved(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


def small_pages(cfg: SourcesConfig, size: int = 2, pages: int = 3) -> SourcesConfig:
    lists = cfg.lists.model_copy(update={"teamtailor_page_size": size, "max_list_pages": pages})
    return cfg.model_copy(update={"lists": lists})


def read(
    cfg: SourcesConfig, make_client: MakeClient, spec: CompanySpec = SPEC, **http: Any
) -> SourceResult:
    return TeamtailorSource(cfg).fetch(spec, make_client(**http))


def feed_calls(site: FakeSite) -> list[str]:
    return [url for url in site.urls() if not url.endswith("/robots.txt")]


# ------------------------------------------------------------------ the normal read


def test_normal_board(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), answer(board()))
    result = read(cfg, make_client)
    assert result.error_kind is None and result.complete and result.pages_fetched == 1
    assert [job.external_id for job in result.jobs] == ["4100001", "4100002", "4100003"]
    # internal and off-board links: invalid, their ids still seen (they could hide a stored job)
    assert result.seen_external_ids == {"4100001", "4100002", "4100003", "4100004", "4100005"}
    assert result.skipped_invalid == 2
    assert feed_calls(fake_site) == [feed()]


def test_first_job_fields(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), answer(board()))
    job = read(cfg, make_client).jobs[0]
    assert job.source_kind == "teamtailor" and job.source_key == HOST
    assert job.title == "Data & ML Engineer ’26 <Platform>"  # &amp; &#x2019; &lt; decoded
    assert job.company_name == "Kestrel Labs"
    assert job.location_raw == "Pune Office; Bengaluru, India"
    assert job.workplace_hint == "hybrid"
    assert job.url == "https://kestrel.teamtailor.com/jobs/4100001-data-ml-engineer"
    assert job.apply_url is None and job.employment_type is None
    assert job.description_text == "Build pipelines for Kestrel Labs.\n• Python\n• SQL"
    assert job.posted_at == datetime(2026, 12, 18, 9, 7, 1, tzinfo=UTC)
    assert job.departments == ["Data"]  # role is not a department; empty division left out


def test_other_fields(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), answer(board()))
    second, third = read(cfg, make_client).jobs[1:]
    assert second.workplace_hint == "remote" and second.posted_at is None
    assert second.departments == ["Analytics", "Insights"] and second.location_raw == ""
    assert third.workplace_hint == "unknown"  # "none" is not set, never a guessed onsite
    assert third.description_text == "" and third.departments == []


@pytest.mark.parametrize(
    ("status", "hint"),
    [("onsite", "onsite"), ("Hybrid", "hybrid"), ("temporary", "unknown"), ("", "unknown")],
)
def test_remote_status(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, status: str, hint: str
) -> None:
    body = item(4200001).replace("</item>", f"<remoteStatus>{status}</remoteStatus></item>")
    fake_site.add(feed(), answer(rss(body)))
    assert read(cfg, make_client).jobs[0].workplace_hint == hint


def test_a_naive_pub_date_gives_no_date(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    body = item(4200001).replace(
        "</item>", "<pubDate>Fri, 18 Dec 2026 10:07:01 -0000</pubDate></item>"
    )
    fake_site.add(feed(), answer(rss(body)))
    assert read(cfg, make_client).jobs[0].posted_at is None


def test_empty_channel_is_complete_with_no_jobs(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss()))
    result = read(cfg, make_client)
    assert result.complete and result.jobs == [] and result.error_kind is None


def test_description_is_cut(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    long_cfg = cfg.model_copy(
        update={"jobs": cfg.jobs.model_copy(update={"max_description_chars": 1000})}
    )
    body = item(4200001).replace("&lt;p&gt;Work.&lt;/p&gt;", "x" * 5000)
    fake_site.add(feed(), answer(rss(body)))
    assert len(read(long_cfg, make_client).jobs[0].description_text) == 1000


def test_a_long_title_is_cut(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001, title="T" * 400))))
    assert read(cfg, make_client).jobs[0].title == "T" * 300


def test_an_item_without_title_is_skipped_and_the_read_complete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001, title=""), item(4200002))))
    result = read(cfg, make_client)
    assert result.complete and [j.external_id for j in result.jobs] == ["4200002"]
    assert result.seen_external_ids == {"4200001", "4200002"} and result.skipped_invalid == 1


def test_the_spec_name_wins_over_the_feed_title(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001), title="Something Else")))
    assert read(cfg, make_client).jobs[0].company_name == "Kestrel Labs"


# ------------------------------------------------------------------ ids


def test_the_id_is_the_job_number_not_the_guid(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    # the guid is a UUID full of digits; the id is the number in the link
    body = item(4200001).replace(
        "00000000-0000-4000-8000-000004200001", "77777777-1111-4222-8333-944444444444"
    )
    fake_site.add(feed(), answer(rss(body)))
    assert read(cfg, make_client).jobs[0].external_id == "4200001"


def test_a_slug_change_keeps_the_id(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, fake_clock: Any
) -> None:
    fake_site.add(
        feed(),
        answer(rss(item(4200001, title="Data Analyst", slug="data-analyst"))),
        answer(rss(item(4200001, title="Senior Data Analyst", slug="senior-data-analyst"))),
    )
    first = read(cfg, make_client)
    fake_clock.advance(2 * 3600)  # past the page cache
    second = read(cfg, make_client)
    assert first.jobs[0].external_id == second.jobs[0].external_id == "4200001"
    assert second.jobs[0].title == "Senior Data Analyst"


def test_a_digits_only_guid_is_used_when_the_link_has_no_number(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    body = (
        "<item><title>Data Analyst</title><link>https://kestrel.teamtailor.com/jobs/open</link>"
        "<guid>4200009</guid></item>"
    )
    fake_site.add(feed(), answer(rss(body)))
    result = read(cfg, make_client)
    # the id is readable (seen), the link has no job number but is on the board: kept
    assert result.complete and [j.external_id for j in result.jobs] == ["4200009"]


def test_an_item_without_a_readable_id_makes_the_read_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    no_id = (
        "<item><title>Mystery Role</title><link>https://kestrel.teamtailor.com/jobs/open</link>"
        "<guid>5e1d0000-aaaa-4bbb-8ccc-dddddddddddd</guid></item>"
    )
    fake_site.add(feed(), answer(rss(item(4200001), no_id)))
    result = read(cfg, make_client)
    assert not result.complete and result.error_kind is None
    assert [j.external_id for j in result.jobs] == ["4200001"] and result.skipped_invalid == 1


def test_a_link_that_cannot_be_read_keeps_the_id_from_the_guid(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    broken = (
        "<item><title>Data Analyst</title><link>https://[kestrel/jobs/4200011-data</link>"
        "<guid>https://kestrel.teamtailor.com/jobs/4200011-data</guid></item>"
    )
    fake_site.add(feed(), answer(rss(item(4200001), broken)))
    result = read(cfg, make_client)
    # the id is readable, so the read stays complete; the job has no usable link: skipped
    assert result.complete and [j.external_id for j in result.jobs] == ["4200001"]
    assert result.seen_external_ids == {"4200001", "4200011"} and result.skipped_invalid == 1


def test_the_host_names_the_company_when_spec_and_feed_have_no_name(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001), title="")))
    spec = SPEC.model_copy(update={"name": ""})
    assert read(cfg, make_client, spec).jobs[0].company_name == "Kestrel"


def test_a_bad_port_is_never_on_the_feed() -> None:
    on_feed = teamtailor._on_feed(HOST)
    assert on_feed(feed())
    assert not on_feed(f"https://{HOST}:99999/jobs.rss")
    assert not on_feed(f"https://{HOST}:x/jobs.rss")


def test_a_repeated_id_in_one_read_makes_it_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001), item(4200001, title="Copy"))))
    result = read(cfg, make_client)
    assert not result.complete and [j.title for j in result.jobs] == ["Data Analyst"]


# ------------------------------------------------------------------ paging


def test_two_pages_store_the_jobs_and_are_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg)
    fake_site.add(feed(0, 2), answer(page(4300001, 2)))
    fake_site.add(feed(2, 2), answer(page(4300003, 1)))
    result = read(small, make_client)
    assert [j.external_id for j in result.jobs] == ["4300001", "4300002", "4300003"]
    assert not result.complete and result.error_kind is None and result.pages_fetched == 2


def test_a_full_page_then_an_empty_page_is_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(0), answer(page(4300001, 100)))
    fake_site.add(feed(100), answer(rss()))
    result = read(cfg, make_client)
    assert len(result.jobs) == 100 and not result.complete
    assert feed_calls(fake_site) == [feed(0), feed(100)]


def test_the_page_limit_reached_is_incomplete(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg, size=2, pages=3)
    for number in range(4):
        fake_site.add(feed(2 * number, 2), answer(page(4300001 + 2 * number, 2)))
    result = read(small, make_client)
    assert len(result.jobs) == 6 and not result.complete and result.error_kind is None
    assert feed_calls(fake_site) == [feed(0, 2), feed(2, 2), feed(4, 2)]


def test_a_failing_second_page_keeps_the_first_page(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg)
    fake_site.add(feed(0, 2), answer(page(4300001, 2)))
    fake_site.add(feed(2, 2), httpx.Response(503))
    result = read(small, make_client, max_retries=0)
    assert [j.external_id for j in result.jobs] == ["4300001", "4300002"]
    assert not result.complete and result.error_kind == "http_5xx"


def test_a_host_that_ignores_offset_stops_after_two_requests(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg, size=2, pages=20)
    for number in range(5):
        fake_site.add(feed(2 * number, 2), answer(page(4300001, 2)))
    result = read(small, make_client)
    assert feed_calls(fake_site) == [feed(0, 2), feed(2, 2)]
    assert len(result.jobs) == 2 and not result.complete and result.error_kind is None


# ------------------------------------------------------------------ errors and shape


def test_404_is_board_not_found(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), httpx.Response(404))
    result = read(cfg, make_client)
    assert result.error_kind == "board_not_found" and not result.complete and result.jobs == []


@pytest.mark.parametrize(
    "body",
    [
        b"<!doctype html><html><body><h1>Jobs</h1></body></html>",  # an HTML page
        b"<html><body><p>Jobs</p></body></html>",
        b'{"jobs": []}',
        b"<rss><channel><title>a</title>",  # truncated
        b"<rss><channel><title>a</title></channel><channel/></rss>",  # two channels
        b"<feed><channel/></feed>",  # not rss
        b"<rss><title>no channel</title></rss>",
        b"",
    ],
)
def test_a_body_that_is_not_one_rss_channel_is_schema(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, body: bytes
) -> None:
    fake_site.add(feed(), answer(body, content_type="text/html"))
    result = read(cfg, make_client)
    assert result.error_kind == "schema" and not result.complete and result.jobs == []


@pytest.mark.parametrize(
    "bad",
    [
        "a&nbsp;b",  # an HTML entity outside CDATA is undefined in XML
        "a&#xD800;b",  # a lone surrogate character reference
        "a&#55296;b",
        "a & b",
        "a <b> c",
    ],
)
def test_one_bad_item_refuses_the_whole_read(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, bad: str
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001), item(4200002, title=bad))))
    result = read(cfg, make_client)
    assert result.error_kind == "schema" and not result.complete and result.jobs == []


def test_nbsp_inside_cdata_is_read(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    body = item(4200001).replace(
        "&lt;p&gt;Work.&lt;/p&gt;", "<![CDATA[<p>Clean&nbsp;data &amp; models</p>]]>"
    )
    fake_site.add(feed(), answer(rss(body)))
    result = read(cfg, make_client)
    assert result.complete and result.jobs[0].description_text == "Clean data & models"


def test_a_feed_over_the_size_limit_is_too_large(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(page(4300001, 100) + b" " * (1024 * 1024)))
    result = read(cfg, make_client, max_response_mb=1, max_feed_mb=1)
    assert result.error_kind == "too_large" and not result.complete and result.jobs == []


def test_an_unexpected_exception_becomes_internal(
    cfg: SourcesConfig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def get(self, url: str, **_: Any) -> FetchResult:
            raise RuntimeError(url)

    with caplog.at_level(logging.DEBUG):
        result = TeamtailorSource(cfg).fetch(SPEC, Broken())
    assert result.error_kind == "internal" and not result.complete
    assert "http" not in caplog.text and HOST not in caplog.text
    assert "RuntimeError" in caplog.text


@pytest.mark.parametrize(
    ("token", "kind"),
    [
        (None, "board_not_found"),
        ("", "board_not_found"),
        ("kestrel", "bad_url"),  # a host has a dot
        ("kestrel teamtailor.com", "bad_url"),
        ("kestrel.teamtailor.com/jobs", "bad_url"),
        ("kestrel.teamtailor.com:8443", "bad_url"),
        ("user@kestrel.teamtailor.com", "bad_url"),
        ("https://kestrel.teamtailor.com", "bad_url"),
        ("teamtailor.com", "bad_url"),
        ("www.teamtailor.com", "bad_url"),
        ("app.teamtailor.com", "bad_url"),
        ("a.b.teamtailor.com", "bad_url"),
        ("93.184.216.34", "bad_url"),
        ("-kestrel.teamtailor.com", "bad_url"),
        ("k" * 64 + ".teamtailor.com", "bad_url"),
        (".".join(["abcdefghi"] * 20) + ".com", "bad_url"),  # over 200 characters
    ],
)
def test_a_bad_token_makes_no_request(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    token: str | None,
    kind: str,
) -> None:
    spec = SPEC.model_copy(update={"ats_token": token})
    result = read(cfg, make_client, spec)
    assert result.error_kind == kind and not result.complete
    assert fake_site.urls() == []


def test_a_token_in_capitals_is_read_lower_case(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(rss(item(4200001))))
    result = read(cfg, make_client, SPEC.model_copy(update={"ats_token": "Kestrel.TeamTailor.com"}))
    assert result.complete and result.jobs[0].source_key == HOST


# ------------------------------------------------------------------ custom domains and robots


def test_a_custom_domain_is_read_like_a_hosted_board(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    host = "jobs.kestrel.example"
    fake_site.add(feed(host=host), answer(rss(item(4200001, host=host))))
    result = read(cfg, make_client, SPEC.model_copy(update={"ats_token": host}))
    assert result.complete and result.jobs[0].source_key == host


def test_a_custom_domain_whose_robots_disallow_the_feed_is_never_asked(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    host = "jobs.kestrel.example"
    fake_site.add(f"https://{host}/robots.txt", text="User-agent: *\nDisallow: /jobs.rss\n")
    fake_site.add(feed(host=host), answer(rss(item(4200001, host=host))))
    result = read(cfg, make_client, SPEC.model_copy(update={"ats_token": host}))
    assert result.error_kind == "robots_disallowed" and not result.complete and result.jobs == []
    assert feed_calls(fake_site) == []


def test_internal_jobs_are_never_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /jobs/internal/\n")
    fake_site.add(feed(), answer(board()))
    read(cfg, make_client)
    assert fake_site.urls() == [ROBOTS, feed()]


# ------------------------------------------------------------------ redirects and final URL


@pytest.mark.parametrize(
    "target",
    [
        "https://career.teamtailor.com/jobs.rss?per_page=100&offset=0",  # another company
        "https://other.teamtailor.com/jobs.rss",
        "https://jobs.kestrel.example/jobs.rss",  # moved to a custom domain
        "https://kestrel.teamtailor.com/jobs",  # the HTML board page
        "http://kestrel.teamtailor.com/jobs.rss",  # no https
        "https://kestrel.teamtailor.com:8443/jobs.rss",
        "https://www.teamtailor.com/",
    ],
)
def test_a_redirect_off_the_feed_is_never_requested(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, target: str
) -> None:
    fake_site.add(feed(), moved(target))
    fake_site.add(target, answer(page(4300001, 3)))
    result = read(cfg, make_client)
    assert result.error_kind == "board_not_found" and not result.complete and result.jobs == []
    assert fake_site.urls() == [ROBOTS, feed()]  # no request and no robots.txt for the hop


def test_a_redirect_off_the_feed_is_never_requested_by_the_probe(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    target = "https://career.teamtailor.com/jobs.rss"
    fake_site.add(feed(), moved(target))
    fake_site.add(target, answer(page(4300001, 3)))
    probe = TeamtailorSource(cfg).probe(HOST, make_client())
    assert probe.status == "unsure" and probe.error_kind == "board_not_found"
    assert probe.job_count is None and fake_site.urls() == [ROBOTS, feed()]


def test_a_redirect_on_the_same_feed_is_followed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    target = f"https://{HOST}/jobs.rss?offset=0&per_page=100"
    fake_site.add(feed(), moved(target))
    fake_site.add(target, answer(rss(item(4200001))))
    result = read(cfg, make_client)
    assert result.complete and [j.external_id for j in result.jobs] == ["4200001"]


@pytest.mark.parametrize(
    "query",
    [
        "?per_page=1&offset=0",  # one item per page: would look like a whole list
        "?per_page=100&offset=100",  # another page
        "?per_page=100",  # no offset
        "",  # no paging at all
        "?per_page=100&offset=0&offset=100",  # a paging key twice
        "?per_page=100&offset=0&tag=data",  # a filter: part of the list only
    ],
)
def test_a_same_host_redirect_to_other_paging_is_refused(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, query: str
) -> None:
    """The final address must keep the paging the adapter asked for: a same-host redirect to
    ?per_page=1 (or any other paging or filter) is refused like another address. Nothing is
    stored and the read is not complete, so no old source can count a miss."""
    target = f"https://{HOST}/jobs.rss{query}"
    fake_site.add(feed(), moved(target))
    fake_site.add(target, answer(rss(item(4200001))))
    result = read(cfg, make_client)
    assert result.error_kind == "board_not_found" and not result.complete and result.jobs == []
    assert result.seen_external_ids == set()
    probe = TeamtailorSource(cfg).probe(HOST, make_client())
    assert (probe.status, probe.job_count) == ("unsure", None)


def test_a_redirect_onto_a_not_read_system_names_it(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    target = "https://kestrel.wd3.myworkdayjobs.com/en-US/careers"
    fake_site.add(feed(), moved(target))
    result = read(cfg, make_client)
    assert result.error_kind == "not_read_system" and not result.complete
    assert result.detected is not None and result.detected.system == "workday"
    assert fake_site.urls() == [ROBOTS, feed()]


class EndsElsewhere:
    """A getter that ignores stay and ends on another host: only the final-URL check is left."""

    def __init__(self, final: str, body: bytes) -> None:
        self.final, self.body = final, body

    def get(self, url: str, **_: Any) -> FetchResult:
        return FetchResult(url=self.final, status=200, content_type=RSS_TYPE, body=self.body)


@pytest.mark.parametrize(
    "final",
    [
        "https://career.teamtailor.com/jobs.rss?per_page=100&offset=0",
        "https://kestrel.teamtailor.com/jobs",
        "https://kestrel.teamtailor.com.evil.example/jobs.rss",
        "https://kestrel.teamtailor.com/jobs.rss?per_page=1&offset=0",  # other paging
    ],
)
def test_a_read_that_ends_on_another_board_stores_nothing(cfg: SourcesConfig, final: str) -> None:
    getter = EndsElsewhere(final, page(4300001, 3))
    result = TeamtailorSource(cfg).fetch(SPEC, getter)
    assert result.error_kind == "board_not_found" and not result.complete and result.jobs == []
    assert result.seen_external_ids == set()
    assert TeamtailorSource(cfg).probe(HOST, getter).status == "unsure"


# ------------------------------------------------------------------ XML safety


SECRET = "kestrel-secret-4c1f"

UNSAFE_BODIES = {
    "doctype": b'<?xml version="1.0"?><!DOCTYPE rss><rss><channel/></rss>',
    "doctype after 2 KB": b'<?xml version="1.0"?>'
    + b"<!-- pad -->" * 200
    + b"<!doctype rss><rss/>",
    "xxe": (
        b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/hostname">]>'
        b"<rss><channel><item><title>&x;</title></item></channel></rss>"
    ),
    "billion laughs": (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
        b'<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
        b"<rss><channel><title>&lol3;</title></channel></rss>"
    ),
    "entity alone": b"<rss><!ENTITY x 'y'><channel/></rss>",
    "utf-16": '<?xml version="1.0" encoding="UTF-16"?><rss><channel/></rss>'.encode("utf-16"),
    "utf-7 declared": b'<?xml version="1.0" encoding="UTF-7"?>+ADw-!DOCTYPE rss+AD4-<rss/>',
    "nul byte": b"<rss>\x00<channel/></rss>",
}


@pytest.mark.parametrize("name", list(UNSAFE_BODIES))
def test_an_unsafe_body_is_refused_before_parsing(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    calls: list[bytes] = []
    real = teamtailor._root
    monkeypatch.setattr(teamtailor, "_root", lambda body: calls.append(body) or real(body))
    fake_site.add(feed(), answer(UNSAFE_BODIES[name]))
    result = read(cfg, make_client)
    assert result.error_kind == "schema" and not result.complete and result.jobs == []
    assert calls == []  # the parser never saw the body


def test_a_safe_body_is_parsed(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Positive control for the spy above: a normal body does reach the parser."""
    calls: list[bytes] = []
    real = teamtailor._root
    monkeypatch.setattr(teamtailor, "_root", lambda body: calls.append(body) or real(body))
    fake_site.add(feed(), answer(rss(item(4200001))))
    assert read(cfg, make_client).complete and len(calls) == 1


class Recorder(etree.Resolver):  # type: ignore[misc]
    """Records every file or URL the parser tries to load."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    def resolve(self, system_url: str, public_id: str, context: Any) -> Any:
        self.asked.append(system_url)
        return None


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    record = Recorder()
    real = teamtailor._parser

    def watched() -> Any:
        parser = real()
        parser.resolvers.add(record)
        return parser

    monkeypatch.setattr(teamtailor, "_parser", watched)
    return record


def test_the_parser_never_resolves_an_external_entity(tmp_path: Path, recorder: Recorder) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text(SECRET, encoding="utf-8")
    body = (
        f'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
        "<rss><channel><title>&x;</title></channel></rss>"
    ).encode()
    root = teamtailor._root(body)  # the parser layer alone, past the raw-bytes check
    assert SECRET not in etree.tostring(root).decode()
    assert recorder.asked == []


def test_the_parser_never_loads_an_external_dtd(tmp_path: Path, recorder: Recorder) -> None:
    dtd = tmp_path / "rss.dtd"
    dtd.write_text(f'<!ENTITY x "{SECRET}">', encoding="utf-8")
    body = (
        f'<?xml version="1.0"?><!DOCTYPE rss SYSTEM "{dtd.as_uri()}"><rss><channel/></rss>'
    ).encode()
    teamtailor._root(body)
    assert recorder.asked == []


def test_the_parser_never_expands_billion_laughs() -> None:
    root = teamtailor._root(UNSAFE_BODIES["billion laughs"])
    assert len(etree.tostring(root)) < 1000


def test_a_parsed_doctype_is_refused_as_a_second_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(teamtailor, "_refuse_unsafe", lambda body: None)
    with pytest.raises(FetchError) as caught:
        teamtailor._channel(UNSAFE_BODIES["doctype"])
    assert caught.value.kind == "schema"


# ------------------------------------------------------------------ fetch_one


def test_fetch_one(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), answer(board()))
    job = TeamtailorSource(cfg).fetch_one(HOST, "4100002", make_client())
    assert job is not None and job.title == "Analytics Lead"
    assert job.company_name == "Kestrel Labs"  # the feed title when no name is given


def test_fetch_one_reads_the_next_page(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg)
    fake_site.add(feed(0, 2), answer(page(4300001, 2)))
    fake_site.add(feed(2, 2), answer(page(4300003, 1)))
    job = TeamtailorSource(small).fetch_one(HOST, "4300003", make_client(), company_name="K L")
    assert job is not None and job.company_name == "K L"


@pytest.mark.parametrize("job_id", ["4100009", "4100004", "4100005", "abc", ""])
def test_fetch_one_not_listed_internal_or_bad_id(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, job_id: str
) -> None:
    fake_site.add(feed(), answer(board()))
    assert TeamtailorSource(cfg).fetch_one(HOST, job_id, make_client()) is None


def test_fetch_one_stops_at_the_page_limit(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    small = small_pages(cfg, size=2, pages=2)
    for number in range(3):
        fake_site.add(feed(2 * number, 2), answer(page(4300001 + 2 * number, 2)))
    assert TeamtailorSource(small).fetch_one(HOST, "4300005", make_client()) is None
    assert feed_calls(fake_site) == [feed(0, 2), feed(2, 2)]  # page 3 is never asked


def test_fetch_one_errors(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), httpx.Response(404))
    assert TeamtailorSource(cfg).fetch_one(HOST, "4100001", make_client()) is None
    with pytest.raises(FetchError) as caught:
        TeamtailorSource(cfg).fetch_one("bad token", "4100001", make_client())
    assert caught.value.kind == "bad_url"


def test_fetch_one_raises_on_a_bad_feed(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(UNSAFE_BODIES["xxe"]))
    with pytest.raises(FetchError) as caught:
        TeamtailorSource(cfg).fetch_one(HOST, "4100001", make_client())
    assert caught.value.kind == "schema"


# ------------------------------------------------------------------ probe


def test_probe_found(cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient) -> None:
    fake_site.add(feed(), answer(board()))
    probe = TeamtailorSource(cfg).probe(HOST, make_client())
    assert probe.status == "found" and probe.job_count == 5 and not probe.more
    assert probe.board_name == "Kestrel Labs"
    assert probe.sample_titles == [
        "Data & ML Engineer ’26 <Platform>",
        "Analytics Lead",
        "Support Analyst",
    ]
    assert probe.board_url == "https://kestrel.teamtailor.com/jobs"
    assert feed_calls(fake_site) == [feed()]  # the first page only


def test_probe_full_first_page_is_more(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(feed(), answer(page(4300001, 100)))
    probe = TeamtailorSource(cfg).probe(HOST, make_client())
    assert probe.status == "found" and probe.job_count == 100 and probe.more
    assert feed_calls(fake_site) == [feed()]


@pytest.mark.parametrize(
    ("response", "status", "kind"),
    [
        (httpx.Response(200, content=rss()), "empty", None),
        (httpx.Response(404), "not_found", "board_not_found"),
        (httpx.Response(403), "unsure", "login_required"),
        (httpx.Response(200, content=b"<html/>"), "unsure", "schema"),
    ],
)
def test_probe_statuses(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    response: httpx.Response,
    status: str,
    kind: str | None,
) -> None:
    fake_site.add(feed(), response)
    probe = TeamtailorSource(cfg).probe(HOST, make_client(max_retries=0))
    assert probe.status == status and probe.error_kind == kind


def test_probe_robots_disallowed_is_unsure(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    fake_site.add(ROBOTS, text="User-agent: *\nDisallow: /\n")
    probe = TeamtailorSource(cfg).probe(HOST, make_client())
    assert probe.status == "unsure" and probe.error_kind == "robots_disallowed"
    assert feed_calls(fake_site) == []


def test_probe_unexpected_exception_is_unsure(
    cfg: SourcesConfig, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def get(self, url: str, **_: Any) -> FetchResult:
            raise RuntimeError(url)

    with caplog.at_level(logging.DEBUG):
        probe = TeamtailorSource(cfg).probe(HOST, Broken())
    assert (probe.status, probe.error_kind, probe.token) == ("unsure", "internal", HOST)
    assert "RuntimeError" in caplog.text and HOST not in caplog.text


def test_probe_bad_token_makes_no_request(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    probe = TeamtailorSource(cfg).probe("www.teamtailor.com", make_client())
    assert probe.status == "unsure" and probe.error_kind == "bad_url" and fake_site.urls() == []


# ------------------------------------------------------------------ registry info


@pytest.mark.parametrize(
    ("url", "token"),
    [
        ("https://kestrel.teamtailor.com/jobs", HOST),
        ("https://Kestrel.Teamtailor.com/", HOST),
        ("https://kestrel.teamtailor.com/jobs/4100001-data-analyst", HOST),
        ("https://www.teamtailor.com/en/", None),
        ("https://app.teamtailor.com/companies", None),
        ("https://teamtailor.com/", None),
        ("https://a.b.teamtailor.com/jobs", None),
        ("https://jobs.kestrel.example/jobs", None),  # custom domains are not detected
    ],
)
def test_board_from_url(url: str, token: str | None) -> None:
    parts = split_url(url)
    assert parts is not None
    board_found = INFO.board_from_url(parts)
    assert (board_found.token if board_found else None) == token
    if board_found:
        assert board_found.system == "teamtailor"


@pytest.mark.parametrize(
    ("url", "wanted"),
    [
        ("https://kestrel.teamtailor.com/jobs/4100001-data-analyst", (HOST, "4100001", "global")),
        ("https://kestrel.teamtailor.com/jobs/4100001", (HOST, "4100001", "global")),
        ("https://kestrel.teamtailor.com/en/jobs/4100001-x", (HOST, "4100001", "global")),
        ("https://kestrel.teamtailor.com/jobs/internal/4100001-x", None),
        ("https://kestrel.teamtailor.com/jobs/data-analyst", None),
        ("https://kestrel.teamtailor.com/jobs", None),
        ("https://www.teamtailor.com/jobs/4100001-x", None),
    ],
)
def test_job_from_url(url: str, wanted: tuple[str, str, str] | None) -> None:
    parts = split_url(url)
    assert parts is not None
    assert INFO.job_from_url(parts) == wanted


def test_feed_url_board_page_and_candidates() -> None:
    assert INFO.kind == "teamtailor" and INFO.label == "Teamtailor"
    assert INFO.is_feed_url(HOST, "/jobs.rss")
    assert not INFO.is_feed_url(HOST, "/jobs")
    assert not INFO.is_feed_url("jobs.kestrel.example", "/jobs.rss")  # only through stay
    assert not INFO.is_feed_url("teamtailor.com.evil.example", "/jobs.rss")
    assert INFO.board_page_url(HOST, "global") == "https://kestrel.teamtailor.com/jobs"
    assert INFO.candidates("kestrel-labs") == [
        "kestrel-labs.teamtailor.com",
        "kestrellabs.teamtailor.com",
    ]
    assert INFO.candidates("kestrel") == [HOST]


def test_make_builds_the_adapter(cfg: SourcesConfig) -> None:
    assert isinstance(INFO.make(cfg, lambda title: True), TeamtailorSource)


# ------------------------------------------------------------------ privacy of logs


def test_logs_hold_no_titles_and_no_links(
    cfg: SourcesConfig,
    fake_site: FakeSite,
    make_client: MakeClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_site.add(feed(), answer(board()))
    fake_site.add(feed(host="lumenridge.teamtailor.com"), moved("https://career.teamtailor.com/x"))
    with caplog.at_level(logging.DEBUG):
        read(cfg, make_client)
        read(cfg, make_client, SPEC.model_copy(update={"ats_token": "lumenridge.teamtailor.com"}))
        TeamtailorSource(cfg).probe(HOST, make_client())
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("jobhunter"))
    assert "lumenridge.teamtailor.com" in ours  # the host only is logged
    for text in ("Data & ML", "Analytics Lead", "pipelines", "http://", "https://", "jobs.rss"):
        assert text not in ours


# ------------------------------------------------- board hosts in another letter case


@pytest.mark.parametrize("token", ["Kestrel.Teamtailor.com", "KESTREL.TEAMTAILOR.COM", HOST])
def test_a_board_host_in_another_letter_case_is_the_same_board(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, token: str
) -> None:
    fake_site.add(feed(), answer(board()))
    probe = TeamtailorSource(cfg).probe(token, make_client())
    assert (probe.token, probe.status, probe.job_count) == (HOST, "found", 5)
    assert feed_calls(fake_site) == [feed()]


def test_candidates_are_in_the_token_rules_lower_case() -> None:
    assert INFO.candidates("Kestrel-Labs") == [
        "kestrel-labs.teamtailor.com",
        "kestrellabs.teamtailor.com",
    ]
