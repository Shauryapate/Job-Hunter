"""Normalising job titles, company names and locations (ARCHITECTURE 12.2, ADR-013).

Plain functions, no database. Duplicates (pipeline/dedupe.py) and the intake filter
(pipeline/intake.py) compare these normalised forms, so each function is deterministic and
idempotent: normalising an already normalised value gives the same value.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from collections.abc import Collection, Iterable
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict

from jobhunter.pipeline.config import LocationsConfig
from jobhunter.sources.base import RawJob, Workplace
from jobhunter.sources.domains import canonical_url

Country = Literal["IN", "other", "unknown"]
Tier = Literal[1, 2, 3]

# Requisition codes (ADR-013 point 2, "Level marks inside codes"). A code is removed only when
# it is purely an id: a marker ("#", "JR", "R-", "Req", "Req ID", "Requisition", "Job ID") followed
# by digits and hyphens ("#1234", "JR123", "R-12345-01", "Req ID: 4567", "REQ-20391"), or 5 or
# more digits alone in brackets ("(12345)"). Nothing else is a code: the rest of a bracket stays in
# the title and its level marks count ("(R-12345-Sr)" keeps "sr", "(2025-IC4)" keeps both words,
# "(2026)" and "R100" stay). Kept narrow on purpose, because a dropped code can no longer keep two
# jobs apart.
_ID_BODY: Final = r"\d{3,}(?:-\d+)*(?!\w)"
_CODE_RES: Final = (
    re.compile(rf"#\s*{_ID_BODY}"),
    re.compile(rf"\b(?:jr-?|r-){_ID_BODY}"),
    re.compile(
        r"\b(?:req(?:uisition)?(?:[\W_]*(?:id|no|number))?|job[\W_]*(?:id|no|number))"
        rf"[\W_]*{_ID_BODY}"
    ),
    re.compile(r"[(\[]\s*\d{5,}\s*[)\]]"),
)
_NON_WORD_RE: Final = re.compile(r"[^\w]+|_")
_LETTER_DIGIT_RE: Final = re.compile(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])")
# A word with a digit is one level mark (ADR-013). Only two shapes are split, so that "L4",
# "L-4" and "L 4" have one spelling: a short letter prefix glued to a number ("l4", "sde2") and
# one letter after a number ("10a"); level_tokens joins them back. "l4ab" gives "l", "4ab", and
# "python3" stays one word.
_PREFIX_GLUE_RE: Final = re.compile(r"([^\W\d_]{1,4})(\d.*)")
_LETTER_GLUE_RE: Final = re.compile(r"(\d+)([^\W\d_])")
_DIGITS_RE: Final = re.compile(r"\d+")
# A word dropped together with the city right after it ("Data Scientist in Pune").
_CITY_LEAD_WORDS: Final = ("in", "at")
_CITY_JOIN_WORDS: Final = ("or", "and")  # "Pune or Hyderabad" is dropped as one list

_LEGAL_SUFFIXES: Final[tuple[tuple[str, ...], ...]] = tuple(
    tuple(suffix.split())
    for suffix in (
        "private limited",
        "pvt ltd",
        "pvt",
        "ltd",
        "limited",
        "inc",
        "llc",
        "llp",
        "plc",
        "gmbh",
        "corp",
        "corporation",
        "and co",
        "co",
    )
)

# Level words of ADR-013. Abbreviations and roman numbers get one spelling, so "Sr." and
# "Senior", "II" and "2" count as the same level.
_LEVEL_WORDS: Final[dict[str, str]] = {
    "intern": "intern",
    "trainee": "trainee",
    "junior": "junior",
    "jr": "junior",
    "associate": "associate",
    "assistant": "assistant",
    "deputy": "deputy",
    "senior": "senior",
    "sr": "senior",
    "lead": "lead",
    "staff": "staff",
    "principal": "principal",
    "manager": "manager",
    "director": "director",
    "head": "head",
}
# Short forms written out for title similarity only (comparable_title).
_SHORT_FORMS: Final[dict[str, str]] = {
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "genai": "generative artificial intelligence",
    "bi": "business intelligence",
    "nlp": "natural language processing",
    "cv": "computer vision",
    "engg": "engineering",
    "mgr": "manager",
}
# "grade", "band" and "level": the value next to them is a level mark ("grade b", "band 3").
_GRADE_WORDS: Final = frozenset({"grade", "band", "level"})
_PREFIX_MAX = 4  # "l", "ic", "sde", "swe", "mts": a short word right before a number joins it
_ROMAN: Final[dict[str, str]] = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}


class LocationInfo(BaseModel):
    """What a location text says: Indian cities, country, workplace and the owner's tier."""

    model_config = ConfigDict(frozen=True)

    cities: list[str]  # canonical city names: the location text's, then the title's
    country: Country
    workplace: Workplace
    tier: Tier | None


class NormalisedJob(BaseModel):
    """The normalised view of one RawJob that dedupe and store work with."""

    model_config = ConfigDict(frozen=True)

    title: str  # normalise_title, with known cities dropped (they are in location.cities)
    company: str  # normalise_company
    family: str | None  # intake.role_family; None for a manual job outside the families
    location: LocationInfo
    canonical_url: str  # canonical_url(job.url)
    content_hash: str


# ---------------------------------------------------------------- text helpers


def _fold(text: str) -> str:
    """NFKC and lower case, "&" as "and"."""
    return unicodedata.normalize("NFKC", text).lower().replace("&", " and ")


def _words(text: str) -> str:
    """Folded text with every run of punctuation as one space."""
    return " ".join(_NON_WORD_RE.sub(" ", _fold(text)).split())


def _has_phrase(words: str, phrase: str) -> bool:
    """True when phrase (already in _words form) is in words as whole words."""
    return bool(phrase) and f" {phrase} " in f" {words} "


def city_spellings(cfg: LocationsConfig) -> frozenset[str]:
    """Every alias of every known city, in _words form."""
    return frozenset(_words(alias) for names in cfg.aliases.values() for alias in names) - {""}


# ---------------------------------------------------------------- titles and companies


def _drop_codes(text: str) -> str:
    for pattern in _CODE_RES:
        text = pattern.sub(" ", text)
    return text


def _spell_number(word: str) -> str:
    """A run of digits in one spelling: ASCII digits without leading zeros ("04" -> "4")."""
    digits = "".join(str(unicodedata.decimal(char)) for char in word)
    return digits.lstrip("0") or "0"


def _split_word(word: str) -> list[str]:
    """One word in level parts (see _PREFIX_GLUE_RE), every number in it in one spelling."""
    parts: list[str] = []
    glued = _PREFIX_GLUE_RE.fullmatch(word)
    if glued:
        parts.append(glued[1])
        word = glued[2]
    letter = _LETTER_GLUE_RE.fullmatch(word)
    parts += [letter[1], letter[2]] if letter else [word]
    return [_DIGITS_RE.sub(lambda digits: _spell_number(digits[0]), part) for part in parts]


def _tokens(text: str) -> list[str]:
    """The words of text: folded, punctuation as spaces, a short prefix and a single letter
    split from a number ("L4", "L-4", "L.4", "L/4" and "L 04" all give "l", "4"; "10A" gives
    "10", "a"), numbers in one spelling. Any other word with a digit stays whole ("l4ab" gives
    "l", "4ab")."""
    return [part for word in _words(text).split() for part in _split_word(word)]


@functools.lru_cache(maxsize=8)
def _city_re(cities: frozenset[str]) -> re.Pattern[str]:
    """Whole-word city spellings (longest first) and lists of them ("pune or hyderabad"),
    with an optional "in" or "at" before them."""
    names = "|".join(re.escape(city) for city in sorted(cities, key=len, reverse=True))
    lead = "|".join(_CITY_LEAD_WORDS)
    joins = "|".join(_CITY_JOIN_WORDS)
    return re.compile(rf"(?<!\S)(?:(?:{lead}) )?(?:{names})(?: (?:{joins}) (?:{names}))*(?!\S)")


def _title_words(text: str, cities: frozenset[str]) -> str:
    """One pass of normalise_title: codes dropped, words, then known cities dropped anywhere
    (a title that is only a city keeps it)."""
    words = " ".join(_tokens(_drop_codes(text)))
    if not cities:
        return words
    return " ".join(_city_re(cities).sub(" ", words).split()) or words


def normalise_title(title: str, cities: Collection[str] = ()) -> str:
    """Lower-case words of a job title, without requisition codes and known cities.

    NFKC, lower case, "&" to "and", requisition codes dropped (see _CODE_RES: only a pure id
    is a code), punctuation to spaces, a short prefix and a single letter split from a number
    ("L-4" and "L4" are both "l 4", see _tokens), numbers without leading zeros, and every city
    spelling in `cities` (see city_spellings) dropped wherever it stands, with an "in" or "at"
    right before it and lists joined by "or" or "and" ("Pune or Hyderabad"); a title that is
    only a city keeps it. The passes repeat until nothing changes, so the result is idempotent.
    The cities are read for the places of the job by title_cities, before anything is dropped.
    """
    spellings = frozenset(cities)
    text = _fold(title)
    while (next_text := _title_words(text, spellings)) != text:
        text = next_text
    return text


def title_cities(title: str, cfg: LocationsConfig) -> list[str]:
    """Canonical cities named anywhere in a title (whole words, every alias), in order.

    Read from the whole title before codes and separators are dropped, so "Pune | Data
    Scientist", "Data Scientist @ Pune" and "Data Scientist - Pune - JR12345" all give Pune.
    """
    return _cities_in([_LETTER_DIGIT_RE.sub(" ", _words(title))], cfg)


def normalise_company(name: str) -> str:
    """Lower-case company name without legal suffixes at the end.

    Only suffixes such as "pvt ltd", "inc" or "gmbh" are dropped, and only at the end; real
    words such as "technologies", "labs" or "india" are kept. A name that is only a suffix
    is kept as it is.
    """
    words = _words(name).split()
    changed = True
    while changed:
        changed = False
        for suffix in _LEGAL_SUFFIXES:
            size = len(suffix)
            if len(words) > size and tuple(words[-size:]) == suffix:
                words = words[:-size]
                changed = True
                break
    return " ".join(words)


# ---------------------------------------------------------------- level marks

_Unit = tuple[Literal["number", "letter", "grade", "level", "word"], str]


def _mark_word(word: str) -> str | None:
    """A word that is a level mark by itself: a roman numeral i..x in one spelling ("ii" ->
    "2") or any word with a digit, whole ("2", "4ab"); else None."""
    if word in _ROMAN:
        return _ROMAN[word]
    return word if any(char.isdecimal() for char in word) else None


def _is_prefix(word: str) -> bool:
    """A short word that joins the number after it ("l 4" -> "l4", "sde ii" -> "sde2")."""
    return (
        len(word) <= _PREFIX_MAX
        and word.isalpha()
        and word not in _LEVEL_WORDS
        and word not in _GRADE_WORDS
        and word not in _ROMAN
    )


def _is_letter(word: str) -> bool:
    return len(word) == 1 and word.isalpha()


def _word_unit(word: str) -> _Unit:
    if word in _LEVEL_WORDS:
        return "level", _LEVEL_WORDS[word]
    if word in _GRADE_WORDS:
        return "grade", word
    return ("letter" if _is_letter(word) else "word"), word


def _starts_a_mark(words: list[str], index: int) -> bool:
    """True when words[index] is a short prefix of the mark word after it ("l" in "l 4")."""
    return (
        _is_prefix(words[index])
        and index + 1 < len(words)
        and _mark_word(words[index + 1]) is not None
    )


def _units(words: list[str]) -> list[_Unit]:
    """The title as units: a mark word (see _mark_word) joined with a short word before it and,
    when it ends in a digit, a single letter after it ("l 4 a" -> "l4a", "l 4ab" -> "l4ab",
    "10 b" -> "10b", "iii a" -> "3a"; but "12345 l 4" -> "12345", "l4"), level and grade words,
    single letters and other words."""
    units: list[_Unit] = []
    index = 0
    while index < len(words):
        start = index
        if _starts_a_mark(words, index):
            index += 1
        mark = _mark_word(words[index])
        if mark is None:
            units.append(_word_unit(words[index]))
            index += 1
            continue
        prefix = words[start] if start < index else ""
        index += 1
        suffix = ""
        if (
            mark[-1].isdecimal()
            and index < len(words)
            and _is_letter(words[index])
            and not _starts_a_mark(words, index)
        ):
            suffix = words[index]
            index += 1
        units.append(("number", f"{prefix}{mark}{suffix}"))
    return units


def _grade_marks(grade: str, neighbours: list[_Unit]) -> set[str]:
    """ "grade b", "band 3": the level-like values next to the word (a number or a single
    letter, before or after it); without one, every word next to it ("entry level" gives
    "level entry"); alone, the word itself."""
    values = [text for kind, text in neighbours if kind in ("number", "letter")]
    if not values:
        values = [text for _kind, text in neighbours]
    return {f"{grade} {value}" for value in values} or {grade}


def level_tokens(title: str) -> frozenset[str]:
    """The level marks of a title (ADR-013 point 2), in one spelling.

    Seniority words ("sr" -> "senior"); every word with a digit as one whole mark, joined with
    a short word before it and a single letter after it ("L-4" -> "l4", "SDE2" and "SDE II" ->
    "sde2", "Grade 10A" -> "10a", "III-A" -> "3a", "L4AB" -> "l4ab"); every roman numeral
    i..x as its own word ("ii" -> "2"); and "grade", "band" or "level" with the value next to
    it, before or after ("Grade B" and "B Grade" -> "grade b"). A requisition code (a pure id,
    see _CODE_RES) is dropped by normalise_title first, so it is never a mark; anything else in
    a bracket stays. Two jobs merge only with equal sets. A roman "i", "v" or "x" that
    is a word ("Data Scientist - X Team") counts as a level too: that can only keep two jobs
    apart, never merge them.
    """
    units = _units(normalise_title(title).split())
    marks: set[str] = set()
    for index, (kind, text) in enumerate(units):
        if kind in ("number", "level"):
            marks.add(text)
        elif kind == "grade":
            neighbours = units[max(index - 1, 0) : index] + units[index + 1 : index + 2]
            marks |= _grade_marks(text, neighbours)
    return frozenset(marks)


def _drop_company(words: list[str], company: str) -> list[str]:
    """Drop the company name from the start or end of a title ("data scientist acme")."""
    name = company.split()
    size = len(name)
    if not size or len(words) <= size:
        return words
    if words[-size:] == name:
        return words[:-size]
    if words[:size] == name:
        return words[size:]
    return words


def comparable_title(norm_title: str, company: str = "") -> str:
    """A normalised title in one spelling, for title similarity only (never stored).

    Level words and numbers get one spelling ("sr" -> "senior", "ii" -> "2"), common short
    forms are written out ("ml" -> "machine learning"), and the normalised company name is
    dropped from the start or end of the title.
    """
    words = _drop_company(norm_title.split(), company)
    spelled = []
    for word in words:
        if word in _LEVEL_WORDS:
            spelled.append(_LEVEL_WORDS[word])
        elif word in _ROMAN:
            spelled.append(_ROMAN[word])
        else:
            spelled.append(_SHORT_FORMS.get(word, word))
    return " ".join(spelled)


# ---------------------------------------------------------------- locations

_LOCATION_SPLIT_RE: Final = re.compile(r"[;|/•\n]|\bor\b")


def _find(parts: Iterable[str], phrases: Iterable[str]) -> bool:
    cleaned = [_words(phrase) for phrase in phrases]
    return any(_has_phrase(part, phrase) for part in parts for phrase in cleaned)


def _cities_in(parts: list[str], cfg: LocationsConfig) -> list[str]:
    hits: list[tuple[int, int, str]] = []
    for index, part in enumerate(parts):
        padded = f" {part} "
        for city, aliases in cfg.aliases.items():
            for alias in aliases:
                spelling = _words(alias)
                position = padded.find(f" {spelling} ") if spelling else -1
                if position >= 0:
                    hits.append((index, position, city))
    ordered: list[str] = []
    for _index, _position, city in sorted(hits):
        if city not in ordered:
            ordered.append(city)
    return ordered


def _workplace(
    hint: Workplace, parts: list[str], cities: list[str], cfg: LocationsConfig
) -> Workplace:
    if hint != "unknown":
        return hint
    if _find(parts, cfg.hybrid_words):
        return "hybrid"
    if _find(parts, cfg.remote_words):
        return "remote"
    return "onsite" if cities else "unknown"


def _tier(
    cities: list[str], country: Country, workplace: Workplace, cfg: LocationsConfig
) -> Tier | None:
    if country == "other":  # a title city of a job abroad is no tier (B5-a)
        return None
    if any(city in cfg.tier1 for city in cities):
        return 1
    if any(city in cfg.tier2 for city in cities) or (workplace == "remote" and country == "IN"):
        return 2
    return 3 if country == "IN" else None


def parse_location(
    raw: str, hint: Workplace, cfg: LocationsConfig, title_cities: Iterable[str] = ()
) -> LocationInfo:
    """Cities, country, workplace and tier of a location text (ARCHITECTURE 12.2).

    country is "IN" when any Indian city or India marker is found in the text (so "Bangalore
    or London" is IN), else "other" when a foreign marker is found, else "unknown".
    title_cities (see title_cities) are added after the cities of the text; they count for
    the workplace and the tier but never change the country, so "Data Scientist - Pune" in
    "London, United Kingdom" is still "other" (and has no tier).
    """
    parts = [_words(part) for part in _LOCATION_SPLIT_RE.split(_fold(raw))]
    parts = [part for part in parts if part]
    found = _cities_in(parts, cfg)
    country: Country
    if found or _find(parts, cfg.india_markers):
        country = "IN"
    elif _find(parts, cfg.foreign_markers):
        country = "other"
    else:
        country = "unknown"
    cities = found + [city for city in title_cities if city not in found]
    workplace = _workplace(hint, parts, cities, cfg)
    return LocationInfo(
        cities=cities,
        country=country,
        workplace=workplace,
        tier=_tier(cities, country, workplace, cfg),
    )


# ---------------------------------------------------------------- whole job


def content_hash(job: RawJob) -> str:
    """sha256 (hex) of the title, location, apply URL and text: a change means "updated"."""
    payload = json.dumps(
        [job.title, job.location_raw, job.apply_url or "", job.description_text],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def normalise_job(job: RawJob, family: str | None, cfg: LocationsConfig) -> NormalisedJob:
    """The NormalisedJob of a RawJob. family comes from intake.role_family (or None)."""
    places = title_cities(job.title, cfg)
    return NormalisedJob(
        title=normalise_title(job.title, city_spellings(cfg)),
        company=normalise_company(job.company_name),
        family=family,
        location=parse_location(job.location_raw, job.workplace_hint, cfg, places),
        canonical_url=canonical_url(job.url),
        content_hash=content_hash(job),
    )
