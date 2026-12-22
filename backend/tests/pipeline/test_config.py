"""The Phase 1 config loaders (jobhunter.pipeline.config).

The real config/sources.yaml is loaded as it is. Every other case writes a temporary config
folder, so these tests never depend on roles.yaml, locations.yaml or companies.yaml in config/.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from datetime import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from jobhunter.config import PROJECT_ROOT, Settings
from jobhunter.pipeline.config import (
    MIN_GAP_SECONDS,
    PipelineConfig,
    PipelineConfigError,
    load_companies_file,
    load_locations_config,
    load_pipeline_config,
    load_roles_config,
    load_sources_config,
)
from jobhunter.sources.base import SOURCE_KINDS

REAL_SOURCES = PROJECT_ROOT / "config" / "sources.yaml"

ROLES: dict[str, Any] = {
    "families": {
        "data_scientist": {
            "label": "Data scientist",
            "include": ["data scientist", "applied scientist"],
            "exclude": ["data scientist intern"],
        },
        "data_analyst": {"label": "Data analyst", "include": ["data analyst"]},
    },
    "exclude_titles": ["director", "vp"],
}

LOCATIONS: dict[str, Any] = {
    "tier1": ["Pune", "Bangalore"],
    "tier2": ["Hyderabad"],
    "aliases": {
        "Pune": ["pune"],
        "Bangalore": ["bangalore", "bengaluru", "blr"],
        "Hyderabad": ["hyderabad"],
        "Gurgaon": ["gurgaon", "gurugram"],
    },
    "india_markers": ["india", "maharashtra"],
    "foreign_markers": ["germany"],
    "remote_words": ["remote", "wfh"],
    "hybrid_words": ["hybrid"],
}

COMPANIES: dict[str, Any] = {
    "companies": [
        {
            "name": "Acme Analytics",
            "slug": "acme-analytics",
            "ats": "greenhouse",
            "ats_token": "acmeanalytics",
            "category": "analytics",
            "cities": ["Pune"],
        },
        {
            "name": "Blue Heron Labs",
            "slug": "blue-heron-labs",
            "careers_url": "https://careers.blueheron.example/jobs",
        },
    ]
}

Writer = Callable[[str, Any], Path]


def _real_sources() -> dict[str, Any]:
    data = yaml.safe_load(REAL_SOURCES.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty temporary config folder that the loaders read from."""
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setattr(settings, "config_dir", folder)
    return folder


@pytest.fixture
def write(config_dir: Path) -> Writer:
    """Write config/<name>.yaml: a str is written as it is, anything else is dumped as YAML."""

    def _write(name: str, data: Any) -> Path:
        path = config_dir / f"{name}.yaml"
        text = data if isinstance(data, str) else yaml.safe_dump(data, sort_keys=False)
        path.write_text(text, encoding="utf-8")
        return path

    return _write


@pytest.fixture
def all_valid(write: Writer) -> None:
    write("sources", _real_sources())
    write("roles", ROLES)
    write("locations", LOCATIONS)
    write("companies", COMPANIES)


def _sources_with(section: str, key: str, value: Any) -> dict[str, Any]:
    data = copy.deepcopy(_real_sources())
    data[section][key] = value
    return data


def _bad(load: Callable[[], object], name: str) -> str:
    with pytest.raises(PipelineConfigError) as caught:
        load()
    message = str(caught.value)
    assert message.startswith(f"config/{name}.yaml ")
    return message


# ---------------------------------------------------------------- sources.yaml


def test_the_real_sources_file_loads(settings: Settings) -> None:
    cfg = load_sources_config()
    assert cfg.http.min_gap_seconds >= MIN_GAP_SECONDS
    assert "@" not in cfg.http.user_agent
    assert sorted(cfg.jobs.source_priority) == sorted(SOURCE_KINDS)
    assert cfg.schedule.run_time() == time(7, 30)
    assert cfg.schedule.timezone == "Asia/Kolkata"
    for pattern in cfg.careers_page.job_link_patterns:
        re.compile(pattern)


def test_a_copy_of_the_real_sources_file_loads(write: Writer) -> None:
    write("sources", _real_sources())
    assert load_sources_config().http.robots_agent == "JobHunterBot"


@pytest.mark.parametrize("gap", [1.9, 0, -1])
def test_min_gap_below_two_seconds_is_rejected(write: Writer, gap: float) -> None:
    write("sources", _sources_with("http", "min_gap_seconds", gap))
    assert "http.min_gap_seconds" in _bad(load_sources_config, "sources")


def test_min_gap_of_exactly_two_seconds_is_accepted(write: Writer) -> None:
    write("sources", _sources_with("http", "min_gap_seconds", 2))
    assert load_sources_config().http.min_gap_seconds == 2.0


def test_the_feed_limit_is_25_mb_beside_a_5_mb_page_limit(settings: Settings) -> None:
    http = load_sources_config().http
    assert http.max_feed_mb == 25
    assert http.max_response_mb == 5


def test_the_feed_limit_defaults_to_25_mb(write: Writer) -> None:
    data = _real_sources()
    del data["http"]["max_feed_mb"]
    write("sources", data)
    assert load_sources_config().http.max_feed_mb == 25


@pytest.mark.parametrize("size", [50.1, 51, 0, -1])
def test_a_feed_limit_outside_0_to_50_mb_is_rejected(write: Writer, size: float) -> None:
    write("sources", _sources_with("http", "max_feed_mb", size))
    assert "http.max_feed_mb" in _bad(load_sources_config, "sources")


def test_a_feed_limit_of_exactly_50_mb_is_accepted(write: Writer) -> None:
    write("sources", _sources_with("http", "max_feed_mb", 50))
    assert load_sources_config().http.max_feed_mb == 50


def test_an_email_in_the_user_agent_is_rejected(write: Writer) -> None:
    agent = "JobHunterBot/0.1 (contact asha.mehta@example.com)"
    write("sources", _sources_with("http", "user_agent", agent))
    message = _bad(load_sources_config, "sources")
    assert "http.user_agent" in message
    assert "asha.mehta" not in message


@pytest.mark.parametrize(
    "priority",
    [
        ["greenhouse", "lever", "ashby", "careers_page"],  # one kind missing
        ["greenhouse", "lever", "ashby", "careers_page", "manual", "manual"],  # one twice
        ["greenhouse", "lever", "ashby", "careers_page", "workday"],  # unknown kind
    ],
)
def test_source_priority_must_list_every_kind_once(write: Writer, priority: list[str]) -> None:
    write("sources", _sources_with("jobs", "source_priority", priority))
    assert "jobs.source_priority" in _bad(load_sources_config, "sources")


def test_a_bad_regex_in_job_link_patterns_is_rejected(write: Writer) -> None:
    write("sources", _sources_with("careers_page", "job_link_patterns", ["/jobs/(unclosed"]))
    with pytest.raises((PipelineConfigError, re.error)):
        load_sources_config()


def test_a_bad_regex_gives_pipeline_config_error(write: Writer) -> None:
    write("sources", _sources_with("careers_page", "job_link_patterns", ["/jobs/(unclosed"]))
    _bad(load_sources_config, "sources")


@pytest.mark.parametrize("zone", ["Asia/Bombay_Typo", "Not/A_Zone", "", "../etc/passwd"])
def test_an_unknown_time_zone_is_rejected(write: Writer, zone: str) -> None:
    write("sources", _sources_with("schedule", "timezone", zone))
    assert "schedule.timezone" in _bad(load_sources_config, "sources")


def test_an_unknown_key_is_rejected(write: Writer) -> None:
    data = _real_sources()
    data["http"]["min_gap_secs"] = 5
    write("sources", data)
    assert "http.min_gap_secs" in _bad(load_sources_config, "sources")


def test_max_backoff_below_backoff_is_rejected(write: Writer) -> None:
    data = _sources_with("http", "backoff_seconds", 30)
    data["http"]["max_backoff_seconds"] = 10
    write("sources", data)
    assert "max_backoff_seconds" in _bad(load_sources_config, "sources")


def test_extra_denied_domains_are_cleaned_and_checked(write: Writer) -> None:
    write("sources", _sources_with("http", "extra_denied_domains", [" Jobs.Example.COM. "]))
    assert load_sources_config().http.extra_denied_domains == ["jobs.example.com"]
    write("sources", _sources_with("http", "extra_denied_domains", ["not a domain"]))
    assert "extra_denied_domains" in _bad(load_sources_config, "sources")


def test_a_bad_daily_time_is_rejected(write: Writer) -> None:
    write("sources", _sources_with("schedule", "daily_time", "24:00"))
    assert "schedule.daily_time" in _bad(load_sources_config, "sources")


# ---------------------------------------------------------------- roles.yaml


def test_roles_load(write: Writer) -> None:
    write("roles", ROLES)
    cfg = load_roles_config()
    assert set(cfg.families) == {"data_scientist", "data_analyst"}
    assert cfg.families["data_analyst"].exclude == []
    assert cfg.exclude_titles == ["director", "vp"]


def test_a_family_key_must_be_snake_case(write: Writer) -> None:
    data = copy.deepcopy(ROLES)
    data["families"]["Data-Engineer"] = {"label": "Data engineer", "include": ["data engineer"]}
    write("roles", data)
    assert "Data-Engineer" in _bad(load_roles_config, "roles")


def test_a_family_needs_include_phrases(write: Writer) -> None:
    data = copy.deepcopy(ROLES)
    data["families"]["data_analyst"]["include"] = []
    write("roles", data)
    assert "families.data_analyst.include" in _bad(load_roles_config, "roles")


# ---------------------------------------------------------------- locations.yaml


def test_locations_load(write: Writer) -> None:
    write("locations", LOCATIONS)
    cfg = load_locations_config()
    assert cfg.tier1 == ["Pune", "Bangalore"]
    assert cfg.aliases["Gurgaon"] == ["gurgaon", "gurugram"]


@pytest.mark.parametrize("tier", ["tier1", "tier2"])
def test_tier_cities_need_aliases(write: Writer, tier: str) -> None:
    data = copy.deepcopy(LOCATIONS)
    data[tier] = [*data[tier], "Ahmedabad"]
    write("locations", data)
    assert "tier cities without aliases: Ahmedabad" in _bad(load_locations_config, "locations")


@pytest.mark.parametrize("spelling", ["blr", "BLR"])
def test_a_spelling_under_two_cities_is_rejected(write: Writer, spelling: str) -> None:
    data = copy.deepcopy(LOCATIONS)
    data["aliases"]["Pune"] = ["pune", spelling]
    write("locations", data)
    assert "a spelling is listed under two cities" in _bad(load_locations_config, "locations")


# ---------------------------------------------------------------- companies.yaml


def test_companies_load_with_defaults(write: Writer) -> None:
    write("companies", COMPANIES)
    seeds = load_companies_file().companies
    assert [seed.slug for seed in seeds] == ["acme-analytics", "blue-heron-labs"]
    assert seeds[1].ats is None
    assert (seeds[1].ats_region, seeds[1].status, seeds[1].cities) == ("global", "unverified", [])


def _companies_with(**changes: Any) -> dict[str, Any]:
    seed = {"name": "Cobalt Data", "slug": "cobalt-data", **changes}
    return {
        "companies": [*COMPANIES["companies"], {k: v for k, v in seed.items() if v is not None}]
    }


def test_a_seed_without_any_source_is_rejected(write: Writer) -> None:
    write("companies", _companies_with())
    assert "needs careers_url, or ats with ats_token" in _bad(load_companies_file, "companies")


def test_a_seed_with_ats_but_no_token_and_no_url_is_rejected(write: Writer) -> None:
    write("companies", _companies_with(ats="workday"))
    assert "needs careers_url" in _bad(load_companies_file, "companies")


@pytest.mark.parametrize("ats", ["greenhouse", "lever", "ashby"])
def test_a_known_hiring_system_without_token_is_rejected(write: Writer, ats: str) -> None:
    write("companies", _companies_with(ats=ats, careers_url="https://cobalt.example/careers"))
    assert "ats_token is required" in _bad(load_companies_file, "companies")


def test_another_hiring_system_with_a_careers_url_is_accepted(write: Writer) -> None:
    write("companies", _companies_with(ats="workday", careers_url="https://cobalt.example/jobs"))
    assert load_companies_file().companies[-1].ats == "workday"


def test_duplicate_slugs_are_rejected(write: Writer) -> None:
    write("companies", _companies_with(slug="acme-analytics", careers_url="https://a.example/j"))
    assert "two seeds have the same slug" in _bad(load_companies_file, "companies")


@pytest.mark.parametrize("slug", ["Acme", "acme--analytics", "-acme", "acme_analytics", "acme "])
def test_a_bad_slug_is_rejected(write: Writer, slug: str) -> None:
    write("companies", _companies_with(slug=slug, careers_url="https://a.example/j"))
    assert "slug must be lower-case" in _bad(load_companies_file, "companies")


@pytest.mark.parametrize("url", ["careers.example.com/jobs", "ftp://a.example/jobs", "https:///x"])
def test_a_careers_url_must_be_absolute_http(write: Writer, url: str) -> None:
    write("companies", _companies_with(careers_url=url))
    assert "careers_url must be an absolute http" in _bad(load_companies_file, "companies")


def test_a_seed_status_other_than_unverified_is_rejected(write: Writer) -> None:
    write("companies", _companies_with(careers_url="https://a.example/j", status="verified"))
    assert "status" in _bad(load_companies_file, "companies")


# ---------------------------------------------------------------- files that cannot be read


@pytest.mark.parametrize(
    ("name", "load"),
    [
        ("sources", load_sources_config),
        ("roles", load_roles_config),
        ("locations", load_locations_config),
        ("companies", load_companies_file),
    ],
)
def test_a_missing_file_names_the_file_only(
    config_dir: Path, name: str, load: Callable[[], object]
) -> None:
    message = _bad(load, name)
    assert message == f"config/{name}.yaml could not be read (FileNotFoundError)"
    assert str(config_dir) not in message


def test_an_unreadable_file_names_the_file_only(config_dir: Path) -> None:
    (config_dir / "roles.yaml").mkdir()  # a folder where the file should be
    message = _bad(load_roles_config, "roles")
    assert message == "config/roles.yaml could not be read (IsADirectoryError)"
    assert str(config_dir) not in message


def test_a_non_yaml_file_names_the_file_only(write: Writer, config_dir: Path) -> None:
    write("locations", "tier1: [Pune\nsecret_marker: {{ broken")
    message = _bad(load_locations_config, "locations")
    assert "not valid YAML" in message
    assert "secret_marker" not in message
    assert str(config_dir) not in message


def test_a_non_utf8_file_names_the_file_only(config_dir: Path) -> None:
    (config_dir / "companies.yaml").write_bytes(b"companies: [\xff\xfe secret]")
    message = _bad(load_companies_file, "companies")
    assert "not UTF-8" in message
    assert "secret" not in message


def test_a_file_that_is_not_a_mapping_is_refused(write: Writer) -> None:
    write("sources", "- just\n- a list\n")
    assert "must contain a mapping" in _bad(load_sources_config, "sources")


def test_a_validation_message_holds_no_values(write: Writer) -> None:
    data = _sources_with("http", "user_agent", "Bot asha.mehta@example.com private-token-123")
    write("sources", data)
    message = _bad(load_sources_config, "sources")
    assert "private-token-123" not in message


# ---------------------------------------------------------------- all four together


def test_the_whole_pipeline_config_loads(all_valid: None) -> None:
    cfg = load_pipeline_config()
    assert isinstance(cfg, PipelineConfig)
    assert cfg.sources.lists.lever_page_size == 100
    assert len(cfg.companies.companies) == 2
    with pytest.raises(ValueError):  # frozen
        cfg.sources.http.min_gap_seconds = 0.5  # type: ignore[misc]


def test_the_first_bad_file_is_named(all_valid: None, write: Writer) -> None:
    write("locations", {**LOCATIONS, "tier1": ["Atlantis"]})
    assert "Atlantis" in _bad(load_pipeline_config, "locations")
