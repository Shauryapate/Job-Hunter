"""sources/base.py: text cleaned once at the door (ADR-012 point 8), the RawJob link check
(QC phase 1, B3, N3), then the other shared types.

Every RawJob text field is cleaned (clean_text) before any other rule: lone surrogates and control
characters go. A link that urlsplit still cannot read after that must never become a RawJob, so it
is never stored. One bad entry or posting never costs the board or the page. No network: feeds
come from a fake getter, and the real clock never sleeps. Every company and posting here is made up.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources import base as base_module
from jobhunter.sources.ashby import AshbySource
from jobhunter.sources.base import (
    ERROR_KINDS,
    MANUAL_CHECK_KINDS,
    CompanySpec,
    DetectedBoard,
    FetchError,
    FetchResult,
    NotReadSystemError,
    RawJob,
    SourceResult,
    SystemClock,
    clean_text,
    is_http_url,
    one_line,
)
from jobhunter.sources.careers_page import CareersPageSource
from jobhunter.sources.greenhouse import GreenhouseSource
from jobhunter.sources.lever import LeverSource

# Links that pass a "starts with http(s)://host" test but that urlsplit cannot read, or reads
# into something else than the text (control characters are dropped silently).
BRACKET_LINKS = [
    "http://[::1",  # unclosed IPv6 bracket
    "https://jobs.example.com]/x",  # stray closing bracket
    "https://[not-an-ip]/x",  # brackets around something that is not an IPv6 address
]
PORT_AND_HOST_LINKS = [
    "https://jobs.example.com:99999/x",  # port out of range
    "https://jobs.example.com:abc/x",  # port that is not a number
    "https://:443/x",  # no host
]
# is_http_url refuses these; RawJob first cleans them (clean_text) into the link on the right.
CONTROL_CHAR_LINKS = {
    "https://jobs.exa\x00mple.com/x": "https://jobs.example.com/x",  # in the host
    "https://jobs.example.com/a\nb": "https://jobs.example.com/ab",  # dropped by urlsplit too
    "https://jobs.example.com/a\x7fb": "https://jobs.example.com/ab",  # DEL
}
# A lone surrogate (an emoji cut in half, JSON "\\ud800") anywhere in a link (QC N3, B3).
SURROGATE_LINKS = {
    "https://jobs.example.com/jobs/\ud800": "https://jobs.example.com/jobs/",  # path
    "https://jobs.example.com/jobs?x=\ud800": "https://jobs.example.com/jobs?x=",  # query
    "https://jobs.example.com/jobs?x=\udc80&y=1": "https://jobs.example.com/jobs?x=&y=1",
    "https://jobs.exa\ud83dmple.com/jobs/1": "https://jobs.example.com/jobs/1",  # host
    "https://jobs.example.com/jobs/1#\udfff": "https://jobs.example.com/jobs/1#",  # fragment
}
CLEANED_LINKS = CONTROL_CHAR_LINKS | SURROGATE_LINKS
ODD_HOST_LINKS = [
    "https://jobs.example.com\uff03/x",  # host that changes under NFKC normalisation
    "https://exa mple.com/x",  # white space in the host
]
# Links that stay unreadable after cleaning: is_http_url and RawJob refuse them.
BAD_LINKS = [*BRACKET_LINKS, *PORT_AND_HOST_LINKS, *ODD_HOST_LINKS]
GOOD_LINKS = [
    "https://jobs.example.com/x",
    "HTTP://Jobs.Example.com:8080/x?a=1#top",
    "https://[2001:db8::1]/x",
    "https://jobs.example.com:/x",  # an empty port is allowed by RFC 3986
    "https://jobs.example.com/a b",  # a space in the path is read as it is
]
FEED_BAD_LINKS = [*BRACKET_LINKS, *PORT_AND_HOST_LINKS]  # what a JSON feed carries as it is
# A JSON-LD url that urljoin cannot read (a bad bracket) is kept as written (jsonld.py).
JSON_LD_BAD_LINKS = [*BRACKET_LINKS, *PORT_AND_HOST_LINKS]


def raw_job(**fields: Any) -> RawJob:
    data: dict[str, Any] = {
        "source_kind": "manual",
        "source_key": "manual",
        "external_id": "x1",
        "title": "Data Analyst",
        "company_name": "Acme Analytics",
        "url": "https://jobs.example.com/x1",
    }
    data.update(fields)
    return RawJob(**data)


@pytest.mark.parametrize("url", [*BAD_LINKS, *CONTROL_CHAR_LINKS])
def test_is_http_url_refuses_links_urlsplit_cannot_read(url: str) -> None:
    assert is_http_url(url) is False


@pytest.mark.parametrize("url", [*GOOD_LINKS, "ftp://jobs.example.com/x", "jobs.example.com/x"])
def test_is_http_url_matches_the_scheme_rule(url: str) -> None:
    assert is_http_url(url) is url.lower().startswith(("http://", "https://"))


@pytest.mark.parametrize("url", BAD_LINKS)
def test_a_raw_job_refuses_a_link_urlsplit_cannot_read(url: str) -> None:
    with pytest.raises(ValueError, match="absolute http or https URL"):
        raw_job(url=url)


@pytest.mark.parametrize("url", BAD_LINKS)
def test_a_raw_job_refuses_an_apply_link_urlsplit_cannot_read(url: str) -> None:
    with pytest.raises(ValueError, match="absolute http or https URL"):
        raw_job(apply_url=url)


@pytest.mark.parametrize("url", GOOD_LINKS)
def test_a_raw_job_keeps_a_good_link_as_it_is(url: str) -> None:
    job = raw_job(url=url, apply_url=url)
    assert job.url == url and job.apply_url == url


@pytest.mark.parametrize(("url", "cleaned"), CLEANED_LINKS.items())
def test_a_raw_job_cleans_a_link_before_it_checks_it(url: str, cleaned: str) -> None:
    """ADR-012 point 8: cleaned at the door, then checked. Before, a lone surrogate failed with
    pydantic's string_unicode and a control character was refused."""
    job = raw_job(url=url, apply_url=url)
    assert job.url == cleaned and job.apply_url == cleaned
    assert is_http_url(job.url)
    job.model_dump_json()  # stored and sent as UTF-8: it must encode


@pytest.mark.parametrize(
    "url", ["\ud800", "https://\ud800/x", "https://jobs.example.com:99\x00999/x"]
)
def test_a_link_that_cleaning_cannot_repair_is_still_refused(url: str) -> None:
    with pytest.raises(ValueError, match="absolute http or https URL"):
        raw_job(url=url)
    with pytest.raises(ValueError, match="absolute http or https URL"):
        raw_job(apply_url=url)


# ---------------------------------------------------------------- clean_text (ADR-012 point 8)


@pytest.mark.parametrize(
    ("text", "keep", "cleaned"),
    [
        ("Data Engineer \ud83d", "", "Data Engineer "),  # an emoji cut in half
        ("R-\udc80104", "", "R-104"),
        ("Data\x00 Analyst\x7f\x9f", "", "Data Analyst"),
        ("Pune\r\nIndia\tKA", "", "PuneIndiaKA"),
        ("line one\r\nline two\tend\x0b", "\n\t", "line one\nline two\tend"),
        ("Montre\u0301al", "", "Montr\u00e9al"),  # NFC
        ("\ud800\udc00", "", ""),  # two surrogates in a str are never one character
        ("", "", ""),
    ],
)
def test_clean_text_removes_lone_surrogates_and_control_characters(
    text: str, keep: str, cleaned: str
) -> None:
    assert clean_text(text, keep=keep) == cleaned
    assert clean_text(cleaned, keep=keep) == cleaned  # once is enough
    cleaned.encode("utf-8")


@pytest.mark.parametrize(
    "text",
    [
        "Senior Data Scientist (NLP) - Bengaluru",
        "Ingénieur Données – Montréal, QC",
        "डेटा विश्लेषक",
        "Data Engineer 🚀",
        "ＡＩ Research Scientist",  # full width stays: only NFKC ids fold it
        "Sr. ML Engineer, Ads\u00a0Ranking",
    ],
)
def test_clean_text_keeps_real_text_as_it_is(text: str) -> None:
    assert clean_text(text) == text


def test_every_code_point_cleans_to_text_that_encodes() -> None:
    every = "".join(chr(code) for code in range(0x110000))
    cleaned = clean_text(every, keep="\n\t")
    cleaned.encode("utf-8")
    assert "\n" in cleaned and "\t" in cleaned and "\r" not in cleaned
    assert not any(0xD800 <= ord(char) <= 0xDFFF for char in cleaned)


def test_one_line_turns_control_white_space_into_one_space() -> None:
    assert one_line("  Data\nScience\x85Lead\x1f(Remote)\x00 ") == "Data Science Lead (Remote)"
    assert one_line("\ud800 \x00 ") == ""


# ---------------------------------------------------------------- the check as feeds see it


class JsonGetter:
    """Every URL answers with the same body."""

    def __init__(self, body: str, content_type: str = "application/json") -> None:
        self.body = body.encode()
        self.content_type = content_type

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        return FetchResult(url=url, status=200, content_type=self.content_type, body=self.body)


class GreenhouseGetter:
    """A Greenhouse board: the list answers every entry, a job link answers its own entry."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries

    def get(self, url: str, *, accept: str = "*/*") -> FetchResult:
        path = urlsplit(url).path
        last = path.rstrip("/").rsplit("/", 1)[-1]
        found = [entry for entry in self.entries if str(entry.get("id")) == last]
        body: Any = {"jobs": self.entries} if path.endswith("/jobs") else found[0]
        return FetchResult(
            url=url, status=200, content_type="application/json", body=json.dumps(body).encode()
        )


GH_SPEC = CompanySpec(slug="acme", name="Acme Analytics", ats="greenhouse", ats_token="acme")


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


@pytest.mark.parametrize("url", FEED_BAD_LINKS)
def test_a_feed_entry_with_a_bad_link_is_counted_and_skipped(cfg: SourcesConfig, url: str) -> None:
    entries = [
        {"id": 1, "title": "Data Analyst", "absolute_url": url},
        {"id": 2, "title": "Data Engineer", "absolute_url": "https://boards.example.com/acme/2"},
    ]
    result = GreenhouseSource(cfg).fetch(GH_SPEC, GreenhouseGetter(entries))
    assert result.error_kind is None and result.complete
    assert [job.external_id for job in result.jobs] == ["2"]
    assert result.skipped_invalid == 1
    assert "1" in result.seen_external_ids  # still seen: a bad entry does not close the job


@pytest.mark.parametrize("url", JSON_LD_BAD_LINKS)
def test_a_json_ld_posting_with_a_bad_link_is_counted_and_skipped(
    cfg: SourcesConfig, url: str
) -> None:
    posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Data Analyst"}
    page = (
        '<html><head><script type="application/ld+json">'
        f"{json.dumps(posting | {'url': url})}</script></head><body></body></html>"
    )
    careers = "https://www.zenith.example/careers/"
    spec = CompanySpec(slug="zenith", name="Zenith Retail", careers_url=careers)
    source = CareersPageSource(cfg, {}, lambda text: True)
    result = source.fetch(spec, JsonGetter(page, content_type="text/html"))
    assert result.jobs == []
    assert result.skipped_invalid == 1


# ------------------------------------- every text field, in every source (ADR-012 point 8, N3)

# A lone surrogate and a control character, as a JSON feed or JSON-LD carries them.
BAD_BITS = ["\ud83d", "\x00", "\udfff\x1b"]


@pytest.mark.parametrize("bit", BAD_BITS)
def test_every_raw_job_text_field_is_cleaned(bit: str) -> None:
    job = raw_job(
        source_key=f"acme{bit}",
        external_id=f"R-{bit}104",
        title=f"Data {bit}Engineer",
        company_name=f"Acme{bit} Analytics",
        location_raw=f"Pune{bit}, India",
        url=f"https://jobs.example.com/r-104?ref={bit}",
        apply_url=f"https://jobs.example.com/r-104/apply{bit}",
        description_text=f"Build{bit} pipelines.\r\nUse SQL.\tDaily.",
        departments=[f"Data{bit} Platform"],
        employment_type=f"Full{bit} time",
    )
    assert job.model_dump(exclude={"source_kind", "workplace_hint", "posted_at"}) == {
        "source_key": "acme",
        "external_id": "R-104",
        "title": "Data Engineer",
        "company_name": "Acme Analytics",
        "location_raw": "Pune, India",
        "url": "https://jobs.example.com/r-104?ref=",
        "apply_url": "https://jobs.example.com/r-104/apply",
        "description_text": "Build pipelines.\nUse SQL.\tDaily.",
        "departments": ["Data Platform"],
        "employment_type": "Full time",
    }
    job.model_dump_json()


def test_every_line_break_in_a_description_becomes_a_new_line() -> None:
    text = "Build pipelines.\rUse SQL.\x0cOwn dbt.\x85Ship daily.\u2028Python\x00 3.\n\n"
    job = raw_job(description_text=text)
    assert job.description_text == "Build pipelines.\nUse SQL.\nOwn dbt.\nShip daily.\nPython 3.\n"


@pytest.mark.parametrize("field", ["title", "company_name", "external_id", "source_key"])
def test_a_required_field_that_cleans_to_nothing_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        raw_job(**{field: "\ud800\x00"})


def test_values_that_are_not_text_still_go_to_the_type_check() -> None:
    with pytest.raises(ValidationError):
        raw_job(departments="Data")
    with pytest.raises(ValidationError):
        raw_job(departments=[7])
    with pytest.raises(ValidationError):
        raw_job(description_text=7)
    assert raw_job(apply_url=None).apply_url is None


GH_GOOD = {"id": 1, "title": "Data Analyst", "absolute_url": "https://boards.example.com/acme/1"}
GH_ENTRY = {
    "id": 2,
    "title": "Data Engineer",
    "absolute_url": "https://boards.example.com/acme/2",
    "location": {"name": "Pune, India"},
    "content": "&lt;p&gt;Build pipelines.&lt;/p&gt;",
    "departments": [{"name": "Data"}],
}
GH_FIELDS = [("title",), ("absolute_url",), ("location", "name"), ("content",)]
GH_FIELDS += [("departments", 0, "name")]


def with_bit(entry: dict[str, Any], path: tuple[str | int, ...], bit: str) -> dict[str, Any]:
    """A deep copy of entry with bit put inside the text value at path: after its first space,
    else at its end."""
    copy: dict[str, Any] = json.loads(json.dumps(entry))
    node: Any = copy
    for key in path[:-1]:
        node = node[key]
    value = node[path[-1]]
    node[path[-1]] = value.replace(" ", f" {bit}", 1) if " " in value else f"{value}{bit}"
    return copy


def assert_kept_and_clean(result: SourceResult, good: str, bad: str) -> None:
    """The board was read whole; the bad entry was cleaned (or, if nothing was left, skipped)."""
    assert result.error_kind is None and result.complete
    ids = [job.external_id for job in result.jobs]
    assert ids[0] == good
    assert ids[1:] == [bad] or (ids[1:] == [] and result.skipped_invalid == 1)
    for job in result.jobs:
        job.model_dump_json()  # every text encodes as UTF-8


@pytest.mark.parametrize("bit", BAD_BITS)
@pytest.mark.parametrize("path", GH_FIELDS)
def test_a_greenhouse_entry_with_a_bad_character_costs_nothing_else(
    cfg: SourcesConfig, path: tuple[str | int, ...], bit: str
) -> None:
    entries = [GH_GOOD, with_bit(GH_ENTRY, path, bit)]
    result = GreenhouseSource(cfg).fetch(GH_SPEC, GreenhouseGetter(entries))
    assert_kept_and_clean(result, "1", "2")
    assert result.jobs[1].description_text == "Build pipelines."


LEVER_GOOD = {"id": "a1", "text": "Data Analyst", "hostedUrl": "https://jobs.example.com/n/a1"}
LEVER_ENTRY = {
    "id": "b2c3d4",
    "text": "Data Engineer",
    "hostedUrl": "https://jobs.example.com/n/b2c3d4",
    "applyUrl": "https://jobs.example.com/n/b2c3d4/apply",
    "categories": {"location": "Pune", "commitment": "Full-time", "team": "Platform"},
    "descriptionPlain": "Build pipelines.",
    "lists": [{"text": "What you do", "content": "<li>Own the warehouse</li>"}],
}
LEVER_FIELDS = [("id",), ("text",), ("hostedUrl",), ("applyUrl",), ("descriptionPlain",)]
LEVER_FIELDS += [("categories", "location"), ("categories", "commitment"), ("lists", 0, "content")]


@pytest.mark.parametrize("bit", BAD_BITS)
@pytest.mark.parametrize("path", LEVER_FIELDS)
def test_a_lever_entry_with_a_bad_character_costs_nothing_else(
    cfg: SourcesConfig, path: tuple[str | int, ...], bit: str
) -> None:
    entries = [LEVER_GOOD, with_bit(LEVER_ENTRY, path, bit)]
    spec = CompanySpec(slug="nimbus", name="Nimbus Data", ats="lever", ats_token="nimbus")
    result = LeverSource(cfg).fetch(spec, JsonGetter(json.dumps(entries)))
    assert_kept_and_clean(result, "a1", "b2c3d4")
    assert result.jobs[1].apply_url == "https://jobs.example.com/n/b2c3d4/apply"


ASHBY_GOOD = {"id": "g1", "title": "Data Analyst", "jobUrl": "https://jobs.example.com/q/g1"}
ASHBY_ENTRY = {
    "id": "b2c3d4",
    "title": "Data Engineer",
    "jobUrl": "https://jobs.example.com/q/b2c3d4",
    "applyUrl": "https://jobs.example.com/q/b2c3d4/apply",
    "location": "Pune",
    "secondaryLocations": [{"location": "Delhi"}],
    "department": "Data",
    "employmentType": "FullTime",
    "descriptionHtml": "<p>Build pipelines.</p>",
}
ASHBY_FIELDS = [("id",), ("title",), ("jobUrl",), ("applyUrl",), ("location",)]
ASHBY_FIELDS += [("secondaryLocations", 0, "location"), ("department",), ("descriptionHtml",)]


@pytest.mark.parametrize("bit", BAD_BITS)
@pytest.mark.parametrize("path", ASHBY_FIELDS)
def test_an_ashby_entry_with_a_bad_character_costs_nothing_else(
    cfg: SourcesConfig, path: tuple[str | int, ...], bit: str
) -> None:
    entries = [ASHBY_GOOD, with_bit(ASHBY_ENTRY, path, bit)]
    spec = CompanySpec(slug="quill", name="Quill Labs", ats="ashby", ats_token="quill")
    result = AshbySource(cfg).fetch(spec, JsonGetter(json.dumps({"jobs": entries})))
    assert_kept_and_clean(result, "g1", "b2c3d4")
    assert result.jobs[1].description_text == "Build pipelines."


CAREERS = "https://www.zenith.example/careers/"
LD_GOOD = {"@type": "JobPosting", "title": "Data Analyst", "url": "/jobs/da-1", "identifier": "G-1"}
LD_POSTING = {
    "@type": "JobPosting",
    "title": "Data Engineer",
    "identifier": {"@type": "PropertyValue", "value": "R-104"},
    "url": "https://www.zenith.example/jobs/r-104?src=careers",
    "description": "<p>Build pipelines.</p>",
    "hiringOrganization": {"name": "Zenith Retail"},
    "jobLocation": {"address": {"addressLocality": "Pune", "addressCountry": "IN"}},
    "employmentType": "FULL_TIME",
    "datePosted": "2026-12-01",
}
LD_FIELDS = [("title",), ("identifier", "value"), ("url",), ("description",), ("employmentType",)]
LD_FIELDS += [("hiringOrganization", "name"), ("jobLocation", "address", "addressLocality")]
LD_FIELDS += [("datePosted",)]


@pytest.mark.parametrize("bit", BAD_BITS)
@pytest.mark.parametrize("path", LD_FIELDS)
def test_a_json_ld_posting_with_a_bad_character_costs_nothing_else(
    cfg: SourcesConfig, path: tuple[str | int, ...], bit: str
) -> None:
    """QC N3: before, a lone surrogate failed the whole careers page as internal."""
    script = json.dumps([LD_GOOD, with_bit(LD_POSTING, path, bit)])  # writes "\\ud83d"
    page = f'<html><script type="application/ld+json">{script}</script></html>'
    spec = CompanySpec(slug="zenith", name="Zenith Retail", careers_url=CAREERS)
    source = CareersPageSource(cfg, {}, lambda text: True)
    result = source.fetch(spec, JsonGetter(page, content_type="text/html"))
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst", "Data Engineer"]
    assert result.skipped_invalid == 0
    bad = result.jobs[1]
    assert bad.url.startswith("https://www.zenith.example/jobs/") and bad.description_text
    for job in result.jobs:
        job.model_dump_json()


# ---------------------------------------------------------------- the other shared types


@pytest.mark.parametrize(
    ("content_type", "body", "text"),
    [
        ("text/html; charset=iso-8859-1", "caf\u00e9".encode("latin-1"), "caf\u00e9"),
        ("text/html; charset=no-such-codec", "caf\u00e9".encode(), "caf\u00e9"),
        ("text/html", b"caf\xff", "caf\ufffd"),
    ],
)
def test_text_uses_the_charset_else_utf_8(content_type: str, body: bytes, text: str) -> None:
    page = FetchResult(
        url="https://jobs.example.com/", status=200, content_type=content_type, body=body
    )
    assert page.text() == text


def test_the_system_clock_sleeps_only_for_a_positive_time(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr(base_module.time, "sleep", slept.append)
    clock = SystemClock()
    for seconds in (0.0, -1.0, 0.25):
        clock.sleep(seconds)
    assert slept == [0.25]
    assert clock.now().tzinfo is UTC and clock.monotonic() > 0


def test_a_posted_time_must_have_a_time_zone_and_is_kept_in_utc() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        raw_job(posted_at=datetime(2026, 12, 1, 9, 30))
    ist = timezone(timedelta(hours=5, minutes=30))
    job = raw_job(posted_at=datetime(2026, 12, 1, 15, 0, tzinfo=ist))
    assert job.posted_at == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
    assert job.posted_at is not None and job.posted_at.tzinfo is UTC


def test_not_read_system_is_an_error_kind_that_needs_a_manual_check() -> None:
    assert "not_read_system" in ERROR_KINDS and "not_read_system" in MANUAL_CHECK_KINDS
    assert SourceResult(error_kind="not_read_system").error_kind == "not_read_system"


def test_a_board_or_page_too_large_to_read_needs_a_manual_check() -> None:
    """more-sources-2026-12-20 part 1 a1: the owner reads an oversized board by hand."""
    assert "too_large" in MANUAL_CHECK_KINDS and "timeout" not in MANUAL_CHECK_KINDS


def test_a_not_read_error_keeps_the_system_and_the_link_out_of_its_message() -> None:
    link = "https://zenith.wd3.myworkdayjobs.com/External?token=1"
    error = NotReadSystemError("workday", link)
    assert isinstance(error, FetchError) and error.kind == "not_read_system"
    assert (error.system, error.url, str(error)) == ("workday", link, "not_read_system")


def test_a_detected_board_keeps_the_link_found() -> None:
    link = "https://zenith.keka.com/careers"
    assert DetectedBoard(system="keka", url=link).url == link
    assert DetectedBoard(system="greenhouse", token="zenith").url is None
    with pytest.raises(ValueError, match="at most 1000"):
        DetectedBoard(system="keka", url="https://zenith.keka.com/" + "a" * 1000)


def test_one_line_fields_collapse_white_space_and_refuse_what_is_not_text() -> None:
    job = raw_job(title="  Data\n Analyst ", company_name="Acme\tAnalytics", location_raw=" Pune ")
    assert (job.title, job.company_name, job.location_raw) == (
        "Data Analyst",
        "Acme Analytics",
        "Pune",
    )
    for field in ("title", "company_name", "location_raw"):
        with pytest.raises(ValidationError):
            raw_job(**{field: 42})
