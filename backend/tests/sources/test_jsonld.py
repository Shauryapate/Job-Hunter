"""Tests for sources/jsonld.py."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jobhunter.sources.jsonld import (
    Listing,
    is_expired,
    job_postings,
    own_url,
    posting_id,
    posting_to_raw,
    stable_id,
)
from tests.sources.test_base import BAD_LINKS, BRACKET_LINKS

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "sources" / "pages"
URL = "https://www.acme.test/careers"


def page(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8")


def convert(posting: dict[str, Any], **kw: Any) -> Any:
    args: dict[str, Any] = {
        "page_url": URL,
        "company_name": "Acme Analytics",
        "source_kind": "careers_page",
        "source_key": "www.acme.test",
        "external_id": "E1",
        "max_chars": 5000,
    }
    return posting_to_raw(posting, **(args | kw))


def test_single_posting_with_relative_url() -> None:
    found = job_postings(page("jsonld_single.html"), URL)
    assert len(found) == 1
    assert found[0]["url"] == "https://www.acme.test/careers/data-analyst"


def test_list_and_type_list() -> None:
    found = job_postings(page("jsonld_list.html"), URL)
    assert [p["title"] for p in found] == ["ML Engineer", "Backend Engineer"]


def test_graph() -> None:
    found = job_postings(page("jsonld_graph.html"), URL)
    assert [p["title"] for p in found] == ["Data Scientist"]


def test_broken_json_is_skipped() -> None:
    found = job_postings(page("jsonld_broken.html"), URL)
    assert [p["title"] for p in found] == ["Fine Analyst"]


def test_no_json_ld_and_empty_page() -> None:
    assert job_postings("<html><body>x</body></html>", URL) == []
    assert job_postings("  ", URL) == []


def test_deeply_nested_graph_is_cut() -> None:
    deep: Any = {"@type": "JobPosting", "title": "Deep"}
    for _ in range(10):
        deep = {"@graph": [deep]}
    html = f'<script type="application/ld+json">{json.dumps(deep)}</script>'
    assert job_postings(html, URL) == []


def test_conversion_of_a_full_posting() -> None:
    posting = job_postings(page("jsonld_single.html"), URL)[0]
    raw = convert(posting)
    assert raw.external_id == "E1"
    assert raw.title == "Data Analyst"
    assert raw.company_name == "Acme Analytics"
    assert raw.location_raw == "Pune, MH, IN"
    assert raw.description_text == "Build dashboards.\n• SQL\n• Python"
    assert raw.posted_at == datetime(2026, 12, 1, tzinfo=UTC)
    assert raw.employment_type == "FULL_TIME"
    assert raw.url == "https://www.acme.test/careers/data-analyst"


def test_conversion_keeps_every_place() -> None:
    posting = job_postings(page("jsonld_list.html"), URL)[1]
    raw = convert(posting)
    assert raw.url == "https://jobs.acme.test/backend"
    assert raw.location_raw == "Pune; Mumbai"


def test_remote_and_utc_time() -> None:
    raw = convert(job_postings(page("jsonld_list.html"), URL)[0])
    assert raw.workplace_hint == "remote"
    assert raw.posted_at == datetime(2026, 12, 2, 8, 30, tzinfo=UTC)
    assert raw.url == URL


def test_title_from_name() -> None:
    assert convert({"name": "Analyst"}).title == "Analyst"


@pytest.mark.parametrize(
    "posting",
    [
        {"identifier": "X"},
        {"title": "   "},
        {"title": "A", "url": "javascript:alert(1)"},
    ],
)
def test_unusable_posting_gives_none(posting: dict[str, Any]) -> None:
    assert convert(posting) is None


def test_odd_field_types_are_tolerated() -> None:
    raw = convert(
        {
            "title": "A",
            "description": 12,
            "datePosted": "yesterday",
            "jobLocation": [3, {"address": "Pune, India"}, {"address": 5}],
            "employmentType": "FULL_TIME",
            "hiringOrganization": 7,
        }
    )
    assert raw.description_text == "" and raw.posted_at is None
    assert raw.location_raw == "Pune, India"
    assert raw.company_name == "7"


def test_naive_time_is_utc_and_bad_date_is_none() -> None:
    assert convert({"title": "A", "datePosted": "2026-12-01T10:00:00"}).posted_at == datetime(
        2026, 12, 1, 10, tzinfo=UTC
    )
    assert convert({"title": "A", "datePosted": "2026-99-99"}).posted_at is None


NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("valid_through", "expired"),
    [
        ("2020-01-31", True),
        ("2026-12-15", True),
        ("2026-12-16", False),  # a plain date holds through the whole day
        ("2026-12-17", False),
        ("2026-12-16T11:00:00Z", True),
        ("2026-12-16T13:00:00Z", False),
        ("2026-12-16T11:00:00", True),
        ("soon", False),
        (None, False),
    ],
)
def test_is_expired(valid_through: str | None, expired: bool) -> None:
    posting = {} if valid_through is None else {"validThrough": valid_through}
    assert is_expired(posting, NOW) is expired


def test_is_expired_defaults_to_now() -> None:
    assert is_expired({"validThrough": "2000-01-01"})
    assert not is_expired({"validThrough": "2999-01-01"})


# ------------------------------------------------------------- bad values never raise (B3)


def ld_html(*postings: dict[str, Any]) -> str:
    """One JSON-LD script per posting, each typed JobPosting."""
    return "".join(
        f'<script type="application/ld+json">{json.dumps({"@type": "JobPosting", **item})}</script>'
        for item in postings
    )


@pytest.mark.parametrize("bad", BAD_LINKS)
def test_a_url_urljoin_cannot_read_is_kept_and_refused(bad: str) -> None:
    """The posting is refused (counted by the caller); the other posting is still read."""
    found = job_postings(ld_html({"title": "Data Engineer", "url": bad}, {"title": "B"}), URL)
    assert [p["title"] for p in found] == ["Data Engineer", "B"]
    assert found[0]["url"] == bad.strip()
    assert convert(found[0]) is None
    assert convert(found[1]) is not None


@pytest.mark.parametrize(
    ("bad", "cleaned"),
    [
        ("https://www.acme.test/jobs/a\x852", "https://www.acme.test/jobs/a2"),
        ("/jobs/\tx", "https://www.acme.test/jobs/x"),
        ("/jobs/r-104\n", "https://www.acme.test/jobs/r-104"),
        ("/jobs/r-104?src=\ud800", "https://www.acme.test/jobs/r-104?src="),
        ("https://www.ac\udc80me.test/jobs/7", "https://www.acme.test/jobs/7"),
        ("\x00/jobs/8", "https://www.acme.test/jobs/8"),
    ],
)
def test_a_url_with_control_characters_or_lone_surrogates_is_cleaned_then_joined(
    bad: str, cleaned: str
) -> None:
    """ADR-012 point 8: cleaned at the door. Before, the posting was refused, or (a lone
    surrogate in the query) the whole careers page failed in canonical_url (QC B3)."""
    found = job_postings(ld_html({"title": "Data Engineer", "url": bad}, {"title": "B"}), URL)
    assert found[0]["url"] == cleaned
    assert convert(found[0]).url == cleaned
    listing = Listing.of(URL)
    assert own_url(found[0], page_url=URL, listing=listing) == cleaned
    assert posting_id(found[0], page_url=URL, listing=listing) == posting_id(
        {"title": "Data Engineer", "url": cleaned}, page_url=URL, listing=listing
    )


@pytest.mark.parametrize("bad", BRACKET_LINKS)
def test_a_page_url_urljoin_cannot_read_keeps_the_relative_url(bad: str) -> None:
    found = job_postings(ld_html({"title": "A", "url": "/jobs/1"}), bad)
    assert found[0]["url"] == "/jobs/1"


def test_json_nested_too_deep_is_skipped_and_the_rest_is_read() -> None:
    deep = "[" * 100_000 + "]" * 100_000
    html = f'<script type="application/ld+json">{deep}</script>' + ld_html({"title": "B"})
    assert [p["title"] for p in job_postings(html, URL)] == ["B"]


def test_a_deeply_nested_name_is_cut() -> None:
    company: Any = "Hidden Name"
    for _ in range(2000):
        company = {"name": company}
    assert convert({"title": "A", "hiringOrganization": company}).company_name == "Acme Analytics"


@pytest.mark.parametrize(
    "when", ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"]
)  # no UTC form: datetime would raise OverflowError
def test_a_time_without_a_utc_form_is_no_time(when: str) -> None:
    raw = convert({"title": "A", "datePosted": when, "validThrough": when})
    assert raw.posted_at is None
    assert not is_expired({"validThrough": when}, NOW)


def test_an_offset_time_is_stored_in_utc() -> None:
    raw = convert({"title": "A", "datePosted": "2026-12-01T10:00:00+05:30"})
    assert raw.posted_at == datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
    assert raw.posted_at.utcoffset() is not None and not raw.posted_at.utcoffset()


# ------------------------------------------------------- ids from the posting alone (B9, N1)

JOB_PAGE = "https://www.acme.test/jobs/data-analyst"
LISTING = Listing.of(URL)
PUNE = {"address": {"addressLocality": "Pune", "addressCountry": "IN"}}
MUMBAI = {"address": {"addressLocality": "Mumbai", "addressCountry": "IN"}}


def sha(anchor: str, title: str, places: str) -> str:
    """The formula of ADR-013 point 3, written out independently of jsonld.py."""
    return hashlib.sha256(f"{anchor}\n{title}\n{places}".encode()).hexdigest()


def pid(posting: dict[str, Any], page_url: str = URL, listing: Listing = LISTING) -> str:
    return posting_id(posting, page_url=page_url, listing=listing)


def test_the_id_is_a_sha256_of_identifier_title_and_places() -> None:
    posting = {"title": "Data Analyst", "identifier": "R-77", "url": "/jobs/a", "jobLocation": PUNE}
    assert pid(posting) == sha("r-77", "data analyst", "pune, in")
    assert len(pid(posting)) == 64
    assert pid({"name": "Analyst", "identifier": {"value": 42}}) == sha("42", "analyst", "")


def test_without_identifier_the_own_link_is_the_anchor() -> None:
    own = {"title": "A", "url": "https://WWW.acme.test/jobs/a/?utm_source=x&b=2&a=1"}
    assert pid(own) == sha("/jobs/a?a=1&b=2", "a", "")  # company domain: no host, no scheme
    other = {"title": "A", "url": "http://www.jobs-hub.test/acme/7"}
    assert pid(other) == sha("jobs-hub.test/acme/7", "a", "")  # elsewhere: no scheme, no www


def test_the_job_page_is_the_own_link_of_a_posting_without_one() -> None:
    assert pid({"title": "A"}, JOB_PAGE) == sha("/jobs/data-analyst", "a", "")
    assert pid({"title": "A", "url": URL}, JOB_PAGE) == pid({"title": "A"}, JOB_PAGE)
    assert own_url({"title": "A"}, page_url=JOB_PAGE, listing=LISTING) == JOB_PAGE


def test_no_identifier_and_no_own_link_leaves_title_and_places() -> None:
    assert pid({"title": "Data Analyst", "jobLocation": PUNE}) == sha(
        "", "data analyst", "pune, in"
    )
    assert own_url({"title": "A"}, page_url=URL, listing=LISTING) is None


@pytest.mark.parametrize(
    "spelling",
    [
        "https://www.acme.test/careers/",
        "http://acme.test/careers",
        "https://ACME.test/careers?utm_source=feed",
        "https://jobs.acme.test/careers",  # another host of the company's domain
        "https://acme.test/jobs",  # the careers URL before the redirect
        "https://www.acme.test/jobs/#open",
    ],
)
def test_the_listing_in_any_spelling_is_nobody_s_own_link(spelling: str) -> None:
    listing = Listing.of("https://acme.test/jobs", URL)  # careers URL, then the redirect target
    posting = {"title": "Data Analyst", "url": spelling}
    assert own_url(posting, page_url=URL, listing=listing) is None
    assert pid(posting, listing=listing) == sha("", "data analyst", "")


def test_the_listing_with_its_own_query_is_an_own_link() -> None:
    """``/careers?job=7`` names one posting on many sites, so it is kept as the anchor."""
    assert pid({"title": "A", "url": URL + "?job=7"}) == sha("/careers?job=7", "a", "")


@pytest.mark.parametrize(
    "posting",
    [
        {"title": "Data Analyst", "url": "/jobs/7", "jobLocation": PUNE},
        {"title": "Data Analyst", "jobLocation": PUNE},
        {"title": "Data Analyst", "url": "#top", "jobLocation": PUNE},
        {"title": "Data Analyst", "url": "", "jobLocation": PUNE},
    ],
)
def test_the_spelling_of_the_listing_url_never_changes_an_id(posting: dict[str, Any]) -> None:
    """The careers URL as configured and the page it lands on, in five spellings."""
    reads = [
        ("https://acme.test/careers", "https://acme.test/careers"),
        ("https://acme.test/careers", "https://www.acme.test/careers"),
        ("https://acme.test/careers", "http://acme.test/careers/"),
        ("https://acme.test/careers", "https://acme.test/careers?lang=en"),
        ("https://acme.test/jobs", "https://careers.acme.test/en/openings"),
    ]
    ids = set()
    for careers, final in reads:
        found = job_postings(ld_html(posting), final)[0]
        ids.add(posting_id(found, page_url=final, listing=Listing.of(careers, final)))
    assert len(ids) == 1


def test_case_white_space_and_the_order_of_places_do_not_change_the_id() -> None:
    one = {"title": "Data  Analyst", "identifier": "R-77", "jobLocation": [PUNE, MUMBAI]}
    two = {"title": "data analyst ", "identifier": " r-77", "jobLocation": [MUMBAI, PUNE]}
    assert pid(one) == pid(two)
    assert pid({"title": "Ｄata Analyst"}) == pid({"title": "Data Analyst"})  # NFKC


def test_another_title_or_place_is_another_id() -> None:
    """An edited title gives a new id: the old posting is then missed and the new one is new."""
    base = {"title": "Data Analyst", "identifier": "R-77", "jobLocation": PUNE}
    assert pid(base) != pid({**base, "title": "Senior Data Analyst"})
    assert pid(base) != pid({**base, "jobLocation": MUMBAI})
    assert pid(base) != pid({**base, "jobLocation": [PUNE, MUMBAI]})


def test_a_constant_identifier_or_generic_url_still_gives_each_posting_its_own_id() -> None:
    for shared in ({"identifier": "Acme"}, {"url": "/careers/apply"}, {"url": URL}):
        ids = {
            pid({"title": title, "jobLocation": place, **shared})
            for title in ("Data Analyst", "Data Scientist")
            for place in (PUNE, MUMBAI)
        }
        assert len(ids) == 4


def test_the_id_ignores_every_other_field() -> None:
    base = {"title": "Data Analyst", "identifier": "R-77"}
    full = {**base, "description": "x", "datePosted": "2026-12-01", "validThrough": "2099-01-01"}
    assert pid(full) == pid(base)
    assert stable_id("R-77", "Data Analyst", "") == pid(base)


def test_a_listing_url_urlsplit_cannot_read_is_tolerated() -> None:
    listing = Listing.of("http://[::1", URL)
    assert listing.home == frozenset({"acme.test"})
    assert own_url({"title": "A", "url": "http://[::1"}, page_url=URL, listing=listing) is None
    assert listing.own_key("mailto:jobs@acme.test") == "mailto:jobs@acme.test"


def test_job_url_is_the_job_page_when_the_posting_points_at_the_listing() -> None:
    raw = convert({"title": "A", "url": URL}, page_url=JOB_PAGE, listing=LISTING)
    assert raw.url == JOB_PAGE


def test_job_url_on_the_listing_page_falls_back_to_the_url_then_the_page() -> None:
    assert convert({"title": "A", "url": URL + "/"}).url == URL + "/"
    assert convert({"title": "A"}).url == URL


# ------------------------------------------- text cleaned once at the door (ADR-012 point 8, N3)

# Round 3 ids (jsonld.py before cleaning existed) of realistic postings without bad characters.
# Cleaning must never change them: a changed id would close a live job and open a new one.
CAREERS = "https://careers.nimbus-data.example/jobs/"
ROUND_3_IDS: list[tuple[dict[str, Any], str]] = [
    (
        {
            "identifier": {"@type": "PropertyValue", "value": "R-10442"},
            "title": "Senior Data Engineer",
            "url": "/jobs/r-10442",
        },
        "472dbcac5dce160ecb57de602c37fc3f7a36e10c35c8dba9b9387fdd67153546",
    ),
    (
        {"title": "Data Scientist II", "url": f"{CAREERS}ds-2?src=li"},
        "7ce67a7cf60ec99ec35c7ba33a6fbb4cc62329cb542878da64979a7489e219fc",
    ),
    (
        {
            "title": "ML Engineer",
            "url": "/jobs/ml-1",
            "jobLocation": [
                {
                    "address": {
                        "addressLocality": "Bengaluru",
                        "addressRegion": "KA",
                        "addressCountry": "IN",
                    }
                },
                {"address": {"addressLocality": "Pune", "addressCountry": "IN"}},
            ],
        },
        "8753fe060b8a22220cf84fc3f7e9e8fa360629f94bf5a3a333ddd5542d03b180",
    ),
    (
        {"title": "Data\nAnalyst", "url": "/jobs/da-7"},
        "b088d8c99b195a5215e7e1eb46e6e43671921c45723960ffe81b4026142b8d0d",
    ),
    (
        {"title": "Analytics\tEngineer\u00a0(Remote)", "url": "/jobs/ae"},
        "bdcd51e1dbef4de354db9e48c4dc8029e05718ba5110f780650811b21ab5145a",
    ),
    (
        {
            "title": "Ingénieur Données",
            "url": "/jobs/ing",
            "jobLocation": {"address": {"addressLocality": "Montre\u0301al"}},
        },
        "836ce35d5660a7d36ff956c50c522dcc87e8966bc76e02cdad2463ad20331833",
    ),
    (
        {"title": "ＡＩ Research Scientist", "url": "/jobs/ai-rs"},
        "b075ee344a136ccd5aa0629b64683b89d85d55f211eb02ad708f770d23f0a75b",
    ),
    (
        {"title": "Data Engineer 🚀", "url": "/jobs/de-rocket"},
        "698877b745f1416f1a4f681e38c8d6203d8d81742c532b253815d2cddbb47024",
    ),
    (
        {"title": "Business Analyst", "jobLocation": {"address": "Hyderabad, India"}},
        "7ad5a9d4bf5bd60d5911439de729877c080eba8af9dff357a21f85e13db27f88",
    ),
    (
        {"title": "Data Platform Lead", "url": CAREERS},
        "70c31c363fe2995b216a9703fb582d4962ab58231995881d13a4b7ecf45f2808",
    ),
    (
        {"title": "Quant Analyst", "url": "/jobs/view?id=889&utm_source=x&lang=en"},
        "f8f3d05540f4ec25a6b6a15d9a5e20a3d04f47b13f001d70b0b3910201298c08",
    ),
    (
        {"title": "डेटा विश्लेषक", "url": "/jobs/hi-1"},
        "0e830c87b68c5ed2e3f78b6dc600c228bd59273c2c73ad9f5bfb97473aeb290f",
    ),
]


@pytest.mark.parametrize(("posting", "round_3_id"), ROUND_3_IDS)
def test_cleaning_never_changes_the_id_of_a_posting_without_bad_characters(
    posting: dict[str, Any], round_3_id: str
) -> None:
    (found,) = job_postings(ld_html(posting), CAREERS)
    assert posting_id(found, page_url=CAREERS, listing=Listing.of(CAREERS)) == round_3_id


def test_cleaning_never_changes_a_stable_id_without_bad_characters() -> None:
    assert stable_id("/jobs/x", "Data Analyst", "Pune") == (
        "19dad5b48fcaf5c6cd57f9746f4c6738be882d6b2703b31de438ed9750734694"
    )
    assert stable_id("/jobs/apply/77", "Sr. Data Scientist – NLP", "") == (
        "b5bb2ea4951f931ab1436404149b893f1499190aab7658bde4338f3652f7a426"
    )


@pytest.mark.parametrize(
    "posting",
    [
        {"title": "Data Engineer", "url": "https://www.acme.test/jobs/\ud800"},
        {"title": "Data Engineer \ud83d", "url": "https://www.acme.test/jobs/de"},
        {"title": "Data Engineer", "identifier": "R-\ud800", "url": "https://www.acme.test/j/1"},
        {"title": "Data Engineer", "url": "https://www.acme.test/jobs?x=\ud800"},
        {"title": "Data Engineer", "url": "https://www.acme.test/jobs?x=\udc80"},
        {"title": "Data Engineer", "url": "https://www.ac\ud800me.test/jobs/1"},
        {"title": "Data Engineer", "jobLocation": {"address": "Pune\ud800"}},
        {"title": "Data\x00 Engineer", "identifier": {"value": "R-\x1b9"}, "url": f"{URL}/\x7f9"},
    ],
    ids=["path", "title", "identifier", "query", "query-low", "host", "place", "controls"],
)
def test_a_bad_character_in_a_posting_never_breaks_its_id_or_its_job(
    posting: dict[str, Any],
) -> None:
    """QC N3: each of these raised UnicodeEncodeError in stable_id or canonical_url, and the
    careers page failed as internal. Now the id is made (also from the raw dict, not cleaned
    by job_postings) and the job is read."""
    listing = Listing.of(URL)
    raw_id = posting_id(posting, page_url=URL, listing=listing)
    (found,) = job_postings(ld_html(posting), URL)
    assert posting_id(found, page_url=URL, listing=listing) == raw_id
    job = convert(found, external_id=raw_id)
    assert job.title == "Data Engineer" and job.external_id == raw_id
    job.model_dump_json()
    convert(posting).model_dump_json()  # the raw dict too


def test_a_stable_id_of_bad_characters_is_the_id_of_the_cleaned_text() -> None:
    assert stable_id("R-\ud800104", "Data \ud83dEngineer\x00", "Pune\x1b") == stable_id(
        "R-104", "Data Engineer", "Pune"
    )


def test_every_text_value_of_a_posting_is_cleaned_at_the_door() -> None:
    posting = {
        "title": "Data \ud83dEngineer",
        "identifier": {"@type": "PropertyValue", "value": "R-\x00104"},
        "description": "<p>Build\ud800 pipelines.</p>\n<p>Use SQL.</p>",
        "hiringOrganization": {"name": "Acme\x1b Analytics"},
        "jobLocation": [{"address": {"addressLocality": "Pu\udfffne", "addressCountry": "IN"}}],
        "employmentType": ["FULL\x7f_TIME"],
        "url": "/jobs/r-104",
    }
    (found,) = job_postings(ld_html(posting), URL)
    assert found["title"] == "Data Engineer"
    assert found["identifier"]["value"] == "R-104"
    assert found["description"] == "<p>Build pipelines.</p>\n<p>Use SQL.</p>"  # line break kept
    assert found["jobLocation"][0]["address"]["addressLocality"] == "Pune"
    job = convert(found)
    assert (job.company_name, job.location_raw, job.employment_type) == (
        "Acme Analytics",
        "Pune, IN",
        "FULL_TIME",
    )
    assert job.description_text == "Build pipelines.\nUse SQL."


def test_a_lone_surrogate_in_a_description_is_cleaned_not_a_crash() -> None:
    """QC B3-b: html_to_text raised UnicodeEncodeError (lxml), so the page failed."""
    job = convert({"title": "Data Engineer", "description": "<p>Own the \ud83d warehouse</p>"})
    assert job.description_text == "Own the warehouse"


def test_values_too_deep_to_be_read_are_dropped_by_the_cleaning() -> None:
    deep: Any = "R-1"
    for _ in range(30):
        deep = {"value": deep}
    (found,) = job_postings(ld_html({"title": "Data Engineer", "x": [deep], "n": 3}), URL)
    node = found["x"][0]
    while isinstance(node, dict):
        node = node["value"]
    assert node is None and found["n"] == 3


def test_a_page_with_a_lone_surrogate_outside_json_is_still_read() -> None:
    html = "<p>Caf\ud800e</p>" + ld_html({"title": "Data Engineer"})
    assert [p["title"] for p in job_postings(html, URL)] == ["Data Engineer"]
