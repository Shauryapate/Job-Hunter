"""Owner rule after QC phase 0 round 3: the parser never drops a line. Made-up text only.

Inside Experience and Projects every line is kept: as an entry header (recognised or
guessed), a bullet, a tool list, or part of the bullet above. Only page footers and lines
before the first entry are skipped, always with a warning.
"""

from __future__ import annotations

import re

import pytest

from jobhunter.resume.parser import ParseResult, parse_resume, verify_grounding
from jobhunter.resume.schema import Fact

NAME = "Asha Mehta\nasha.mehta@example.com\n"
EXP = f"{NAME}EXPERIENCE\nAcme Corp – Analyst Jan 2019 – Dec 2019\n"
TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _entries(result: ParseResult) -> list[tuple[str, str, str, list[str]]]:
    return [
        (e.company, e.start, e.end, [b.text for b in e.bullets]) for e in result.facts.experience
    ]


def _projects(result: ParseResult) -> list[tuple[str, str, list[str], list[str]]]:
    return [
        (p.name, p.date, [t.text for t in p.tools], [b.text for b in p.bullets])
        for p in result.facts.projects
    ]


def _all_grounded(result: ParseResult, text: str) -> bool:
    return verify_grounding(result.facts.iter_facts(), text, []) == []


# ---------------------------------------------------------------- QC round 3 silent rows


@pytest.mark.parametrize(
    ("bullet", "header", "company"),
    [
        (
            "Optimised inference kernels in C++",
            "Globex Analytics – Data Intern 06.20 – 08.20",
            None,
        ),
        ("Optimised inference kernels in C++", "Globex Analytics – Data Intern", None),
        ("Built dashboards for 12 teams,", "Globex Analytics – Data Intern 06.20 – 08.20", None),
        ("Ported services to Python 3.10+", "Globex Analytics – Data Intern 06.20 – 08.20", None),
        (
            "Built dashboards for 12 teams",
            "eClerx Services – Data Intern 06.20 – 08.20",
            "eClerx Services",
        ),
        ("Built dashboards for 12 teams", "iMerit Technology – Data Intern", "iMerit Technology"),
        ("Built dashboards for 12 teams", "Globex Analytics – Data Intern Jun–Aug 2020", None),
    ],
)
def test_a_second_employer_after_a_bullet_is_a_new_entry(
    bullet: str, header: str, company: str | None
) -> None:
    text = f"{EXP}• {bullet}\n{header}\n• Cleaned data for 3 clients\n"
    result = parse_resume(text, [])
    assert _entries(result) == [
        ("Acme Corp", "Jan 2019", "Dec 2019", [bullet]),
        (company or "Globex Analytics", "", "", ["Cleaned data for 3 clients"]),
    ]
    assert result.warnings == ["line 6 (Experience): dates not recognised"]
    assert _all_grounded(result, text)


def test_a_second_employer_with_dates_on_the_next_line_gets_those_dates() -> None:
    text = (
        f"{EXP}• Optimised inference kernels in C++\nGlobex Analytics – Data Intern\n"
        "Jun 2020 – Aug 2020\n• Cleaned data for 3 clients\n"
    )
    result = parse_resume(text, [])
    assert _entries(result)[1] == (
        "Globex Analytics",
        "Jun 2020",
        "Aug 2020",
        ["Cleaned data for 3 clients"],
    )
    assert result.warnings == ["line 6 (Experience): entry header guessed; please check"]
    assert _all_grounded(result, text)


# ---------------------------------------------------------------- honest layouts (QC L1, L2)


L1 = (
    f"{EXP}"
    "• Built ETL pipelines in Python and SQL for the finance team\n"
    "Tableau dashboards now used by 40 analysts\n"
    "• Trained a churn model, improving\n"
    "ROC-AUC by 8%\n"
    "• Cut report time by 15%\n"
    "Globex Analytics – Data Intern Jun 2020 – Aug 2020\n"
    "• Cleaned 2M rows of sales data using Pandas\n"
    "NumPy and SQL\n"
    "• Built a RAG chatbot over 500 internal\n"
    "PDFs with LangChain\n"
)
L2 = (
    f"{NAME}EXPERIENCE\n"
    "Acme Corp Jan 2019 – Dec 2019\nData Analyst\n"
    "● Built dashboards in Power BI for 12 teams across 3 regions, saving\n"
    "10 hours a week\n"
    "● Automated weekly reports with\n"
    "Python and Airflow\n"
    "● Presented results to the\n"
    "CFO every month\n"
)


def test_layout_l1_keeps_every_bullet_whole() -> None:
    result = parse_resume(L1, [])
    assert [e[3] for e in _entries(result)] == [
        [
            "Built ETL pipelines in Python and SQL for the finance team Tableau dashboards now "
            "used by 40 analysts",
            "Trained a churn model, improving ROC-AUC by 8%",
            "Cut report time by 15%",
        ],
        [
            "Cleaned 2M rows of sales data using Pandas NumPy and SQL",
            "Built a RAG chatbot over 500 internal PDFs with LangChain",
        ],
    ]
    assert result.warnings == [
        f"line {n} (Experience): line joined to the bullet above; please check"
        for n in (6, 8, 12, 14)
    ]
    assert _all_grounded(result, L1)


def test_layout_l2_keeps_every_bullet_and_the_title_line() -> None:
    result = parse_resume(L2, [])
    assert _entries(result) == [
        (
            "Acme Corp",
            "Jan 2019",
            "Dec 2019",
            [
                "Data Analyst",
                "Built dashboards in Power BI for 12 teams across 3 regions, saving 10 hours "
                "a week",
                "Automated weekly reports with Python and Airflow",
                "Presented results to the CFO every month",
            ],
        )
    ]
    assert result.warnings == [
        "line 5 (Experience): line kept as a bullet; please check",
        "line 7 (Experience): line joined to the bullet above; please check",
    ]
    assert _all_grounded(result, L2)


@pytest.mark.parametrize(
    "typed",
    [
        "Built ETL pipelines in Python and SQL for the finance team Tableau dashboards now used "
        "by 40 analysts",
        "Trained a churn model, improving ROC-AUC by 8%",
        "Cut report time by 15%",
        "Built a RAG chatbot over 500 internal PDFs with LangChain",
    ],
)
def test_a_retyped_joined_bullet_is_grounded(typed: str) -> None:
    assert verify_grounding([Fact(id="exp1.b9", kind="bullet", text=typed)], L1, []) == []


def test_text_across_two_bullets_is_still_not_grounded() -> None:
    typed = "Cut report time by 15% Globex Analytics"
    assert verify_grounding([Fact(id="exp1.b9", kind="bullet", text=typed)], L1, []) != []


# ---------------------------------------------------------------- undated projects (N9)


def test_undated_project_blocks_are_kept() -> None:
    text = (
        f"{NAME}PROJECTS\n"
        "Price Tracker\nTools: Python, Flask\n– Tracked prices for 3 shops\n"
        "Stock Forecaster 2022\n– Built an LSTM model\n"
        "Resume Matcher\n– Ranked 200 resumes with embeddings\n"
        "Chat Helper: RAG Bot\nMar 2024\n– Answered questions over 50 PDFs\n"
    )
    result = parse_resume(text, [])
    assert _projects(result) == [
        ("Price Tracker", "", ["Python", "Flask"], ["Tracked prices for 3 shops"]),
        ("Stock Forecaster", "2022", [], ["Built an LSTM model"]),
        ("Resume Matcher", "", [], ["Ranked 200 resumes with embeddings"]),
        ("Chat Helper", "Mar 2024", [], ["Answered questions over 50 PDFs"]),
    ]
    assert result.facts.projects[3].subtitle == "RAG Bot"
    assert result.warnings == [
        "line 4 (Projects): project header guessed",
        "line 9 (Projects): project header guessed",
        "line 11 (Projects): project header guessed",
    ]
    assert _all_grounded(result, text)


def test_a_dated_project_line_without_a_bullet_below_is_a_guessed_project() -> None:
    text = (
        f"{NAME}PROJECTS\nPrice Tracker 2023\n– Built a tracker.\n"
        "Stock Forecaster – LSTM app 2022\nA forecaster for 50 stocks\n"
    )
    result = parse_resume(text, [])
    assert _projects(result)[1] == ("Stock Forecaster", "2022", [], ["A forecaster for 50 stocks"])
    assert result.facts.projects[1].subtitle == "LSTM app"
    assert result.warnings == [
        "line 6 (Projects): entry header guessed; please check",
        "line 7 (Projects): line kept as a bullet; please check",
    ]


# ---------------------------------------------------------------- the other new branches


def test_a_date_only_line_after_a_bullet_starts_an_entry_with_only_dates() -> None:
    text = f"{EXP}• Built dashboards.\nJun 2020 – Aug 2020\n• Cleaned data.\n"
    result = parse_resume(text, [])
    assert _entries(result)[1] == ("", "Jun 2020", "Aug 2020", ["Cleaned data."])
    assert result.warnings == ["line 6 (Experience): entry header guessed; please check"]


def test_a_single_date_on_the_line_under_a_guessed_header_is_its_end_date() -> None:
    text = f"{EXP}• Built dashboards.\nGlobex – Intern\nJun 2020\n• Cleaned data.\n"
    result = parse_resume(text, [])
    assert _entries(result)[1] == ("Globex", "", "Jun 2020", ["Cleaned data."])


@pytest.mark.parametrize("line", ["Data Analyst | Pune", "Jun 2019 – Dec 2019", "Remote role"])
def test_a_line_right_under_a_header_is_kept_as_a_bullet(line: str) -> None:
    text = f"{NAME}EXPERIENCE\nAcme Corp Jan 2019 – Dec 2019\n{line}\n• Built dashboards.\n"
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == [line, "Built dashboards."]
    assert result.warnings == ["line 5 (Experience): line kept as a bullet; please check"]


def test_an_entry_separator_line_at_the_start_of_the_section_is_a_guessed_entry() -> None:
    text = f"{NAME}EXPERIENCE\nAcme Corp – Analyst\nJan 2019 – Dec 2019\n• Built dashboards.\n"
    result = parse_resume(text, [])
    assert _entries(result) == [("Acme Corp", "Jan 2019", "Dec 2019", ["Built dashboards."])]
    assert result.warnings == ["line 4 (Experience): entry header guessed; please check"]


def test_tool_lines_without_a_place_of_their_own_are_kept_as_bullets() -> None:
    text = (
        f"{EXP}Tech stack: Python, SQL\n"
        "PROJECTS\nTools: Go\nPrice Tracker 2023\nTools: Python\nTools: Flask,\nRedis\n"
    )
    result = parse_resume(text, [])
    assert _entries(result)[0][3] == ["Tech stack: Python, SQL"]
    assert _projects(result) == [("Price Tracker", "2023", ["Python"], ["Tools: Flask, Redis"])]
    assert result.warnings == [
        "line 5 (Experience): line kept as a bullet; please check",
        "line 7 (Projects): unrecognised line skipped",
        "line 10 (Projects): line kept as a bullet; please check",
    ]


def test_a_plain_tool_list_that_ends_with_a_comma_goes_on_in_the_next_line() -> None:
    text = f"{NAME}PROJECTS\nPrice Tracker 2023\nTools: Python, Flask,\nRedis, Docker\n– Built it."
    result = parse_resume(text, [])
    assert _projects(result) == [
        ("Price Tracker", "2023", ["Python", "Flask", "Redis", "Docker"], ["Built it."])
    ]
    # "Redis, Docker" could also be a project header before its bullet, so it is warned.
    assert result.warnings == ["line 6 (Projects): line joined to the bullet above; please check"]


CHURN = f"{NAME}PROJECTS\nChurn Predictor 2022\n• Trained a churn model on 10k rows\n"
CHURN_PROJECT = (
    "Churn Predictor",
    "2022",
    ["Python", "Pandas", "Flask"],
    ["Trained a churn model on 10k rows"],
)
SALES_BULLET = "• Built a sales dashboard for 5 teams"


@pytest.mark.parametrize(
    ("tools", "header", "warning"),
    [
        # A1: a wrapped list that ends open, then a header with an entry separator.
        (
            "Tools: Python, Pandas,\nScikit-learn, Flask,",
            "Sales Dashboard – Streamlit app",
            "dates not recognised",
        ),
        # A1b: a list that ends with a comma, then a bare project header.
        ("Tech Stack: Python, Pandas, Flask,", "Sales Dashboard", "project header guessed"),
        # A1c: a "[" list that is never closed, then a bare project header.
        ("Tools: [Python, Pandas, Flask", "Sales Dashboard", "project header guessed"),
        # A1d control: the list is closed.
        ("Tools: Python, Pandas, Flask", "Sales Dashboard", "project header guessed"),
    ],
)
def test_an_open_tool_list_does_not_swallow_the_next_project_header(
    tools: str, header: str, warning: str
) -> None:
    text = f"{CHURN}{tools}\n{header}\n{SALES_BULLET}"
    result = parse_resume(text, [])
    projects = result.facts.projects
    assert [p.id for p in projects] == ["proj1", "proj2"]
    assert [b.text for b in projects[1].bullets] == ["Built a sales dashboard for 5 teams"]
    assert projects[1].tools == []
    assert [b.text for b in projects[0].bullets] == ["Trained a churn model on 10k rows"]
    assert "Sales" not in " ".join(t.text for t in projects[0].tools)
    header_line = 4 + tools.count("\n") + 3
    assert result.warnings == [f"line {header_line} (Projects): {warning}"]
    assert _all_grounded(result, text)


def test_an_honest_wrapped_tool_list_stays_one_tool_list() -> None:
    text = f"{CHURN}Tools: Python, Pandas,\nScikit-learn, Flask\n• Tuned it"
    result = parse_resume(text, [])
    assert _projects(result) == [
        (
            "Churn Predictor",
            "2022",
            ["Python", "Pandas", "Scikit-learn", "Flask"],
            ["Trained a churn model on 10k rows", "Tuned it"],
        )
    ]
    # "Scikit-learn, Flask" could also be a project header before its bullet, so it is warned.
    assert result.warnings == ["line 7 (Projects): line joined to the bullet above; please check"]


def test_a_bracket_tool_list_closed_on_a_short_line_stays_one_tool_list() -> None:
    text = f"{CHURN}Tools: [Python, Pandas,\nFlask]\n• Tuned it"
    result = parse_resume(text, [])
    assert _projects(result) == [
        (*CHURN_PROJECT[:3], ["Trained a churn model on 10k rows", "Tuned it"])
    ]
    # "Flask]" could also be a project header before its bullet, so it is warned.
    assert result.warnings == ["line 7 (Projects): line joined to the bullet above; please check"]


@pytest.mark.parametrize(
    ("tools", "header", "joined"),
    [
        # N1: a plain list that ends open, then a header that holds a comma.
        ("Tools: Python, Pandas,", "Sales Dashboard, Streamlit", ["Sales Dashboard", "Streamlit"]),
        # N7: an open "[" list, then a header that holds a "]".
        ("Tools: [Python, Pandas,", "Sales Dashboard [Streamlit]", ["Sales Dashboard [Streamlit"]),
    ],
)
def test_a_project_header_taken_into_an_open_tool_list_is_warned(
    tools: str, header: str, joined: list[str]
) -> None:
    text = f"{CHURN}{tools}\n{header}\n{SALES_BULLET}"
    result = parse_resume(text, [])
    assert _projects(result) == [
        (
            "Churn Predictor",
            "2022",
            ["Python", "Pandas", *joined],
            ["Trained a churn model on 10k rows", "Built a sales dashboard for 5 teams"],
        )
    ]
    assert result.warnings == ["line 7 (Projects): line joined to the bullet above; please check"]
    assert _all_grounded(result, text)


@pytest.mark.parametrize(
    ("wrap", "more"),
    [
        ("Scikit-learn, Flask,\ndocker", ["Scikit-learn", "Flask", "docker"]),  # then lower case
        ("scikit-learn, flask", ["scikit-learn", "flask"]),  # lower case before the bullet
    ],
)
def test_a_wrap_that_is_no_project_header_stays_silent(wrap: str, more: list[str]) -> None:
    text = f"{CHURN}Tools: Python, Pandas,\n{wrap}\n• Tuned it"
    result = parse_resume(text, [])
    assert _projects(result) == [
        (
            "Churn Predictor",
            "2022",
            ["Python", "Pandas", *more],
            ["Trained a churn model on 10k rows", "Tuned it"],
        )
    ]
    assert result.warnings == []
    assert _all_grounded(result, text)


def test_a_bullet_before_the_first_entry_is_skipped_with_its_joined_lines() -> None:
    text = f"{NAME}EXPERIENCE\n• Built dashboards\nTableau for 12 teams\n"
    result = parse_resume(text, [])
    assert result.facts.experience == []
    assert result.warnings == [
        "line 4 (Experience): bullet without an entry header skipped",
        "line 5 (Experience): line joined to the bullet above; please check",
    ]


# ---------------------------------------------------------------- no line is lost


LAYOUTS = [
    L1,
    L2,
    f"{EXP}• Optimised kernels in C++\nGlobex Analytics – Data Intern 06.20 – 08.20\n"
    "• Cleaned data",
    f"{EXP}– Built dashboards for\n+20% revenue\n§ Cleaned data\n12 teams\nGlobex (3 months)\n"
    "– Ran it",
    f"{EXP}• Built dashboards.\nJun 2020 – Aug 2020\nGlobex | Jun 2020 – Aug 2020 | Remote\n– Did",
    f"{EXP}Data Analyst\nTools: Python, SQL\n1. Built dashboards.\n2. Cleaned data.\n",
    f"{NAME}PROJECTS\nPrice Tracker\nTools: [Python,\nFlask]\n– Tracked 3 shops\nResume Bot\n"
    "Mar 2024\n– Ranked 200 resumes\nChat Helper – RAG Bot (2 months)\nA helper for 50 PDFs\n",
]


@pytest.mark.parametrize("text", LAYOUTS)
def test_every_word_after_the_first_entry_lands_in_a_fact(text: str) -> None:
    result = parse_resume(text, [])
    kept = {token for fact in result.facts.iter_facts() for token in TOKEN_RE.findall(fact.text)}
    body = text.split("\n", 3)[3]  # the lines after the name, the email and the heading
    lost = {token for token in TOKEN_RE.findall(body) if token not in kept}
    assert lost <= {"Tools"}  # the label of a project's tool line is not a fact
    assert result.warnings  # each layout has at least one unsure line, and says so
    assert _all_grounded(result, text)
