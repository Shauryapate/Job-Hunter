"""Where a line after a bullet goes (QC phase 0, B3 and N2; owner rule "never drop a line").
Made-up text only.

A line with a date-like token or an entry separator starts a new (guessed) entry. Any other
plain line is joined to the open bullet, with a warning when it starts with a capital letter
or a digit and the bullet does not end open. A line with an unknown mark is a new bullet.
Warnings hold line numbers, never line text.
"""

from __future__ import annotations

import pytest

from jobhunter.resume.parser import ParseResult, parse_resume, verify_grounding

HEAD = "Asha Mehta\nExperience\nAcme Corp – Analyst Jan 2019 – Dec 2019\n"
DATES_WARNING = "line 5 (Experience): dates not recognised"
JOINED_WARNING = "line 5 (Experience): line joined to the bullet above; please check"
ACME = ("Acme Corp", "Jan 2019", "Dec 2019")


def _entries(result: ParseResult) -> list[tuple[str, str, str, list[str]]]:
    return [
        (e.company, e.start, e.end, [b.text for b in e.bullets]) for e in result.facts.experience
    ]


def _all_grounded(result: ParseResult, text: str) -> bool:
    return verify_grounding(result.facts.iter_facts(), text, []) == []


# ---------------------------------------------------------------- short dates in headers


@pytest.mark.parametrize(
    ("dates", "start", "end"),
    [
        ("06/20 – 08/20", "06/20", "08/20"),
        ("6/20-8/20", "6/20", "8/20"),
        ("Jun 20 – Aug 20", "Jun 20", "Aug 20"),
        ("May'20 – Aug'20", "May'20", "Aug'20"),
        ("May’20 – Aug’20", "May’20", "Aug’20"),
        ("Jun '20 - Aug '20", "Jun '20", "Aug '20"),
        ("jun 20 – aug 20", "jun 20", "aug 20"),
        ("06/20 – Present", "06/20", "Present"),
        ("2020-21", "2020", "21"),
        ("2019/20", "2019", "20"),
        ("2020 – 21", "2020", "21"),
    ],
)
@pytest.mark.parametrize("stop", ["", "."], ids=["no-full-stop", "full-stop"])
def test_second_header_with_a_short_date_starts_its_own_entry(
    dates: str, start: str, end: str, stop: str
) -> None:
    text = (
        f"{HEAD}– Built dashboards for 12 teams{stop}\n"
        f"Globex Analytics – Data Intern {dates}\n– Cleaned data for 3 clients{stop}"
    )
    result = parse_resume(text, [])
    assert result.warnings == []
    assert _entries(result) == [
        (*ACME, [f"Built dashboards for 12 teams{stop}"]),
        ("Globex Analytics", start, end, [f"Cleaned data for 3 clients{stop}"]),
    ]
    assert _all_grounded(result, text)


# ---------------------------------------------------------------- guessed entries


@pytest.mark.parametrize(
    ("line", "company", "title"),
    [
        ("Globex Analytics – Data Intern (3 months)", "Globex Analytics", "Data Intern (3 months)"),
        ("Globex Analytics – Data Intern (6 mo)", "Globex Analytics", "Data Intern (6 mo)"),
        ("Globex Analytics – Data Intern (2 yrs)", "Globex Analytics", "Data Intern (2 yrs)"),
        (
            "Globex Analytics – Data Intern, Summer 2020",
            "Globex Analytics",
            "Data Intern, Summer 2020",
        ),
        (
            "Globex Analytics – Data Intern since May'20",
            "Globex Analytics",
            "Data Intern since May'20",
        ),
        ("Globex Analytics – Data Intern from 06/20", "Globex Analytics", "Data Intern from 06/20"),
        (
            "Globex Analytics – Data Intern from Jun 20",
            "Globex Analytics",
            "Data Intern from Jun 20",
        ),
        ("Globex Analytics Pvt Ltd – Data Intern", "Globex Analytics Pvt Ltd", "Data Intern"),
        ("Globex Analytics | Data Intern", "Globex Analytics", "Data Intern"),
        ("Globex Analytics - Data Intern", "Globex Analytics", "Data Intern"),
        ("Globex Analytics (3 months)", "Globex Analytics (3 months)", ""),
    ],
)
def test_a_line_that_may_start_an_entry_starts_a_guessed_entry(
    line: str, company: str, title: str
) -> None:
    text = f"{HEAD}– Built dashboards for 12 teams\n{line}\n– Cleaned data for 3 clients"
    result = parse_resume(text, [])
    assert _entries(result) == [
        (*ACME, ["Built dashboards for 12 teams"]),
        (company, "", "", ["Cleaned data for 3 clients"]),
    ]
    assert result.facts.experience[1].title == title
    assert result.warnings == [DATES_WARNING]
    assert _all_grounded(result, text)


@pytest.mark.parametrize(
    "line",
    ["globex analytics – data intern (3 months)", "since may'20 at globex", "from 06/20 at globex"],
)
def test_a_lower_case_line_with_a_date_like_token_starts_a_guessed_entry(line: str) -> None:
    text = f"{HEAD}– Built dashboards for\n{line}\n– Cleaned data for 3 clients"
    result = parse_resume(text, [])
    assert [e[3] for e in _entries(result)] == [
        ["Built dashboards for"],
        ["Cleaned data for 3 clients"],
    ]
    assert result.warnings == [DATES_WARNING]


def test_warnings_hold_line_numbers_not_line_text() -> None:
    text = f"{HEAD}– Built dashboards for 12 teams\nGlobex Analytics – Data Intern (3 months)"
    result = parse_resume(text, [])
    assert result.warnings == [DATES_WARNING]
    assert not any("Globex" in w or "Intern" in w for w in result.warnings)


# ---------------------------------------------------------------- date-only lines


def test_a_date_only_line_under_a_guessed_header_gives_its_dates() -> None:
    """Never an entry named after a month: the date line is the dates of the header above."""
    text = (
        f"{HEAD}– Built dashboards for 12 teams\nGlobex Analytics Pvt Ltd – Data Intern\n"
        "Jun 2020 – Aug 2020\n– Cleaned data for 3 clients"
    )
    result = parse_resume(text, [])
    assert _entries(result) == [
        (*ACME, ["Built dashboards for 12 teams"]),
        ("Globex Analytics Pvt Ltd", "Jun 2020", "Aug 2020", ["Cleaned data for 3 clients"]),
    ]
    assert result.facts.experience[1].title == "Data Intern"
    assert result.warnings == ["line 5 (Experience): entry header guessed; please check"]
    assert _all_grounded(result, text)


@pytest.mark.parametrize(
    "line", ["Jun 2020 – Aug 2020", "06/20 – 08/20", "May'20 – Present", "2020-21", "Jun 2020"]
)
def test_a_date_only_line_is_never_a_header_in_any_section(line: str) -> None:
    for heading in ("Experience", "Projects", "Education"):
        text = f"Asha Mehta\n{heading}\n{line}\n– Built dashboards."
        result = parse_resume(text, [])
        facts = result.facts
        assert (facts.experience, facts.projects, facts.education) == ([], [], []), heading
        assert result.warnings, heading


# ---------------------------------------------------------------- what still continues


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("– Built dashboards in Power BI and", "Tableau for 12 teams"),
        ("– Built dashboards in Power BI or", "Tableau for 12 teams"),
        ("– Built a forecast of", "Sales for 12 teams"),
        ("– Built dashboards with", "Tableau for 12 teams"),
        ("– Moved reports to", "Tableau for 12 teams"),
        ("– Built dashboards for", "Sales and Finance teams"),
        ("– Built dashboards in", "Tableau for 12 teams"),
        ("– Built dashboards for the", "Sales team"),
        ("– Built dashboards using", "Tableau for 12 teams"),
        ("– Built dashboards in Power BI,", "Tableau and Excel"),
        ("– Built dashboards for", "12 teams across 3 regions"),
        ("– Built a forecast for", "2021 sales across 4 cities"),
        ("– Cut costs by", "$2M a year"),
        ("– Built dashboards in", "“Power BI” for 12 teams"),
        ("– Built dashboards for 12 teams", "across 3 regions"),
        ("– Built dashboards and flagged", "“out of stock” gaps"),
        ("– Built a tool that", "may 20 analysts use daily"),
    ],
)
def test_a_line_that_clearly_continues_the_bullet_is_glued(first: str, second: str) -> None:
    text = f"{HEAD}{first}\n{second}\n– Cleaned data."
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == [f"{first.removeprefix('– ')} {second}", "Cleaned data."]
    assert result.warnings == []
    assert _all_grounded(result, text)


def test_a_hyphen_wrap_is_glued_without_a_space() -> None:
    text = f"{HEAD}– Built an Event-\nDriven pipeline\n– Cleaned data."
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == ["Built an Event-Driven pipeline", "Cleaned data."]


@pytest.mark.parametrize(
    "second",
    [
        "Tableau reports for 12 teams",
        "Stock Forecaster with LSTM Models",
        "12 teams",
        "Globex Analytics",
        "eClerx Services",
        "“Power BI” for 12 teams",
    ],
)
@pytest.mark.parametrize("end", ["Power BI", "C++", "Python 3.10+", "1,200+ users"])
def test_a_capitalised_or_number_line_after_a_finished_word_is_glued_with_a_warning(
    second: str, end: str
) -> None:
    """Changed by the owner rule: such a line was dropped with its bullets; now it is kept."""
    text = f"{HEAD}– Built dashboards in {end}\n{second}\n– Cleaned data."
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == [f"Built dashboards in {end} {second}", "Cleaned data."]
    assert result.warnings == [JOINED_WARNING]
    assert _all_grounded(result, text)


def test_an_undated_project_header_after_a_bullet_without_a_full_stop_is_guessed() -> None:
    text = (
        "Asha Mehta\nProjects\nPrice Tracker 2023\n– Built a tracker in Python\n"
        "Stock Forecaster with LSTM Models\n– Forecast prices for 50 stocks"
    )
    result = parse_resume(text, [])
    projects = [(p.name, p.date, [b.text for b in p.bullets]) for p in result.facts.projects]
    assert projects == [
        ("Price Tracker", "2023", ["Built a tracker in Python"]),
        ("Stock Forecaster with LSTM Models", "", ["Forecast prices for 50 stocks"]),
    ]
    assert result.warnings == ["line 5 (Projects): project header guessed"]


# ---------------------------------------------------------------- lines that start with a symbol


@pytest.mark.parametrize(
    "glyph", ["➤", "·", "—", "→", "»", "◆", "▸", "◇", "›", "⇒", "", "", "o", "+", ">"]
)
def test_a_known_glyph_starts_its_own_bullet(glyph: str) -> None:
    text = f"{HEAD}• Built dashboards for 12 teams\n{glyph} Cleaned data for 3 clients"
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == ["Built dashboards for 12 teams", "Cleaned data for 3 clients"]
    assert result.warnings == []


@pytest.mark.parametrize(
    ("line", "bullet"),
    [
        ("§ Cleaned data", "Cleaned data"),
        ("※ Cleaned data", "Cleaned data"),
        ("~ Cleaned data", "Cleaned data"),
        ("= Cleaned data", "Cleaned data"),
        ("🔹 Cleaned data", "Cleaned data"),
        ("★★ Cleaned data", "Cleaned data"),
        ("+20% revenue", "+20% revenue"),
        ("#1 in sales", "#1 in sales"),
        ("@Acme", "@Acme"),
        ("%done", "%done"),
    ],
)
def test_a_line_that_starts_with_an_unknown_symbol_is_a_new_bullet(line: str, bullet: str) -> None:
    """Changed by the owner rule: such a line was dropped; now it is a bullet, with a warning."""
    text = f"{HEAD}– Built dashboards for\n{line}\n– Cleaned data."
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == ["Built dashboards for", bullet, "Cleaned data."]
    assert result.warnings == ["line 5 (Experience): unknown bullet mark"]
    assert _all_grounded(result, text)
