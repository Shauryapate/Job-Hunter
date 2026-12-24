"""Tests for sources/careers_page.py (fake HttpGetter and fake adapters, no network)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jobhunter.db.base import Base
from jobhunter.db.models import Company, Job, User
from jobhunter.db.session import SessionLocal, create_db_engine
from jobhunter.pipeline.companies import record_check
from jobhunter.pipeline.config import (
    PipelineConfig,
    SourcesConfig,
    load_roles_config,
    load_sources_config,
)
from jobhunter.pipeline.intake import role_family
from jobhunter.pipeline.run import RunSummary, run_pipeline
from jobhunter.sources import careers_page
from jobhunter.sources.base import (
    AtsKind,
    CompanySpec,
    DetectedBoard,
    FetchError,
    FetchResult,
    HttpGetter,
    NotReadSystemError,
    RawJob,
    Source,
    SourceKind,
    SourceResult,
)
from jobhunter.sources.careers_page import CareersPageSource, careers_source_key
from jobhunter.sources.jsonld import stable_id
from jobhunter.sources.registry import build_sources
from tests.pipeline.conftest import USER_ID
from tests.pipeline.test_run import FakeGetter as SiteGetter
from tests.pipeline.test_run import Run, factory, jsonld_page, make_cfg
from tests.sources.conftest import FakeClock, FakeSite, MakeClient
from tests.sources.test_base import BRACKET_LINKS, ODD_HOST_LINKS, PORT_AND_HOST_LINKS

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "pages"
CAREERS = "https://www.zenith.test/careers/"
SPEC = CompanySpec(slug="zenith", name="Zenith Retail", careers_url=CAREERS)


def html_result(
    name_or_html: str, url: str = CAREERS, content_type: str = "text/html"
) -> FetchResult:
    path = PAGES / name_or_html
    text = path.read_text(encoding="utf-8") if path.suffix == ".html" else name_or_html
    return FetchResult(url=url, status=200, content_type=content_type, body=text.encode())


class FakeGetter:
    def __init__(self, responses: dict[str, FetchResult | Exception]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    def get(
        self, url: str, *, accept: str = "*/*", stay: Callable[[str], bool] | None = None
    ) -> FetchResult:
        self.calls.append(url)
        if stay is not None and not stay(url):
            raise AssertionError("a feed read asked for a URL its stay refuses")
        item = self.responses[url]
        if isinstance(item, Exception):
            raise item
        return item


class FakeAdapter:
    def __init__(self, kind: SourceKind, result: SourceResult | None = None) -> None:
        self.kind: SourceKind = kind
        self.result = result or SourceResult(complete=True, pages_fetched=1)
        self.specs: list[CompanySpec] = []

    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult:
        self.specs.append(spec)
        return self.result.model_copy(deep=True)


@pytest.fixture
def cfg() -> SourcesConfig:
    return load_sources_config()


def analyst(text: str) -> bool:
    return "analyst" in text.lower() or "engineer" in text.lower()


def source(cfg: SourcesConfig, adapters: dict[AtsKind, Source] | None = None) -> CareersPageSource:
    return CareersPageSource(cfg, adapters or {}, analyst)


def link_of(board: DetectedBoard | None) -> str | None:
    """The link a detected board keeps for the owner."""
    assert board is not None
    return board.url


def test_json_ld_on_the_careers_page(cfg: SourcesConfig) -> None:
    getter = FakeGetter({CAREERS: html_result("jsonld_single.html")})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind is None and result.complete
    da17 = stable_id("DA-17", "Data Analyst", "Pune, MH, IN")
    assert [j.external_id for j in result.jobs] == [da17]
    assert result.jobs[0].source_kind == "careers_page"
    assert result.jobs[0].source_key == "www.zenith.test/zenith"
    assert result.pages_fetched == 1 and getter.calls == [CAREERS]
    assert result.seen_external_ids == {da17}


def test_expired_and_invalid_postings(cfg: SourcesConfig) -> None:
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result("jsonld_expired.html")}))
    assert [j.external_id for j in result.jobs] == [stable_id("NEW-1", "Open Analyst", "")]
    assert result.skipped_expired == 2 and result.skipped_invalid == 1
    assert result.seen_external_ids == {
        stable_id("OLD-1", "Old Analyst", ""),
        stable_id("OLD-2", "Old Analyst Two", ""),
        stable_id("NEW-1", "Open Analyst", ""),
        stable_id("NO-TITLE", "", ""),
    }
    assert result.complete


def test_only_expired_postings_is_a_complete_empty_read(cfg: SourcesConfig) -> None:
    body = (
        '<script type="application/ld+json">{"@type":"JobPosting","title":"Old",'
        '"url":"/jobs/old","validThrough":"2020-01-01"}</script>'
    )
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result(body)}))
    assert result.complete and result.error_kind is None and not result.jobs
    assert result.skipped_expired == 1
    assert result.seen_external_ids == {stable_id("/jobs/old", "Old", "")}


def test_the_same_posting_twice_is_kept_once_counted_and_the_read_stays_complete(
    cfg: SourcesConfig,
) -> None:
    one = '{"@type":"JobPosting","title":"Data Analyst","identifier":"1"}'
    again = '{"@type":"JobPosting","title":"data  analyst","identifier":"1","url":"/x"}'
    body = f'<script type="application/ld+json">[{one},{again}]</script>'
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result(body)}))
    assert len(result.jobs) == 1 and result.skipped_invalid == 1
    assert result.complete and result.error_kind is None


@pytest.mark.parametrize(
    ("page", "kind", "token", "region"),
    [
        ("embedded_greenhouse.html", "greenhouse", "zenithretail", "global"),
        ("embedded_lever_eu.html", "lever", "zenith-eu", "eu"),
    ],
)
def test_embedded_board_goes_to_the_adapter(
    cfg: SourcesConfig, page: str, kind: AtsKind, token: str, region: str
) -> None:
    job = RawJob(
        source_kind=kind, source_key=token, external_id="1", title="Analyst",
        company_name="Zenith Retail", url="https://x.test/1",
    )  # fmt: skip
    adapter = FakeAdapter(kind, SourceResult(complete=True, jobs=[job], pages_fetched=2))
    getter = FakeGetter({CAREERS: html_result(page)})
    result = source(cfg, {kind: adapter}).fetch(SPEC, getter)
    assert result.jobs == [job] and result.complete
    assert result.pages_fetched == 3  # the adapter's two plus the careers page
    assert result.detected is not None
    assert (result.detected.system, result.detected.token) == (kind, token)
    assert adapter.specs[0].ats == kind and adapter.specs[0].ats_token == token
    assert adapter.specs[0].ats_region == region
    assert adapter.specs[0].careers_url == CAREERS
    assert getter.calls == [CAREERS]


def test_adapter_error_is_returned_with_detected(cfg: SourcesConfig) -> None:
    adapter = FakeAdapter("greenhouse", SourceResult(error_kind="board_not_found"))
    getter = FakeGetter({CAREERS: html_result("embedded_greenhouse.html")})
    result = source(cfg, {"greenhouse": adapter}).fetch(SPEC, getter)
    assert result.error_kind == "board_not_found" and not result.complete
    assert result.detected is not None and result.detected.system == "greenhouse"


def test_board_without_an_adapter_falls_through(cfg: SourcesConfig) -> None:
    getter = FakeGetter({CAREERS: html_result("embedded_greenhouse.html")})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "needs_browser"
    assert result.detected is not None and result.detected.token == "zenithretail"


LINKS = {
    "https://www.zenith.test/jobs/data-analyst-pune": "job_detail_text.html",
    "https://careers.zenith.test/jobs/ml-engineer": "job_detail_jsonld.html",
}


def listing(cfg_page: str = "listing_links.html") -> dict[str, FetchResult | Exception]:
    responses: dict[str, FetchResult | Exception] = {CAREERS: html_result(cfg_page)}
    for url, name in LINKS.items():
        responses[url] = html_result(name, url)
    return responses


def test_job_links_are_followed(cfg: SourcesConfig) -> None:
    getter = FakeGetter(listing())
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, *LINKS]  # no office-manager, other.test, about, mailto
    assert result.complete and result.error_kind is None
    assert result.pages_fetched == 3
    by_id = {j.external_id: j for j in result.jobs}
    text_job = by_id[stable_id("/jobs/data-analyst-pune", "Data Analyst", "")]
    assert text_job.title == "Data Analyst"
    assert text_job.description_text == "Data Analyst\nWork with SQL and Python in Pune."
    assert text_job.company_name == "Zenith Retail"
    ld_job = by_id[stable_id("ZEN-9", "Machine Learning Engineer", "Bengaluru, IN")]
    assert ld_job.title == "Machine Learning Engineer" and ld_job.location_raw == "Bengaluru, IN"
    assert ld_job.company_name == "Zenith Retail"
    assert result.seen_external_ids == set(by_id)


def test_page_cap_makes_the_read_incomplete(cfg: SourcesConfig) -> None:
    capped = cfg.model_copy(
        update={
            "careers_page": cfg.careers_page.model_copy(update={"max_job_pages_per_company": 1})
        }
    )
    getter = FakeGetter(listing())
    result = source(capped).fetch(SPEC, getter)
    assert len(getter.calls) == 2 and not result.complete
    assert len(result.jobs) == 1 and result.error_kind is None


def test_zero_page_cap_opens_nothing(cfg: SourcesConfig) -> None:
    capped = cfg.model_copy(
        update={
            "careers_page": cfg.careers_page.model_copy(update={"max_job_pages_per_company": 0})
        }
    )
    getter = FakeGetter(listing())
    result = source(capped).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and not result.complete and not result.jobs
    assert result.error_kind is None


def test_one_failing_job_page_makes_it_incomplete(cfg: SourcesConfig) -> None:
    responses = listing()
    responses["https://careers.zenith.test/jobs/ml-engineer"] = FetchError("timeout")
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert not result.complete and result.error_kind is None
    assert len(result.jobs) == 1


def test_every_job_page_failing_gives_that_error(cfg: SourcesConfig) -> None:
    responses = listing()
    for url in LINKS:
        responses[url] = FetchError("http_404")
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.error_kind == "http_404" and not result.complete and not result.jobs


def test_job_page_with_the_wrong_content_type(cfg: SourcesConfig) -> None:
    responses = listing()
    for url in LINKS:
        responses[url] = html_result("x", url, content_type="application/pdf")
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.error_kind == "bad_content_type" and not result.complete


def test_job_link_with_all_postings_expired(cfg: SourcesConfig) -> None:
    responses = listing()
    responses["https://careers.zenith.test/jobs/ml-engineer"] = html_result(
        "jsonld_expired.html", "https://careers.zenith.test/jobs/ml-engineer"
    )
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.skipped_expired == 2 and result.complete
    assert stable_id("NEW-1", "Open Analyst", "") in {j.external_id for j in result.jobs}


def test_a_page_that_links_to_workday_names_it_and_still_reads_its_own_jobs(
    cfg: SourcesConfig,
) -> None:
    """The page links to Workday: a person must check that system (not_read_system, with the
    link), the job on the company's own page is still read, and nothing closes."""
    link = "https://www.zenith.test/jobs/data-analyst-pune"
    getter = FakeGetter(
        {CAREERS: html_result("workday.html"), link: html_result("job_detail_text.html", link)}
    )
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "not_read_system" and not result.complete
    assert result.detected is not None and result.detected.system == "workday"
    assert result.detected.token is None
    assert link_of(result.detected) == "https://zenith.wd3.myworkdayjobs.com/External"
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert getter.calls == [CAREERS, link]


def test_javascript_only_page_needs_a_browser(cfg: SourcesConfig) -> None:
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result("js_only.html")}))
    assert result.error_kind == "needs_browser" and not result.complete and not result.jobs


def test_readable_page_without_jobs(cfg: SourcesConfig) -> None:
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result("text_no_jobs.html")}))
    assert result.error_kind == "no_jobs_found" and not result.complete


def test_careers_page_errors(cfg: SourcesConfig) -> None:
    assert (
        source(cfg).fetch(SPEC.model_copy(update={"careers_url": None}), FakeGetter({})).error_kind
        == "bad_url"
    )
    for kind in ("denied_domain", "robots_disallowed", "http_404", "timeout"):
        getter = FakeGetter({CAREERS: FetchError(kind)})  # type: ignore[arg-type]
        assert source(cfg).fetch(SPEC, getter).error_kind == kind
    pdf = FakeGetter({CAREERS: html_result("x", content_type="application/pdf")})
    result = source(cfg).fetch(SPEC, pdf)
    assert result.error_kind == "bad_content_type" and result.pages_fetched == 1


def test_unexpected_exception_becomes_internal(cfg: SourcesConfig) -> None:
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: RuntimeError("boom with secret")}))
    assert result.error_kind == "internal" and not result.complete


def test_aria_label_gives_the_link_text(cfg: SourcesConfig) -> None:
    body = '<main><a href="/jobs/x1" aria-label="Data Analyst"><img src="a.png"></a></main>'
    link = "https://www.zenith.test/jobs/x1"
    getter = FakeGetter({CAREERS: html_result(body), link: html_result("<main>hi</main>", link)})
    result = source(cfg).fetch(SPEC, getter)
    assert [j.title for j in result.jobs] == ["Data Analyst"]


def test_bad_hrefs_are_ignored(cfg: SourcesConfig) -> None:
    body = (
        '<a href="javascript:void(0)">Analyst</a><a href="#top">Analyst</a>'
        '<a href="ftp://www.zenith.test/jobs/a">Analyst</a><a href="http://[bad/jobs/a">Analyst</a>'
        '<a href="/jobs/ok"></a>'
    )
    getter = FakeGetter({CAREERS: html_result(body)})
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and result.error_kind == "needs_browser"


@pytest.mark.parametrize(
    "bad", ["/jobs/a\x01b", "/jobs/a\x7fb", "https://www.zenith.test:99999/jobs/c"]
)
def test_a_link_raw_job_would_refuse_is_never_fetched_and_the_rest_is_read(
    cfg: SourcesConfig, bad: str
) -> None:
    """One unreadable href must not turn the whole page into an internal error."""
    good = "https://www.zenith.test/jobs/data-analyst-pune"
    body = f'<main><a href="{bad}">Data Analyst</a><a href="{good}">Data Engineer</a></main>'
    getter = FakeGetter(
        {CAREERS: html_result(body), good: html_result("job_detail_text.html", good)}
    )
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, good]
    assert result.error_kind is None and result.complete
    assert [job.url for job in result.jobs] == [good]


# ------------------------------------------------- B7: one source key per company


def ld_page(*postings: str) -> FetchResult:
    return html_result(f'<script type="application/ld+json">[{",".join(postings)}]</script>')


def test_two_companies_on_one_host_get_their_own_source_key(cfg: SourcesConfig) -> None:
    host = "https://jobs.sharedhost.test"
    page = ld_page('{"@type":"JobPosting","title":"Data Analyst","identifier":"1"}')
    getter = FakeGetter({f"{host}/orchid": page, f"{host}/banyan": page})
    orchid = CompanySpec(slug="orchid-data", name="Orchid Data", careers_url=f"{host}/orchid")
    banyan = CompanySpec(slug="banyan-ai", name="Banyan AI", careers_url=f"{host}/banyan")
    keys = [source(cfg).fetch(spec, getter).jobs[0].source_key for spec in (orchid, banyan)]
    assert keys == ["jobs.sharedhost.test/orchid-data", "jobs.sharedhost.test/banyan-ai"]


def test_source_key_comes_from_the_careers_url_not_the_redirect(cfg: SourcesConfig) -> None:
    """The pipeline counts misses with careers_source_key(spec), so a redirect must not move it."""
    moved = html_result("jsonld_single.html", url="https://jobs.zenith-hr.test/openings")
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: moved}))
    assert result.jobs[0].source_key == careers_source_key(SPEC) == "www.zenith.test/zenith"


def test_careers_source_key_needs_a_careers_url() -> None:
    with pytest.raises(FetchError, match="bad_url"):
        careers_source_key(SPEC.model_copy(update={"careers_url": None}))


# ------------------------------------------------- B9: one stable id per posting


SHAPES = {
    "no id and no url": '{"@type":"JobPosting","title":"%s"}',
    "url of the listing page": '{"@type":"JobPosting","title":"%s","url":"/careers/"}',
    "constant identifier": '{"@type":"JobPosting","title":"%s","identifier":{"value":"Zenith"}}',
    "shared apply url": '{"@type":"JobPosting","title":"%s","url":"/careers/apply"}',
}
TITLES = ("Data Analyst", "Data Scientist", "Data Engineer")


def ids_of(cfg: SourcesConfig, shape: str, titles: tuple[str, ...]) -> dict[str, str]:
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: ld_page(*(shape % t for t in titles))}))
    return {job.title: job.external_id for job in result.jobs}


@pytest.mark.parametrize("shape", SHAPES.values(), ids=SHAPES.keys())
def test_postings_that_share_a_value_each_get_their_own_id(cfg: SourcesConfig, shape: str) -> None:
    page = ld_page(*(shape % title for title in TITLES))
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: page}))
    assert [job.title for job in result.jobs] == list(TITLES)
    assert len({job.external_id for job in result.jobs}) == 3
    assert result.complete and result.skipped_invalid == 0
    assert result.seen_external_ids == {job.external_id for job in result.jobs}


@pytest.mark.parametrize("shape", SHAPES.values(), ids=SHAPES.keys())
@pytest.mark.parametrize(
    "before_after",
    [(TITLES, TITLES[1:]), (TITLES[:1], TITLES), (TITLES[:2], TITLES[:1]), (TITLES[2:], TITLES)],
    ids=["3 to 2", "1 to 3", "2 to 1", "1 to 3 (another)"],
)
def test_an_id_never_depends_on_the_other_postings(
    cfg: SourcesConfig, shape: str, before_after: tuple[tuple[str, ...], tuple[str, ...]]
) -> None:
    """N1: a posting keeps its id when others come or go; no posting takes another's id."""
    before, after = (ids_of(cfg, shape, titles) for titles in before_after)
    for title in set(before) & set(after):
        assert before[title] == after[title]
    for title in set(after) - set(before):
        assert after[title] not in before.values()


def test_one_requisition_in_two_cities_is_two_postings(cfg: SourcesConfig) -> None:
    r77 = '{"@type":"JobPosting","title":"Data Analyst","identifier":"R-77","url":"/careers/r-77",'
    pune = r77 + '"jobLocation":{"address":{"addressLocality":"Pune"}}}'
    mumbai = r77 + '"jobLocation":{"address":{"addressLocality":"Mumbai"}}}'
    alone = source(cfg).fetch(SPEC, FakeGetter({CAREERS: ld_page(pune)}))
    both = source(cfg).fetch(SPEC, FakeGetter({CAREERS: ld_page(pune, mumbai)}))
    assert [job.external_id for job in alone.jobs] == [stable_id("R-77", "Data Analyst", "Pune")]
    assert [job.external_id for job in both.jobs] == [
        stable_id("R-77", "Data Analyst", "Pune"),
        stable_id("R-77", "Data Analyst", "Mumbai"),
    ]


def test_generic_url_on_job_pages_uses_the_job_page(cfg: SourcesConfig) -> None:
    """Job pages whose JSON-LD points at the careers page get the job page as link and URL."""
    names = ("data-analyst", "data-engineer", "ml-engineer")
    jobs = [f"https://www.zenith.test/jobs/{name}" for name in names]
    responses: dict[str, FetchResult | Exception] = {
        CAREERS: html_result("listing_generic_links.html")
    }
    responses |= {url: html_result("job_detail_generic_url.html", url) for url in jobs}
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert [job.external_id for job in result.jobs] == [
        stable_id(f"/jobs/{name}", "Data Role", "Pune, IN") for name in names
    ]
    assert [job.url for job in result.jobs] == jobs
    assert result.complete and result.skipped_invalid == 0


def test_a_job_page_id_comes_from_the_link_followed_not_the_redirect(cfg: SourcesConfig) -> None:
    link = "https://www.zenith.test/jobs/data-analyst"
    body = '<main><a href="/jobs/data-analyst">Data Analyst</a></main>'
    page = (
        '<script type="application/ld+json">{"@type":"JobPosting","title":"Data Analyst"}</script>'
    )
    ids = set()
    for final in (link, "https://zenith.test/jobs/data-analyst/", "https://apply.zenith.test/r/9"):
        getter = FakeGetter({CAREERS: html_result(body), link: html_result(page, final)})
        ids.add(source(cfg).fetch(SPEC, getter).jobs[0].external_id)
    assert ids == {stable_id("/jobs/data-analyst", "Data Analyst", "")}


def test_a_text_job_and_a_posting_that_share_a_link_are_both_kept(cfg: SourcesConfig) -> None:
    """A JSON-LD job whose own URL is the link of another (text) job is another posting."""
    text_job = "https://www.zenith.test/jobs/data-analyst-pune"
    ld_job = "https://careers.zenith.test/jobs/ml-engineer"
    clash = (
        '<script type="application/ld+json">{"@type":"JobPosting",'
        f'"title":"Machine Learning Engineer","url":"{text_job}"}}</script>'
    )
    responses = listing()
    responses[ld_job] = html_result(clash, ld_job)
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert [job.title for job in result.jobs] == ["Data Analyst", "Machine Learning Engineer"]
    assert result.skipped_invalid == 0 and result.complete and result.error_kind is None


def test_expired_posting_without_id_is_seen_under_its_own_id(cfg: SourcesConfig) -> None:
    old = '{"@type":"JobPosting","title":"Data Analyst","validThrough":"2020-01-01"}'
    new = '{"@type":"JobPosting","title":"Data Scientist"}'
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: ld_page(old, new)}))
    assert result.skipped_expired == 1 and len(result.jobs) == 1
    assert result.seen_external_ids == {
        stable_id("", "Data Analyst", ""),
        stable_id("", "Data Scientist", ""),
    }


# ------------------------------------------------- B3: a JSON-LD url urlsplit cannot read


# Links that cleaning at the door (ADR-012 point 8) cannot repair: a control character is removed
# there, so such a link is read; these stay unreadable.
STILL_BAD_LINKS = [*BRACKET_LINKS, *PORT_AND_HOST_LINKS, *ODD_HOST_LINKS]


@pytest.mark.parametrize("bad", STILL_BAD_LINKS)
def test_one_unreadable_json_ld_url_costs_only_that_posting(cfg: SourcesConfig, bad: str) -> None:
    good = {"@type": "JobPosting", "title": "Data Analyst", "identifier": "A-1", "url": "/jobs/a"}
    broken = {"@type": "JobPosting", "title": "Data Engineer", "identifier": "A-2", "url": bad}
    page = ld_page(json.dumps(good), json.dumps(broken))
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: page}))
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.skipped_invalid == 1
    assert stable_id("A-2", "Data Engineer", "") in result.seen_external_ids


@pytest.mark.parametrize("bad", BRACKET_LINKS)
def test_an_unreadable_json_ld_url_on_a_job_page_costs_only_that_posting(
    cfg: SourcesConfig, bad: str
) -> None:
    responses = listing()
    ld_job = "https://careers.zenith.test/jobs/ml-engineer"
    broken = {"@type": "JobPosting", "title": "Machine Learning Engineer", "url": bad}
    responses[ld_job] = html_result(ld_page(json.dumps(broken)).text(), ld_job)
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.skipped_invalid == 1


@pytest.mark.parametrize("bad", BRACKET_LINKS)
def test_a_final_page_url_urlsplit_cannot_read_is_never_internal(
    cfg: SourcesConfig, bad: str
) -> None:
    body = '<main><a href="/jobs/x1">Data Analyst</a></main>'
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result(body, url=bad)}))
    assert result.error_kind == "needs_browser" and not result.jobs


# ------------------------------------------- SRC-3, N2: hiring systems we do not read


NOT_READ_CAREERS = {
    "workday wd1": ("workday", "https://kestrel.wd1.myworkdayjobs.com/en-US/External"),
    "workday wd3": ("workday", "https://kestrel.wd3.myworkdayjobs.com/en-US/External"),
    "workday wd5": ("workday", "https://kestrel.wd5.myworkdayjobs.com/Careers"),
    "myworkday wd5": ("workday", "https://wd5.myworkday.com/kestrel/d/inst/1$9/jobs.htmld"),
    "myworkdaysite": ("workday", "https://wd3.myworkdaysite.com/recruiting/kestrel/External"),
    "keka": ("keka", "https://kestrel.keka.com/careers"),
    "darwinbox": ("darwinbox", "https://kestrel.darwinbox.in/ms/candidate/careers"),
    "smartrecruiters": ("smartrecruiters", "https://careers.smartrecruiters.com/KestrelLabs"),
    "ideographic dot": ("workday", "https://kestrel.wd1.myworkdayjobs。com/External"),
    "full-width dot": ("workday", "https://kestrel.wd1.myworkdayjobs．com/External"),
    "half-width dot": ("keka", "https://kestrel.keka｡com/careers"),
    "full-width letters": ("keka", "https://kestrel.ＫＥＫＡ.com/careers"),
    "upper case, trailing dot": ("darwinbox", "https://KESTREL.DarwinBox.IN./careers"),
}


@pytest.mark.parametrize(("system", "url"), NOT_READ_CAREERS.values(), ids=NOT_READ_CAREERS)
def test_careers_url_on_a_system_we_do_not_read_is_never_fetched(
    cfg: SourcesConfig, system: str, url: str
) -> None:
    spec = CompanySpec(company_id=7, slug="kestrel", name="Kestrel Labs", careers_url=url)
    getter = FakeGetter({})  # any request would fail the read with "internal"
    result = source(cfg).fetch(spec, getter)
    assert getter.calls == [] and result.pages_fetched == 0
    assert not result.jobs and not result.complete
    assert result.error_kind == "not_read_system"  # not no_jobs_found or needs_browser
    assert result.detected is not None and result.detected.system == system
    assert link_of(result.detected) == url
    company = Company(user_id=1, slug="kestrel", name="Kestrel Labs", careers_url=url)
    record_check(company, result, datetime(2026, 12, 19, tzinfo=UTC))
    assert company.check_status == "needs_manual_check"
    assert company.detected_system == system


def test_careers_url_that_redirects_onto_workday_is_not_read(cfg: SourcesConfig) -> None:
    workday = "https://zenith.wd3.myworkdayjobs.com/External"
    moved = html_result('<a href="/jobs/data-analyst">Data Analyst</a>', url=workday)
    getter = FakeGetter({CAREERS: moved})
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and result.pages_fetched == 1
    assert result.error_kind == "not_read_system" and not result.jobs and not result.complete
    assert result.detected is not None and result.detected.system == "workday"
    assert link_of(result.detected) == workday


JOB_PAGE_TARGETS = [target for _, target in NOT_READ_CAREERS.values()][:8]


@pytest.mark.parametrize("target", JOB_PAGE_TARGETS)
def test_a_job_link_that_lands_on_a_system_we_do_not_read_is_not_read(
    cfg: SourcesConfig, target: str
) -> None:
    """SRC-3: the page after the redirect is not read, nothing closes, the owner is told."""
    moved = "https://www.zenith.test/jobs/ml-engineer"
    text = "https://www.zenith.test/jobs/data-analyst-pune"
    body = (
        '<main><a href="/jobs/ml-engineer">Machine Learning Engineer</a>'
        '<a href="/jobs/data-analyst-pune">Data Analyst</a></main>'
    )
    posting = '{"@type":"JobPosting","title":"Machine Learning Engineer","identifier":"W-1"}'
    getter = FakeGetter(
        {
            CAREERS: html_result(body),
            moved: html_result(ld_page(posting).text(), url=target),
            text: html_result("job_detail_text.html", text),
        }
    )
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, moved, text] and result.pages_fetched == 3
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert not result.complete and result.error_kind == "not_read_system"
    expected = NOT_READ_CAREERS[next(k for k, v in NOT_READ_CAREERS.items() if v[1] == target)][0]
    assert result.detected is not None and result.detected.system == expected
    assert link_of(result.detected) == target
    company = Company(user_id=1, slug="zenith", name="Zenith Retail", careers_url=CAREERS)
    record_check(company, result, datetime(2026, 12, 20, tzinfo=UTC))
    assert company.check_status == "needs_manual_check"


def test_every_job_link_landing_on_workday_gives_not_read_system(cfg: SourcesConfig) -> None:
    body = '<main><a href="/jobs/ml-engineer">Machine Learning Engineer</a></main>'
    moved = "https://www.zenith.test/jobs/ml-engineer"
    getter = FakeGetter(
        {
            CAREERS: html_result(body),
            moved: html_result("<main>x</main>", url="https://zenith.wd1.myworkdayjobs.com/j/1"),
        }
    )
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "not_read_system" and not result.jobs and not result.complete
    assert result.detected is not None and result.detected.system == "workday"


# Contract change (T5, design 3.5): kestrel.teamtailor.com/jobs and apply.workable.com/kestrel/
# are boards we read now; they delegate (test below). The other hosted systems are still pages.
HOSTED_SYSTEMS = {
    "recruitee": "https://kestrel.recruitee.com/",
    "freshteam": "https://kestrel.freshteam.com/jobs",
    "zohorecruit": "https://kestrel.zohorecruit.in/jobs/Careers",
    "successfactors": "https://career5.successfactors.eu/career?company=kestrel",
    "taleo": "https://kestrel.taleo.net/careersection/2/jobsearch.ftl",
    "icims": "https://careers-kestrel.icims.com/jobs",
    "oraclecloud": "https://kestrel.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience",
    "phenom": "https://kestrel.phenompeople.com/careers",
    "eightfold": "https://kestrel.eightfold.ai/careers",
}


@pytest.mark.parametrize(("system", "url"), HOSTED_SYSTEMS.items())
def test_other_hosted_systems_are_read_like_any_careers_page(
    cfg: SourcesConfig, system: str, url: str
) -> None:
    """N2: ADR-012 point 8 refuses only Workday, SmartRecruiters, Keka and Darwinbox."""
    spec = CompanySpec(slug="kestrel", name="Kestrel Labs", careers_url=url)
    posting = '{"@type":"JobPosting","title":"Data Analyst","identifier":"DA-1"}'
    getter = FakeGetter({url: html_result(ld_page(posting).text(), url=url)})
    result = source(cfg).fetch(spec, getter)
    assert getter.calls == [url]
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.error_kind is None and result.complete
    assert result.detected is not None and result.detected.system == system


NEW_BOARDS = {
    "pinpoint": ("https://kestrel.pinpointhq.com/", "kestrel"),
    "teamtailor": ("https://kestrel.teamtailor.com/jobs", "kestrel.teamtailor.com"),
    "workable": ("https://apply.workable.com/kestrel/", "kestrel"),
}


@pytest.mark.parametrize(("system", "url", "token"), [(k, *v) for k, v in NEW_BOARDS.items()])
@pytest.mark.parametrize("where", ["careers url", "link on the page"])
def test_a_careers_page_on_or_linking_a_new_board_delegates_to_its_adapter(
    cfg: SourcesConfig, system: AtsKind, url: str, token: str, where: str
) -> None:
    """AC 15: a page that is, or links to exactly one, Pinpoint, Teamtailor or Workable board
    goes to that adapter with the board's token; the page itself is read once."""
    page = url if where == "careers url" else CAREERS
    spec = CompanySpec(slug="kestrel", name="Kestrel Labs", careers_url=page)
    body = "<main>Jobs</main>" if where == "careers url" else f'<a href="{url}">Jobs</a>'
    adapter = FakeAdapter(system, SourceResult(complete=True, pages_fetched=1))
    getter = FakeGetter({page: html_result(body, url=page)})
    result = source(cfg, {system: adapter}).fetch(spec, getter)
    assert getter.calls == [page]
    assert [(s.ats, s.ats_token) for s in adapter.specs] == [(system, token)]
    assert result.complete and result.pages_fetched == 2
    assert result.detected == DetectedBoard(system=system, token=token)


ATS = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "ats"
WORKABLE_WWW = "https://www.workable.com/api/accounts/kestrel-labs?details=true"
WORKABLE_APPLY = "https://apply.workable.com/api/v1/widget/accounts/kestrel-labs?details=true"
REAL_BOARDS: dict[str, tuple[str, str, Callable[[FakeSite], None]]] = {
    "pinpoint": (
        "https://lumenridge.pinpointhq.com/",
        "lumenridge",
        lambda site: site.add(
            "https://lumenridge.pinpointhq.com/postings.json",
            content=(ATS / "pinpoint_board.json").read_bytes(),
            headers={"content-type": "application/json"},
        ),
    ),
    "teamtailor": (
        "https://kestrel.teamtailor.com/jobs",
        "kestrel.teamtailor.com",
        lambda site: site.add(
            "https://kestrel.teamtailor.com/jobs.rss?per_page=100&offset=0",
            content=(ATS / "teamtailor_board.xml").read_bytes(),
            headers={"content-type": "application/rss+xml"},
        ),
    ),
    "workable": (
        "https://apply.workable.com/kestrel-labs/",
        "kestrel-labs",
        lambda site: (
            site.add(WORKABLE_WWW, status_code=302, headers={"location": WORKABLE_APPLY}),
            site.add(
                WORKABLE_APPLY,
                content=(ATS / "workable_account.json").read_bytes(),
                headers={"content-type": "application/json"},
            ),
        ),
    ),
}


@pytest.mark.parametrize("system", REAL_BOARDS)
def test_the_real_registry_reads_a_new_board_linked_from_a_careers_page(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient, system: str
) -> None:
    """Design 8.3 Done: delegation to the three new adapters works from a careers page, through
    build_sources and the PoliteClient (which honours each adapter's stay)."""
    link, token, serve_feed = REAL_BOARDS[system]
    fake_site.add(
        CAREERS,
        text=f'<main><a href="{link}">Open roles</a></main>',
        headers={"content-type": "text/html"},
    )
    serve_feed(fake_site)
    careers = build_sources(cfg, lambda title: True)["careers_page"]
    result = careers.fetch(SPEC, make_client())
    assert result.error_kind is None and result.complete and result.jobs
    assert {(job.source_kind, job.source_key) for job in result.jobs} == {(system, token)}
    assert result.detected == DetectedBoard(system=system, token=token)
    assert CAREERS in fake_site.urls() and link not in fake_site.urls()  # board page not read


def test_a_job_link_that_lands_on_another_hosted_system_is_read(cfg: SourcesConfig) -> None:
    body = '<main><a href="/jobs/ml-engineer">Machine Learning Engineer</a></main>'
    moved = "https://www.zenith.test/jobs/ml-engineer"
    target = "https://zenith.teamtailor.com/jobs/1-ml-engineer"
    getter = FakeGetter(
        {CAREERS: html_result(body), moved: html_result("job_detail_jsonld.html", target)}
    )
    result = source(cfg).fetch(SPEC, getter)
    assert [job.title for job in result.jobs] == ["Machine Learning Engineer"]
    assert result.error_kind is None and result.complete


LOOK_ALIKES = [
    "https://notmyworkdayjobs.com/careers",
    "https://myworkdayjobs.com.kestrel.example/careers",
    "https://www.kestrel-keka.com/careers",
    "https://keka.com.kestrel.example/jobs",
    "https://smartrecruiters.kestrel.example/jobs",
    "https://kestrel.example/careers/workday",
]


@pytest.mark.parametrize("url", LOOK_ALIKES)
def test_look_alike_hosts_are_read(cfg: SourcesConfig, url: str) -> None:
    spec = CompanySpec(slug="kestrel", name="Kestrel Labs", careers_url=url)
    posting = '{"@type":"JobPosting","title":"Data Analyst","identifier":"DA-1"}'
    getter = FakeGetter({url: html_result(ld_page(posting).text(), url=url)})
    result = source(cfg).fetch(spec, getter)
    assert getter.calls == [url] and [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.error_kind is None


# ------------------------------------- B9 and N1 through the real pipeline and store


KESTREL = {
    "name": "Kestrel Labs",
    "slug": "kestrel-labs",
    "careers_url": "https://kestrel.example/careers",
}
KESTREL_URL = KESTREL["careers_url"]
T0 = datetime(2026, 12, 16, 2, 0, tzinfo=UTC)


@pytest.fixture
def site() -> SiteGetter:
    return SiteGetter()


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """A SQLite file database in tmp_path with every table and the default user."""
    made = create_db_engine(f"sqlite:///{tmp_path / 'jobs.db'}")
    Base.metadata.create_all(made)
    with SessionLocal(bind=made) as db:
        db.add(User(id=USER_ID, display_name="Asha Mehta"))
        db.commit()
    yield made
    made.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with SessionLocal(bind=engine) as db:
        yield db


@pytest.fixture
def pipeline(engine: Engine, site: SiteGetter) -> Run:
    """pipeline(cfg): one run of the real pipeline on the fake site; one hour passes after it."""
    clock = FakeClock(T0)

    def _run(cfg: PipelineConfig) -> RunSummary:
        summary = run_pipeline(factory(engine), cfg, site, clock, user_id=USER_ID)
        clock.advance(3600)
        return summary

    return _run


def kposting(title: str, city: str = "Pune", **extra: Any) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": title,
        "description": f"<p>Made-up work for a {title} at Kestrel Labs in {city}.</p>",
        "validThrough": "2099-01-01",
        "jobLocation": {"address": {"addressLocality": city, "addressCountry": "IN"}},
        **extra,
    }


def serve(getter: SiteGetter, *postings: dict[str, Any], final: str = KESTREL_URL) -> None:
    body = jsonld_page(*postings).encode()
    getter.routes[KESTREL_URL] = FetchResult(
        url=final, status=200, content_type="text/html", body=body
    )


Row = tuple[int, str, list[str], str, datetime, list[tuple[str, bool]]]


def rows(session: Session) -> dict[int, Row]:
    """Every stored job: id, title, cities, status, first seen, [(source id, open)]."""
    session.expire_all()
    found: dict[int, Row] = {}
    for job in session.scalars(select(Job).order_by(Job.id)):
        links = [(item.external_id, item.closed_at is None) for item in job.sources]
        found[job.id] = (job.id, job.title, list(job.cities), job.status, job.first_seen_at, links)
    return found


R77 = {"identifier": {"@type": "PropertyValue", "value": "R-77"}, "url": "/careers/r-77"}


def test_a_second_city_added_to_a_requisition_keeps_the_first_job(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """N1: 1 posting, then 2 (R-77 also in Mumbai), then 1 again. The Pune job keeps its row,
    id and first-seen date and is never closed; the Mumbai job closes after two full reads."""
    cfg = make_cfg([KESTREL])
    serve(site, kposting("Data Analyst", "Pune", **R77))
    pipeline(cfg)
    (pune,) = rows(session).values()
    for _ in range(3):
        serve(
            site,
            kposting("Data Analyst", "Pune", **R77),
            kposting("Data Analyst", "Mumbai", **R77),
        )
        pipeline(cfg)
        now = rows(session)
        assert now[pune[0]] == pune and len(now) == 2
    mumbai = next(row for row in now.values() if row[0] != pune[0])
    assert mumbai[2] == ["Mumbai"] and mumbai[3] == "open"
    for step in range(3):
        serve(site, kposting("Data Analyst", "Pune", **R77))
        summary = pipeline(cfg)
        now = rows(session)
        assert now[pune[0]] == pune
        assert now[mumbai[0]][3] == ("open" if step == 0 else "closed")
        assert summary.totals["new"] == 0


SHAPE_EXTRAS: dict[str, dict[str, Any]] = {
    "constant identifier": {"identifier": {"@type": "PropertyValue", "value": "Kestrel"}},
    "generic apply url": {"url": "/careers/apply"},
    "url of the listing": {"url": KESTREL_URL},
    "no id and no url": {},
}


@pytest.mark.parametrize("extra", SHAPE_EXTRAS.values(), ids=SHAPE_EXTRAS)
def test_a_page_that_drops_to_one_posting_never_turns_one_job_into_another(
    pipeline: Run, site: SiteGetter, session: Session, extra: dict[str, Any]
) -> None:
    """B9: 2 postings, then 1 (three runs), then another one. No stored row changes title, and
    the posting left keeps its row."""
    cfg = make_cfg([KESTREL])
    serve(site, kposting("Data Analyst", **extra), kposting("Data Scientist", **extra))
    pipeline(cfg)
    first = {row[1]: row for row in rows(session).values()}
    for _ in range(3):
        serve(site, kposting("Data Analyst", **extra))
        pipeline(cfg)
    now = rows(session)
    assert now[first["Data Analyst"][0]] == first["Data Analyst"]
    assert now[first["Data Scientist"][0]][3] == "closed"
    serve(site, kposting("Machine Learning Engineer", **extra))
    pipeline(cfg)
    now = rows(session)
    assert {row[0]: row[1] for row in now.values() if row[0] in (r[0] for r in first.values())} == {
        row[0]: row[1] for row in first.values()
    }
    (ml,) = (row for row in now.values() if row[1] == "Machine Learning Engineer")
    assert ml[3] == "open" and ml[0] not in {row[0] for row in first.values()}


LISTING_SPELLINGS = [
    KESTREL_URL,
    "https://www.kestrel.example/careers",
    "https://kestrel.example/careers/?lang=en",
    "http://kestrel.example/careers",
    "https://jobs.kestrel.example/en/openings",
]


def test_the_spelling_of_the_listing_url_never_changes_a_job(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """With and without www, with a query, before and after a redirect: the same three rows."""
    cfg = make_cfg([KESTREL])
    postings = (
        kposting("Data Analyst", url=KESTREL_URL),
        kposting("Data Scientist", url="#open"),
        kposting("Data Engineer"),
    )
    serve(site, *postings)
    pipeline(cfg)
    first = rows(session)
    assert len(first) == 3
    for final in LISTING_SPELLINGS[1:] * 2:
        serve(site, *postings, final=final)
        summary = pipeline(cfg)
        assert rows(session) == first
        assert summary.totals["new"] == 0 and summary.totals["closed"] == 0


def test_an_edited_title_is_a_new_posting_and_the_job_stays_visible(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """The id comes from the title too, so an edit gives a new id (ADR-013 point 3)."""
    cfg = make_cfg([KESTREL])
    serve(site, kposting("Data Analyst", **R77))
    pipeline(cfg)
    (old,) = rows(session).values()
    for _ in range(3):
        serve(site, kposting("Data Analyst, Payments", **R77))
        pipeline(cfg)
    now = rows(session)
    ids = {source_id for row in now.values() for source_id, _ in row[5]}
    assert old[5][0][0] in ids and len(ids) == 2
    assert [row[1] for row in now.values() if row[3] == "open"] == ["Data Analyst, Payments"]
    assert all(
        not is_open for row in now.values() for sid, is_open in row[5] if sid == old[5][0][0]
    )


# ------------------------------------- N6: step 3 and step 4 both run, always


FEATURED_LINKS = [
    f"https://www.zenith.test/jobs/{name}"
    for name in ("data-analyst", "data-engineer", "ml-engineer", "analytics-engineer", "bi-analyst")
]
FEATURED = "https://www.zenith.test/jobs/data-scientist-featured"


def roles(title: str) -> bool:
    """The owner's real role filter (config/roles.yaml), as the pipeline passes it."""
    return role_family(title, load_roles_config()) is not None


def featured_site(
    cfg_page: str = "listing_featured_jsonld.html",
) -> dict[str, FetchResult | Exception]:
    responses: dict[str, FetchResult | Exception] = {CAREERS: html_result(cfg_page)}
    for url in FEATURED_LINKS:
        name = url.rsplit("/", 1)[1].replace("-", " ").title()
        responses[url] = html_result(f"<main><h1>{name}</h1><p>Made-up work.</p></main>", url)
    return responses


def test_job_links_are_read_even_when_the_page_has_a_json_ld_posting(cfg: SourcesConfig) -> None:
    """N6: one featured JSON-LD posting plus five job links gives six jobs and a complete read.
    The featured posting's own link is not opened again: one job, not two."""
    getter = FakeGetter(featured_site())
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert result.error_kind is None and result.complete
    assert getter.calls == [CAREERS, *FEATURED_LINKS]  # FEATURED is covered by its posting
    assert [job.title for job in result.jobs] == [
        "Data Scientist",
        "Data Analyst",
        "Data Engineer",
        "Machine Learning Engineer",
        "Analytics Engineer",
        "BI Analyst",
    ]
    assert result.jobs[0].url == FEATURED and result.jobs[0].location_raw == "Pune, IN"
    assert result.seen_external_ids == {job.external_id for job in result.jobs}
    assert result.pages_fetched == 6


def test_a_link_covered_by_a_posting_in_another_spelling_is_not_opened(cfg: SourcesConfig) -> None:
    posting = (
        '{"@type":"JobPosting","title":"Data Scientist",'
        '"url":"https://zenith.test/jobs/data-scientist-featured?utm_source=home"}'
    )
    body = ld_page(posting).text() + '<a href="/jobs/data-scientist-featured">Data Scientist</a>'
    getter = FakeGetter({CAREERS: html_result(body)})
    result = source(cfg).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and len(result.jobs) == 1 and result.complete


def test_a_failing_job_link_next_to_a_posting_makes_the_read_incomplete(
    cfg: SourcesConfig,
) -> None:
    responses = featured_site()
    responses[FEATURED_LINKS[2]] = FetchError("timeout")
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, FakeGetter(responses))
    assert not result.complete and result.error_kind is None
    assert len(result.jobs) == 5


def test_postings_and_more_links_than_the_page_limit_is_incomplete(cfg: SourcesConfig) -> None:
    capped = cfg.model_copy(
        update={
            "careers_page": cfg.careers_page.model_copy(update={"max_job_pages_per_company": 3})
        }
    )
    getter = FakeGetter(featured_site())
    result = CareersPageSource(capped, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, *FEATURED_LINKS[:3]]
    assert not result.complete and result.error_kind is None and len(result.jobs) == 4


ZENITH_SEED = {"name": "Zenith Retail", "slug": "zenith", "careers_url": CAREERS}


def serve_site(getter: SiteGetter, responses: dict[str, FetchResult | Exception]) -> None:
    getter.routes.clear()
    for url, answer in responses.items():
        assert isinstance(answer, FetchResult | FetchError)
        getter.routes[url] = answer


def open_titles(session: Session) -> list[str]:
    return sorted(row[1] for row in rows(session).values() if row[3] == "open")


def test_one_featured_posting_and_five_job_links_close_nothing_over_three_runs(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    cfg = make_cfg([ZENITH_SEED])
    live = sorted(
        ["Data Scientist", "Data Analyst", "Data Engineer", "Machine Learning Engineer",
         "Analytics Engineer", "BI Analyst"]
    )  # fmt: skip
    first: dict[int, Row] = {}
    for _ in range(3):
        serve_site(site, featured_site())
        summary = pipeline(cfg)
        assert summary.totals["closed"] == 0
        assert open_titles(session) == live
        first = first or rows(session)
        assert rows(session) == first  # no row changes or gets a second one


def test_a_featured_json_ld_posting_that_appears_never_closes_the_link_jobs(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """QC round 3, B9 reviewer v9: run 1 has only job links; from run 2 the page adds one
    featured JSON-LD posting. The link job is still live and must stay open."""
    cfg = make_cfg([ZENITH_SEED])
    link = "https://www.zenith.test/careers/jobs/data-analyst"
    links = '<a href="/careers/jobs/data-analyst">Data Analyst</a>'
    featured = jsonld_page(kposting("Data Scientist", url="/careers/jobs/ds-9"))
    for step in range(4):
        site.html(link, "<main>Data Analyst at Zenith. Made-up text.</main>")
        page = featured.replace("<body></body>", f"<body>{links}</body>") if step else links
        site.html(CAREERS, page)
        pipeline(cfg)
    assert open_titles(session) == ["Data Analyst", "Data Scientist"]


# ------------------------------------- not-read systems: one rule, with the link


ON_PAGE = {
    "workday link": (
        '<a href="https://zenith.wd3.myworkdayjobs.com/External">Search all jobs</a>',
        "workday",
        "https://zenith.wd3.myworkdayjobs.com/External",
    ),
    "keka iframe": (
        '<iframe src="https://zenith.keka.com/careers"></iframe>',
        "keka",
        "https://zenith.keka.com/careers",
    ),
    "smartrecruiters widget": (
        '<script src="//careers.smartrecruiters.com/ZenithRetail/widget.js"></script>',
        "smartrecruiters",
        "https://careers.smartrecruiters.com/ZenithRetail/widget.js",
    ),
    "darwinbox button": (
        '<a class="btn" href="https://zenith.darwinbox.in/ms/candidate/careers">Openings</a>',
        "darwinbox",
        "https://zenith.darwinbox.in/ms/candidate/careers",
    ),
}
LONG_TEXT = "<p>" + "Zenith Retail builds tools for shop owners across India. " * 12 + "</p>"


@pytest.mark.parametrize(("html", "system", "link"), ON_PAGE.values(), ids=ON_PAGE)
@pytest.mark.parametrize("text", [LONG_TEXT, ""], ids=["readable", "short"])
def test_a_page_that_links_to_or_embeds_a_system_we_do_not_read_names_it(
    cfg: SourcesConfig, html: str, system: str, link: str, text: str
) -> None:
    """Never no_jobs_found or needs_browser: the jobs are on that system (real run 1, group b)."""
    getter = FakeGetter({CAREERS: html_result(f"<main><h1>Careers</h1>{text}{html}</main>")})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "not_read_system" and not result.complete and not result.jobs
    assert result.detected is not None and result.detected.system == system
    assert link_of(result.detected) == link
    assert getter.calls == [CAREERS]
    company = Company(user_id=1, slug="zenith", name="Zenith Retail", careers_url=CAREERS)
    record_check(company, result, datetime(2026, 12, 21, tzinfo=UTC))
    assert company.check_status == "needs_manual_check" and company.detected_system == system


def test_a_workday_link_beats_a_hosted_system_we_read(cfg: SourcesConfig) -> None:
    """Contract change (T5, design 3.5 and Q17): the hosted link is a recruitee page now, a
    system read as a page; a Teamtailor link is a board, which wins (next test)."""
    body = (
        '<a href="https://zenith.recruitee.com/">Teams</a>'
        '<a href="https://zenith.wd1.myworkdayjobs.com/Careers">Jobs</a>'
    )
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: html_result(body)}))
    assert result.error_kind == "not_read_system"
    assert result.detected is not None and result.detected.system == "workday"


def test_a_teamtailor_board_and_a_workday_link_delegate_to_teamtailor(cfg: SourcesConfig) -> None:
    """Design 3.5 / Q17: a board with a token wins over a not-read link, as for Greenhouse."""
    body = (
        '<a href="https://zenith.teamtailor.com/jobs">Teams</a>'
        '<a href="https://zenith.wd1.myworkdayjobs.com/Careers">Jobs</a>'
    )
    adapter = FakeAdapter("teamtailor")
    result = source(cfg, {"teamtailor": adapter}).fetch(
        SPEC, FakeGetter({CAREERS: html_result(body)})
    )
    assert [(s.ats, s.ats_token) for s in adapter.specs] == [
        ("teamtailor", "zenith.teamtailor.com")
    ]
    assert result.error_kind is None
    assert result.detected == DetectedBoard(system="teamtailor", token="zenith.teamtailor.com")


# ------------------------------------- one board per page (design 3.5, review T B4)

TWO_BOARDS = {
    "teamtailor and pinpoint": (
        '<a href="https://kestrel.teamtailor.com/jobs">Jobs</a>'
        '<a href="https://lumenridge.pinpointhq.com/">Our client Lumen Ridge</a>',
        "teamtailor",
    ),
    "two greenhouse boards": (
        '<a href="https://boards.greenhouse.io/zenith">Jobs</a>'
        '<a href="https://boards.greenhouse.io/zenithlabs">Sister company</a>',
        "greenhouse",
    ),
    "lever global and eu": (
        '<a href="https://jobs.lever.co/zenith">Jobs</a>'
        '<a href="https://jobs.eu.lever.co/zenith">EU jobs</a>',
        "lever",
    ),
    "workable and ashby": (
        '<a href="https://apply.workable.com/zenith/">Jobs</a>'
        '<script src="https://jobs.ashbyhq.com/zenith/embed"></script>',
        "workable",
    ),
}


@pytest.mark.parametrize(("html", "first"), TWO_BOARDS.values(), ids=TWO_BOARDS)
def test_a_page_linking_two_boards_delegates_to_none_and_saves_none(
    cfg: SourcesConfig, html: str, first: str
) -> None:
    """AC 15: two different boards on one page (a sister company, a client) -> the page is read
    as a page, no adapter is asked, and record_check saves no board."""
    adapters: dict[AtsKind, Source] = {
        kind: FakeAdapter(kind)
        for kind in ("greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable")
    }
    body = f"<main><h1>Careers</h1>{html}</main>"
    getter = FakeGetter({CAREERS: html_result(body)})
    result = source(cfg, adapters).fetch(SPEC, getter)
    assert all(not adapter.specs for adapter in adapters.values())  # type: ignore[attr-defined]
    assert getter.calls == [CAREERS]
    assert result.detected == DetectedBoard(system=first)  # named, no token
    company = Company(user_id=1, slug="zenith", name="Zenith Retail", careers_url=CAREERS)
    record_check(company, result, datetime(2026, 12, 24, tzinfo=UTC))
    assert (company.ats, company.ats_token) == (None, None)
    assert company.detected_system == first


def test_the_same_board_linked_twice_still_delegates(cfg: SourcesConfig) -> None:
    """One board in two spellings (page link and API link, other case) is one board."""
    body = (
        '<a href="https://jobs.ashbyhq.com/Zenith">Jobs</a>'
        '<script src="https://api.ashbyhq.com/posting-api/job-board/zenith"></script>'
        '<a href="https://jobs.ashbyhq.com/Zenith/9f8e7d6c-0000-1111-2222-333344445555">One</a>'
    )
    adapter = FakeAdapter("ashby")
    result = source(cfg, {"ashby": adapter}).fetch(SPEC, FakeGetter({CAREERS: html_result(body)}))
    assert [(s.ats, s.ats_token) for s in adapter.specs] == [("ashby", "Zenith")]
    assert result.detected == DetectedBoard(system="ashby", token="Zenith")


RefusedHop = NotReadSystemError  # what PoliteClient raises for a hop onto a not-read system


def test_a_careers_url_whose_redirect_the_client_refuses_names_the_hop(
    cfg: SourcesConfig,
) -> None:
    hop = "https://zenith.wd5.myworkdayjobs.com/External"
    getter = FakeGetter({CAREERS: RefusedHop("workday", hop)})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "not_read_system" and not result.complete
    assert result.pages_fetched == 1 and getter.calls == [CAREERS]
    assert result.detected is not None and result.detected.system == "workday"
    assert link_of(result.detected) == hop


def test_the_real_client_error_for_a_refused_hop_is_read(cfg: SourcesConfig) -> None:
    hop = "https://zenith.keka.com/careers"
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: NotReadSystemError("keka", hop)}))
    assert result.error_kind == "not_read_system"
    assert result.detected is not None and result.detected.system == "keka"
    assert link_of(result.detected) == hop


def test_a_not_read_error_without_details_still_needs_a_manual_check(cfg: SourcesConfig) -> None:
    getter = FakeGetter({CAREERS: FetchError("not_read_system")})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind == "not_read_system"
    assert result.detected is not None and result.detected.system == "unknown"
    assert link_of(result.detected) == CAREERS


def test_a_job_link_whose_redirect_the_client_refuses_names_the_hop(cfg: SourcesConfig) -> None:
    hop = "https://careers.smartrecruiters.com/ZenithRetail/744000001"
    responses = listing()
    responses["https://careers.zenith.test/jobs/ml-engineer"] = RefusedHop("smartrecruiters", hop)
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.error_kind == "not_read_system" and not result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.detected is not None and result.detected.system == "smartrecruiters"
    assert link_of(result.detected) == hop
    assert result.pages_fetched == 3


def test_the_first_not_read_system_met_is_the_one_named(cfg: SourcesConfig) -> None:
    responses = listing()
    finals = ("https://zenith.keka.com/careers/1", "https://zenith.wd1.myworkdayjobs.com/j/2")
    for url, final in zip(LINKS, finals, strict=True):
        responses[url] = html_result("<main>x</main>", url=final)
    result = source(cfg).fetch(SPEC, FakeGetter(responses))
    assert result.detected is not None and result.detected.system == "keka"


def test_a_careers_page_too_large_to_read_keeps_that_kind(cfg: SourcesConfig) -> None:
    """too_large is reported as it is (a manual-check kind is decided in sources/base.py)."""
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: FetchError("too_large", 200)}))
    assert result.error_kind == "too_large" and not result.complete and not result.jobs


# ------------------------------------- real run 1, group a2: careers pages misread


def test_job_links_none_for_the_owners_roles_need_a_manual_check(cfg: SourcesConfig) -> None:
    """Four job links (one Principal, which the roles exclude), none for the owner: a link that
    names a job outside the owner's roles never makes the read complete, so a person checks the
    page (short text: needs_browser) and nothing closes. Nothing is opened."""
    getter = FakeGetter({CAREERS: html_result("listing_other_roles.html")})
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert result.error_kind == "needs_browser" and not result.complete and not result.jobs
    assert getter.calls == [CAREERS] and result.pages_fetched == 1


@pytest.mark.parametrize(
    ("text", "kind"), [(LONG_TEXT, "no_jobs_found"), ("", "needs_browser")], ids=["long", "short"]
)
def test_nav_links_alone_are_not_job_links(cfg: SourcesConfig, text: str, kind: str) -> None:
    body = (
        f"<main><h1>Careers</h1>{text}<div id='root'></div>"
        '<a href="/careers/life-at-zenith">Life at Zenith</a><a href="/careers/teams">Teams</a>'
        '<a href="/careers/students">Students &amp; graduates</a>'
        '<a href="/careers/engineering">Meet our engineers</a>'
        '<a href="/careers/search">Search jobs</a></main>'
    )
    getter = FakeGetter({CAREERS: html_result(body)})
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert result.error_kind == kind and not result.complete and getter.calls == [CAREERS]


def test_a_relevant_text_of_a_link_wins_over_its_generic_text(cfg: SourcesConfig) -> None:
    link = "https://www.zenith.test/jobs/data-analyst"
    body = (
        '<a href="/jobs/data-analyst">Apply now</a><a href="/jobs/data-analyst">Data Analyst</a>'
        '<a href="/jobs/sales-executive">Apply</a>'
        '<a href="/jobs/sales-executive">Sales Executive</a>'
    )
    getter = FakeGetter(
        {CAREERS: html_result(body), link: html_result("<main><h1>Join us</h1></main>", link)}
    )
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, link]
    assert [job.title for job in result.jobs] == ["Data Analyst"] and result.complete


# ------------------------------------- N7: generic buttons are no job links

# Marketing buttons on careers pages. None names a job, so none is a job link: never opened, never
# counted. A page with only such links keeps its manual-check kind and closes nothing.
GENERIC_TEXTS = ["Learn more", "Read more", "Explore", "Know more", "here", "Apply", "View job"]
MARKETING = ("/careers/life-at-zenith", "/careers/values", "/careers/teams")


def marketing_site(text: str, button: str) -> dict[str, FetchResult | Exception]:
    body = f"<main><h1>Careers</h1>{text}<div id='root'></div>"
    body += "".join(f'<a href="{path}">{button}</a>' for path in MARKETING) + "</main>"
    responses: dict[str, FetchResult | Exception] = {CAREERS: html_result(body)}
    for path in MARKETING:
        url = f"https://www.zenith.test{path}"
        responses[url] = html_result(
            "<main><h1>Data Analyst</h1><p>Life at Zenith.</p></main>", url
        )
    return responses


@pytest.mark.parametrize("button", GENERIC_TEXTS)
@pytest.mark.parametrize(
    ("text", "kind"), [(LONG_TEXT, "no_jobs_found"), ("", "needs_browser")], ids=["long", "short"]
)
def test_a_page_with_only_generic_buttons_needs_a_manual_check(
    cfg: SourcesConfig, button: str, text: str, kind: str
) -> None:
    """N7: even when the page behind the button has a role's h1, nothing is opened or stored."""
    getter = FakeGetter(marketing_site(text, button))
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert result.error_kind == kind and not result.complete and not result.jobs
    assert getter.calls == [CAREERS] and result.pages_fetched == 1


def test_apply_buttons_under_role_headings_are_not_opened(cfg: SourcesConfig) -> None:
    """Roles named only in headings, each with an "Apply", "View job" or "Learn more" button:
    the static page names no job link, so a person checks it (round 3 behaviour)."""
    responses: dict[str, FetchResult | Exception] = {
        CAREERS: html_result("listing_apply_links.html")
    }
    slugs = (
        "key-account-manager-supply",
        "lead-human-data",
        "data-scientist-ml",
        "analytics-engineer",
    )
    for slug in slugs:
        url = f"https://www.zenith.test/careers/{slug}/"
        responses[url] = html_result("<main><h1>Data Scientist</h1></main>", url)
    getter = FakeGetter(responses)
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and not result.jobs
    assert result.error_kind == "needs_browser" and not result.complete


def test_generic_buttons_next_to_a_posting_are_not_opened(cfg: SourcesConfig) -> None:
    """E8: the careers page's own JSON-LD is read; a "Learn more" link adds nothing."""
    posting = '{"@type":"JobPosting","title":"Data Analyst","identifier":"DA-1"}'
    body = ld_page(posting).text() + '<a href="/careers/life-at-zenith">Learn more</a>'
    responses = marketing_site("", "x")
    responses[CAREERS] = html_result(body)
    getter = FakeGetter(responses)
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS] and [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.complete and result.error_kind is None and result.skipped_invalid == 0


def test_a_generic_button_does_not_count_against_the_page_limit(cfg: SourcesConfig) -> None:
    capped = cfg.model_copy(
        update={
            "careers_page": cfg.careers_page.model_copy(update={"max_job_pages_per_company": 1})
        }
    )
    body = '<a href="/jobs/a">Apply</a><a href="/jobs/b">Data Analyst</a>'
    first = "https://www.zenith.test/jobs/b"
    getter = FakeGetter({CAREERS: html_result(body), first: html_result("<main>x</main>", first)})
    result = CareersPageSource(capped, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, first]
    assert result.complete and [job.title for job in result.jobs] == ["Data Analyst"]


ZENITH = "https://www.zenith.test"
N7_LISTING = (
    "<html><body><main><h1>Open roles</h1>"
    "<a href='/careers/jobs/data-analyst'>Data Analyst</a>"
    "<a href='/careers/jobs/data-scientist'>Data Scientist</a>"
    "</main></body></html>"
)
N7_SHELL = (
    "<html><head><title>Careers</title></head><body><div id='app'></div>"
    "<section><h2>Life at Zenith</h2><a href='/careers/life-at-zenith'>Learn more</a></section>"
    "<script src='/static/app.js'></script></body></html>"
)


def test_a_redesign_to_a_javascript_shell_with_learn_more_closes_nothing(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """N7 (QC round 4): run 1 lists two jobs as links. From run 2 the jobs move behind
    JavaScript and the static page keeps one "Learn more" button. The company needs a manual
    check in every later run, and the two stored live jobs never close."""
    cfg = make_cfg([ZENITH_SEED])
    site.html(CAREERS, N7_LISTING)
    for slug, title in (("data-analyst", "Data Analyst"), ("data-scientist", "Data Scientist")):
        site.html(
            f"{ZENITH}/careers/jobs/{slug}", f"<main><h1>{title}</h1><p>Pune, India</p></main>"
        )
    pipeline(cfg)
    assert open_titles(session) == ["Data Analyst", "Data Scientist"]
    site.routes.clear()
    site.html(CAREERS, N7_SHELL)
    site.html(f"{ZENITH}/careers/life-at-zenith", "<main><h1>Data Analyst</h1></main>")
    for _ in range(4):
        summary = pipeline(cfg)
        assert summary.totals["closed"] == 0 and summary.totals["new"] == 0
        (line,) = summary.companies
        assert (line["status"], line["error_kind"]) == ("needs_check", "needs_browser")
        company = session.scalars(select(Company)).one()
        session.refresh(company)
        assert company.check_status == "needs_manual_check"
        assert open_titles(session) == ["Data Analyst", "Data Scientist"]


# ------------------------------------- job links outside the owner's roles count for nothing

# Static careers pages whose only job-like links name jobs outside the owner's roles. Such a link
# is never opened and never counted, so the read is never complete and nothing closes on a guess.
NON_ROLE_LINKS = {
    "intern and learn more": (
        '<a href="/careers/internships">Become an Intern</a>'
        '<a href="/careers/life-at-zenith">Learn more</a>'
    ),
    "other job titles": (
        '<a href="/careers/jobs/software-engineer">Software Engineer</a>'
        '<a href="/careers/jobs/sales-manager">Sales Manager</a>'
    ),
    "titles with apply buttons": (
        '<a href="/jobs/software-engineer">Software Engineer</a>'
        '<a href="/jobs/software-engineer">Apply</a>'
        '<a href="/jobs/sales-manager">Sales Manager</a>'
        '<a href="/jobs/sales-manager">Learn more</a>'
    ),
    "apply under a heading": (
        '<h3>Sales Executive</h3><a href="/jobs/sales-executive">Apply now</a>'
    ),
    "aria label": '<a href="/jobs/sales-manager" aria-label="Sales Manager"></a>',
    "nested spans": (
        '<a href="/careers/jobs/se-1"><span>Software</span> <span>Engineer</span>'
        "<span>Ahmedabad</span></a>"
    ),
}


def non_role_site(text: str, links: str) -> dict[str, FetchResult | Exception]:
    """The careers page, and a job page with a role's h1 behind every link it could open."""
    responses: dict[str, FetchResult | Exception] = {
        CAREERS: html_result(f"<main><h1>Careers</h1>{text}<div id='root'></div>{links}</main>")
    }
    for path in ("internships", "life-at-zenith", "jobs/software-engineer", "jobs/sales-manager",
                 "jobs/se-1"):  # fmt: skip
        url = f"{ZENITH}/careers/{path}"
        responses[url] = html_result("<main><h1>Data Analyst</h1></main>", url)
    for path in ("software-engineer", "sales-manager", "sales-executive"):
        url = f"{ZENITH}/jobs/{path}"
        responses[url] = html_result("<main><h1>Data Analyst</h1></main>", url)
    return responses


@pytest.mark.parametrize("links", NON_ROLE_LINKS.values(), ids=NON_ROLE_LINKS)
@pytest.mark.parametrize(
    ("text", "kind"), [(LONG_TEXT, "no_jobs_found"), ("", "needs_browser")], ids=["long", "short"]
)
def test_links_naming_only_other_jobs_need_a_manual_check(
    cfg: SourcesConfig, links: str, text: str, kind: str
) -> None:
    getter = FakeGetter(non_role_site(text, links))
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert result.error_kind == kind and not result.complete and not result.jobs
    assert getter.calls == [CAREERS] and result.pages_fetched == 1
    assert not result.seen_external_ids


def test_role_links_next_to_other_jobs_are_a_complete_read(cfg: SourcesConfig) -> None:
    """Kept: the role links are opened and stored, the other job links and buttons are not."""
    link = f"{ZENITH}/careers/jobs/data-analyst"
    body = (
        '<a href="/careers/jobs/data-analyst">Data Analyst</a>'
        + NON_ROLE_LINKS["other job titles"]
        + NON_ROLE_LINKS["titles with apply buttons"]
    )
    responses = non_role_site(LONG_TEXT, body)
    responses[link] = html_result("<main><h1>Data Analyst</h1><p>Pune</p></main>", link)
    getter = FakeGetter(responses)
    result = CareersPageSource(cfg, {}, roles).fetch(SPEC, getter)
    assert getter.calls == [CAREERS, link] and result.pages_fetched == 2
    assert result.complete and result.error_kind is None
    assert [job.title for job in result.jobs] == ["Data Analyst"]


TWO_ROLES = (
    ("data-analyst", "Data Analyst"),
    ("data-scientist", "Data Scientist"),
)


def serve_roles(getter: SiteGetter, extra: str, *jobs: tuple[str, str]) -> None:
    """The careers page with a link per role job, the extra links, and each job's own page."""
    getter.routes.clear()
    found = "".join(f"<a href='/careers/jobs/{slug}'>{title}</a>" for slug, title in jobs)
    getter.html(CAREERS, f"<main><h1>Open roles</h1>{found}{extra}</main>")
    for slug, title in jobs:
        getter.html(
            f"{ZENITH}/careers/jobs/{slug}", f"<main><h1>{title}</h1><p>Pune, India</p></main>"
        )


@pytest.mark.parametrize("links", NON_ROLE_LINKS.values(), ids=NON_ROLE_LINKS)
def test_a_redesign_to_links_naming_other_jobs_closes_nothing(
    pipeline: Run, site: SiteGetter, session: Session, links: str
) -> None:
    """Run 1 lists two role jobs. From run 2 the page only links to jobs outside the owner's
    roles (or to buttons). In every later run the company needs a manual check and the two
    stored live jobs stay open."""
    cfg = make_cfg([ZENITH_SEED])
    serve_roles(site, "", *TWO_ROLES)
    pipeline(cfg)
    assert open_titles(session) == ["Data Analyst", "Data Scientist"]
    site.routes.clear()
    for url, answer in non_role_site("", links).items():
        assert isinstance(answer, FetchResult)
        site.routes[url] = answer
    for _ in range(4):
        summary = pipeline(cfg)
        assert summary.totals["closed"] == 0 and summary.totals["new"] == 0
        (line,) = summary.companies
        assert (line["status"], line["error_kind"]) == ("needs_check", "needs_browser")
        company = session.scalars(select(Company)).one()
        session.refresh(company)
        assert company.check_status == "needs_manual_check"
        assert open_titles(session) == ["Data Analyst", "Data Scientist"]
    assert site.calls.count(CAREERS) == 5


def test_a_role_job_gone_from_a_page_with_other_role_links_still_closes(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """Kept: normal closing. The page keeps one role link (a complete read) next to links to
    other jobs; the role job that left the page closes after the miss limit, the other stays."""
    cfg = make_cfg([ZENITH_SEED])
    extra = NON_ROLE_LINKS["other job titles"] + NON_ROLE_LINKS["intern and learn more"]
    serve_roles(site, extra, *TWO_ROLES)
    pipeline(cfg)
    assert open_titles(session) == ["Data Analyst", "Data Scientist"]
    closed = []
    for _ in range(3):
        serve_roles(site, extra, TWO_ROLES[0])
        summary = pipeline(cfg)
        (line,) = summary.companies
        assert line["error_kind"] is None
        closed.append(summary.totals["closed"])
    assert closed == [0, 1, 0]
    assert open_titles(session) == ["Data Analyst"]


# ------------------------------------- one bad posting costs only that posting


def test_a_posting_whose_id_cannot_be_made_costs_only_that_posting(
    cfg: SourcesConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = careers_page.posting_id

    def posting_id(posting: dict[str, Any], **kwargs: Any) -> str:
        if posting.get("identifier") == "BAD":
            raise UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")
        return real(posting, **kwargs)

    monkeypatch.setattr(careers_page, "posting_id", posting_id)
    bad = '{"@type":"JobPosting","title":"Data Engineer","identifier":"BAD","url":"/jobs/de"}'
    good = '{"@type":"JobPosting","title":"Data Analyst","identifier":"A-1"}'
    body = ld_page(bad, good).text() + '<a href="/jobs/de">Data Engineer</a>'
    link = "https://www.zenith.test/jobs/de"
    getter = FakeGetter({CAREERS: html_result(body), link: html_result("<main>x</main>", link)})
    result = source(cfg).fetch(SPEC, getter)
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst", "Data Engineer"]
    assert result.skipped_invalid == 1


def test_a_posting_raw_job_cannot_be_made_from_costs_only_that_posting(
    cfg: SourcesConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = careers_page.posting_to_raw

    def posting_to_raw(posting: dict[str, Any], **kwargs: Any) -> RawJob | None:
        if posting.get("identifier") == "BAD":
            raise ValueError("bad text")
        return real(posting, **kwargs)

    monkeypatch.setattr(careers_page, "posting_to_raw", posting_to_raw)
    bad = '{"@type":"JobPosting","title":"Data Engineer","identifier":"BAD"}'
    good = '{"@type":"JobPosting","title":"Data Analyst","identifier":"A-1"}'
    result = source(cfg).fetch(SPEC, FakeGetter({CAREERS: ld_page(bad, good)}))
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert result.skipped_invalid == 1 and result.complete and result.error_kind is None
    assert stable_id("BAD", "Data Engineer", "") in result.seen_external_ids


def test_a_text_job_whose_id_cannot_be_made_costs_only_that_job(
    cfg: SourcesConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = careers_page.stable_id

    def stable_id_(anchor: str, title: str, location: str) -> str:
        if "pune" in anchor:
            raise UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")
        return real(anchor, title, location)

    monkeypatch.setattr(careers_page, "stable_id", stable_id_)
    result = source(cfg).fetch(SPEC, FakeGetter(listing()))
    assert [job.title for job in result.jobs] == ["Machine Learning Engineer"]
    assert result.skipped_invalid == 1 and result.complete and result.error_kind is None


# ------------------------------------- JavaScript-only systems (design 2026-12-23 section 6)

KESTREL_SPEC = CompanySpec(slug="kestrel-labs", name="Kestrel Labs", careers_url=KESTREL_URL)
JS_TEXT = "<p>" + "Kestrel Labs makes made-up sensors for farms in Pune. " * 37 + "</p>"  # 2000+
JS_MARKERS = {
    "phenom": '<script src="https://cdn.phenompeople.com/CareerConnectResources/kestrel/app.js">'
    "</script>",
    "oraclecloud": '<a href="https://ekst.fa.ap1.oraclecloud.com/hcmUI/CandidateExperience/en/'
    'sites/CX_1">Openings</a>',
    "eightfold": '<iframe src="https://kestrel.eightfold.ai/careers"></iframe>',
    "turbohire": '<a href="https://kestrel.turbohire.co/careers">Openings</a>',
}


def js_page(marker: str, text: str = JS_TEXT, extra: str = "") -> FetchResult:
    body = f"<html><body><main><h1>Careers</h1>{text}{marker}{extra}</main></body></html>"
    return html_result(body, url=KESTREL_URL)


@pytest.mark.parametrize("text", [JS_TEXT, ""], ids=["long", "short"])
@pytest.mark.parametrize("system", JS_MARKERS)
def test_a_javascript_only_page_with_no_jobs_needs_a_browser_and_names_its_system(
    cfg: SourcesConfig, system: str, text: str
) -> None:
    """Acceptance 23: needs_browser with the system named, after exactly one page request, never
    complete (nothing closes), whatever the text length."""
    assert len(JS_TEXT) > 2000
    getter = FakeGetter({KESTREL_URL: js_page(JS_MARKERS[system], text)})
    result = source(cfg).fetch(KESTREL_SPEC, getter)
    assert result.error_kind == "needs_browser" and not result.complete and not result.jobs
    assert result.detected is not None
    assert (result.detected.system, result.detected.token) == (system, None)
    assert getter.calls == [KESTREL_URL] and result.pages_fetched == 1
    company = Company(user_id=1, slug="kestrel-labs", name="Kestrel Labs", careers_url=KESTREL_URL)
    record_check(company, result, datetime(2026, 12, 24, tzinfo=UTC))
    assert company.check_status == "needs_manual_check" and company.detected_system == system


def test_the_same_long_page_without_the_system_link_has_no_jobs_found(cfg: SourcesConfig) -> None:
    """The rule keys on the system: without its link the long page is a readable empty page."""
    getter = FakeGetter({KESTREL_URL: js_page("")})
    result = source(cfg).fetch(KESTREL_SPEC, getter)
    assert result.error_kind == "no_jobs_found" and not result.complete
    assert result.detected is None and getter.calls == [KESTREL_URL]


def test_a_javascript_only_page_makes_one_request_through_the_polite_client(
    cfg: SourcesConfig, fake_site: FakeSite, make_client: MakeClient
) -> None:
    """robots.txt aside, the careers page is the only request: the system's link is not read."""
    page = js_page(JS_MARKERS["phenom"])
    fake_site.add(
        KESTREL_URL, status_code=200, text=page.text(), headers={"content-type": "text/html"}
    )
    result = source(cfg).fetch(KESTREL_SPEC, make_client())
    assert result.error_kind == "needs_browser"
    assert fake_site.urls() == ["https://kestrel.example/robots.txt", KESTREL_URL]


@pytest.mark.parametrize("system", JS_MARKERS)
def test_jobs_found_on_a_javascript_only_page_are_a_normal_read(
    cfg: SourcesConfig, system: str
) -> None:
    """The JavaScript-only name never turns a read that found jobs into needs_browser."""
    posting = json.dumps(kposting("Data Analyst"))
    marker = JS_MARKERS[system] + f'<script type="application/ld+json">{posting}</script>'
    result = source(cfg).fetch(KESTREL_SPEC, FakeGetter({KESTREL_URL: js_page(marker)}))
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst"]


def test_job_links_on_a_javascript_only_page_are_still_read(cfg: SourcesConfig) -> None:
    link = "https://kestrel.example/jobs/data-analyst-pune"
    extra = f'<a href="{link}">Data Analyst</a>'
    getter = FakeGetter(
        {
            KESTREL_URL: js_page(JS_MARKERS["eightfold"], extra=extra),
            link: html_result("<main>Made-up work at Kestrel Labs.</main>", link),
        }
    )
    result = source(cfg).fetch(KESTREL_SPEC, getter)
    assert result.error_kind is None and result.complete
    assert [job.title for job in result.jobs] == ["Data Analyst"]
    assert getter.calls == [KESTREL_URL, link]


def test_a_workday_link_on_a_javascript_only_page_is_still_not_read_system(
    cfg: SourcesConfig,
) -> None:
    """A system we do not read wins: the owner is sent to Workday, as before."""
    workday = '<a href="https://kestrel.wd3.myworkdayjobs.com/External">Jobs</a>'
    getter = FakeGetter({KESTREL_URL: js_page(JS_MARKERS["phenom"], extra=workday)})
    result = source(cfg).fetch(KESTREL_SPEC, getter)
    assert result.error_kind == "not_read_system" and not result.complete
    assert result.detected is not None and result.detected.system == "workday"
    assert getter.calls == [KESTREL_URL]


def test_a_javascript_only_page_never_closes_a_job(
    pipeline: Run, site: SiteGetter, session: Session
) -> None:
    """A job read earlier stays open through three needs_browser reads of the page."""
    cfg = make_cfg([KESTREL])
    serve(site, kposting("Data Analyst"))
    pipeline(cfg)
    (before,) = rows(session).values()
    site.routes[KESTREL_URL] = js_page(JS_MARKERS["oraclecloud"])
    for _ in range(3):
        pipeline(cfg)
    assert rows(session) == {before[0]: before} and before[3] == "open"
    company = session.scalars(select(Company)).one()
    assert (company.check_status, company.last_error_kind) == (
        "needs_manual_check",
        "needs_browser",
    )
    assert company.detected_system == "oraclecloud"
