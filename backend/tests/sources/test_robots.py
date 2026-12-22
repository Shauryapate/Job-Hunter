"""sources/robots.py: robots.txt rules as RFC 9309 says, read with protego."""

from __future__ import annotations

import pytest

from jobhunter.sources import robots
from jobhunter.sources.robots import MAX_ROBOTS_BYTES, RobotsPolicy, policy_from_response

BASE = "https://careers.acme-analytics.example"


def parse(text: str, agent: str = "JobHunterBot") -> RobotsPolicy:
    return policy_from_response(200, text.encode("utf-8"), agent)


def test_wildcard_and_end_anchor() -> None:
    policy = parse("User-agent: *\nDisallow: /*.pdf$\nDisallow: /private*/draft\n")
    assert not policy.allows(f"{BASE}/files/offer.pdf")
    assert policy.allows(f"{BASE}/files/offer.pdf?download=1")  # "$" anchors the end
    assert not policy.allows(f"{BASE}/private-area/x/draft")
    assert policy.allows(f"{BASE}/jobs/123")


def test_longest_match_wins() -> None:
    policy = parse("User-agent: *\nDisallow: /jobs\nAllow: /jobs/open\nDisallow: /jobs/open/old\n")
    assert not policy.allows(f"{BASE}/jobs/closed")
    assert policy.allows(f"{BASE}/jobs/open/data-scientist")
    assert not policy.allows(f"{BASE}/jobs/open/old/1")
    # Order does not matter, only the length of the rule.
    reordered = parse("User-agent: *\nAllow: /jobs/open\nDisallow: /jobs\n")
    assert reordered.allows(f"{BASE}/jobs/open/1")
    assert not reordered.allows(f"{BASE}/jobs/other")


def test_allow_beats_disallow_on_a_tie() -> None:
    policy = parse("User-agent: *\nDisallow: /careers\nAllow: /careers\n")
    assert policy.allows(f"{BASE}/careers")
    flipped = parse("User-agent: *\nAllow: /careers\nDisallow: /careers\n")
    assert flipped.allows(f"{BASE}/careers")


def test_our_group_overrides_star() -> None:
    text = (
        "User-agent: *\nDisallow: /\nCrawl-delay: 9\n\nUser-agent: JobHunterBot\nDisallow: /admin\n"
    )
    policy = parse(text)
    assert policy.allows(f"{BASE}/jobs")
    assert not policy.allows(f"{BASE}/admin/x")
    assert policy.crawl_delay() is None  # the * group's delay is not ours
    other = parse(text, agent="SomeOtherBot")
    assert not other.allows(f"{BASE}/jobs")
    assert other.crawl_delay() == 9.0


def test_agent_name_matches_any_case() -> None:
    policy = parse("User-agent: jobhunterbot\nDisallow: /\n")
    assert not policy.allows(f"{BASE}/jobs")


def test_star_group_applies_when_no_group_names_us() -> None:
    policy = parse("User-agent: OtherBot\nAllow: /\n\nUser-agent: *\nDisallow: /jobs\n")
    assert not policy.allows(f"{BASE}/jobs/1")
    assert policy.allows(f"{BASE}/about")


def test_disallow_all_and_empty_file() -> None:
    assert not parse("User-agent: *\nDisallow: /\n").allows(f"{BASE}/")
    assert parse("").allows(f"{BASE}/anything")
    assert parse("User-agent: *\nDisallow:\n").allows(f"{BASE}/anything")


def test_crawl_delay() -> None:
    assert parse("User-agent: *\nCrawl-delay: 5\n").crawl_delay() == 5.0
    assert parse("User-agent: *\nCrawl-delay: 45\n").crawl_delay() == 45.0
    assert parse("User-agent: *\nDisallow: /x\n").crawl_delay() is None


def test_byte_order_mark_and_bad_bytes() -> None:
    body = b"\xef\xbb\xbfUser-agent: *\nDisallow: /secret\n\xff\xfe\n"
    policy = policy_from_response(200, body)
    assert not policy.allows(f"{BASE}/secret/1")
    assert policy.allows(f"{BASE}/jobs")


def test_only_the_first_500_kib_is_read() -> None:
    filler = "# " + "x" * 1000 + "\n"
    head = "User-agent: *\nDisallow: /early\n"
    body = head + filler * (MAX_ROBOTS_BYTES // len(filler) + 5) + "Disallow: /late\n"
    policy = parse(body)
    assert not policy.allows(f"{BASE}/early")
    assert policy.allows(f"{BASE}/late")


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 451])
def test_4xx_allows_everything(status: int) -> None:
    policy = policy_from_response(status, b"User-agent: *\nDisallow: /\n")
    assert not policy.unreachable
    assert policy.allows(f"{BASE}/jobs")
    assert policy.crawl_delay() is None


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504, None, 100, 302])
def test_429_5xx_and_no_answer_deny_everything(status: int | None) -> None:
    policy = policy_from_response(status, b"")
    assert policy.unreachable
    assert not policy.allows(f"{BASE}/")
    assert policy.crawl_delay() is None


def test_parser_crash_denies(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(content: str) -> None:
        raise RuntimeError("bad file")

    monkeypatch.setattr(robots.Protego, "parse", boom)
    policy = policy_from_response(200, b"User-agent: *\nAllow: /\n")
    assert policy.unreachable
    assert not policy.allows(f"{BASE}/")


def test_allow_all_and_deny_all() -> None:
    assert RobotsPolicy.allow_all().allows(f"{BASE}/x")
    assert not RobotsPolicy.deny_all().allows(f"{BASE}/x")
