"""Grounding rules (QC phase 0, B2a, B2b and B2c). Made-up text only.

B2a: text glued across lines the parser keeps apart is not grounded.
B2c: a part of a source word or number is not grounded.
B2b: a duplicate fact id cannot hide an invented fact.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from jobhunter.resume import parser
from jobhunter.resume.parser import parse_resume, verify_grounding
from jobhunter.resume.schema import Bullet, Experience, Fact, FactsBank

SKILLS = (
    "Asha Mehta\nSkills\n"
    "Programming: Python, Java\nScripting: Bash, PowerShell\nDatabases: MySQL, PostgreSQL"
)
TWO_LINES = "Programming: Python, Java\nScripting: Bash, PowerShell"
WORDS = (
    "Asha Mehta\nSkills\n"
    "Languages: JavaScript, MySQL, C++, C#, PySpark\n"
    "Strategy: Go-to-market planning\n"
    "Experience\nAcme – Analyst 2020 – 2021\n"
    "– Cut report time by 15% for 140 users across 12 teams."
)
INVENTED = "Led a team of 40 engineers across 3 countries."


def _grounded(text: str, source: str) -> bool:
    return verify_grounding([Fact(id="x", kind="skill", text=text)], source, []) == []


# ---------------------------------------------------------------- B2a: across lines


@pytest.mark.parametrize("source", [SKILLS, TWO_LINES], ids=["skills-section", "bare-lines"])
@pytest.mark.parametrize("text", ["JavaScript", "Python, JavaScript", "PowerShell Databases"])
def test_text_glued_across_separate_lines_is_not_grounded(source: str, text: str) -> None:
    assert not _grounded(text, source)


@pytest.mark.parametrize(
    "text", ["Python, Java", "Java", "Bash, PowerShell", "PowerShell", "MySQL, PostgreSQL"]
)
def test_text_inside_one_line_stays_grounded(text: str) -> None:
    assert _grounded(text, SKILLS)


def test_separate_skill_lines_parse_and_ground() -> None:
    result = parse_resume(SKILLS, [])
    assert result.warnings == []
    assert [[f.text for f in g.items] for g in result.facts.skills] == [
        ["Python", "Java"],
        ["Bash", "PowerShell"],
        ["MySQL", "PostgreSQL"],
    ]


def test_skill_item_wrapped_at_a_hyphen_is_grounded_in_its_joined_form() -> None:
    """The one real-resume fact that needed the old squashed form has this shape:
    a skill item split after "letter-" at a line end, the next line starting with a letter."""
    source = "Asha Mehta\nSkills\nSystems: Async Programming, Event-\nDriven Systems, Sockets"
    result = parse_resume(source, [])
    assert result.warnings == []
    assert [f.text for f in result.facts.skills[0].items] == [
        "Async Programming",
        "Event-Driven Systems",
        "Sockets",
    ]
    assert _grounded("Event-Driven Systems", source)
    assert not _grounded("EventDriven Systems", source)


def test_a_bullet_wrapped_over_a_page_footer_is_grounded_as_the_parser_joins_it() -> None:
    source = (
        "Asha Mehta\nExperience\nAcme – Analyst 2020 – 2021\n"
        "– Built dashboards for\nPage 1 of 2\n12 retail teams."
    )
    result = parse_resume(source, [])
    assert [b.text for b in result.facts.experience[0].bullets] == [
        "Built dashboards for 12 retail teams."
    ]
    assert result.warnings == ["line 5: page number or footer skipped"]
    assert not _grounded("for Page 1", source)


# ---------------------------------------------------------------- B2c: word edges


@pytest.mark.parametrize(
    "text", ["Java", "Script", "SQL", "C", "Spark", "Py", "Go", "Go-to", "5%", "40", "2 teams"]
)
def test_part_of_a_word_or_number_is_not_grounded(text: str) -> None:
    assert not _grounded(text, WORDS)


@pytest.mark.parametrize(
    "text",
    [
        "JavaScript",
        "JavaScript, MySQL",
        "C++",
        "C#",
        "PySpark",
        "Go-to-market",
        "15%",
        "140",
        "12 teams",
        "Cut report time by 15% for 140 users across 12 teams.",
    ],
)
def test_whole_words_and_numbers_stay_grounded(text: str) -> None:
    assert _grounded(text, WORDS)


def test_every_occurrence_is_checked_not_only_the_first() -> None:
    source = "Asha Mehta\nSkills\nLanguages: JavaScript, Java"
    assert _grounded("Java", source)


def test_word_edge_rules_parse_cleanly() -> None:
    result = parse_resume(WORDS, [])
    assert result.warnings == []
    assert [f.text for f in result.facts.skills[0].items] == [
        "JavaScript",
        "MySQL",
        "C++",
        "C#",
        "PySpark",
    ]


def test_grounding_falls_back_to_single_lines_if_grouping_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def explode(*args: object) -> None:
        raise RuntimeError("boom")

    source = "Asha Mehta\nSkills\nCore: Python, Event-\nDriven Design"
    monkeypatch.setattr(parser, "_units", explode)
    assert _grounded("Python", source)
    assert not _grounded("Event-Driven Design", source)


# ---------------------------------------------------------------- B2b: duplicate ids


def _bullet(fact_id: str, text: str) -> dict[str, str]:
    return {"id": fact_id, "kind": "bullet", "text": text}


def _skill(fact_id: str, text: str) -> dict[str, str]:
    return {"id": fact_id, "kind": "skill", "text": text}


DUPLICATES = {
    "bullet": {
        "experience": [
            {
                "id": "exp1",
                "bullets": [_bullet("exp1.b1", INVENTED), _bullet("exp1.b1", "Built dashboards.")],
            }
        ]
    },
    "bullet-vs-field": {
        "experience": [
            {"id": "exp1", "company": "Acme", "bullets": [_bullet("exp1.company", INVENTED)]}
        ]
    },
    "entry-id": {
        "education": [
            {"id": "edu1", "institution": "Northfield"},
            {"id": "edu1", "institution": "Southfield", "degree": "BSc"},
        ]
    },
    "tool": {
        "projects": [{"id": "proj1", "tools": [_skill("p.t1", "Go"), _skill("p.t1", "Rust")]}]
    },
    "skill": {
        "skills": [
            {"id": "skill.a", "items": [_skill("skill.a.1", "Go")]},
            {"id": "skill.b", "items": [_skill("skill.a.1", "Rust")]},
        ]
    },
    "link": {
        "contact": {
            "links": [
                {"id": "contact.link1", "kind": "link", "text": "https://example.com/a"},
                {"id": "contact.link1", "kind": "link", "text": "https://example.com/b"},
            ]
        }
    },
    "language": {
        "contact": {
            "languages": [
                {"id": "contact.lang1", "kind": "language", "text": "Hindi"},
                {"id": "contact.lang1", "kind": "language", "text": "Tamil"},
            ]
        }
    },
}
DUPLICATE_IDS = {
    "bullet": "exp1.b1",
    "bullet-vs-field": "exp1.company",
    "entry-id": "edu1.institution",
    "tool": "p.t1",
    "skill": "skill.a.1",
    "link": "contact.link1",
    "language": "contact.lang1",
}


@pytest.mark.parametrize("case", list(DUPLICATES))
def test_duplicate_fact_id_is_rejected_naming_only_the_id(case: str) -> None:
    with pytest.raises(ValidationError) as caught:
        FactsBank.model_validate(DUPLICATES[case])
    fact_id = DUPLICATE_IDS[case]
    errors = caught.value.errors()
    assert [(e["type"], e["msg"], e["input"]) for e in errors] == [
        ("duplicate_fact_id", f"duplicate fact id: {fact_id}", fact_id)
    ]
    assert "Led a team" not in str(caught.value)
    assert "Led a team" not in caught.value.json()


def test_iterating_every_fact_reports_an_invented_duplicate() -> None:
    """Even a bank built without validation is checked fact by fact, never through the dict."""
    source = "Asha Mehta\nExperience\nAcme – Analyst 2020 – 2021\n– Built dashboards."
    bank = FactsBank.model_construct(
        experience=[
            Experience.model_construct(
                id="exp1",
                bullets=[
                    Bullet(id="exp1.b1", kind="bullet", text=INVENTED),
                    Bullet(id="exp1.b1", kind="bullet", text="Built dashboards."),
                ],
            )
        ]
    )
    assert verify_grounding(bank.iter_facts(), source, []) == ["exp1.b1"]


# ---------------------------------------------------------------- N1: skill group names


def _group_bank(name: str) -> FactsBank:
    return FactsBank.model_validate(
        {
            "skills": [
                {
                    "id": "skill.programming",
                    "name": name,
                    "items": [_skill("skill.programming.1", "Python")],
                }
            ]
        }
    )


def test_a_skill_group_name_is_a_fact_with_a_field_id() -> None:
    facts = list(_group_bank("Programming").iter_facts())
    assert [(f.id, f.kind, f.text) for f in facts] == [
        ("skill.programming.name", "skill", "Programming"),
        ("skill.programming.1", "skill", "Python"),
    ]
    assert [f.id for f in _group_bank("").iter_facts()] == ["skill.programming.1"]


def test_an_invented_skill_group_name_is_not_grounded() -> None:
    source = "Asha Mehta\nSkills\nProgramming: Python, Java"
    assert verify_grounding(_group_bank("Programming").iter_facts(), source, []) == []
    invented = _group_bank("Kubernetes Certified Administrator").iter_facts()
    assert verify_grounding(invented, source, []) == ["skill.programming.name"]


def test_an_item_cannot_reuse_the_group_name_id() -> None:
    data = {"skills": [{"id": "s", "name": "Core", "items": [_skill("s.name", "Go")]}]}
    with pytest.raises(ValidationError) as caught:
        FactsBank.model_validate(data)
    assert [e["input"] for e in caught.value.errors()] == ["s.name"]
