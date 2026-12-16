"""Where lines are filed (QC phase 0, B3; owner rule "never drop a line"). A line that may start
something new starts a guessed entry; any other line is joined to the open bullet; anything
unsure is reported by line number. Made-up text only."""

from __future__ import annotations

import pytest

from jobhunter.resume.parser import ParseResult, parse_resume, verify_grounding

HEAD = "Asha Mehta\nExperience\nInitech – Analyst Jan 2021 – Present\n"


def _bullets(result: ParseResult) -> list[list[str]]:
    return [[b.text for b in e.bullets] for e in result.facts.experience]


def _all_grounded(result: ParseResult, text: str) -> bool:
    return verify_grounding(result.facts.iter_facts(), text, []) == []


# ---------------------------------------------------------------- dated headers


@pytest.mark.parametrize(
    ("header", "start", "end"),
    [
        ("Globex – Intern 06/2020 – 08/2020", "06/2020", "08/2020"),
        ("Globex – Intern 6/2020-8/2020", "6/2020", "8/2020"),
        ("Globex – Intern 06-2020 – 08-2020", "06-2020", "08-2020"),
        ("Globex – Intern 06.2020 – 08.2020", "06.2020", "08.2020"),
        ("Globex – Intern Jun 2020 to Aug 2020", "Jun 2020", "Aug 2020"),
        ("Globex – Intern 2019 to 2020", "2019", "2020"),
        ("Globex – Intern 06/2020 – Current", "06/2020", "Current"),
        ("Globex – Intern 06/2020 to Now", "06/2020", "Now"),
    ],
)
def test_second_header_with_numeric_or_to_dates_starts_a_new_entry(
    header: str, start: str, end: str
) -> None:
    text = f"{HEAD}– Built dashboards for 12 teams.\n{header}\n– Cleaned survey data."
    result = parse_resume(text, [])
    assert result.warnings == []
    second = result.facts.experience[1]
    assert (second.company, second.title, second.start, second.end) == (
        "Globex",
        "Intern",
        start,
        end,
    )
    assert _bullets(result) == [["Built dashboards for 12 teams."], ["Cleaned survey data."]]
    assert _all_grounded(result, text)


@pytest.mark.parametrize(
    ("line", "title"),
    [("Globex – Intern 2020", "Intern 2020"), ("Globex – Intern since May 2020", None)],
)
def test_dated_line_that_is_no_header_starts_a_guessed_entry(line: str, title: str | None) -> None:
    """Changed by the owner rule: the line and the bullets after it were dropped."""
    text = f"{HEAD}– Built dashboards for 12 teams.\n{line}\n– Cleaned survey data."
    result = parse_resume(text, [])
    second = result.facts.experience[1]
    assert (second.company, second.title, second.start, second.end) == (
        "Globex",
        title or "Intern since May 2020",
        "",
        "",
    )
    assert _bullets(result) == [["Built dashboards for 12 teams."], ["Cleaned survey data."]]
    assert result.warnings == ["line 5 (Experience): dates not recognised"]


@pytest.mark.parametrize(
    ("line", "company", "title", "start", "end"),
    [
        ("Globex – Intern (06/2020 – 08/2020)", "Globex", "Intern", "06/2020", "08/2020"),
        (
            "Globex, Jun 2020 – Aug 2020, Pune",
            "Globex, Jun 2020 – Aug 2020, Pune",
            "",
            *("Jun 2020", "Aug 2020"),
        ),
        ("Jun 2020 – Aug 2020 | Globex – Intern", "Globex", "Intern", "Jun 2020", "Aug 2020"),
        ("Globex | 2020-21 | Remote", "Globex", "2020-21 | Remote", "2020", "21"),
    ],
)
def test_a_guessed_header_takes_a_date_range_found_in_it(
    line: str, company: str, title: str, start: str, end: str
) -> None:
    text = f"{HEAD}– Built dashboards for 12 teams.\n{line}\n– Cleaned survey data."
    result = parse_resume(text, [])
    second = result.facts.experience[1]
    assert (second.company, second.title, second.start, second.end) == (company, title, start, end)
    assert result.warnings == ["line 5 (Experience): entry header guessed; please check"]
    assert _all_grounded(result, text)


# ---------------------------------------------------------------- undated project headers


PROJECTS = "Asha Mehta\nProjects\nInventory Bot Jan 2025\n"


@pytest.mark.parametrize(
    ("bullet", "after"),
    [
        ("– Built a stock tracker for 3 shops.", "– Scraped prices daily."),
        ("– Built a stock tracker for 3 shops", "– Scraped prices daily."),
        ("– Built a stock tracker for 3 shops", "Tools: Python, Flask"),
    ],
    ids=["after-sentence", "before-bullet", "before-tools"],
)
def test_undated_project_header_is_a_guessed_project(bullet: str, after: str) -> None:
    """Changed by the owner rule (N9): the project and its lines were dropped; now kept."""
    text = f"{PROJECTS}{bullet}\nPrice Tracker\n{after}"
    result = parse_resume(text, [])
    first, second = result.facts.projects
    assert [b.text for b in first.bullets] == [bullet.removeprefix("– ")]
    assert first.tools == []
    assert (second.id, second.name, second.date) == ("proj2", "Price Tracker", "")
    content = [b.text for b in second.bullets] + [t.text for t in second.tools]
    assert content == (
        ["Python", "Flask"] if after.startswith("Tools") else ["Scraped prices daily."]
    )
    assert result.warnings == ["line 5 (Projects): project header guessed"]
    assert _all_grounded(result, text)


@pytest.mark.parametrize(
    ("first", "second", "joined"),
    [
        ("– Built a tracker with", "pandas and Flask.", "Built a tracker with pandas and Flask."),
        ("– Built a tracker using", "Python, Flask and Redis for 3 shops.", None),
        ("– Built a tracker for", "2021 sales across 4 cities.", None),
        ("– Built an Event-", "Driven tracker", "Built an Event-Driven tracker"),
        ("– Built a tracker in Python, Flask,", "redis", None),
    ],
)
def test_lines_that_cannot_start_an_entry_are_still_glued(
    first: str, second: str, joined: str | None
) -> None:
    text = f"{PROJECTS}{first}\n{second}\n– Next bullet."
    result = parse_resume(text, [])
    expected = joined or f"{first.removeprefix('– ')} {second}"
    assert [b.text for b in result.facts.projects[0].bullets] == [expected, "Next bullet."]
    assert result.warnings == []
    assert _all_grounded(result, text)


@pytest.mark.parametrize("first", ["– Built a tracker in Python,", "– Built a tracker with"])
def test_a_project_like_line_after_an_open_bullet_is_joined_with_a_warning(first: str) -> None:
    """It may be an undated project header, or the end of the bullet: kept whole, and warned.
    Changed by the owner rule: "Python," + "Flask" was joined with no warning."""
    text = f"{PROJECTS}{first}\nFlask\n– Next bullet."
    result = parse_resume(text, [])
    expected = f"{first.removeprefix('– ')} Flask"
    assert [b.text for b in result.facts.projects[0].bullets] == [expected, "Next bullet."]
    assert result.warnings == ["line 5 (Projects): line joined to the bullet above; please check"]
    assert _all_grounded(result, text)


# ---------------------------------------------------------------- page footers


@pytest.mark.parametrize(
    "footer", ["Page 1 of 2", "page 2", "1/2", "2 of 3", "- 1 -", "– 2 –", "3"]
)
def test_page_footer_is_skipped_with_a_warning_never_glued(footer: str) -> None:
    text = f"{HEAD}– Built dashboards for 12 teams.\n{footer}\n– Cleaned survey data."
    result = parse_resume(text, [])
    assert _bullets(result) == [["Built dashboards for 12 teams.", "Cleaned survey data."]]
    assert result.warnings == ["line 5: page number or footer skipped"]


def test_text_of_only_a_footer() -> None:
    result = parse_resume("Page 1 of 2", [])
    assert result.facts.contact.name == ""
    assert result.warnings == ["line 1: page number or footer skipped", "no section headings found"]


# ---------------------------------------------------------------- bullet glyphs


@pytest.mark.parametrize("glyph", [*"–•●▪◦➢○■□►▶✓✔❖♦⁃‣", "-", "*"])
def test_every_bullet_glyph_starts_its_own_bullet(glyph: str) -> None:
    text = f"{HEAD}{glyph} Built dashboards.\n{glyph} Cleaned survey data."
    result = parse_resume(text, [])
    assert _bullets(result) == [["Built dashboards.", "Cleaned survey data."]]
    assert result.warnings == []


def test_mixed_glyphs_are_never_merged() -> None:
    text = f"{HEAD}– Built dashboards.\n➢ Cleaned survey data.\n○ Wrote reports."
    result = parse_resume(text, [])
    assert _bullets(result) == [["Built dashboards.", "Cleaned survey data.", "Wrote reports."]]


@pytest.mark.parametrize("line", ["➢", "***", "★ ★"])
def test_a_line_of_symbols_only_is_reported_not_glued(line: str) -> None:
    result = parse_resume(f"{HEAD}– Built dashboards.\n{line}\n– Cleaned survey data.", [])
    assert _bullets(result) == [["Built dashboards.", "Cleaned survey data."]]
    assert result.warnings == ["line 5 (Experience): line of symbols skipped"]


# ---------------------------------------------------------------- education degree


EDU = "Asha Mehta\nEducation\nNorthfield College, Pune 2020 – 2024\n"


@pytest.mark.parametrize(
    "line",
    [
        "Relevant Coursework: ML, Statistics, DBMS",
        "Coursework: Data Structures, Algorithms",
        "CGPA: 8.9/10",
        "GPA 3.8",
        "Percentage: 92%",
        "Achievements: Dean's list for 2 years",
        "Dean's list for 2 years",
    ],
)
def test_line_without_a_degree_is_never_the_degree(line: str) -> None:
    result = parse_resume(f"{EDU}{line}", [])
    assert result.facts.education[0].degree == ""
    assert result.warnings == [
        "line 4 (Education): unrecognised line skipped",
        "edu1: no degree found; degree left empty",
    ]


def test_degree_after_a_label_line_is_found() -> None:
    text = f"{EDU}Relevant Coursework: ML, Statistics\nB.Tech in Computer Science CGPA: 8.9"
    result = parse_resume(text, [])
    edu = result.facts.education[0]
    assert (edu.degree, edu.field, edu.cgpa) == ("B.Tech", "Computer Science", "8.9")
    assert result.warnings == ["line 4 (Education): unrecognised line skipped"]


def test_missing_degree_is_reported_per_entry() -> None:
    text = f"{EDU}Northfield School, Pune 2018 – 2020\nClass XII (CBSE)"
    result = parse_resume(text, [])
    assert [e.degree for e in result.facts.education] == ["", "Class XII (CBSE)"]
    assert result.warnings == ["edu1: no degree found; degree left empty"]


@pytest.mark.parametrize(
    "line",
    [
        "B.Tech",
        "BTech in Information Technology",
        "B.E. in Mechanical Engineering",
        "BE Civil",
        "BSc Physics",
        "B.Sc in Chemistry",
        "BS in Economics",
        "BCA",
        "MCA",
        "BBA",
        "B.Com",
        "M.Tech in AI",
        "M.E.",
        "MSc Statistics",
        "M.Sc. in Mathematics",
        "MS in Computer Science",
        "MBA",
        "Bachelor of Science",
        "Bachelor's in Design",
        "Master of Data Science",
        "Diploma in IT",
        "PhD in Physics",
        "Ph.D. in Biology",
        "Class XII (CBSE)",
        "Class X, ICSE",
        "12th, GSEB",
        "10th Standard",
        "SSC",
        "HSC",
        "Higher Secondary Certificate",
        "Senior Secondary (CBSE)",
        "Intermediate (MPC)",
        "A-Levels",
        "High School Diploma",
        "Honours Bachelor of Science",
    ],
)
def test_degree_words(line: str) -> None:
    text = f"{EDU}{line}"
    result = parse_resume(text, [])
    assert result.facts.education[0].degree != ""
    assert result.warnings == []
    assert _all_grounded(result, text)
