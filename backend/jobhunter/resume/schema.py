"""Facts bank schema: the single source of truth for hard rule 2 (no invented content)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator
from pydantic_core import InitErrorDetails, PydanticCustomError

FactKind = Literal[
    "contact", "education", "experience", "project", "bullet", "skill", "language", "link"
]

# A number token, kept as written with the unit or symbol attached to it:
#   start   - not glued to a preceding letter or digit
#   prefix  - optional single letter or currency sign right before the digits (v3, K2, T4, $5)
#   digits  - digits with optional decimal or thousands groups (1.5, 1,200, 8.80)
#   unit    - optional letters, optionally after one hyphen (12s, 70B, 4-bit, 10-node)
#   symbols - optional trailing percent or plus signs (87%, 1,200+)
# Digits glued to a word ("Qwen2") are part of that word and are not number tokens.
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:[A-Za-z$₹€£](?=\d))?"
    r"\d+(?:[.,]\d+)*"
    r"(?:-?[A-Za-z]+)?"
    r"[%+]*"
)

# Words inside parentheses that describe a level, not a tool: "AWS (Basic)".
_LEVEL_WORDS = frozenset(
    {"basic", "beginner", "intermediate", "advanced", "familiar", "proficient", "expert"}
)
_PAREN_RE = re.compile(r"\(([^()]*)\)")


def at_word_edges(text: str, start: int, end: int) -> bool:
    """Whether text[start:end] is a whole word or number of text, not a part of one.

    This one rule serves both grounding and number tokens, so the two always agree.
    Not whole: "Java" in "JavaScript", "C" in "C++", "Go" in "Go-to-market",
    "5%" in "87.5%", "200" in "1,200", "12" or "Python 3" in "Python 3.12",
    ".NET" or "NET" in "ASP.NET", "8B" in "Llama-3.1-8B" (a hyphenated word).
    """
    return start < end and not _glued_before(text, start) and not _glued_after(text, end)


def _char(text: str, index: int) -> str:
    """The character at index, or "" outside the text (never wraps around)."""
    return text[index] if 0 <= index < len(text) else ""


def _glued_before(text: str, start: int) -> bool:
    before, prev, first = _char(text, start - 1), _char(text, start - 2), text[start]
    if before.isalnum():
        return True
    if before in (".", ",") and prev.isdigit() and first.isdigit():
        return True  # inside a decimal or thousands number: "87.5", "1,200"
    if before == "." and prev.isalnum() and first.isalpha():
        return True  # inside a dotted name: "ASP.NET", "Node.js"
    if before == "-" and prev.isalnum():
        word = text[: start - 1].split()[-1]
        return any(ch.isalpha() for ch in word)  # "Llama-3.1-8B", "T-SQL"; not "2019-2020"
    return False


def _glued_after(text: str, end: int) -> bool:
    after, nxt, last = _char(text, end), _char(text, end + 1), text[end - 1]
    if after.isalnum() or after in ("+", "#"):
        return True
    if after == "-" and nxt.isalpha():
        return True
    if after in (".", ",") and last.isdigit() and nxt.isdigit():
        return True  # "87" in "87.5", "1" in "1,200"
    return after == "." and last.isalnum() and nxt.isalpha()  # "ASP" in "ASP.NET"


def extract_numbers(text: str) -> list[str]:
    """Return every number token in the text (see NUMBER_RE), in order, without repeats.
    A token that is part of a longer word ("4" in "GPT-4") is not a number of the text."""
    tokens = (m.group(0) for m in NUMBER_RE.finditer(text) if at_word_edges(text, *m.span()))
    return list(dict.fromkeys(tokens))


def expand_term(item: str) -> list[str]:
    """Return a skill or tool item plus its parts in parentheses.

    "Groq (Llama 3.3 70B)" gives ["Groq (Llama 3.3 70B)", "Groq", "Llama 3.3 70B"];
    "Fine-tuning (QLoRA/PEFT)" gives the item, "Fine-tuning", "QLoRA" and "PEFT".
    Level words such as "Basic" are left out.
    """
    terms = [item.strip()]
    if "(" in item:
        terms.append(item.split("(", 1)[0].strip())
        for inner in _PAREN_RE.findall(item):
            parts = re.split(r"[/,]", inner)
            terms.extend(p.strip() for p in parts if p.strip().lower() not in _LEVEL_WORDS)
    return list(dict.fromkeys(t for t in terms if t))


class Fact(BaseModel):
    """One piece of text taken word for word from the resume."""

    id: str
    kind: FactKind
    text: str


class Bullet(Fact):
    """A bullet line, with the numbers and skill or tool terms it contains."""

    numbers: list[str] = Field(default_factory=list)
    terms: list[str] = Field(default_factory=list)


class Education(BaseModel):
    id: str
    institution: str = ""
    degree: str = ""
    field: str = ""
    start: str = ""
    end: str = ""
    cgpa: str = ""
    location: str = ""


class Experience(BaseModel):
    id: str
    company: str = ""
    title: str = ""
    start: str = ""
    end: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


class Project(BaseModel):
    id: str
    name: str = ""
    subtitle: str = ""
    date: str = ""
    tools: list[Fact] = Field(default_factory=list)
    bullets: list[Bullet] = Field(default_factory=list)


class SkillGroup(BaseModel):
    id: str
    name: str = ""
    items: list[Fact] = Field(default_factory=list)


class Contact(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[Fact] = Field(default_factory=list)
    languages: list[Fact] = Field(default_factory=list)


EDUCATION_FIELDS = ("institution", "location", "degree", "field", "start", "end", "cgpa")
EXPERIENCE_FIELDS = ("company", "title", "start", "end")
PROJECT_FIELDS = ("name", "subtitle", "date")
SKILL_GROUP_FIELDS = ("name",)
CONTACT_FIELDS = ("name", "email", "phone", "location")


def _field_facts(
    model: BaseModel, prefix: str, fields: tuple[str, ...], kind: FactKind
) -> Iterator[Fact]:
    """Yield one fact per non-empty string field, with id "<prefix>.<field>"."""
    for name in fields:
        value = getattr(model, name)
        if value:
            yield Fact(id=f"{prefix}.{name}", kind=kind, text=value)


def _duplicate_id_error(fact_id: str) -> ValidationError:
    """A validation error that names the id only. Its input is the id, so an API 422 body
    never echoes the facts (FastAPI copies the input of each error into the response)."""
    detail: InitErrorDetails = {
        "type": PydanticCustomError(
            "duplicate_fact_id", "duplicate fact id: {fact_id}", {"fact_id": fact_id}
        ),
        "loc": (),
        "input": fact_id,
    }
    return ValidationError.from_exception_data("FactsBank", [detail])


class FactsBank(BaseModel):
    """Everything the resume says, each piece with a stable id. Fact ids are unique."""

    version: int = 1
    contact: Contact = Field(default_factory=Contact)
    education: list[Education] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[SkillGroup] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_fact_ids(self) -> FactsBank:
        """Reject a repeated fact id: in all_facts() the last one would hide the first."""
        seen: set[str] = set()
        for fact in self.iter_facts():
            if fact.id in seen:
                raise _duplicate_id_error(fact.id)
            seen.add(fact.id)
        return self

    def iter_facts(self) -> Iterator[Fact]:
        """Every fact in resume order. Checks of every fact use this, not all_facts()."""
        yield from _field_facts(self.contact, "contact", CONTACT_FIELDS, "contact")
        yield from self.contact.links
        yield from self.contact.languages
        for edu in self.education:
            yield from _field_facts(edu, edu.id, EDUCATION_FIELDS, "education")
        for exp in self.experience:
            yield from _field_facts(exp, exp.id, EXPERIENCE_FIELDS, "experience")
            yield from exp.bullets
        for proj in self.projects:
            yield from _field_facts(proj, proj.id, PROJECT_FIELDS, "project")
            yield from proj.tools
            yield from proj.bullets
        for group in self.skills:
            yield from _field_facts(group, group.id, SKILL_GROUP_FIELDS, "skill")
            yield from group.items

    def all_facts(self) -> dict[str, Fact]:
        """Map fact id to fact, in resume order. Scalar fields appear as "<entry id>.<field>"
        (a skill group name is "<group id>.name")."""
        return {fact.id: fact for fact in self.iter_facts()}

    def vocabulary(self) -> set[str]:
        """Every skill and tool term (with its parts in parentheses), lower-cased."""
        items = [f.text for g in self.skills for f in g.items]
        items += [f.text for p in self.projects for f in p.tools]
        return {term.lower() for item in items for term in expand_term(item)}

    def all_numbers(self) -> set[str]:
        """Every number token in the resume, except in contact details and link URLs."""
        texts = (f.text for f in self.iter_facts() if f.kind not in ("contact", "link"))
        return {number for text in texts for number in extract_numbers(text)}
