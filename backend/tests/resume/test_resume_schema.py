"""Facts bank schema: number tokens, term expansion and the FactsBank helpers."""

from __future__ import annotations

import pytest

from jobhunter.resume.schema import (
    Bullet,
    Contact,
    Experience,
    Fact,
    FactsBank,
    Project,
    SkillGroup,
    expand_term,
    extract_numbers,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Achieved 87% latency reduction (12s→1.5s).", ["87%", "12s", "1.5s"]),
        ("semantic search over 1,200+ products", ["1,200+"]),
        ("a 10-node agent that classifies 10 intents", ["10-node", "10"]),
        ("QLoRA (4-bit, free Kaggle T4) with 65 tests", ["4-bit", "T4", "65"]),
        ("Saaras v3 and Bulbul v3 with Kimi K2", ["v3", "K2"]),
        ("matched every column across 152 rows.", ["152"]),
        ("Llama 3.3 70B", ["3.3", "70B"]),
        ("CGPA: 8.80", ["8.80"]),
        ("Aug,2023 - July,2026", ["2023", "2026"]),
        ("saved $5M and ₹20K+ for 3x users", ["$5M", "₹20K+", "3x"]),
        ("Qwen2 and GPT-4 and no digits here", []),
        ("plain words only", []),
    ],
)
def test_extract_numbers(text: str, expected: list[str]) -> None:
    assert extract_numbers(text) == expected


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ("Python", ["Python"]),
        ("Groq (Llama 3.3 70B)", ["Groq (Llama 3.3 70B)", "Groq", "Llama 3.3 70B"]),
        (
            "Fine-tuning (QLoRA/PEFT)",
            ["Fine-tuning (QLoRA/PEFT)", "Fine-tuning", "QLoRA", "PEFT"],
        ),
        ("AWS (Basic)", ["AWS (Basic)", "AWS"]),
        (
            "Async Programming (asyncio)",
            ["Async Programming (asyncio)", "Async Programming", "asyncio"],
        ),
        ("Cloud (AWS, GCP)", ["Cloud (AWS, GCP)", "Cloud", "AWS", "GCP"]),
        ("  ", []),
    ],
)
def test_expand_term(item: str, expected: list[str]) -> None:
    assert expand_term(item) == expected


def _bank() -> FactsBank:
    bullet = Bullet(
        id="exp1.b1", kind="bullet", text="Cut cost by 40% using Redis", numbers=["40%"]
    )
    return FactsBank(
        contact=Contact(
            name="Asha Mehta",
            email="asha.mehta@example.com",
            phone="+91 90000 00000",
            links=[Fact(id="contact.link1", kind="link", text="https://example.com/a1")],
        ),
        experience=[
            Experience(id="exp1", company="Brightlane", start="June 2025", bullets=[bullet])
        ],
        projects=[
            Project(
                id="proj1",
                name="RouteWise",
                tools=[Fact(id="proj1.t1", kind="skill", text="Groq (Llama 3.3 70B)")],
            )
        ],
        skills=[
            SkillGroup(
                id="skill.data",
                name="Data",
                items=[Fact(id="skill.data.1", kind="skill", text="Redis")],
            )
        ],
    )


def test_empty_bank_has_no_facts() -> None:
    bank = FactsBank()
    assert bank.version == 1
    assert bank.all_facts() == {}
    assert bank.vocabulary() == set()
    assert bank.all_numbers() == set()


def test_all_facts_includes_contact_fields_and_skips_empty_fields() -> None:
    facts = _bank().all_facts()
    assert list(facts) == [
        "contact.name",
        "contact.email",
        "contact.phone",
        "contact.link1",
        "exp1.company",
        "exp1.start",
        "exp1.b1",
        "proj1.name",
        "proj1.t1",
        "skill.data.name",
        "skill.data.1",
    ]
    assert facts["contact.email"].kind == "contact"
    assert facts["exp1.start"].text == "June 2025"


def test_vocabulary_is_lower_cased_with_parenthetical_parts() -> None:
    assert _bank().vocabulary() == {"redis", "groq (llama 3.3 70b)", "groq", "llama 3.3 70b"}


def test_all_numbers_skips_contact_and_links() -> None:
    assert _bank().all_numbers() == {"40%", "2025", "3.3", "70B"}


def test_json_shape_matches_the_api_contract() -> None:
    dumped = _bank().model_dump()
    assert set(dumped) == {"version", "contact", "education", "experience", "projects", "skills"}
    assert set(dumped["contact"]) == {"name", "email", "phone", "location", "links", "languages"}
    assert set(dumped["experience"][0]) == {"id", "company", "title", "start", "end", "bullets"}
    assert set(dumped["experience"][0]["bullets"][0]) == {"id", "kind", "text", "numbers", "terms"}
    assert set(dumped["projects"][0]) == {"id", "name", "subtitle", "date", "tools", "bullets"}
    assert set(dumped["skills"][0]) == {"id", "name", "items"}
    assert FactsBank.model_validate(dumped) == _bank()
