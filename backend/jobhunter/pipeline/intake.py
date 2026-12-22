"""The intake filter: which openings are stored at all (ARCHITECTURE 12.2, ADR-013).

A job is kept when its title belongs to one of the owner's role families and its location is
not clearly outside India. Unknown locations and remote jobs without a country are kept:
Phase 2 decides those. Manual jobs never pass through here (the owner chose them).
"""

from __future__ import annotations

from typing import Literal

from jobhunter.pipeline.config import RolesConfig
from jobhunter.pipeline.normalise import LocationInfo, normalise_title
from jobhunter.sources.base import RawJob

IntakeDecision = Literal["keep", "skip_role", "skip_location"]


def _phrase(text: str) -> str:
    """A config phrase in the same word form as a normalised title."""
    return normalise_title(text)


def _contains(title: str, phrase: str) -> bool:
    words = _phrase(phrase)
    return bool(words) and f" {words} " in f" {title} "


def _best_include(title: str, phrases: list[str]) -> int:
    """Number of words of the longest include phrase found in title (0: none)."""
    return max((len(_phrase(p).split()) for p in phrases if _contains(title, p)), default=0)


def role_family(title: str, cfg: RolesConfig) -> str | None:
    """The role family of a job title, or None when it belongs to none.

    A family matches when one of its include phrases is in the normalised title as whole
    words and none of its exclude phrases is. A word of exclude_titles in the title means no
    family at all. When several families match, the one with the longest matching phrase
    (in words) wins; a tie goes to the family listed first in roles.yaml (genai_engineer is
    listed before ml_engineer, so "generative ai engineer" is genai, not "ai engineer").
    """
    norm = normalise_title(title)
    if not norm or any(_contains(norm, word) for word in cfg.exclude_titles):
        return None
    best_key: str | None = None
    best_size = 0
    for key, family in cfg.families.items():
        if any(_contains(norm, phrase) for phrase in family.exclude):
            continue
        size = _best_include(norm, family.include)
        if size > best_size:
            best_key, best_size = key, size
    return best_key


def intake_decision(job: RawJob, loc: LocationInfo, cfg: RolesConfig) -> IntakeDecision:
    """keep, skip_role (no role family) or skip_location (only when the country is "other")."""
    if role_family(job.title, cfg) is None:
        return "skip_role"
    if loc.country == "other":
        return "skip_location"
    return "keep"
