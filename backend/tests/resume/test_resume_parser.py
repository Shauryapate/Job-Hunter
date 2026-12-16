"""Parser tests on the made-up fixture resume (plain-text extraction shape)."""

from __future__ import annotations

import pytest

from jobhunter.resume import parser
from jobhunter.resume.parser import ParseResult, parse_resume, verify_grounding
from jobhunter.resume.schema import Bullet, Fact, FactsBank

from .pdf_builder import FIXTURE_LINKS, fixture_text

EXPECTED_IDS = [
    *("contact.name", "contact.email", "contact.phone", "contact.location"),
    *("contact.link1", "contact.link2", "contact.link3"),
    *("contact.lang1", "contact.lang2", "contact.lang3"),
    *(f"edu1.{f}" for f in ("institution", "location", "degree", "field", "start", "end", "cgpa")),
    *(f"edu2.{f}" for f in ("institution", "location", "degree", "field", "start", "end", "cgpa")),
    *("exp1.company", "exp1.title", "exp1.start", "exp1.end", "exp1.b1", "exp1.b2"),
    *("exp2.company", "exp2.title", "exp2.start", "exp2.end", "exp2.b1"),
    *("proj1.name", "proj1.subtitle", "proj1.date"),
    *(f"proj1.t{n}" for n in range(1, 8)),
    *("proj1.b1", "proj1.b2"),
    *("proj2.name", "proj2.date"),
    *(f"proj2.t{n}" for n in range(1, 6)),
    "proj2.b1",
    *("proj3.name", "proj3.subtitle", "proj3.date"),
    *(f"proj3.t{n}" for n in range(1, 5)),
    "proj3.b1",
    *("skill.programming.name", *(f"skill.programming.{n}" for n in range(1, 5))),
    *("skill.machine-learning.name", *(f"skill.machine-learning.{n}" for n in range(1, 6))),
    *("skill.data-engineering.name", *(f"skill.data-engineering.{n}" for n in range(1, 6))),
    *("skill.tools-platforms.name", *(f"skill.tools-platforms.{n}" for n in range(1, 6))),
]


@pytest.fixture(scope="module")
def result() -> ParseResult:
    return parse_resume(fixture_text(), FIXTURE_LINKS)


def _bullet(bank: FactsBank, fact_id: str) -> Bullet:
    fact = bank.all_facts()[fact_id]
    assert isinstance(fact, Bullet)
    return fact


# ---------------------------------------------------------------- exact expectations


def test_fixture_parses_without_warnings(result: ParseResult) -> None:
    assert result.warnings == []


def test_fixture_fact_ids(result: ParseResult) -> None:
    assert list(result.facts.all_facts()) == EXPECTED_IDS


def test_fixture_counts(result: ParseResult) -> None:
    bank = result.facts
    assert len(bank.education) == 2
    assert [len(e.bullets) for e in bank.experience] == [2, 1]
    assert [len(p.bullets) for p in bank.projects] == [2, 1, 1]
    assert [len(p.tools) for p in bank.projects] == [7, 5, 4]
    assert [len(g.items) for g in bank.skills] == [4, 5, 5, 5]


def test_fixture_contact(result: ParseResult) -> None:
    contact = result.facts.contact
    assert contact.name == "Asha Mehta"
    assert contact.email == "asha.mehta@example.com"
    assert contact.phone == "+91 90000 00000"
    assert contact.location == "Pune, Maharashtra, India"
    assert [f.text for f in contact.links] == FIXTURE_LINKS
    assert [(f.id, f.kind, f.text) for f in contact.languages] == [
        ("contact.lang1", "language", "English"),
        ("contact.lang2", "language", "Hindi"),
        ("contact.lang3", "language", "Marathi"),
    ]


def test_fixture_education(result: ParseResult) -> None:
    first, second = result.facts.education
    assert first.model_dump() == {
        "id": "edu1",
        "institution": "Northfield Institute of Technology",
        "degree": "Bachelor of Engineering",
        "field": "Computer Engineering",
        "start": "Aug,2022",
        "end": "May,2026",
        "cgpa": "8.45",
        "location": "Maharashtra",
    }
    assert (second.degree, second.start, second.end, second.cgpa) == (
        "Diploma",
        "Jul.2019",
        "June.2022",
        "9.12",
    )


def test_fixture_experience_headers(result: ParseResult) -> None:
    exp1, exp2 = result.facts.experience
    assert (exp1.id, exp1.company, exp1.title, exp1.start, exp1.end) == (
        "exp1",
        "Brightlane Analytics",
        "Machine Learning Intern",
        "January 2026",
        "Present",
    )
    assert (exp2.company, exp2.title, exp2.start, exp2.end) == (
        "Quillstone Labs",
        "Data Analyst Intern",
        "June 2025",
        "August 2025",
    )


def test_wrapped_bullet_is_joined_with_one_space(result: ParseResult) -> None:
    bullet = _bullet(result.facts, "exp1.b1")
    assert bullet.text == (
        "Built a demand forecasting service for 40 retail stores with PyTorch and FastAPI, "
        "cutting manual planning time by 30% across weekly cycles and sharing results with "
        "the operations team."
    )
    assert bullet.numbers == ["40", "30%"]
    assert bullet.terms == ["PyTorch", "FastAPI"]


def test_hyphen_wrapped_bullet_is_joined_without_space(result: ParseResult) -> None:
    bullet = _bullet(result.facts, "exp1.b2")
    assert bullet.text.startswith("Designed an Event-Driven ingestion job on PostgreSQL")
    assert bullet.numbers == ["2.5M"]
    assert bullet.terms == ["PostgreSQL"]


def test_bullet_with_arrow_percent_and_plus(result: ParseResult) -> None:
    bullet = _bullet(result.facts, "proj1.b1")
    assert bullet.text == (
        "Cut route planning time by 87% (12s→1.5s) by caching distance matrices in Redis and "
        "batching solver calls for 1,200+ daily orders across the city."
    )
    assert bullet.numbers == ["87%", "12s", "1.5s", "1,200+"]
    assert bullet.terms == ["Redis"]


def test_bullet_numbers_and_terms(result: ParseResult) -> None:
    bank = result.facts
    assert _bullet(bank, "proj1.b2").numbers == ["v3", "65", "4-bit"]
    curly = _bullet(bank, "proj2.b1")
    assert "“out of stock”" in curly.text
    assert curly.numbers == ["10-class", "152", "91%"]
    assert curly.terms == ["QLoRA"]  # from the parenthetical part of "Fine-tuning (QLoRA/PEFT)"
    assert _bullet(bank, "proj3.b1").terms == ["Tesseract", "pandas", "Streamlit"]
    assert _bullet(bank, "exp2.b1").terms == ["pandas", "SQL"]


def test_fixture_projects(result: ParseResult) -> None:
    proj1, proj2, proj3 = result.facts.projects
    assert (proj1.name, proj1.subtitle, proj1.date) == (
        "RouteWise",
        "Delivery Route Optimiser",
        "March 2026",
    )
    assert (proj2.name, proj2.subtitle, proj2.date) == ("Shelf Scanner", "", "June 2025")
    assert (proj3.name, proj3.subtitle, proj3.date) == (
        "LedgerLens",
        "Receipt to Ledger Converter",
        "Sep 2025",
    )
    assert [t.text for t in proj1.tools] == [
        "Python",
        "FastAPI",
        "OR-Tools",
        "PostgreSQL",
        "Redis",
        "Groq (Llama 3.3 70B)",
        "Docker",
    ]
    assert proj2.tools[3].model_dump() == {
        "id": "proj2.t4",
        "kind": "skill",
        "text": "Fine-tuning (QLoRA/PEFT)",
    }


def test_fixture_skills(result: ParseResult) -> None:
    skills = result.facts.skills
    assert [(g.id, g.name) for g in skills] == [
        ("skill.programming", "Programming"),
        ("skill.machine-learning", "Machine Learning"),
        ("skill.data-engineering", "Data Engineering"),
        ("skill.tools-platforms", "Tools & Platforms"),
    ]
    assert [f.text for f in skills[1].items] == [
        "Scikit-learn",
        "PyTorch",
        "Fine-tuning (QLoRA/PEFT)",
        "Computer Vision (OpenCV/YOLO)",
        "Time Series Forecasting",
    ]
    # missing spaces after the colon and comma, a hyphen line-wrap and a trailing period
    assert [f.text for f in skills[2].items] == [
        "ETL",
        "PostgreSQL",
        "Redis",
        "Docker",
        "Event-Driven Pipelines",
    ]
    assert skills[3].items[-1].text == "FastAPI"
    assert skills[3].items[2].id == "skill.tools-platforms.3"


def test_fixture_vocabulary_and_numbers(result: ParseResult) -> None:
    vocabulary = result.facts.vocabulary()
    assert {"groq", "llama 3.3 70b", "fine-tuning", "qlora", "peft", "aws", "yolo"} <= vocabulary
    assert "basic" not in vocabulary
    assert len(vocabulary) == 33
    assert result.facts.all_numbers() == {
        *("1,200+", "1.5s", "10-class", "12s", "152", "2.5M", "2019", "2022", "2025", "2026"),
        *("3.3", "30%", "300+", "4-bit", "40", "65", "70B", "8.45", "87%", "9.12", "91%", "v3"),
    }


# ---------------------------------------------------------------- grounding


@pytest.mark.parametrize("fact_id", EXPECTED_IDS)
def test_every_fact_is_grounded(result: ParseResult, fact_id: str) -> None:
    fact = result.facts.all_facts()[fact_id]
    assert verify_grounding([fact], fixture_text(), FIXTURE_LINKS) == []


@pytest.mark.parametrize("fact_id", EXPECTED_IDS)
def test_any_tampered_fact_is_reported(result: ParseResult, fact_id: str) -> None:
    fact = result.facts.all_facts()[fact_id]
    tampered = fact.model_copy(update={"text": fact.text + " (led 99% more)"})
    assert verify_grounding([tampered], fixture_text(), FIXTURE_LINKS) == [fact_id]


def test_verify_grounding_reports_only_the_bad_ids(result: ParseResult) -> None:
    facts = list(result.facts.all_facts().values())
    changed_number = _bullet(result.facts, "proj1.b1").model_copy(
        update={"id": "fake.b1", "text": "Cut route planning time by 97% (12s→1.5s)"}
    )
    invented_skill = Fact(id="fake.s1", kind="skill", text="Kubernetes")
    empty = Fact(id="fake.e1", kind="skill", text="   ")
    link_in_text_only = Fact(id="fake.l1", kind="link", text="Linkedin")
    bad = [changed_number, invented_skill, empty, link_in_text_only]
    report = verify_grounding([*facts, *bad], fixture_text(), FIXTURE_LINKS)
    assert report == ["fake.b1", "fake.s1", "fake.e1", "fake.l1"]


def test_wrapped_bullet_grounds_across_the_line_break() -> None:
    text = "Asha Mehta\nExperience\nAcme – Analyst 2020 – 2021\n– Designed an Event-\nDriven job"
    joined = Fact(id="x", kind="bullet", text="Designed an Event-Driven job")
    assert verify_grounding([joined], text, []) == []


# ---------------------------------------------------------------- determinism


def test_parse_is_deterministic() -> None:
    first = parse_resume(fixture_text(), FIXTURE_LINKS)
    second = parse_resume(fixture_text(), list(FIXTURE_LINKS))
    assert first.model_dump() == second.model_dump()
    assert first.model_dump_json() == second.model_dump_json()


def test_repeated_links_are_listed_once() -> None:
    result = parse_resume(fixture_text(), [*FIXTURE_LINKS, FIXTURE_LINKS[0]])
    assert [f.text for f in result.facts.contact.links] == FIXTURE_LINKS


# ---------------------------------------------------------------- robustness


@pytest.mark.parametrize("text", ["", "   \n\t\n  "])
def test_empty_text_gives_empty_bank(text: str) -> None:
    result = parse_resume(text, [])
    assert result.facts == FactsBank()
    assert result.warnings == ["resume text is empty"]


def test_text_without_headings() -> None:
    text = "Asha Mehta\nasha.mehta@example.com — Pune, Maharashtra\nBuilt many things at work"
    result = parse_resume(text, [])
    contact = result.facts.contact
    assert (contact.name, contact.email, contact.location) == (
        "Asha Mehta",
        "asha.mehta@example.com",
        "Pune, Maharashtra",
    )
    assert (result.facts.education, result.facts.experience) == ([], [])
    assert result.warnings == [
        "no section headings found",
        "line 3 (contact): unrecognised contact item skipped",
    ]


def test_unknown_section_is_reported_not_guessed() -> None:
    text = fixture_text().replace(
        "Skills\n", "Certifications\nCloud Practitioner 2025\nKaggle Expert\nSkills\n"
    )
    result = parse_resume(text, FIXTURE_LINKS)
    assert result.warnings == [
        "line 30: section 'Certifications' is not read by the parser; 2 lines skipped"
    ]
    assert list(result.facts.all_facts()) == EXPECTED_IDS


def test_bullets_without_header_are_reported() -> None:
    text = "Asha Mehta\nExperience\n– Built a thing\nProjects\n– Made a thing\nwrapped line"
    result = parse_resume(text, [])
    assert (result.facts.experience, result.facts.projects) == ([], [])
    assert result.warnings == [
        "line 3 (Experience): bullet without an entry header skipped",
        "line 5 (Projects): bullet without an entry header skipped",
    ]


def test_first_line_that_is_not_a_name() -> None:
    result = parse_resume("Education\nNorthfield Polytechnic, Pune 2024\nDiploma", [])
    assert result.facts.contact.name == ""
    assert result.warnings == ["line 1: first line does not look like a name; name left empty"]
    edu = result.facts.education[0]
    assert (edu.institution, edu.location, edu.start, edu.end, edu.degree) == (
        "Northfield Polytechnic",
        "Pune",
        "",
        "2024",
        "Diploma",
    )


def test_contact_odd_items() -> None:
    text = (
        "Asha Mehta\n"
        "asha.mehta@example.com — asha.m@example.org — www.example.com/asha — Portfolio\n"
        "+91 90000 00000 — +91 90000 11111 — Pune — Mumbai\n"
        "Skills\nCore: Python"
    )
    result = parse_resume(text, [])
    contact = result.facts.contact
    assert (contact.email, contact.phone, contact.location) == (
        "asha.mehta@example.com",
        "+91 90000 00000",
        "Pune",
    )
    assert result.warnings == [
        "line 2 (contact): unrecognised contact item skipped",
        "line 3 (contact): unrecognised contact item skipped",
        "line 3 (contact): unrecognised contact item skipped",
    ]


def test_unrecognised_lines_in_each_section() -> None:
    text = (
        "Asha Mehta\n"
        "Education\nstray education line\n"
        "Northfield College 2020 - 2024\nBSc\nanother stray line\n"
        "Experience\nstray experience line\n"
        "Brightlane Analytics June 2025 – Present\n– Did work\n"
        "Projects\nstray project line\n"
        "Skills\nno group yet\nCore: Python"
    )
    result = parse_resume(text, [])
    assert result.warnings == [
        "line 3 (Education): unrecognised line skipped",
        "line 6 (Education): unrecognised line skipped",
        "line 8 (Experience): unrecognised line skipped",
        "line 12 (Projects): unrecognised line skipped",
        "line 14 (Skills): unrecognised line skipped",
    ]
    edu = result.facts.education[0]
    assert (edu.institution, edu.location, edu.start, edu.end, edu.degree) == (
        "Northfield College",
        "",
        "2020",
        "2024",
        "BSc",
    )
    exp = result.facts.experience[0]
    assert (exp.company, exp.title, exp.start, exp.end) == (
        "Brightlane Analytics",
        "",
        "June 2025",
        "Present",
    )


def test_project_tool_lists_that_wrap_or_stay_open() -> None:
    text = (
        "Asha Mehta\nProjects\n"
        "Alpha Tool Jan 2025\nTool: [Python, FastAPI (async,\nworkers), Redis]\n– Did alpha\n"
        "Beta Tool: Data Mover Feb 2025\nTools: [Go, Rust\n– Did beta\n"
        "Gamma Feb 2025\nDelta Mar 2025 – Apr 2025\nTech Stack: [Java,\nKotlin"
    )
    result = parse_resume(text, [])
    alpha, beta, gamma, delta = result.facts.projects
    assert [t.text for t in alpha.tools] == ["Python", "FastAPI (async, workers)", "Redis"]
    assert [b.id for b in alpha.bullets] == ["proj1.b1"]
    assert (beta.name, beta.subtitle) == ("Beta Tool", "Data Mover")
    assert [t.text for t in beta.tools] == ["Go", "Rust"]
    assert [b.text for b in beta.bullets] == ["Did beta"]
    assert gamma.tools == gamma.bullets == []
    assert delta.date == "Mar 2025 – Apr 2025"
    assert [t.text for t in delta.tools] == ["Java", "Kotlin"]
    assert result.warnings == []


def test_project_header_on_the_last_line() -> None:
    result = parse_resume("Asha Mehta\nProjects\nOmega Planner Jun 2025", [])
    assert [(p.id, p.name, p.date) for p in result.facts.projects] == [
        ("proj1", "Omega Planner", "Jun 2025")
    ]
    assert result.warnings == []


def test_skill_groups_edge_cases() -> None:
    text = (
        "Asha Mehta\nSkills\n"
        "Programming:\nPython, SQL, .\n"
        "Programming: Go\n"
        "Empty:\n"
        "Systems, Concurrency & Networking: Async Programming (asyncio), Multithreading,"
        "Multiprocessing."
    )
    result = parse_resume(text, [])
    skills = result.facts.skills
    assert [(g.id, [f.text for f in g.items]) for g in skills] == [
        ("skill.programming", ["Python", "SQL"]),
        ("skill.programming-2", ["Go"]),
        (
            "skill.systems-concurrency-networking",
            ["Async Programming (asyncio)", "Multithreading", "Multiprocessing"],
        ),
    ]
    assert result.warnings == ["skill group 'Empty' has no items; skipped"]


def test_ungrounded_facts_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = [
        *("contact.email", "contact.link1", "contact.lang1", "edu1.cgpa"),
        *("exp1.title", "exp1.b1", "proj1.name", "proj1.t1", "proj1.b2", "skill.programming.1"),
        "skill.machine-learning.name",
    ]
    monkeypatch.setattr(parser, "verify_grounding", lambda facts, text, links: bad)
    result = parse_resume(fixture_text(), FIXTURE_LINKS)
    assert result.warnings == [f"fact {i} dropped: not found in the resume text" for i in bad]
    assert list(result.facts.all_facts()) == [i for i in EXPECTED_IDS if i not in bad]
    assert result.facts.contact.email == ""
    assert result.facts.education[0].cgpa == ""
    assert [b.id for b in result.facts.projects[0].bullets] == ["proj1.b1"]
    assert [g.name for g in result.facts.skills][:2] == ["Programming", ""]


def test_parser_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(parser, "_parse_section", explode)
    result = parse_resume(fixture_text(), FIXTURE_LINKS)
    assert result.facts == FactsBank()
    assert result.warnings == ["parser error (RuntimeError); nothing was extracted"]
