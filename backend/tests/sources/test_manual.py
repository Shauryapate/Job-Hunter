"""Tests for sources/manual.py (fake HttpGetter and fake adapters, no network)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from jobhunter.pipeline.config import SourcesConfig, load_sources_config
from jobhunter.sources.base import (
    AtsKind,
    CompanySpec,
    FetchError,
    FetchResult,
    HttpGetter,
    NotReadSystemError,
    RawJob,
    SourceKind,
    SourceResult,
)
from jobhunter.sources.manual import ManualAddError, raw_job_from_text, raw_job_from_url
from jobhunter.sources.registry import build_sources, feed_adapters
from tests.sources.test_base import BAD_LINKS, BRACKET_LINKS

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "pages"
JOB_URL = "https://jobs.acme.test/openings/7"


class FakeGetter:
    def __init__(self, responses: dict[str, FetchResult | Exception] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        item = self.responses[url]
        if isinstance(item, Exception):
            raise item
        return item


def page(name_or_html: str, url: str = JOB_URL, content_type: str = "text/html") -> FetchResult:
    path = PAGES / name_or_html
    text = path.read_text(encoding="utf-8") if path.suffix == ".html" else name_or_html
    return FetchResult(url=url, status=200, content_type=content_type, body=text.encode())


class FakeAdapter:
    """Has fetch_one like the real adapters; records what it was asked."""

    def __init__(self, kind: SourceKind, answer: RawJob | Exception | None) -> None:
        self.kind: SourceKind = kind
        self.answer = answer
        self.asked: list[tuple[Any, ...]] = []

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        raise AssertionError("not used")

    def fetch_one(self, token: str, job_id: str, client: HttpGetter, **kw: Any) -> RawJob | None:
        self.asked.append((token, job_id, kw))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def ats_job(kind: SourceKind) -> RawJob:
    return RawJob(
        source_kind=kind, source_key="acme", external_id="9", title="Data Analyst",
        company_name="Acme", url="https://x.test/9",
    )  # fmt: skip


GLOBAL = {"region": "global"}


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


# ---------------------------------------------------------------- refused links


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/42",
        "https://in.indeed.com/viewjob?jk=1",
        "https://www.naukri.com/job-listings-x",
        "https://uk.glassdoor.com/job/1",
    ],
)
def test_denied_domain_makes_no_request(cfg: SourcesConfig, url: str) -> None:
    getter = FakeGetter()
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(url, getter, cfg, {})
    assert caught.value.kind == "denied_domain"
    assert getter.calls == []


def test_extra_denied_domain_from_config(cfg: SourcesConfig) -> None:
    http = cfg.http.model_copy(update={"extra_denied_domains": ["jobs.acme.test"]})
    getter = FakeGetter()
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, getter, cfg.model_copy(update={"http": http}), {})
    assert caught.value.kind == "denied_domain" and getter.calls == []


@pytest.mark.parametrize(
    "url",
    ["", "not a url", "ftp://x.test/a", "https://user:pw@x.test/a", "https://x.test/" + "a" * 1000],
)
def test_bad_url(cfg: SourcesConfig, url: str) -> None:
    getter = FakeGetter()
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(url, getter, cfg, {})
    assert caught.value.kind == "bad_url" and getter.calls == []


@pytest.mark.parametrize("url", [f"{JOB_URL}\x01b", f"{JOB_URL}\x7f", f"{JOB_URL}\x85b"])
def test_a_link_with_a_control_character_is_bad_url_before_any_request(
    cfg: SourcesConfig, url: str
) -> None:
    """url_host reads such a link, but RawJob refuses it: it is refused before it is fetched."""
    getter = FakeGetter({url: page("<html><head><title>Data Analyst</title></head></html>", url)})
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(url, getter, cfg, {})
    assert caught.value.kind == "bad_url" and getter.calls == []


def test_a_denied_link_with_a_control_character_is_still_denied(cfg: SourcesConfig) -> None:
    getter = FakeGetter()
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url("https://www.linkedin.com/jobs/view/4\x012", getter, cfg, {})
    assert caught.value.kind == "denied_domain" and getter.calls == []


# ---------------------------------------------------------------- hiring systems


@pytest.mark.parametrize(
    ("url", "kind", "token", "job_id", "extra"),
    [
        # Contract change (T5): every adapter's fetch_one gets the region (design 2.2 E).
        ("https://boards.greenhouse.io/acme/jobs/4001", "greenhouse", "acme", "4001", GLOBAL),
        ("https://jobs.lever.co/acme/abc-1", "lever", "acme", "abc-1", GLOBAL),
        ("https://jobs.eu.lever.co/acme/abc-1", "lever", "acme", "abc-1", {"region": "eu"}),
        ("https://jobs.ashbyhq.com/acme/uuid-1", "ashby", "acme", "uuid-1", GLOBAL),
        ("https://kestrel.pinpointhq.com/postings/4417", "pinpoint", "kestrel", "4417", GLOBAL),
        (
            "https://kestrel.pinpointhq.com/en/postings/4417",
            "pinpoint", "kestrel", "4417", GLOBAL,
        ),
        (
            "https://kestrel.teamtailor.com/jobs/5123-data-analyst",
            "teamtailor", "kestrel.teamtailor.com", "5123", GLOBAL,
        ),
        (
            "https://apply.workable.com/kestrel/j/AB12CD34EF/",
            "workable", "kestrel", "AB12CD34EF", GLOBAL,
        ),
    ],
)  # fmt: skip
def test_ats_links_go_through_fetch_one(
    cfg: SourcesConfig, url: str, kind: AtsKind, token: str, job_id: str, extra: dict[str, str]
) -> None:
    expected = ats_job(kind)
    adapter = FakeAdapter(kind, expected)
    getter = FakeGetter()
    got = raw_job_from_url(f"  {url} ", getter, cfg, {kind: adapter})
    assert got == expected
    assert adapter.asked == [(token, job_id, extra)]
    assert getter.calls == []  # the adapter read the feed, this module read nothing


REAL_JOB_LINKS = {
    "greenhouse": "https://job-boards.greenhouse.io/kestrel/jobs/4001",
    "lever": "https://jobs.lever.co/kestrel/abc-1",
    "ashby": "https://jobs.ashbyhq.com/kestrel/uuid-1",
    "pinpoint": "https://kestrel.pinpointhq.com/postings/4417",
    "teamtailor": "https://kestrel.teamtailor.com/jobs/5123-data-analyst",
    "workable": "https://apply.workable.com/kestrel/j/AB12CD34EF/",
}


@pytest.mark.parametrize(("kind", "url"), REAL_JOB_LINKS.items())
def test_a_pasted_link_of_each_system_goes_through_the_real_registry_adapter(
    cfg: SourcesConfig, monkeypatch: pytest.MonkeyPatch, kind: AtsKind, url: str
) -> None:
    """AC 16: the adapters of build_sources (as POST /api/jobs/manual takes them) read the link
    with their own fetch_one; no other adapter is asked and this module requests nothing."""
    adapters = feed_adapters(build_sources(cfg, lambda title: True))
    asked: list[str] = []
    for name, adapter in adapters.items():

        def record(*args: Any, name: str = name, **kw: Any) -> RawJob:
            asked.append(name)
            return ats_job(name)  # type: ignore[arg-type]

        monkeypatch.setattr(adapter, "fetch_one", record)
    getter = FakeGetter()
    assert raw_job_from_url(url, getter, cfg, adapters).source_kind == kind
    assert asked == [kind] and getter.calls == []


def test_ats_job_not_found(cfg: SourcesConfig) -> None:
    adapter = FakeAdapter("lever", None)
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url("https://jobs.lever.co/acme/abc", FakeGetter(), cfg, {"lever": adapter})
    assert caught.value.kind == "no_jobs_found"


def test_ats_fetch_error_keeps_its_kind(cfg: SourcesConfig) -> None:
    adapter = FakeAdapter("greenhouse", FetchError("timeout"))
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(
            "https://boards.greenhouse.io/acme/jobs/1", FakeGetter(), cfg, {"greenhouse": adapter}
        )
    assert caught.value.kind == "timeout"


def test_ats_link_without_an_adapter_is_read_as_a_page(cfg: SourcesConfig) -> None:
    url = "https://jobs.lever.co/acme/abc"
    getter = FakeGetter({url: page("og_only.html", url)})
    assert raw_job_from_url(url, getter, cfg, {}).title == "Product Analyst"
    assert getter.calls == [url]


# ---------------------------------------------------------------- other pages


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_page_with_json_ld(cfg: SourcesConfig) -> None:
    getter = FakeGetter({JOB_URL: page("job_detail_jsonld.html")})
    raw = raw_job_from_url(JOB_URL, getter, cfg, {})
    assert raw.source_kind == "manual" and raw.source_key == "manual"
    assert raw.title == "Machine Learning Engineer"
    assert raw.company_name == "Zenith Retail"
    assert raw.location_raw == "Bengaluru, IN"
    assert raw.external_id == digest(JOB_URL)
    assert raw.url == JOB_URL


def test_page_with_json_ld_missing_title_falls_back_to_the_page(cfg: SourcesConfig) -> None:
    html = (
        '<title>Analyst | Acme</title><script type="application/ld+json">'
        '{"@type":"JobPosting","identifier":"1"}</script><main>Hello there</main>'
    )
    raw = raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page(html)}), cfg, {})
    assert raw.title == "Analyst | Acme"


def test_page_with_only_og_title_and_text(cfg: SourcesConfig) -> None:
    raw = raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page("og_only.html")}), cfg, {})
    assert raw.title == "Product Analyst"
    assert raw.company_name == "Orbit Foods"
    assert raw.description_text == "Product Analyst\nAnalyse orders in Mumbai."
    assert raw.location_raw == "" and raw.workplace_hint == "unknown"
    assert raw.external_id == digest(JOB_URL)


def test_page_with_only_a_title_tag_names_the_company_from_the_host(cfg: SourcesConfig) -> None:
    url = "https://careers.kite-labs.test/x?utm_source=a"
    raw = raw_job_from_url(url, FakeGetter({url: page("title_only.html", url)}), cfg, {})
    assert raw.title == "Junior Analyst"
    assert raw.company_name == "Kite Labs"
    assert raw.external_id == digest("https://careers.kite-labs.test/x")


def test_page_without_a_title(cfg: SourcesConfig) -> None:
    getter = FakeGetter({JOB_URL: page("no_title.html")})
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, getter, cfg, {})
    assert caught.value.kind == "no_jobs_found"


def test_page_title_too_long_is_cut(cfg: SourcesConfig) -> None:
    html = f"<title>{'Analyst ' * 100}</title><p>x</p>"
    raw = raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page(html)}), cfg, {})
    assert len(raw.title) <= 300


def test_non_html_page(cfg: SourcesConfig) -> None:
    getter = FakeGetter({JOB_URL: page("x", content_type="application/pdf")})
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, getter, cfg, {})
    assert caught.value.kind == "bad_content_type"


@pytest.mark.parametrize("kind", ["robots_disallowed", "http_404", "timeout", "login_required"])
def test_fetch_errors_keep_their_kind(cfg: SourcesConfig, kind: str) -> None:
    getter = FakeGetter({JOB_URL: FetchError(kind)})  # type: ignore[arg-type]
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, getter, cfg, {})
    assert caught.value.kind == kind


# ---------------------------------------------------------------- pasted text

TEXT = "We are looking for an analyst to work with SQL and Python on retail data. " * 4


def test_text_job(cfg: SourcesConfig) -> None:
    raw = raw_job_from_text("  Data  Analyst ", "Acme  Analytics", TEXT, "Pune", None, cfg)
    assert raw.source_kind == "manual" and raw.source_key == "manual"
    assert raw.title == "Data Analyst" and raw.company_name == "Acme Analytics"
    assert raw.location_raw == "Pune"
    assert raw.description_text == TEXT.strip()
    assert raw.external_id == digest(TEXT.strip())
    assert raw.url == f"https://jobhunter.invalid/manual/{raw.external_id}"


def test_text_job_with_url_hashes_the_canonical_url(cfg: SourcesConfig) -> None:
    link = "https://WWW.Acme.test/jobs/1/?utm_source=x"
    raw = raw_job_from_text("Analyst", "Acme", TEXT, "", f" {link} ", cfg)
    assert raw.external_id == digest("https://www.acme.test/jobs/1")
    assert raw.url == link


def test_text_job_may_name_a_denied_portal_as_its_origin(cfg: SourcesConfig) -> None:
    link = "https://www.linkedin.com/jobs/view/42"
    assert raw_job_from_text("Analyst", "Acme", TEXT, "", link, cfg).url == link


def test_text_is_cut_to_the_configured_limit(cfg: SourcesConfig) -> None:
    jobs = cfg.jobs.model_copy(update={"max_description_chars": 1000})
    raw = raw_job_from_text("A", "B", "x" * 5000, "", None, cfg.model_copy(update={"jobs": jobs}))
    assert len(raw.description_text) == 1000


@pytest.mark.parametrize(
    ("title", "company", "text"),
    [
        ("Analyst", "Acme", "x" * 199),
        ("Analyst", "Acme", " " * 300),
        ("", "Acme", TEXT),
        ("   ", "Acme", TEXT),
        ("Analyst", "", TEXT),
    ],
)
def test_text_too_short_or_missing_parts(
    cfg: SourcesConfig, title: str, company: str, text: str
) -> None:
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_text(title, company, text, "", None, cfg)
    assert caught.value.kind == "no_jobs_found"


def test_exactly_200_characters_is_enough(cfg: SourcesConfig) -> None:
    assert raw_job_from_text("A", "B", "x" * 200, "", None, cfg).description_text == "x" * 200


@pytest.mark.parametrize("link", ["ftp://x.test/a", "just words", "https://x.test/" + "a" * 1000])
def test_text_job_with_a_bad_url(cfg: SourcesConfig, link: str) -> None:
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_text("A", "B", TEXT, "", link, cfg)
    assert caught.value.kind == "bad_url"


def test_company_name_and_title_are_cut_not_refused(cfg: SourcesConfig) -> None:
    raw = raw_job_from_text("T" * 400, "C" * 300, TEXT, "L" * 900, None, cfg)
    assert len(raw.title) == 300 and len(raw.company_name) == 200 and len(raw.location_raw) == 500


# ------------------------------------------------- pasted links on hosted systems, bad JSON-LD


@pytest.mark.parametrize(
    ("link", "system"),
    [
        ("https://kestrel.keka.com/careers/jobdetails/42", "keka"),
        (
            "https://kestrel.wd3.myworkdayjobs.com/en-US/External/job/Pune/Data-Analyst_R-104",
            "workday",
        ),
        ("https://jobs.smartrecruiters.com/KestrelLabs/743999-data-engineer", "smartrecruiters"),
        ("https://smrtr.io/kQx7Z", "smartrecruiters"),
        ("https://kestrel.darwinbox.in/ms/candidate/careers/a1b2", "darwinbox"),
        ("https://Kestrel.KEKA.com./careers/jobdetails/42", "keka"),
    ],
)
def test_a_pasted_link_on_a_system_we_do_not_read_is_refused_before_any_request(
    cfg: SourcesConfig, link: str, system: str
) -> None:
    """ADR-012 point 8 (2026-12-21) "Every hop is checked first": the first URL too, also for a
    link the owner pasted. Before, a pasted Keka job page was read."""
    getter = FakeGetter({})
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(link, getter, cfg, {})
    assert (caught.value.kind, caught.value.system) == ("not_read_system", system)
    assert getter.calls == []


def test_a_pasted_link_that_redirects_onto_a_system_we_do_not_read_names_it(
    cfg: SourcesConfig,
) -> None:
    """The client refuses the hop before asking it (NotReadSystemError); the answer names it."""
    hop = NotReadSystemError("workday", "https://kestrel.wd5.myworkdayjobs.com/External/job/1")
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: hop}), cfg, {})
    assert (caught.value.kind, caught.value.system) == ("not_read_system", "workday")


def test_a_pasted_link_that_fails_names_no_system(cfg: SourcesConfig) -> None:
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: FetchError("timeout")}), cfg, {})
    assert (caught.value.kind, caught.value.system) == ("timeout", None)


def test_a_json_ld_url_with_a_control_character_is_cleaned_and_kept(cfg: SourcesConfig) -> None:
    """ADR-012 point 8 "Text is cleaned once at the door": the tab is removed, so the posting's
    own link is read (before, the link was refused and the page link was kept)."""
    posting = json.dumps({"@type": "JobPosting", "title": "Data Engineer", "url": "/jobs/a\tb"})
    body = (
        f'<html><head><title>Data Engineer</title><script type="application/ld+json">{posting}'
        "</script></head><main>Build pipelines.</main></html>"
    )
    raw = raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page(body)}), cfg, {})
    assert raw.url == "https://jobs.acme.test/jobs/ab" and raw.title == "Data Engineer"


@pytest.mark.parametrize("bad", BAD_LINKS)
def test_a_json_ld_url_that_cannot_be_read_falls_back_to_the_page(
    cfg: SourcesConfig, bad: str
) -> None:
    posting = json.dumps({"@type": "JobPosting", "title": "Data Engineer", "url": bad})
    body = (
        f'<html><head><title>Data Engineer</title><script type="application/ld+json">{posting}'
        "</script></head><main>Build pipelines.</main></html>"
    )
    raw = raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page(body)}), cfg, {})
    assert raw.url == JOB_URL and raw.title == "Data Engineer"


@pytest.mark.parametrize("bad", BRACKET_LINKS)
def test_a_json_ld_url_that_cannot_be_read_on_a_page_without_title_is_no_jobs_found(
    cfg: SourcesConfig, bad: str
) -> None:
    posting = json.dumps({"@type": "JobPosting", "title": "Data Engineer", "url": bad})
    body = f'<script type="application/ld+json">{posting}</script><main>x</main>'
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, FakeGetter({JOB_URL: page(body)}), cfg, {})
    assert caught.value.kind == "no_jobs_found"


# ------------------------------------------------- a source that misbehaves

NESTED_FEED = b'{"data": ' + b"[" * 100_000 + b"]" * 100_000 + b', "jobs": []}'


class EchoGetter:
    """Answers every URL with one JSON body, as that URL (so the final-URL checks pass)."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        return FetchResult(url=url, status=200, content_type="application/json", body=self.body)


@pytest.mark.parametrize("kind", ["greenhouse", "lever", "ashby", "pinpoint", "workable"])
def test_a_nested_feed_body_behind_a_pasted_link_is_a_plain_refusal(
    cfg: SourcesConfig, kind: AtsKind
) -> None:
    """The real adapter reads a body nested too deep: ManualAddError with the kind of an
    unreadable body, never RecursionError."""
    adapters = feed_adapters(build_sources(cfg, lambda title: True))
    getter = EchoGetter(NESTED_FEED)
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(REAL_JOB_LINKS[kind], getter, cfg, adapters)
    assert caught.value.kind in ("bad_json", "schema")
    assert len(getter.calls) == 1


@pytest.mark.parametrize("error", [RuntimeError("boom"), RecursionError(), KeyError("x")])
def test_an_adapter_that_raises_anything_else_is_an_internal_refusal_logged_by_type_only(
    cfg: SourcesConfig, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    """The safety net: fetch_one promises FetchError only; if it breaks that promise the owner
    gets the plain refusal (kind internal), and the log holds the type, no link, no text."""
    link = "https://apply.workable.com/kestrel/j/AB12CD34EF/"
    adapter = FakeAdapter("workable", error)
    caplog.set_level("WARNING")
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(link, FakeGetter(), cfg, {"workable": adapter})
    assert caught.value.kind == "internal" and caught.value.system is None
    assert adapter.asked  # the adapter was really asked
    [record] = [r for r in caplog.records if r.name == "jobhunter.sources.manual"]
    assert record.getMessage() == f"manual add: read failed: {type(error).__name__}"
    assert "kestrel" not in caplog.text and "AB12CD34EF" not in caplog.text
    assert "boom" not in caplog.text


def test_a_page_read_that_raises_anything_else_is_an_internal_refusal(cfg: SourcesConfig) -> None:
    getter = FakeGetter({JOB_URL: RuntimeError("client bug")})
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(JOB_URL, getter, cfg, {})
    assert caught.value.kind == "internal"


def test_the_safety_net_keeps_the_refusals_of_the_read_itself(cfg: SourcesConfig) -> None:
    """A ManualAddError raised inside the read (no job at the link) is not turned into
    internal by the safety net."""
    adapter = FakeAdapter("workable", None)
    with pytest.raises(ManualAddError) as caught:
        raw_job_from_url(
            "https://apply.workable.com/kestrel/j/AB12CD34EF/",
            FakeGetter(),
            cfg,
            {"workable": adapter},
        )
    assert caught.value.kind == "no_jobs_found"
