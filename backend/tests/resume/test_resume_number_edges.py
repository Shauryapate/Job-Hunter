"""Parts of numbers and dotted or hyphenated names are not grounded (QC phase 0, B2c rest).

The rule (schema.at_word_edges) is shared by grounding and by number tokens, so the two guards
always agree. Made-up text only.
"""

from __future__ import annotations

import pytest

from jobhunter.resume.parser import parse_resume, verify_grounding
from jobhunter.resume.schema import Fact, at_word_edges, extract_numbers

NUMBERS = (
    "Raised accuracy to 87.5% on 1,200 samples.",
    "Grew revenue to $1.5M in 2.5 years.",
    "Scored 78.92% in Class XII.",
    "Served 1,200+ daily orders.",
)
TOOLS = "Python 3.12, Llama-3.1-8B, ASP.NET, Node.js, C++, C#, T-SQL, scikit-learn"
SOURCE = "Asha Mehta\nSkills\nStack: " + TOOLS + "\nNotes\n" + "\n".join(NUMBERS)


def _grounded(text: str, source: str = SOURCE) -> bool:
    return verify_grounding([Fact(id="x", kind="skill", text=text)], source, []) == []


@pytest.mark.parametrize(
    ("part", "rule"),
    [
        ("5%", "3: starts with a digit after a digit and '.'"),
        ("87", "4: ends with a digit before '.' and a digit"),
        ("200", "3: starts with a digit after a digit and ','"),
        ("1", "4: ends with a digit before ',' and a digit"),
        ("5M", "3"),
        ("5 years", "3"),
        ("92%", "3"),
        ("78", "4"),
        ("12", "3"),
        ("Python 3", "4"),
        ("8B", "hyphen after a word that holds a letter"),
        ("1-8B", "3"),
        ("Llama-3", "4"),
        ("3.1-8B", "hyphen after a word that holds a letter"),
        (".NET", "1: the character before is a letter"),
        ("NET", "5 / dotted name: '.' after a letter"),
        ("P.NET", "1"),
        ("ASP", "dotted name: '.' before a letter"),
        ("js", "dotted name"),
        ("Node", "dotted name"),
        ("SQL", "hyphen after a word that holds a letter"),
        ("learn", "hyphen after a word that holds a letter"),
        ("scikit", "2: hyphen followed by a letter"),
        ("C", "2: followed by '+'"),
    ],
)
def test_a_part_of_a_number_or_name_is_not_grounded(part: str, rule: str) -> None:
    """Each part below appears in the source only inside a longer number or name."""
    assert not _grounded(part, SOURCE), rule


def test_a_number_without_its_plus_is_not_grounded() -> None:
    assert not _grounded("1,200", "Asha Mehta\nNotes\nServed 1,200+ daily orders.")


@pytest.mark.parametrize(
    "whole",
    [
        "87.5%",
        "1,200",
        "1,200+",
        "$1.5M",
        "2.5 years",
        "78.92%",
        "Python 3.12",
        "Llama-3.1-8B",
        "ASP.NET",
        "Node.js",
        "C++",
        "C#",
        "T-SQL",
        "scikit-learn",
        "Raised accuracy to 87.5% on 1,200 samples.",
    ],
)
def test_whole_numbers_and_names_stay_grounded(whole: str) -> None:
    assert _grounded(whole)


@pytest.mark.parametrize(
    ("word", "fact"),
    [("ASP.NET", ".NET"), ("4.5", ".5"), ("4,500", ",500"), ("v.2", ".2"), ("A,B", ",B")],
)
def test_a_fact_that_starts_with_a_dot_or_comma_after_a_letter_or_digit_is_not_grounded(
    word: str, fact: str
) -> None:
    """Rules 1 and 5: the character before a match is checked whatever the fact starts with."""
    text = f"Asha Mehta\nNotes\nUsed {word} daily"
    assert not _grounded(fact, text)
    assert _grounded(word, text)


def test_a_fact_that_starts_with_a_dot_after_a_space_is_grounded() -> None:
    assert _grounded(".NET", "Asha Mehta\nSkills\nStack: .NET, Go")


@pytest.mark.parametrize(
    ("line", "facts"),
    [
        ("Acme – Analyst 2019-2020", ["2019", "2020", "2019-2020"]),
        ("Acme – Analyst 6/2020-8/2020", ["6/2020", "8/2020"]),
        ("Acme – Analyst Jan 2019 -Dec 2019", ["Jan 2019", "Dec 2019"]),
        ("Acme – Analyst 2016 - Present", ["2016", "Present"]),
        ("Acme – Analyst Jul.2019 - Aug.2020", ["Jul.2019", "Aug.2020"]),
    ],
)
def test_dates_joined_by_a_hyphen_stay_grounded(line: str, facts: list[str]) -> None:
    text = f"Asha Mehta\nNotes\n{line}"
    assert all(_grounded(fact, text) for fact in facts)


def test_parsed_dates_joined_by_a_hyphen_are_kept() -> None:
    text = "Asha Mehta\nExperience\nAcme – Analyst 2019-2020\n– Built dashboards."
    result = parse_resume(text, [])
    assert result.warnings == []
    assert (result.facts.experience[0].start, result.facts.experience[0].end) == ("2019", "2020")


# ---------------------------------------------------------------- number tokens agree


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("Raised accuracy to 87.5% on 1,200 samples.", ["87.5%", "1,200"]),
        ("Grew revenue to $1.5M in 2.5 years.", ["$1.5M", "2.5"]),
        ("Scored 78.92% in Class XII.", ["78.92%"]),
        ("Python 3.12 and Llama-3.1-8B", ["3.12"]),
        ("GPT-4 and COVID-19 and T5", ["T5"]),
        ("8.45", ["8.45"]),
        ("1,200", ["1,200"]),
        ("v.2 and No.1 and Jul.2019", ["2", "1", "2019"]),
        ("2019-2020", ["2019", "2020"]),
    ],
)
def test_number_tokens_are_whole_numbers(text: str, tokens: list[str]) -> None:
    assert extract_numbers(text) == tokens


@pytest.mark.parametrize("text", [*NUMBERS, TOOLS])
def test_every_number_token_is_grounded_and_no_part_of_one_is_a_token(text: str) -> None:
    source = f"Asha Mehta\nNotes\n{text}"
    tokens = extract_numbers(text)
    assert all(_grounded(token, source) for token in tokens)
    parts = {"5%", "87", "200", "5M", "92%", "12", "8B", "1-8B", "1", "5", "3"}
    assert not parts & set(tokens)


def test_edges_at_the_start_and_end_of_the_text() -> None:
    """A match at index 0 or at the very end never looks around the text."""
    assert at_word_edges("8.45", 0, 4)
    assert at_word_edges("1,200", 0, 5)
    assert not at_word_edges("8.45", 2, 4)
    assert not at_word_edges("8.45", 0, 1)
    assert not at_word_edges("abc", 1, 1)
