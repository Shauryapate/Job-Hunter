"""Typed view of the Phase 1 config files (ARCHITECTURE section 12.4). The Lead owns this file.

config/sources.yaml   how to fetch: polite HTTP, page limits, closing, duplicates, schedule
config/roles.yaml     which job titles belong to the owner's role families
config/locations.yaml city names, aliases and location tiers
config/companies.yaml the watchlist seeds
"""

from __future__ import annotations

import re
from datetime import time
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from jobhunter.config import load_yaml_config
from jobhunter.sources.base import SOURCE_KINDS, Region, SourceKind

MIN_GAP_SECONDS = 2.0  # hard rule 5: never less than one request every 2 seconds per domain
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")


class PipelineConfigError(ValueError):
    """A Phase 1 config file is missing or invalid. The message names the file only."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------- sources.yaml


class HttpConfig(_Strict):
    """Polite crawling (hard rule 5, ADR-012)."""

    user_agent: str = Field(min_length=8, max_length=200)
    robots_agent: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z][A-Za-z0-9_-]*$")
    min_gap_seconds: float = Field(ge=MIN_GAP_SECONDS, le=60)
    max_crawl_delay_seconds: float = Field(ge=MIN_GAP_SECONDS, le=120)
    timeout_seconds: float = Field(gt=0, le=60)
    max_retries: int = Field(ge=0, le=5)
    backoff_seconds: float = Field(ge=0.5, le=60)
    max_backoff_seconds: float = Field(ge=1, le=300)
    max_redirects: int = Field(ge=0, le=10)
    max_response_mb: float = Field(gt=0, le=20)  # pages and every other host
    max_feed_mb: float = Field(default=25, gt=0, le=50)  # the official feeds, ADR-012 point 8
    cache_ttl_minutes: int = Field(ge=0, le=7 * 24 * 60)
    robots_cache_hours: int = Field(ge=1, le=7 * 24)
    host_failure_limit: int = Field(ge=1, le=10)
    extra_denied_domains: list[str] = Field(default_factory=list)  # added to the built-in list

    @field_validator("user_agent")
    @classmethod
    def _no_email(cls, value: str) -> str:
        """The user agent identifies the tool, never a person."""
        if "@" in value:
            raise ValueError("must not contain an email address")
        return value

    @field_validator("extra_denied_domains")
    @classmethod
    def _domains(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip().lower().rstrip(".") for item in value]
        bad = [item for item in cleaned if not _DOMAIN_RE.match(item)]
        if bad:
            raise ValueError(f"not a domain name: {len(bad)} entries")
        return cleaned

    @model_validator(mode="after")
    def _backoff_order(self) -> HttpConfig:
        if self.max_backoff_seconds < self.backoff_seconds:
            raise ValueError("max_backoff_seconds must be at least backoff_seconds")
        return self


class CareersPageConfig(_Strict):
    """Limits for reading company career pages (source B)."""

    max_job_pages_per_company: int = Field(ge=0, le=50)
    max_pages_per_run: int = Field(ge=1, le=5000)
    min_text_chars: int = Field(ge=0, le=10000)  # less visible text than this: "needs_browser"
    job_link_patterns: list[str] = Field(min_length=1)  # regular expressions on the link path

    @field_validator("job_link_patterns")
    @classmethod
    def _compiles(cls, value: list[str]) -> list[str]:
        for pattern in value:
            try:
                re.compile(pattern)
            except re.error:
                raise ValueError("job_link_patterns: not a valid regular expression") from None
        return value


class ListsConfig(_Strict):
    """Paging of hiring-system feeds."""

    lever_page_size: int = Field(ge=1, le=100)
    max_list_pages: int = Field(ge=1, le=100)  # more pages than this: the list counts as incomplete


class JobsConfig(_Strict):
    """Storing and closing jobs."""

    close_after_misses: int = Field(ge=1, le=10)  # complete reads in a row without the job
    max_description_chars: int = Field(ge=1000, le=200_000)
    source_priority: list[SourceKind]  # whose text a job shows when it has several sources

    @field_validator("source_priority")
    @classmethod
    def _all_kinds_once(cls, value: list[SourceKind]) -> list[SourceKind]:
        if sorted(value) != sorted(SOURCE_KINDS):
            raise ValueError("must list every source kind exactly once")
        return value


class DedupeConfig(_Strict):
    """When two openings count as the same job (pipeline/dedupe.py)."""

    title_similarity: int = Field(ge=85, le=100)  # rapidfuzz token_sort_ratio on normalised titles
    posted_window_days: int = Field(ge=1, le=365)


class RunConfig(_Strict):
    """One pipeline run."""

    max_minutes: int = Field(ge=5, le=600)
    stale_minutes: int = Field(ge=2, le=120)  # a running row with an older heartbeat is abandoned


class ScheduleConfig(_Strict):
    """The daily run (master prompt 9.8)."""

    enabled: bool
    daily_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str
    catch_up_on_start: bool
    startup_delay_seconds: int = Field(ge=0, le=3600)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown time zone") from None
        return value

    def run_time(self) -> time:
        """daily_time as a time of day."""
        hours, minutes = self.daily_time.split(":")
        return time(int(hours), int(minutes))


class SourcesConfig(_Strict):
    """The whole of config/sources.yaml."""

    http: HttpConfig
    careers_page: CareersPageConfig
    lists: ListsConfig
    jobs: JobsConfig
    dedupe: DedupeConfig
    run: RunConfig
    schedule: ScheduleConfig


# ---------------------------------------------------------------- roles.yaml


class RoleFamily(_Strict):
    """One target role family (master prompt section 4)."""

    label: str = Field(min_length=1)
    include: list[str] = Field(min_length=1)  # phrases matched as whole words in a normalised title
    exclude: list[str] = Field(default_factory=list)


class RolesConfig(_Strict):
    """The whole of config/roles.yaml."""

    families: dict[str, RoleFamily] = Field(min_length=1)
    exclude_titles: list[str] = Field(default_factory=list)  # titles never kept

    @field_validator("families")
    @classmethod
    def _keys(cls, value: dict[str, RoleFamily]) -> dict[str, RoleFamily]:
        bad = [key for key in value if not re.match(r"^[a-z][a-z0-9_]*$", key)]
        if bad:
            raise ValueError(f"family keys must be lower_snake_case: {', '.join(bad)}")
        return value


# ---------------------------------------------------------------- locations.yaml


class LocationsConfig(_Strict):
    """The whole of config/locations.yaml."""

    tier1: list[str] = Field(min_length=1)  # canonical city names
    tier2: list[str] = Field(default_factory=list)  # remote India is also tier 2, by rule
    aliases: dict[str, list[str]] = Field(min_length=1)  # canonical city -> lower-case spellings
    india_markers: list[str] = Field(min_length=1)  # "india", state names, ...
    foreign_markers: list[str] = Field(default_factory=list)  # country and city names outside India
    remote_words: list[str] = Field(min_length=1)
    hybrid_words: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _tiers_are_known_cities(self) -> LocationsConfig:
        unknown = [city for city in self.tier1 + self.tier2 if city not in self.aliases]
        if unknown:
            raise ValueError(f"tier cities without aliases: {', '.join(unknown)}")
        spellings = [s.lower() for names in self.aliases.values() for s in names]
        if len(spellings) != len(set(spellings)):
            raise ValueError("a spelling is listed under two cities")
        return self


# ---------------------------------------------------------------- companies.yaml

Category = Literal[
    "product",
    "ai_startup",
    "analytics",
    "consulting",
    "gcc",
    "gift_city_fintech",
    "remote_first",
    "gujarat_tech",
]


class CompanySeed(_Strict):
    """One watchlist seed. Every seed starts unverified until a run checks its careers link."""

    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=120)
    careers_url: str | None = Field(default=None, max_length=1000)
    ats: str | None = Field(default=None, max_length=40)
    ats_token: str | None = Field(default=None, max_length=200)
    ats_region: Region = "global"
    category: Category | None = None
    cities: list[str] = Field(default_factory=list)
    status: Literal["unverified"] = "unverified"

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError("slug must be lower-case letters, digits and single hyphens")
        return value

    @field_validator("careers_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        if value is not None and not re.match(r"^https?://[^\s/]+", value):
            raise ValueError("careers_url must be an absolute http or https URL")
        return value

    @model_validator(mode="after")
    def _source_given(self) -> CompanySeed:
        if self.careers_url is None and not (self.ats and self.ats_token):
            raise ValueError("needs careers_url, or ats with ats_token")
        if self.ats in ("greenhouse", "lever", "ashby") and not self.ats_token:
            raise ValueError("ats_token is required for greenhouse, lever and ashby")
        return self


class CompaniesFile(_Strict):
    """The whole of config/companies.yaml."""

    companies: list[CompanySeed]

    @field_validator("companies")
    @classmethod
    def _unique_slugs(cls, value: list[CompanySeed]) -> list[CompanySeed]:
        slugs = [seed.slug for seed in value]
        if len(slugs) != len(set(slugs)):
            raise ValueError("two seeds have the same slug")
        return value


# ---------------------------------------------------------------- loading


class PipelineConfig(_Strict):
    """Everything the Phase 1 pipeline reads from config/."""

    sources: SourcesConfig
    roles: RolesConfig
    locations: LocationsConfig
    companies: CompaniesFile


def _describe(error: ValidationError) -> str:
    parts = []
    for item in error.errors():
        location = ".".join(str(piece) for piece in item["loc"]) or "<root>"
        parts.append(f"{location}: {item['msg']}")
    return "; ".join(parts)


def _load(name: str, model: type[_Strict]) -> Any:
    try:
        data = load_yaml_config(name)
    except OSError as exc:  # the OS message holds the full path, so only the kind is kept
        kind = type(exc).__name__
        raise PipelineConfigError(f"config/{name}.yaml could not be read ({kind})") from None
    except ValueError as exc:  # ConfigFileError names the file, never its content
        raise PipelineConfigError(f"config/{name}.yaml could not be read: {exc}") from None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise PipelineConfigError(f"config/{name}.yaml is invalid: {_describe(exc)}") from None


def load_sources_config() -> SourcesConfig:
    """Read and validate config/sources.yaml."""
    result: SourcesConfig = _load("sources", SourcesConfig)
    return result


def load_roles_config() -> RolesConfig:
    """Read and validate config/roles.yaml."""
    result: RolesConfig = _load("roles", RolesConfig)
    return result


def load_locations_config() -> LocationsConfig:
    """Read and validate config/locations.yaml."""
    result: LocationsConfig = _load("locations", LocationsConfig)
    return result


def load_companies_file() -> CompaniesFile:
    """Read and validate config/companies.yaml."""
    result: CompaniesFile = _load("companies", CompaniesFile)
    return result


def load_pipeline_config() -> PipelineConfig:
    """Read all four Phase 1 config files. Raises PipelineConfigError naming the first bad file."""
    return PipelineConfig(
        sources=load_sources_config(),
        roles=load_roles_config(),
        locations=load_locations_config(),
        companies=load_companies_file(),
    )
