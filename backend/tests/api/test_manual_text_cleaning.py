"""POST /api/jobs/manual, link mode: text cleaned once at the door (ADR-012 point 8, QC B3, N3).

A pasted page whose JSON-LD posting holds a lone surrogate (an emoji cut in half, JSON
"\\ud83d") or a control character in any field is read with that text cleaned, or answered with
422. It never answers 500. Before, a lone surrogate in the posting's url query raised
UnicodeEncodeError in canonical_url. No network: pages come from a fake getter. Every company and
posting here is made up.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jobhunter.api.jobs import link_message
from jobhunter.db.models import Job
from tests.api.test_jobs_api import LONG_TEXT, config_dir, getter  # noqa: F401
from tests.pipeline.test_run import FakeGetter

URL = "https://careers.acme.example/jobs/data-engineer"
POSTING: dict[str, Any] = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Data Engineer",
    "identifier": {"@type": "PropertyValue", "value": "R-2231"},
    "url": "https://careers.acme.example/jobs/data-engineer?src=board",
    "description": "<p>Build batch and streaming pipelines.</p>",
    "hiringOrganization": {"name": "Acme Analytics"},
    "jobLocation": {"address": {"addressLocality": "Pune", "addressCountry": "IN"}},
    "employmentType": "FULL_TIME",
}


def job_page(posting: dict[str, Any], *, title: bool) -> str:
    """json.dumps writes a lone surrogate as the escape "\\ud800", as a real page would."""
    head = "<title>Data Engineer - Acme</title>" if title else ""
    script = json.dumps(posting)
    return (
        f'<html><head>{head}<script type="application/ld+json">{script}</script></head>'
        f"<body><main><p>{LONG_TEXT}</p></main></body></html>"
    )


BAD_POSTINGS = {
    "url-query": {"url": "https://careers.acme.example/jobs/data-engineer?src=\ud800"},
    "url-query-relative": {"url": "/jobs/data-engineer?src=\udfff"},
    "url-path": {"url": "https://careers.acme.example/jobs/data-engineer\ud800"},
    "url-host": {"url": "https://careers.ac\ud83dme.example/jobs/data-engineer"},
    "url-control": {"url": "https://careers.acme.example/jobs/data-engineer\x00?src=board"},
    "title": {"title": "Data Engineer \ud83d"},
    "title-control": {"title": "Data\x1b Engineer"},
    "identifier": {"identifier": {"@type": "PropertyValue", "value": "R-\ud8002231"}},
    "description": {"description": "<p>Build batch and \ud83d streaming pipelines.</p>"},
    "company": {"hiringOrganization": {"name": "Acme\udc80 Analytics"}},
    "city": {"jobLocation": {"address": {"addressLocality": "Pune\ud800\x00"}}},
    "employment": {"employmentType": "FULL\x7f_TIME"},
}


@pytest.mark.parametrize("title", [True, False], ids=["page-title", "no-title"])
@pytest.mark.parametrize("change", BAD_POSTINGS.values(), ids=BAD_POSTINGS.keys())
def test_a_bad_character_in_a_pasted_posting_is_cleaned_never_500(
    client: TestClient,
    config_dir: Path,  # noqa: F811
    db: Session,
    getter: FakeGetter,  # noqa: F811
    change: dict[str, Any],
    title: bool,
) -> None:
    getter.html(URL, job_page(POSTING | change, title=title))
    answer = client.post("/api/jobs/manual", json={"url": URL})
    assert answer.status_code == 201, answer.text
    job = answer.json()
    assert job["title"] == "Data Engineer" and job["company_name"] == "Acme Analytics"
    assert job["url"].startswith("https://careers.acme.example/jobs/data-engineer")
    assert "Build batch and streaming pipelines." in client.get(f"/api/jobs/{job['id']}").text
    assert job["cities"] == ["Pune"]
    assert client.get("/api/jobs").status_code == 200
    assert db.scalar(select(func.count(Job.id))) == 1


def test_a_posting_whose_title_cleans_to_nothing_falls_back_to_the_page_title(
    client: TestClient,
    config_dir: Path,  # noqa: F811
    getter: FakeGetter,  # noqa: F811
) -> None:
    getter.html(URL, job_page(POSTING | {"title": "\ud83d\x00"}, title=True))
    answer = client.post("/api/jobs/manual", json={"url": URL})
    assert answer.status_code == 201, answer.text
    assert answer.json()["title"] == "Data Engineer - Acme" and answer.json()["url"] == URL


def test_without_a_page_title_it_is_422_not_500(
    client: TestClient,
    config_dir: Path,  # noqa: F811
    db: Session,
    getter: FakeGetter,  # noqa: F811
) -> None:
    getter.html(URL, job_page(POSTING | {"title": "\ud83d\x00"}, title=False))
    answer = client.post("/api/jobs/manual", json={"url": URL})
    assert answer.status_code == 422
    assert answer.json() == {"detail": link_message("no_jobs_found")}
    assert db.scalar(select(func.count(Job.id))) == 0


@pytest.mark.parametrize(
    "link",
    [
        "https://xn--a-.example/jobs/1",  # httpx raised a raw idna.IDNAError: 500 (QC B3)
        "https://careers.xn--acme-.example/jobs/data-engineer",
        "https://xn--.example/jobs/1",
    ],
)
def test_a_pasted_link_whose_host_is_not_a_valid_idna_name_is_422_before_any_request(
    client: TestClient,
    config_dir: Path,  # noqa: F811
    getter: FakeGetter,  # noqa: F811
    link: str,
) -> None:
    answer = client.post("/api/jobs/manual", json={"url": link})
    assert answer.status_code == 422
    assert answer.json() == {"detail": link_message("bad_url")}
    assert getter.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {"url": "https://careers.acme.example/jobs/1?ref=\ud800"},
        {"title": "Data \ud83d Engineer", "company": "Acme Analytics", "text": LONG_TEXT},
        {"title": "Data Engineer", "company": "Acme", "text": LONG_TEXT + "\udfff"},
    ],
    ids=["link", "text-title", "text-body"],
)
def test_a_lone_surrogate_in_the_pasted_input_itself_is_422_never_500(
    client: TestClient,
    config_dir: Path,  # noqa: F811
    getter: FakeGetter,  # noqa: F811
    body: dict[str, str],
) -> None:
    """The request body is not page text: its schema refuses text that is not valid Unicode.
    json.dumps sends the lone surrogate as the escape "\\ud800", as a browser would."""
    headers = {"content-type": "application/json"}
    answer = client.post("/api/jobs/manual", content=json.dumps(body), headers=headers)
    assert answer.status_code == 422
    assert getter.calls == []
