"""Tests for sources/detect.py."""

from __future__ import annotations

import pytest

from jobhunter.sources.base import DetectedBoard
from jobhunter.sources.detect import (
    board_from_job_url,
    detect_board,
    name_only_system,
    not_read_link,
    not_read_system,
)

PAGE = "https://www.zenith.test/careers"


@pytest.mark.parametrize(
    ("url", "system", "token", "region"),
    [
        ("https://boards.greenhouse.io/acme", "greenhouse", "acme", "global"),
        ("https://job-boards.greenhouse.io/acme/jobs/1", "greenhouse", "acme", "global"),
        ("https://boards.greenhouse.io/embed/job_board?for=acme2", "greenhouse", "acme2", "global"),
        ("https://boards-api.greenhouse.io/v1/boards/acme3/jobs", "greenhouse", "acme3", "global"),
        ("https://jobs.lever.co/acme-l", "lever", "acme-l", "global"),
        ("https://jobs.eu.lever.co/acme-eu/", "lever", "acme-eu", "eu"),
        ("https://jobs.ashbyhq.com/Acme", "ashby", "Acme", "global"),
        ("https://api.ashbyhq.com/posting-api/job-board/acme-a", "ashby", "acme-a", "global"),
    ],
)
def test_board_from_the_page_url(url: str, system: str, token: str, region: str) -> None:
    assert detect_board(url, "") == DetectedBoard(system=system, token=token, region=region)  # type: ignore[arg-type]


def test_embed_script_in_html() -> None:
    html = (
        '<script src="https://boards.greenhouse.io/embed/job_board/js?for=zenithretail"></script>'
    )
    assert detect_board(PAGE, html) == DetectedBoard(system="greenhouse", token="zenithretail")


def test_embed_with_escaped_slashes_and_entities() -> None:
    html = (
        r'<script>var s="https:\/\/boards.greenhouse.io\/embed\/job_board'
        r'?x=1&amp;for=acme";</script>'
    )
    assert detect_board(PAGE, html) == DetectedBoard(system="greenhouse", token="acme")


def test_ashby_embed_script_and_iframe() -> None:
    html = '<iframe src="//jobs.ashbyhq.com/acme-a/embed?x=1"></iframe>'
    assert detect_board(PAGE, html) == DetectedBoard(system="ashby", token="acme-a")


def test_lever_link_in_html() -> None:
    html = '<a href="https://jobs.eu.lever.co/acme-eu">jobs</a>'
    assert detect_board(PAGE, html) == DetectedBoard(system="lever", token="acme-eu", region="eu")


def test_embed_without_token_is_nothing() -> None:
    assert (
        detect_board(PAGE, '<a href="https://boards.greenhouse.io/embed/job_board">x</a>') is None
    )


def test_gh_jid_alone_cannot_be_read() -> None:
    assert detect_board(PAGE, '<a href="/jobs?gh_jid=123">Analyst</a>') is None


def test_supported_board_beats_a_named_system() -> None:
    html = (
        '<a href="https://acme.wd3.myworkdayjobs.com/x">w</a>'
        '<a href="https://jobs.lever.co/acme">l</a>'
    )
    assert detect_board(PAGE, html) == DetectedBoard(system="lever", token="acme")


@pytest.mark.parametrize(
    ("host", "system"),
    [
        ("acme.wd3.myworkdayjobs.com", "workday"),
        ("careers.smartrecruiters.com", "smartrecruiters"),
        ("career5.successfactors.com", "successfactors"),
        ("acme.taleo.net", "taleo"),
        ("careers-acme.icims.com", "icims"),
        ("acme.darwinbox.in", "darwinbox"),
        ("acme.keka.com", "keka"),
        ("acme.zohorecruit.com", "zohorecruit"),
        ("acme.freshteam.com", "freshteam"),
        ("apply.workable.com", "workable"),
        ("acme.teamtailor.com", "teamtailor"),
        ("acme.recruitee.com", "recruitee"),
        ("eabc.fa.us2.oraclecloud.com", "oraclecloud"),
        ("acme.phenompeople.com", "phenom"),
        ("acme.eightfold.ai", "eightfold"),
    ],
)
def test_systems_known_by_name_only(host: str, system: str) -> None:
    found = detect_board(f"https://{host}/jobs", "")
    assert found == DetectedBoard(system=system, token=None)


def test_vendor_home_page_itself_is_not_a_board() -> None:
    assert detect_board("https://keka.com/", "") is None


def test_nothing_found() -> None:
    assert detect_board(PAGE, "<p>no links</p>") is None
    assert detect_board("not a url", "") is None
    assert detect_board("ftp://boards.greenhouse.io/acme", "") is None


def test_unsafe_token_is_not_taken() -> None:
    assert detect_board("https://jobs.lever.co/%2e%2e%2f", "") is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://boards.greenhouse.io/acme/jobs/4001",
            ("greenhouse", "acme", "4001", "global"),
        ),
        (
            "https://job-boards.greenhouse.io/acme/jobs/4001?gh_src=x",
            ("greenhouse", "acme", "4001", "global"),
        ),
        (
            "https://boards.greenhouse.io/embed/job_app?for=acme&token=4002",
            ("greenhouse", "acme", "4002", "global"),
        ),
        (
            "https://jobs.lever.co/acme/0a1b2c3d-1111-2222-3333-444455556666",
            ("lever", "acme", "0a1b2c3d-1111-2222-3333-444455556666", "global"),
        ),
        (
            "https://jobs.eu.lever.co/acme/abc-123/apply",
            ("lever", "acme", "abc-123", "eu"),
        ),
        (
            "https://jobs.ashbyhq.com/acme/9f8e7d6c-0000-1111-2222-333344445555",
            ("ashby", "acme", "9f8e7d6c-0000-1111-2222-333344445555", "global"),
        ),
    ],
)
def test_board_from_job_url(url: str, expected: tuple[str, str, str, str]) -> None:
    assert board_from_job_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://boards.greenhouse.io/acme",
        "https://boards.greenhouse.io/acme/jobs",
        "https://boards.greenhouse.io/embed/job_app?for=acme",
        "https://jobs.lever.co/acme",
        "https://jobs.ashbyhq.com/acme",
        "https://jobs.ashbyhq.com/acme/bad%20id",
        "https://www.example.com/acme/jobs/1",
        "https://api.ashbyhq.com/posting-api/job-board/acme",
        "mailto:x@y.test",
        "",
    ],
)
def test_board_from_job_url_refuses(url: str) -> None:
    assert board_from_job_url(url) is None


def test_api_links_without_a_token_are_nothing() -> None:
    assert detect_board("https://boards-api.greenhouse.io/v1/other", "") is None
    assert detect_board("https://boards-api.greenhouse.io/v1/boards/%20x/jobs", "") is None
    assert detect_board("https://jobs.lever.co/", "") is None
    assert detect_board("https://jobs.ashbyhq.com/embed", "") is None
    assert detect_board("https://api.ashbyhq.com/posting-api/job-board/%20", "") is None
    assert detect_board("http://[bad/", "") is None


@pytest.mark.parametrize(
    ("url", "system"),
    [
        ("https://kestrel.wd3.myworkdayjobs.com/en-US/External", "workday"),
        ("https://kestrel.keka.com/careers", "keka"),
        ("https://kestrel.darwinbox.in/ms/candidate/careers", "darwinbox"),
        ("https://careers.smartrecruiters.com/KestrelLabs", "smartrecruiters"),
        ("//KESTREL.Keka.com./careers", "keka"),
        ("https://keka.com/", None),  # the vendor's own site is not a board
        ("https://boards.greenhouse.io/kestrel", None),  # read by an adapter, not name only
        ("https://www.kestrel.test/careers", None),
        ("mailto:jobs@kestrel.test", None),
    ],
)
def test_name_only_system_from_the_url_alone(url: str, system: str | None) -> None:
    assert name_only_system(url) == system


@pytest.mark.parametrize(
    ("url", "system"),
    [
        ("https://wd5.myworkday.com/kestrel/d/jobs", "workday"),
        ("https://kestrel.wd1.myworkdayjobs\u3002com/x", "workday"),  # ideographic full stop
        ("https://kestrel.wd1.myworkdayjobs\uff0ecom/x", "workday"),  # full-width full stop
        ("https://kestrel.keka\uff61com/x", "keka"),  # half-width ideographic full stop
        ("https://kestrel.\uff2b\uff25\uff2b\uff21.com/x", "keka"),  # full-width letters
        ("https://a..kestrel.keka.com/x", "keka"),  # IDNA refuses an empty label
        ("https://" + "k" * 64 + ".keka.com/x", "keka"),  # and a label of 64 letters
        ("https://kestrel.teamtailor.com/jobs", "teamtailor"),
        ("https://notmyworkdayjobs.com/x", None),
        ("https://myworkdayjobs.com.kestrel.example/x", None),
    ],
)
def test_name_only_system_reads_the_host_as_it_is_sent(url: str, system: str | None) -> None:
    assert name_only_system(url) == system


@pytest.mark.parametrize(
    ("url", "system"),
    [
        ("https://kestrel.wd1.myworkdayjobs.com/External", "workday"),
        ("https://kestrel.wd3.myworkdayjobs.com/External", "workday"),
        ("https://kestrel.wd5.myworkdayjobs.com/External", "workday"),
        ("https://wd5.myworkday.com/kestrel/d/jobs", "workday"),
        ("https://wd3.myworkdaysite.com/recruiting/kestrel", "workday"),
        ("https://jobs.smartrecruiters.com/KestrelLabs/1", "smartrecruiters"),
        ("https://kestrel.keka.com/careers", "keka"),
        ("https://kestrel.darwinbox.in/ms/candidate/careers", "darwinbox"),
        ("https://kestrel.darwinbox.com/ms/candidate/careers", "darwinbox"),
        ("https://kestrel.wd1.myworkdayjobs\u3002com/x", "workday"),
        ("https://smrtr.io/kQx7Z", "smartrecruiters"),  # SmartRecruiters' own short links
        ("https://SMRTR.io./kQx7Z", "smartrecruiters"),
        ("https://www.smrtr.io.kestrel.example/x", None),
        ("https://kestrel.teamtailor.com/jobs", None),
        ("https://kestrel.recruitee.com/", None),
        ("https://apply.workable.com/kestrel/", None),
        ("https://kestrel.freshteam.com/jobs", None),
        ("https://kestrel.zohorecruit.in/jobs/Careers", None),
        ("https://kestrel.taleo.net/careersection", None),
        ("https://notmyworkdayjobs.com/x", None),
        ("https://keka.com/", None),
        ("http://[bad/", None),
    ],
)
def test_only_four_systems_are_not_read(url: str, system: str | None) -> None:
    """ADR-012 point 8: Workday, SmartRecruiters, Keka and Darwinbox; nothing else."""
    assert not_read_system(url) == system


def test_a_board_host_with_a_full_width_dot_is_still_found() -> None:
    board = detect_board("https://boards.greenhouse\uff0eio/kestrel", "")
    assert board is not None and (board.system, board.token) == ("greenhouse", "kestrel")


NOT_READ_ON_PAGES = {
    "anchor": (
        '<a href="https://zenith.wd3.myworkdayjobs.com/External">Search jobs</a>',
        ("workday", "https://zenith.wd3.myworkdayjobs.com/External"),
    ),
    "iframe": (
        '<iframe src="https://zenith.keka.com/careers"></iframe>',
        ("keka", "https://zenith.keka.com/careers"),
    ),
    "protocol-relative script": (
        '<script src="//careers.smartrecruiters.com/Zenith/widget.js"></script>',
        ("smartrecruiters", "https://careers.smartrecruiters.com/Zenith/widget.js"),
    ),
    "escaped json in a script": (
        '<script>{"jobs":"https:\\/\\/zenith.darwinbox.in\\/ms\\/candidate\\/careers"}</script>',
        ("darwinbox", "https://zenith.darwinbox.in/ms/candidate/careers"),
    ),
    "after a hosted system we read": (
        '<a href="https://zenith.teamtailor.com/jobs">Jobs</a>'
        '<a href="https://zenith.wd1.myworkdayjobs.com/Careers">More jobs</a>',
        ("workday", "https://zenith.wd1.myworkdayjobs.com/Careers"),
    ),
}


@pytest.mark.parametrize(("html", "expected"), NOT_READ_ON_PAGES.values(), ids=NOT_READ_ON_PAGES)
def test_not_read_link_finds_the_first_link_to_a_system_we_do_not_read(
    html: str, expected: tuple[str, str]
) -> None:
    assert not_read_link(PAGE, f"<main><h1>Careers</h1>{html}</main>") == expected


def test_not_read_link_counts_the_page_url_itself() -> None:
    page = "https://zenith.wd5.myworkdayjobs.com/External"
    assert not_read_link(page, "") == ("workday", page)


@pytest.mark.parametrize(
    "html",
    [
        "",
        '<a href="https://zenith.teamtailor.com/jobs">Jobs</a>',
        '<a href="https://www.zenith-keka.test/careers">Careers</a>',
        "<p>We moved from Workday and Keka to our own page.</p>",
    ],
)
def test_not_read_link_is_none_for_other_pages(html: str) -> None:
    assert not_read_link(PAGE, html) is None
