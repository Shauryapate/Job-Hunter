"""Rule-based resume parser. Turns resume text into a grounded facts bank. No LLM, no I/O.

Flow: clean the lines, drop page footers, take the name, split the rest into a contact block
and sections by heading, group each section into logical units (a bullet with its wrapped
lines, a wrapped tool list, a wrapped skill group), parse the units with small state machines,
fill bullet terms from the skill and tool vocabulary, then drop every fact that is not found
inside one unit of the source (grounding).
In Experience and Projects no line is ever dropped (_Grouper): a line that fits no clear rule
is still kept (as a new entry, a bullet or part of the bullet above) and is reported in the
warnings by line number. Only page footers and lines before the first entry are skipped, with
a warning.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field

from jobhunter.resume.schema import (
    CONTACT_FIELDS,
    EDUCATION_FIELDS,
    EXPERIENCE_FIELDS,
    PROJECT_FIELDS,
    SKILL_GROUP_FIELDS,
    Bullet,
    Contact,
    Education,
    Experience,
    Fact,
    FactsBank,
    Project,
    SkillGroup,
    at_word_edges,
    expand_term,
    extract_numbers,
)

Line = tuple[int, str]  # (1-based line number in the source text, whitespace-collapsed text)

_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_NUM_MONTH = r"(?:0?[1-9]|1[0-2])"
_YEAR = r"(?:19|20)\d{2}"
# "Aug 2022", "Aug,2022", "Jul.2019", "06/2020", "06-2020", "06.2020" or a bare year.
_DATE = rf"(?:{_MONTH}[.,]?\s*|{_NUM_MONTH}[/.-])?{_YEAR}"
_END = rf"(?:{_DATE}|present|current|now|ongoing)"
_RANGE = r"(?:\s*[-–—]\s*|\s+to\s+)"
# Short forms with a 2-digit year: "Jun 20", "May'20", "Jun '20" and "06/20".
_SHORT_YEAR = r"\d{2}(?!\d)"
_MONTH_SHORT = rf"{_MONTH}(?:\s*['’‘]\s*|\s+){_SHORT_YEAR}"
_NUM_SHORT = rf"{_NUM_MONTH}/{_SHORT_YEAR}"
_ANY_DATE = rf"(?:{_DATE}|{_MONTH_SHORT}|{_NUM_SHORT})"
_ANY_END = rf"(?:{_ANY_DATE}|present|current|now|ongoing)"
_ANY_RANGE = rf"{_ANY_DATE}{_RANGE}{_ANY_END}"
_YEAR_SPAN = rf"{_YEAR}\s*[-–—/]\s*{_SHORT_YEAR}"  # "2020-21", "2019/20"
# A date range anywhere in a line, for an entry header the parser had to guess.
_RANGE_SEARCH_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?:(?P<start>{_ANY_DATE}){_RANGE}(?P<end>{_ANY_END})"
    rf"|(?P<span_start>{_YEAR})\s*[-–—/]\s*(?P<span_end>{_SHORT_YEAR}))(?![A-Za-z0-9])",
    re.I,
)

_EDU_HEADER_RE = re.compile(
    rf"^(?P<head>.+?)\s+(?P<start>{_DATE})(?:{_RANGE}(?P<end>{_END}))?$", re.I
)
_EXP_HEADER_RES = (
    re.compile(rf"^(?P<head>.+?)\s+(?P<start>{_ANY_DATE}){_RANGE}(?P<end>{_ANY_END})$", re.I),
    re.compile(rf"^(?P<head>.+?)\s+(?P<start>{_YEAR})\s*[-–—/]\s*(?P<end>{_SHORT_YEAR})$", re.I),
)
# A project has one date or a range. A lone "06/20" is too much like a score ("9/10").
_PROJ_HEADER_RE = re.compile(
    rf"^(?P<head>.+?)\s+(?P<date>{_ANY_RANGE}|{_YEAR_SPAN}|{_DATE}|{_MONTH_SHORT})$", re.I
)
# A line that is only a date or a date range is never an entry header ("Jun 2020 – Aug 2020").
_DATE_ONLY_RE = re.compile(rf"^(?:{_ANY_RANGE}|{_YEAR_SPAN}|{_ANY_DATE})$", re.I)
# A date-like token. A line that holds one may start an entry, so it is never glued to a bullet:
# a range, a month with a year (also "May'20", "Jun '20", "Jun 20"), a numeric month with a year
# ("06/2020", "06/20"), a year span ("2020-21"), a duration in brackets ("(3 months)", "(6 mo)"),
# or a year at the end of the line. Not one: a bare year inside a sentence ("since 2021 we"),
# or a lower-case "may 20" (a verb and a number).
_DATE_LIKE_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?:{_ANY_RANGE}|{_MONTH}[.,]?\s*{_YEAR}|{_MONTH}\s*['’‘]\s*{_SHORT_YEAR}"
    rf"|(?-i:(?=[A-Z])){_MONTH}\s+{_SHORT_YEAR})(?![A-Za-z0-9])"
    rf"|(?<![A-Za-z0-9.,/])(?:{_NUM_MONTH}[/.-]{_YEAR}|{_NUM_SHORT}|{_YEAR_SPAN})(?![A-Za-z0-9])"
    r"|\(\s*\d+(?:\.\d+)?\s*(?:months?|mos?|yrs?|years?|weeks?|wks?)\.?\s*\)"
    rf"|(?<![A-Za-z0-9.,]){_YEAR}\)?$",
    re.I,
)
_DEGREE_RE = re.compile(
    r"^(?P<degree>.+?)(?:\s+in\s+(?P<field>.+?))?"
    r"(?:\s*[,|]?\s*\b(?:cgpa|gpa|cpi|sgpa)\s*:?\s*(?P<cgpa>\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?))?$",
    re.I,
)
# Degree and school-level abbreviations, matched with their case (so "BE" but not "be").
_DEGREE_ABBR_RE = re.compile(
    r"(?<![A-Za-z])(?:"
    r"[BM]\.?\s?(?:Tech|Sc|S|E|A|Com|Arch|Des|Pharm|Ed|Phil)|BCA|MCA|BBA|MBA|PGDM|PGDBA"
    r"|Ph\.?\s?D|D\.?\s?Phil|MBBS|BDS|LL\.?\s?[BM]|SSC|HSC|SSLC|CBSE|ICSE|ISC|I?GCSE|GSEB|IB|PUC"
    r")\.?(?![A-Za-z])"
)
# Degree and school-level words, matched in any case.
_DEGREE_WORD_RE = re.compile(
    r"\b(?:bachelor(?:'?s)?|master(?:'?s)?|diploma|doctor(?:ate)?|associate|graduation"
    r"|post\s*-?\s*graduat\w*|under\s*-?\s*graduat\w*|matriculation|intermediate"
    r"|(?:higher|senior)\s+secondary|secondary\s+school|high\s+school|state\s+board"
    r"|[ao][\s-]levels?|(?:class|std\.?|standard|grade)\s*(?:x|xii|10|12)(?:th)?|10th|12th)\b",
    re.I,
)
# A label at the start of an education line: such a line is never the degree.
_EDU_LABEL_RE = re.compile(
    r"^(?:relevant\s+)?(?:coursework|courses?|subjects|modules|cgpa|gpa|cpi|sgpa|percentage"
    r"|marks|score|achievements?|awards?|activities|thesis|dissertation)\b",
    re.I,
)
_ENTRY_SEP_RE = re.compile(r"\s+[–—|-]\s+")
_PROJECT_SEP_RE = re.compile(r"\s+[–—|-]\s+|:\s*")
# Bullet glyphs, including Word's symbol-font bullets (the Unicode private use area).
# The marks "-", "*", "+", ">" and Word's level-2 "o" are bullets only when a space follows.
_GLYPHS = "–—•●▪◦➢➤○■□►▶▸▹◆◇✓✔❖♦⁃‣·→⇒➔➜»›❯-"
_BULLET_RE = re.compile(rf"^(?:[{_GLYPHS}]\s*|[-*+>o]\s+)(?P<body>\S.*)$")
# What a plain line may start with: a letter, a digit, an opening bracket or quote, or a
# currency sign. A line that starts with any other symbol is a bullet with an unknown mark.
_PLAIN_START = "([{\"'“‘$₹€£"
# An unknown bullet mark: symbols, then a space, then the bullet text.
_MARK_RE = re.compile(r"^[^\w\s]+\s+(?P<body>\S.*)$")
# The end of a bullet line that clearly goes on in the next line: an open mark, or a word
# that cannot end a sentence. Not "+": "C++" and "3.10+" end a bullet.
_OPEN_END = ("-", ",", "&", "/", "(", ":", ";", "–", "—")
# fmt: off
_CONNECTORS = frozenset({
    "a", "an", "the", "and", "or", "nor", "but", "of", "with", "without", "to", "for", "in",
    "into", "on", "onto", "at", "by", "from", "as", "via", "using", "across", "over", "under",
    "between", "through", "within", "than", "per", "about", "after", "before", "during", "while",
    "which", "that", "who", "whose", "where", "including", "such", "like", "both", "either",
    "each", "every", "its", "their", "our", "his", "her", "my", "your", "is", "are", "was",
    "were", "be", "been", "being", "has", "have", "had", "also", "toward", "towards", "among",
    "upon", "around", "against", "along", "beyond", "plus", "vs", "vs.", "e.g.", "i.e.", "&",
})
# fmt: on
_FOOTER_RE = re.compile(
    r"^(?:page\s*\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?|\d{1,3}\s*(?:of|/)\s*\d{1,3}"
    r"|[-–—]?\s*\d{1,3}\s*[-–—]?)$",
    re.I,
)
_TOOL_RE = re.compile(r"^(?:tools?|tech(?:nologies|\s*stack)?|stack)\s*:\s*(?P<body>.*)$", re.I)
_SKILL_GROUP_RE = re.compile(r"^(?P<name>[^:]{1,50}?)\s*:\s*(?P<rest>.*)$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_PHONE_RE = re.compile(r"^[+(]*\d[\d\s().+-]{5,}\d$")
_LANGUAGES_RE = re.compile(r"^languages?\s*:\s*(?P<body>.+)$", re.I)
_URL_RE = re.compile(r"https?://|www\.|\.(?:com|io|dev|me|in|org)/", re.I)
_CONTACT_SEP_RE = re.compile(r"\s*[—|•·]\s*")

_SECTION_HEADINGS = {
    "education": "education",
    "academic background": "education",
    "academics": "education",
    "experience": "experience",
    "work experience": "experience",
    "professional experience": "experience",
    "internship": "experience",
    "internships": "experience",
    "employment": "experience",
    "projects": "projects",
    "personal projects": "projects",
    "academic projects": "projects",
    "key projects": "projects",
    "skills": "skills",
    "technical skills": "skills",
    "skills & tools": "skills",
    "skills and tools": "skills",
}
# Headings of sections this parser does not read. Their lines are reported, not guessed.
_OTHER_HEADINGS = frozenset(
    {
        "summary",
        "profile",
        "objective",
        "certifications",
        "certificates",
        "achievements",
        "awards",
        "honors",
        "publications",
        "interests",
        "hobbies",
        "activities",
        "extracurricular activities",
        "volunteering",
        "leadership",
        "coursework",
        "relevant coursework",
        "references",
        "languages",
        "positions of responsibility",
    }
)
# Visible labels of links whose URL lives only in the PDF link annotations.
_LINK_LABELS = frozenset(
    {"github", "gitlab", "linkedin", "portfolio", "website", "kaggle", "leetcode", "blog", "link"}
)
_MAX_HEADING_WORDS = 6
_MAX_GROUP_NAME_WORDS = 6
_MAX_PROJECT_GUESS_WORDS = 8


class ParseResult(BaseModel):
    facts: FactsBank
    warnings: list[str] = Field(default_factory=list)


@dataclass
class _Section:
    key: str  # "education" | "experience" | "projects" | "skills" | "other"
    heading: str
    lineno: int
    lines: list[Line] = field(default_factory=list)


@dataclass(frozen=True)
class _Layout:
    name: str
    contact: list[Line]
    sections: list[_Section]


_ItemKind = Literal["header", "guess", "bullet", "tools", "skip"]


@dataclass(frozen=True)
class _Item:
    """One logical unit of an Experience or Projects section.

    kind: "header" a recognised entry header, "guess" an entry header the parser had to guess,
    "bullet" a bullet with its wrapped lines, "tools" a tool line with its wrapped lines,
    "skip" a line before the first entry. warnings: the notes on its lines, in line order.
    """

    lineno: int
    text: str
    kind: _ItemKind
    warnings: tuple[str, ...] = ()
    dates: str = ""  # a date-only line right under a guessed header: that header's dates


class _Found(NamedTuple):
    """The dates found in a guessed header line."""

    head: str  # the line without its dates (the whole line when they sit in its middle)
    date: str  # the dates as written, "" when none were found
    start: str
    end: str
    span: tuple[int, int] | None = None  # where the dates sit in head, when head keeps them


@dataclass
class _SkillRun:
    """One skill group: its name, its item text line by line, and its source lines."""

    name: str
    parts: list[str]
    lines: list[str]


# ---------------------------------------------------------------- grounding


class _Source:
    """The logical units of the source, as the parser builds them.

    A unit is one line, or a bullet, tool list or skill group with its wrapped lines joined
    the way _join_wrapped joins them. A fact must sit inside one unit, at word edges, so text
    glued across lines the parser keeps apart, or a part of a word or number, is not grounded.
    """

    def __init__(self, units: Iterable[str]) -> None:
        self.units = [unit for unit in units if unit]

    def holds(self, value: str) -> bool:
        target = _normalise(value)
        return bool(target) and any(_occurs_at_edges(unit, target) for unit in self.units)


def _occurs_at_edges(unit: str, target: str) -> bool:
    """True when some occurrence of target in unit is a whole word or number of it
    (schema.at_word_edges, the rule number tokens use too)."""
    start = unit.find(target)
    while start != -1:
        if at_word_edges(unit, start, start + len(target)):
            return True
        start = unit.find(target, start + 1)
    return False


def _normalise(text: str) -> str:
    return " ".join(text.split())


def _source_of(text: str) -> _Source:
    """The units of the text. If grouping ever fails, fall back to single lines (stricter)."""
    lines = _clean_lines(text)
    try:
        return _Source(_units(_layout(lines, [])))
    except Exception:  # a grounding check must never crash a save
        return _Source(line for _, line in lines)


def verify_grounding(facts: Iterable[Fact], text: str, links: Sequence[str]) -> list[str]:
    """Return the ids of facts NOT found in the source.

    A link fact must equal one of the links. Any other fact must appear, after whitespace
    normalising, inside one logical unit of the text (see _Source), at word edges.
    Empty texts are never grounded. Pass every fact (FactsBank.iter_facts), not a dict.
    """
    source = _source_of(text)
    link_set = set(links)
    return [
        fact.id
        for fact in facts
        if not (fact.text in link_set if fact.kind == "link" else source.holds(fact.text))
    ]


def parse_resume(text: str, links: list[str]) -> ParseResult:
    """Parse resume text plus its link targets into a grounded facts bank. Never raises."""
    try:
        return _parse(text, list(dict.fromkeys(links)))
    except Exception as exc:  # last-resort guard: odd input must never crash a run
        warning = f"parser error ({type(exc).__name__}); nothing was extracted"
        return ParseResult(facts=FactsBank(), warnings=[warning])


def _parse(text: str, links: list[str]) -> ParseResult:
    lines = _clean_lines(text)
    if not lines:
        return ParseResult(facts=FactsBank(), warnings=["resume text is empty"])
    warnings: list[str] = []
    layout = _layout(lines, warnings)
    if not layout.sections:
        warnings.append("no section headings found")
    bank = FactsBank(contact=_parse_contact(layout.name, layout.contact, links, warnings))
    source = _Source(_units(layout))
    for section in layout.sections:
        _parse_section(section, bank, source, warnings)
    _fill_terms(bank)
    bad = verify_grounding(bank.iter_facts(), text, links)
    warnings.extend(f"fact {fact_id} dropped: not found in the resume text" for fact_id in bad)
    return ParseResult(facts=_drop_facts(bank, set(bad)) if bad else bank, warnings=warnings)


# ---------------------------------------------------------------- lines and sections


def _clean_lines(text: str) -> list[Line]:
    cleaned = ((n, _normalise(raw)) for n, raw in enumerate(text.splitlines(), start=1))
    return [(n, line) for n, line in cleaned if line]


def _layout(lines: list[Line], warnings: list[str]) -> _Layout:
    """Drop page footers, take the name, split the rest into the contact block and sections."""
    kept: list[Line] = []
    for lineno, line in lines:
        if _FOOTER_RE.match(line):
            warnings.append(f"line {lineno}: page number or footer skipped")
        else:
            kept.append((lineno, line))
    name, body = _take_name(kept, warnings)
    contact, sections = _split_sections(body)
    return _Layout(name=name, contact=contact, sections=sections)


def _units(layout: _Layout) -> list[str]:
    units = [layout.name, *(line for _, line in layout.contact)]
    for section in layout.sections:
        units.append(section.heading)
        units.extend(_section_units(section))
    return units


def _section_units(section: _Section) -> list[str]:
    if section.key in ("experience", "projects"):
        return [unit for item in _section_items(section) for unit in (item.text, item.dates)]
    if section.key == "skills":
        runs, loose = _skill_runs(section.lines)
        return [_join_wrapped(run.lines) for run in runs] + [line for _, line in loose]
    return [line for _, line in section.lines]


def _take_name(lines: list[Line], warnings: list[str]) -> tuple[str, list[Line]]:
    """The first line is the name when it looks like one (no heading, digits, @ or colon)."""
    if not lines:
        return "", []
    lineno, first = lines[0]
    looks_like_name = (
        _heading_key(first) is None
        and not any(ch.isdigit() or ch in "@:" for ch in first)
        and len(first.split()) <= _MAX_HEADING_WORDS
    )
    if looks_like_name:
        return first, lines[1:]
    warnings.append(f"line {lineno}: first line does not look like a name; name left empty")
    return "", lines


def _heading_key(line: str) -> str | None:
    """Section key of a heading line, or None. A heading may end with link labels."""
    words = line.split()
    if len(words) > _MAX_HEADING_WORDS:
        return None
    for cut in range(len(words), 0, -1):
        if not all(word.lower() in _LINK_LABELS for word in words[cut:]):
            break
        head = " ".join(words[:cut]).lower().rstrip(":")
        if head in _SECTION_HEADINGS:
            return _SECTION_HEADINGS[head]
        if head in _OTHER_HEADINGS:
            return "other"
    return None


def _split_sections(lines: list[Line]) -> tuple[list[Line], list[_Section]]:
    contact: list[Line] = []
    sections: list[_Section] = []
    for lineno, line in lines:
        key = _heading_key(line)
        if key is not None:
            sections.append(_Section(key=key, heading=line, lineno=lineno))
        elif sections:
            sections[-1].lines.append((lineno, line))
        else:
            contact.append((lineno, line))
    return contact, sections


def _parse_section(
    section: _Section, bank: FactsBank, source: _Source, warnings: list[str]
) -> None:
    if section.key == "education":
        _parse_education(section.lines, bank.education, warnings)
    elif section.key == "experience":
        _parse_experience(_section_items(section), bank.experience, warnings)
    elif section.key == "projects":
        _parse_projects(_section_items(section), bank.projects, warnings)
    elif section.key == "skills":
        _parse_skills(section.lines, bank.skills, source, warnings)
    else:
        warnings.append(
            f"line {section.lineno}: section '{section.heading}' is not read by the parser; "
            f"{len(section.lines)} lines skipped"
        )


def _skipped(lineno: int, section: str, what: str = "unrecognised line") -> str:
    return f"line {lineno} ({section}): {what} skipped"


def _note(lineno: int, section: str, what: str) -> str:
    return f"line {lineno} ({section}): {what}"


_DATES_UNKNOWN = "dates not recognised"
_ENTRY_GUESSED = "entry header guessed; please check"
_PROJECT_GUESSED = "project header guessed"
_JOINED = "line joined to the bullet above; please check"
_UNKNOWN_MARK = "unknown bullet mark"
_KEPT_AS_BULLET = "line kept as a bullet; please check"


# ---------------------------------------------------------------- text helpers


def _join_wrapped(parts: Sequence[str]) -> str:
    """Join physical lines: a word split by a hyphen ("Event-" + "Driven") gets no space."""
    text = ""
    for part in parts:
        if not text:
            text = part
        elif _splits_word(text, part):
            text += part
        else:
            text += " " + part
    return text


def _splits_word(before: str, after: str) -> bool:
    """Whether a word is split by a hyphen at the line end ("Event-" + "Driven")."""
    return len(before) > 1 and before.endswith("-") and before[-2].isalpha() and after[:1].isalpha()


def _split_items(text: str) -> list[str]:
    """Split on commas that are not inside parentheses; strip and drop empty items."""
    items: list[str] = []
    depth = 0
    current = ""
    for ch in text:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if ch == "," and depth <= 0:
            items.append(current)
            current = ""
        else:
            current += ch
    items.append(current)
    return [item.strip() for item in items if item.strip()]


def _split_head(head: str, separator: re.Pattern[str]) -> tuple[str, str]:
    parts = separator.split(head, maxsplit=1)
    return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else (head.strip(), "")


def _add_bullet(
    entry: Experience | Project | None, item: _Item, section: str, warnings: list[str]
) -> None:
    """Append a bullet with id "<entry id>.b<n>"; a bullet before any header is reported.
    A tool line that has no place of its own is kept as a bullet, with a warning."""
    if entry is None:
        what = "bullet without an entry header" if item.kind == "bullet" else "unrecognised line"
        warnings.append(_skipped(item.lineno, section, what))
        return
    if item.kind == "tools":
        warnings.append(_note(item.lineno, section, _KEPT_AS_BULLET))
    fact_id = f"{entry.id}.b{len(entry.bullets) + 1}"
    entry.bullets.append(
        Bullet(id=fact_id, kind="bullet", text=item.text, numbers=extract_numbers(item.text))
    )


# ---------------------------------------------------------------- grouping into units


def _section_items(section: _Section) -> list[_Item]:
    lines = section.lines
    if section.key == "experience":
        experience = _Grouper(
            lines, "Experience", lambda idx: _exp_header(lines[idx][1]) is not None
        )
        return experience.group()
    return _Grouper(lines, "Projects", lambda idx: _is_project_header(lines, idx)).group()


class _Grouper:
    """Groups the lines of an Experience or Projects section into items. No line is dropped.

    In order, a line is: a recognised header; a bullet; a tool line; the next line of an open
    tool list (not a line with a date-like token or an entry separator, nor a possible project
    header without a comma or the closing "]", and such a header with them is warned); a bullet
    with an unknown mark (warned); a date-only line (the dates of the guessed header above, else
    a new guessed entry); a line with a date-like token or an entry separator after content or
    at the start, a new guessed entry (warned); in Projects, a short capitalised line before a
    bullet, a tool line or a date line, a guessed project (warned); otherwise it is joined to
    the open bullet (warned when it starts with a capital letter or a digit and the bullet does
    not end open), or kept as a new bullet (warned). A line before the first entry is skipped
    with a warning.
    """

    def __init__(
        self, lines: Sequence[Line], section: str, header_at: Callable[[int], bool]
    ) -> None:
        self.lines = lines
        self.section = section
        self.header_at = header_at
        self.items: list[_Item] = []
        self.run: list[str] = []  # the open bullet or tool line, line by line
        self.run_kind: Literal["bullet", "tools"] = "bullet"
        self.run_start = 0
        self.run_warnings: list[str] = []
        self.bracket = False  # the open tool line is a "[...]" list
        self.state: Literal["start", "header", "body"] = "start"
        self.dates_due = False  # the next line holds the dates of the guessed header above

    def group(self) -> list[_Item]:
        for idx, (lineno, text) in enumerate(self.lines):
            self._take(idx, lineno, text)
        self._close()
        return self.items

    def _take(self, idx: int, lineno: int, text: str) -> None:
        if self.dates_due:
            self.dates_due = False
            self.items[-1] = replace(self.items[-1], dates=text)
            return
        bullet = _BULLET_RE.match(text)
        if self.header_at(idx):
            self._emit(lineno, text, "header")
            self.state = "header"
        elif bullet:
            self._open(lineno, bullet["body"], "bullet")
        elif tool := _TOOL_RE.match(text):
            self._open(lineno, text, "tools")
            self.bracket = tool["body"].startswith("[")
        elif self._tool_list_open() and self._continues_tools(idx, text):
            if self.section == "Projects" and _looks_like_project(self.lines, idx):
                self.run_warnings.append(_note(lineno, self.section, _JOINED))  # by "," or "]"
            self.run.append(text)
        elif not (text[0].isalnum() or text[0] in _PLAIN_START):
            self._marked(lineno, text)
        else:
            self._plain(idx, lineno, text)

    def _plain(self, idx: int, lineno: int, text: str) -> None:
        """A line with no bullet mark that is no header and no tool line."""
        project_like = self.section == "Projects" and _looks_like_project(self.lines, idx)
        if _DATE_ONLY_RE.match(text):
            self._date_line(idx, lineno, text)
        elif self.state != "header" and (_DATE_LIKE_RE.search(text) or _ENTRY_SEP_RE.search(text)):
            self._guess(idx, lineno, text, "")
        elif project_like and self.state != "header" and not self._bullet_ends_open():
            self._guess(idx, lineno, text, _PROJECT_GUESSED)
        elif self.run and self.run_kind == "bullet":
            self._join(lineno, text, project_like)
        elif self.state == "start":
            self._emit(lineno, text, "skip", _skipped(lineno, self.section))
        else:
            self._open(lineno, text, "bullet", _note(lineno, self.section, _KEPT_AS_BULLET))

    def _date_line(self, idx: int, lineno: int, text: str) -> None:
        """A line that is only dates. It never names an entry after a month."""
        if self.state == "start":
            self._emit(lineno, text, "skip", _skipped(lineno, self.section))
        elif self.state == "header":
            self._open(lineno, text, "bullet", _note(lineno, self.section, _KEPT_AS_BULLET))
        else:
            self._guess(idx, lineno, text, "")

    def _guess(self, idx: int, lineno: int, text: str, what: str) -> None:
        """A guessed entry header. Its warning says whether its dates were found."""
        dated = bool(_found_dates(text, projects=self.section == "Projects").date)
        following = self.lines[idx + 1][1] if idx + 1 < len(self.lines) else ""
        self.dates_due = not dated and bool(_DATE_ONLY_RE.match(following))
        if not what:
            what = _ENTRY_GUESSED if dated or self.dates_due else _DATES_UNKNOWN
        self._emit(lineno, text, "guess", _note(lineno, self.section, what))
        self.state = "header"

    def _marked(self, lineno: int, text: str) -> None:
        """A line that starts with a symbol that is no known bullet mark."""
        if not any(ch.isalnum() for ch in text):
            self._emit(lineno, text, "skip", _skipped(lineno, self.section, "line of symbols"))
            return
        mark = _MARK_RE.match(text)
        body = mark["body"] if mark else text  # "+20% revenue" keeps its sign
        self._open(lineno, body, "bullet", _note(lineno, self.section, _UNKNOWN_MARK))

    def _join(self, lineno: int, text: str, project_like: bool) -> None:
        """Join a line to the open bullet; warn when it may start something new."""
        before = self.run[-1]
        word = text.lstrip(_PLAIN_START)  # "“Power BI” for 12 teams" starts with "Power"
        capital = _starts_capitalised(word) or word[:1].isdigit()
        if (capital and not _ends_open(before)) or (
            project_like and not _splits_word(before, text)
        ):
            self.run_warnings.append(_note(lineno, self.section, _JOINED))
        self.run.append(text)

    def _bullet_ends_open(self) -> bool:
        return bool(self.run) and self.run_kind == "bullet" and _ends_open(self.run[-1])

    def _tool_list_open(self) -> bool:
        """A "[...]" tool list stays open until its "]"; a plain one while it ends with ","."""
        if not self.run or self.run_kind != "tools":
            return False
        last = self.run[-1]
        return "]" not in last if self.bracket else last.endswith(",")

    def _continues_tools(self, idx: int, text: str) -> bool:
        """The next line of an open tool list. A line with a date-like token or an entry
        separator is never one. A line that could be a project header is one only when it
        shows it is part of the list: it holds a comma, or the closing "]" of a "[...]" list."""
        if _DATE_LIKE_RE.search(text) or _ENTRY_SEP_RE.search(text):
            return False
        listed = "," in text or (self.bracket and "]" in text)
        return listed or not (self.section == "Projects" and _looks_like_project(self.lines, idx))

    def _open(
        self, lineno: int, text: str, kind: Literal["bullet", "tools"], *warnings: str
    ) -> None:
        self._close()
        self.run, self.run_kind, self.run_start = [text], kind, lineno
        self.run_warnings = list(warnings)
        self.state = "body"

    def _emit(self, lineno: int, text: str, kind: _ItemKind, *warnings: str) -> None:
        self._close()
        self.items.append(_Item(lineno, text, kind, warnings))

    def _close(self) -> None:
        if self.run:
            text = _join_wrapped(self.run)
            self.items.append(_Item(self.run_start, text, self.run_kind, tuple(self.run_warnings)))
            self.run, self.run_warnings = [], []


def _starts_capitalised(text: str) -> bool:
    """A capital letter, or a brand such as "eClerx" or "iMerit"."""
    return text[:1].isupper() or (text[:1].islower() and text[1:2].isupper())


def _ends_open(text: str) -> bool:
    return text.endswith(_OPEN_END) or text.split()[-1].lower() in _CONNECTORS


def _looks_like_project(lines: Sequence[Line], idx: int) -> bool:
    """A short capitalised line without a full stop, before a bullet, a tool line or a date
    line: an undated project header."""
    text = lines[idx][1]
    if len(text.split()) > _MAX_PROJECT_GUESS_WORDS or text.endswith("."):
        return False
    following = lines[idx + 1][1] if idx + 1 < len(lines) else ""
    after = (_BULLET_RE, _TOOL_RE, _DATE_ONLY_RE)
    return _starts_capitalised(text) and any(rx.match(following) for rx in after)


def _found_dates(text: str, *, projects: bool) -> _Found:
    """The dates in a guessed header line: a project's dated header form, a date range found
    anywhere, or the whole line when it is only a date (then it is the end date)."""
    if projects and not _DATE_ONLY_RE.match(text):
        header = _PROJ_HEADER_RE.match(text)
        if header:
            return _Found(header["head"], header["date"], "", "")
    match = _RANGE_SEARCH_RE.search(text)
    if match is None:
        return _Found("", text, "", text) if _DATE_ONLY_RE.match(text) else _Found(text, "", "", "")
    before, after = text[: match.start()], text[match.end() :]
    start = match["start"] or match["span_start"]
    end = match["end"] or match["span_end"]
    if not after.strip(" )]"):
        return _Found(before.rstrip(" ,|–—-(["), match.group(0), start, end)
    if not before.strip(" ([|"):
        return _Found(after.lstrip(" ,|–—-)]"), match.group(0), start, end)
    # Dates in the middle: keep the whole line, so nothing is lost.
    return _Found(text, match.group(0), start, end, match.span())


def _split_guess(found: _Found, separator: re.Pattern[str]) -> tuple[str, str]:
    """Split a guessed header at its first separator that is not inside its dates."""
    for sep in separator.finditer(found.head):
        inside = (
            found.span is not None and found.span[0] < sep.end() and sep.start() < found.span[1]
        )
        if not inside:
            return found.head[: sep.start()].strip(), found.head[sep.end() :].strip()
    return found.head.strip(), ""


# ---------------------------------------------------------------- contact


def _parse_contact(name: str, lines: list[Line], links: list[str], warnings: list[str]) -> Contact:
    contact = Contact(name=name)
    for lineno, line in lines:
        items = [item for item in _CONTACT_SEP_RE.split(line) if item]
        for item in items:
            if not _read_contact_item(contact, item, multi=len(items) > 1):
                warnings.append(_skipped(lineno, "contact", "unrecognised contact item"))
    contact.links = [
        Fact(id=f"contact.link{n}", kind="link", text=url) for n, url in enumerate(links, start=1)
    ]
    return contact


def _read_contact_item(contact: Contact, item: str, *, multi: bool) -> bool:
    """Store one contact item on the contact. Returns False when the item fits no rule."""
    languages = _LANGUAGES_RE.match(item)
    email = _EMAIL_RE.search(item)
    if languages:
        for text in _split_items(languages["body"].rstrip(".")):
            fact_id = f"contact.lang{len(contact.languages) + 1}"
            contact.languages.append(Fact(id=fact_id, kind="language", text=text))
    elif email and not contact.email:
        contact.email = email.group(0)
    elif _is_phone(item) and not contact.phone:
        contact.phone = item
    elif item.lower() in _LINK_LABELS or _URL_RE.search(item):
        pass  # a link label or a visible URL: link targets come from the PDF annotations
    elif _is_location(item, multi=multi) and not contact.location:
        contact.location = item
    else:
        return False
    return True


def _is_phone(item: str) -> bool:
    digits = sum(ch.isdigit() for ch in item)
    return bool(_PHONE_RE.match(item)) and 7 <= digits <= 15


def _is_location(item: str, *, multi: bool) -> bool:
    """A place name: "City, State, Country", or one capitalised place on a multi-item line."""
    parts = [part.strip() for part in item.split(",")]
    places = all(
        part[:1].isupper()
        and len(part.split()) <= 3
        and all(ch.isalpha() or ch in " .'-" for ch in part)
        for part in parts
    )
    return places and (len(parts) > 1 or multi)


# ---------------------------------------------------------------- education


def _parse_education(lines: list[Line], out: list[Education], warnings: list[str]) -> None:
    """A dated header starts an entry; the first later line with a degree word is its degree."""
    awaiting_degree: Education | None = None
    for lineno, line in lines:
        plain = not (_EDU_LABEL_RE.match(line) or _DATE_ONLY_RE.match(line))
        header = _EDU_HEADER_RE.match(line) if plain else None
        if header:
            _warn_no_degree(awaiting_degree, warnings)
            institution, location = _split_institution(header["head"])
            awaiting_degree = Education(
                id=f"edu{len(out) + 1}",
                institution=institution,
                location=location,
                start=header["start"] if header["end"] else "",
                end=header["end"] or header["start"],
            )
            out.append(awaiting_degree)
        elif awaiting_degree is not None and _is_degree_line(line):
            _fill_degree(awaiting_degree, line)
            awaiting_degree = None
        else:
            warnings.append(_skipped(lineno, "Education"))
    _warn_no_degree(awaiting_degree, warnings)


def _warn_no_degree(entry: Education | None, warnings: list[str]) -> None:
    if entry is not None:
        warnings.append(f"{entry.id}: no degree found; degree left empty")


def _is_degree_line(line: str) -> bool:
    """A line that names a degree or school level and does not start with a label."""
    if _EDU_LABEL_RE.match(line):
        return False
    return bool(_DEGREE_ABBR_RE.search(line) or _DEGREE_WORD_RE.search(line))


def _split_institution(head: str) -> tuple[str, str]:
    """ "Institution, Region" -> (institution, region); the last comma separates them."""
    institution, sep, location = head.rpartition(",")
    return (institution.strip(), location.strip()) if sep else (head.strip(), "")


def _fill_degree(entry: Education, line: str) -> None:
    match = _DEGREE_RE.match(line)
    if match:  # the pattern accepts any non-empty line
        entry.degree = match["degree"].strip()
        entry.field = (match["field"] or "").strip()
        entry.cgpa = match["cgpa"] or ""


# ---------------------------------------------------------------- experience


def _parse_experience(items: list[_Item], out: list[Experience], warnings: list[str]) -> None:
    entry: Experience | None = None
    for item in items:
        if item.kind == "header":
            entry = _experience_from_header(item.text, f"exp{len(out) + 1}")
            out.append(entry)
        elif item.kind == "guess":
            entry = _experience_from_guess(item, f"exp{len(out) + 1}")
            out.append(entry)
        elif item.kind != "skip":  # a bullet, or a tool line kept as a bullet
            _add_bullet(entry, item, "Experience", warnings)
        warnings.extend(item.warnings)


def _exp_header(line: str) -> re.Match[str] | None:
    """The match of a dated experience header. A line that is only dates is not one."""
    if _DATE_ONLY_RE.match(line):
        return None
    return next((m for m in (rx.match(line) for rx in _EXP_HEADER_RES) if m), None)


def _experience_from_header(line: str, entry_id: str) -> Experience:
    match = _exp_header(line)
    assert match is not None  # only called for header lines
    company, title = _split_head(match["head"], _ENTRY_SEP_RE)
    return Experience(
        id=entry_id, company=company, title=title, start=match["start"], end=match["end"]
    )


def _experience_from_guess(item: _Item, entry_id: str) -> Experience:
    """Company is the text before the entry separator, title the text after it."""
    found = _found_dates(item.text, projects=False)
    dates = _found_dates(item.dates, projects=False) if item.dates else found
    company, title = _split_guess(found, _ENTRY_SEP_RE)
    return Experience(id=entry_id, company=company, title=title, start=dates.start, end=dates.end)


# ---------------------------------------------------------------- projects


def _is_project_header(lines: Sequence[Line], idx: int) -> bool:
    """A name-plus-date line followed by a tool line, a bullet, another header or the end."""
    if _DATE_ONLY_RE.match(lines[idx][1]) or not _PROJ_HEADER_RE.match(lines[idx][1]):
        return False
    if idx + 1 == len(lines):
        return True
    following = lines[idx + 1][1]
    return any(rx.match(following) for rx in (_TOOL_RE, _BULLET_RE, _PROJ_HEADER_RE))


def _parse_projects(items: list[_Item], out: list[Project], warnings: list[str]) -> None:
    entry: Project | None = None
    for item in items:
        if item.kind == "header":
            entry = _project_from_header(item.text, f"proj{len(out) + 1}")
            out.append(entry)
        elif item.kind == "guess":
            entry = _project_from_guess(item, f"proj{len(out) + 1}")
            out.append(entry)
        elif item.kind == "tools" and entry is not None and not entry.tools:
            entry.tools = _tool_facts(entry.id, item.text)
        elif item.kind != "skip":  # a bullet, or a second tool line kept as a bullet
            _add_bullet(entry, item, "Projects", warnings)
        warnings.extend(item.warnings)


def _project_from_header(line: str, entry_id: str) -> Project:
    match = _PROJ_HEADER_RE.match(line)
    assert match is not None  # only called for header lines
    name, subtitle = _split_head(match["head"], _PROJECT_SEP_RE)
    return Project(id=entry_id, name=name, subtitle=subtitle, date=match["date"])


def _project_from_guess(item: _Item, entry_id: str) -> Project:
    found = _found_dates(item.text, projects=True)
    name, subtitle = _split_guess(found, _PROJECT_SEP_RE)
    return Project(id=entry_id, name=name, subtitle=subtitle, date=item.dates or found.date)


def _tool_facts(project_id: str, line: str) -> list[Fact]:
    tool = _TOOL_RE.match(line)
    assert tool is not None  # only called for tool lines
    items = tool["body"].strip().removeprefix("[").rstrip(" .").removesuffix("]")
    return [
        Fact(id=f"{project_id}.t{n}", kind="skill", text=text)
        for n, text in enumerate(_split_items(items), start=1)
    ]


# ---------------------------------------------------------------- skills


def _skill_runs(lines: list[Line]) -> tuple[list[_SkillRun], list[Line]]:
    """Split a Skills section into groups, plus the lines before the first group."""
    runs: list[_SkillRun] = []
    loose: list[Line] = []
    for lineno, line in lines:
        start = _SKILL_GROUP_RE.match(line)
        is_start = start is not None and len(start["name"].split()) <= _MAX_GROUP_NAME_WORDS
        if start and is_start and not (runs and _expects_more(runs[-1].parts)):
            rest = start["rest"].strip()
            runs.append(_SkillRun(start["name"].strip(), [rest] if rest else [], [line]))
        elif runs:
            runs[-1].parts.append(line)
            runs[-1].lines.append(line)
        else:
            loose.append((lineno, line))
    return runs, loose


def _parse_skills(
    lines: list[Line], out: list[SkillGroup], source: _Source, warnings: list[str]
) -> None:
    runs, loose = _skill_runs(lines)
    warnings.extend(_skipped(lineno, "Skills") for lineno, _ in loose)
    used = {group.id for group in out}
    for run in runs:
        group = _skill_group(run.name, run.parts, _unique_slug(run.name, used), source)
        if group.items:
            used.add(group.id)
            out.append(group)
        else:
            warnings.append(f"skill group '{run.name}' has no items; skipped")


def _expects_more(parts: list[str]) -> bool:
    """A group whose last line ends with a comma or hyphen continues even past a colon."""
    return bool(parts) and parts[-1].endswith((",", "-"))


def _unique_slug(name: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "group"
    slug, n = base, 1
    while f"skill.{slug}" in used:
        n += 1
        slug = f"{base}-{n}"
    return slug


def _skill_group(name: str, parts: list[str], slug: str, source: _Source) -> SkillGroup:
    items = _split_items(_join_wrapped(parts))
    if items and items[-1].endswith("."):
        trimmed = items[-1].rstrip(".").strip()
        if not trimmed:
            items.pop()  # a lone period after the last comma is not an item
        elif source.holds(trimmed):
            items[-1] = trimmed
    facts = [
        Fact(id=f"skill.{slug}.{n}", kind="skill", text=text)
        for n, text in enumerate(items, start=1)
    ]
    return SkillGroup(id=f"skill.{slug}", name=name, items=facts)


# ---------------------------------------------------------------- terms and dropping facts


def _term_patterns(bank: FactsBank) -> list[tuple[str, re.Pattern[str]]]:
    """Each vocabulary term (first spelling seen) with a case-insensitive whole-word pattern."""
    items = [f.text for g in bank.skills for f in g.items]
    items += [f.text for p in bank.projects for f in p.tools]
    terms: dict[str, str] = {}
    for item in items:
        for term in expand_term(item):
            terms.setdefault(term.lower(), term)
    return [
        (term, re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.I))
        for term in terms.values()
    ]


def _match_terms(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    """Vocabulary terms found in the text, ordered by first position (longer first on ties)."""
    hits = []
    for term, pattern in patterns:
        found = pattern.search(text)
        if found:
            hits.append((found.start(), -len(term), term.lower(), term))
    return [term for *_, term in sorted(hits)]


def _fill_terms(bank: FactsBank) -> None:
    patterns = _term_patterns(bank)
    bullets = [b for e in bank.experience for b in e.bullets]
    bullets += [b for p in bank.projects for b in p.bullets]
    for bullet in bullets:
        bullet.terms = _match_terms(bullet.text, patterns)


def _keep[F: Fact](facts: list[F], bad: set[str]) -> list[F]:
    return [fact for fact in facts if fact.id not in bad]


def _blanked(prefix: str, fields: tuple[str, ...], bad: set[str]) -> dict[str, object]:
    return {name: "" for name in fields if f"{prefix}.{name}" in bad}


def _drop_facts(bank: FactsBank, bad: set[str]) -> FactsBank:
    """Copy of the bank without the given fact ids (scalar fields become "")."""
    contact = bank.contact.model_copy(
        update={
            **_blanked("contact", CONTACT_FIELDS, bad),
            "links": _keep(bank.contact.links, bad),
            "languages": _keep(bank.contact.languages, bad),
        }
    )
    education = [e.model_copy(update=_blanked(e.id, EDUCATION_FIELDS, bad)) for e in bank.education]
    experience = [
        e.model_copy(
            update={**_blanked(e.id, EXPERIENCE_FIELDS, bad), "bullets": _keep(e.bullets, bad)}
        )
        for e in bank.experience
    ]
    projects = [
        p.model_copy(
            update={
                **_blanked(p.id, PROJECT_FIELDS, bad),
                "tools": _keep(p.tools, bad),
                "bullets": _keep(p.bullets, bad),
            }
        )
        for p in bank.projects
    ]
    skills = [
        g.model_copy(
            update={**_blanked(g.id, SKILL_GROUP_FIELDS, bad), "items": _keep(g.items, bad)}
        )
        for g in bank.skills
    ]
    return bank.model_copy(
        update={
            "contact": contact,
            "education": education,
            "experience": experience,
            "projects": projects,
            "skills": skills,
        }
    )
