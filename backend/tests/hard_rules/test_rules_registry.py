"""Registry of the seven hard rules and the tests that cover each.

Parts that are not testable yet show up as skipped tests in every run, so the gap stays visible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Rule:
    """One hard rule: what covers it today and what is still pending."""

    number: int
    title: str
    covered_by: tuple[str, ...]
    pending: tuple[tuple[int, str], ...] = field(default=())


RULES = (
    Rule(1, "No sending", ("hard_rules/test_no_send.py",)),
    Rule(
        2,
        "No invented resume content",
        ("resume/test_resume_parser.py", "resume/test_concurrent_parse.py"),
        ((3, "truth guard with adversarial tests"),),
    ),
    Rule(
        3,
        "No scraping of login or forbidden sites",
        (
            "hard_rules/test_no_browser_automation.py",
            "hard_rules/test_no_scraping.py",
            "sources/test_denylist.py",
        ),
    ),
    Rule(4, "No automatic form filling", ("hard_rules/test_no_browser_automation.py",)),
    Rule(
        5,
        "Polite crawling",
        (
            "hard_rules/test_polite_crawling.py",
            "hard_rules/test_feed_finder_approval.py",
            "sources/test_robots.py",
            "sources/test_http.py",
        ),
    ),
    Rule(
        6,
        "Privacy",
        (
            "hard_rules/test_privacy.py",
            "hard_rules/test_personal_data_not_in_repo.py",
            "hard_rules/test_env_values_not_in_repo.py",
            "llm/test_secrets.py",
        ),
    ),
    Rule(
        7,
        "Human approval before anything leaves the machine",
        ("hard_rules/test_no_send.py", "hard_rules/test_feed_finder_approval.py"),
        ((4, "every outward action needs a click, covered by API tests"),),
    ),
)

PENDING = [
    pytest.param(
        rule.number,
        what,
        id=f"rule{rule.number}-phase{phase}",
        marks=pytest.mark.skip(reason=f"pending phase {phase}: rule {rule.number} {what}"),
    )
    for rule in RULES
    for phase, what in rule.pending
]


def test_all_seven_rules_are_registered() -> None:
    assert [rule.number for rule in RULES] == [1, 2, 3, 4, 5, 6, 7]


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: f"rule{rule.number}")
def test_every_rule_is_covered_or_pending(rule: Rule) -> None:
    assert rule.covered_by or rule.pending


@pytest.mark.parametrize(
    "relative",
    sorted({path for rule in RULES for path in rule.covered_by}),
)
def test_covering_test_file_exists_and_has_tests(relative: str) -> None:
    path = TESTS_DIR / relative
    assert path.is_file(), f"{relative} is listed in the registry but missing"
    assert re.search(r"^def test_", path.read_text(encoding="utf-8"), re.MULTILINE)


@pytest.mark.parametrize(
    ("number", "relative"),
    [
        (rule.number, path)
        for rule in RULES
        for path in rule.covered_by
        if path.startswith("hard_rules/")
    ],
)
def test_hard_rule_file_names_the_rule_it_covers(number: int, relative: str) -> None:
    """A hard-rules file listed for rule N says "rule N" (or "rules ... N") in its first line."""
    first_line = (TESTS_DIR / relative).read_text(encoding="utf-8").splitlines()[0]
    assert re.search(rf"\brules?\b[^:]*\b{number}\b", first_line, re.IGNORECASE), first_line


@pytest.mark.parametrize(("number", "what"), PENDING)
def test_pending_rule_coverage(number: int, what: str) -> None:
    raise AssertionError(f"rule {number}: {what} is not tested yet")


@pytest.mark.parametrize("number", [3, 5])
def test_phase_1_rules_have_no_pending_marker(number: int) -> None:
    """Phase 1 covers rules 3 (denylist) and 5 (polite crawling) in full."""
    rule = next(rule for rule in RULES if rule.number == number)
    assert all(phase != 1 for phase, _ in rule.pending)
    assert any(path.startswith("hard_rules/") for path in rule.covered_by)
