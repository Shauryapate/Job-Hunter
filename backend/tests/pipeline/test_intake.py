"""The intake filter (jobhunter.pipeline.intake, ADR-013) against the real config/roles.yaml."""

from __future__ import annotations

import pytest

from jobhunter.config import Settings
from jobhunter.pipeline.config import LocationsConfig, RolesConfig, load_roles_config
from jobhunter.pipeline.intake import intake_decision, role_family
from jobhunter.pipeline.normalise import LocationInfo, parse_location
from tests.pipeline.conftest import make_raw

FAMILIES = {"data_scientist", "ml_engineer", "genai_engineer", "data_analyst", "data_engineer"}

# Made-up titles in the shapes hiring systems use. None means "not stored" (skip_role).
TITLES: list[tuple[str, str | None]] = [
    # data_scientist
    ("Data Scientist", "data_scientist"),
    ("Senior Data Scientist", "data_scientist"),
    ("Sr. Data Scientist - Bengaluru (R-10234)", "data_scientist"),
    ("Data Scientist II, Payments", "data_scientist"),
    ("Associate Data Scientist", "data_scientist"),
    ("Data Science Intern", "data_scientist"),
    ("Lead Data Scientist - Risk", "data_scientist"),
    ("Decision Scientist", "data_scientist"),
    ("Applied Scientist, Search", "data_scientist"),
    ("Statistician - Clinical Analytics", "data_scientist"),
    ("Data Science Manager", "data_scientist"),
    ("Machine Learning Data Scientist", "data_scientist"),  # tie: listed first
    # ml_engineer
    ("Machine Learning Engineer", "ml_engineer"),
    ("ML Engineer", "ml_engineer"),
    ("Senior ML Engineer, Ranking", "ml_engineer"),
    ("MLOps Engineer", "ml_engineer"),
    ("ML Ops Engineer", "ml_engineer"),
    ("AI Engineer", "ml_engineer"),
    ("AI/ML Engineer", "ml_engineer"),
    ("AI-ML Developer", "ml_engineer"),
    ("Deep Learning Engineer", "ml_engineer"),
    ("Computer Vision Engineer", "ml_engineer"),
    ("NLP Engineer", "ml_engineer"),
    ("Software Engineer, Machine Learning", "ml_engineer"),
    ("Research Engineer - Computer Vision", "ml_engineer"),
    ("AI Research Engineer", "ml_engineer"),
    ("Applied AI Engineer, Agentic Workflows", "ml_engineer"),  # "ai engineer" is longer
    ("Staff Machine Learning Engineer", "ml_engineer"),
    # genai_engineer
    ("GenAI Engineer", "genai_engineer"),
    ("Gen AI Developer", "genai_engineer"),
    ("Generative AI Engineer", "genai_engineer"),
    ("LLM Engineer", "genai_engineer"),
    ("Senior Software Engineer - LLM Platform", "genai_engineer"),
    ("Prompt Engineer", "genai_engineer"),
    ("AI Engineer - Agentic AI", "genai_engineer"),
    ("Conversational AI Developer", "genai_engineer"),
    ("Large Language Model Engineer", "genai_engineer"),
    ("LLMOps Platform Engineer", "genai_engineer"),
    # data_analyst
    ("Data Analyst", "data_analyst"),
    ("Junior Data Analyst", "data_analyst"),
    ("Business Analyst", "data_analyst"),
    ("Product Analyst", "data_analyst"),
    ("Analytics Associate", "data_analyst"),
    ("Marketing Analytics Specialist", "data_analyst"),
    ("Business Intelligence Analyst", "data_analyst"),
    ("BI Developer", "data_analyst"),
    ("Power BI Developer", "data_analyst"),
    ("Analyst, Product Analytics", "data_analyst"),
    ("Data Analytics Trainee", "data_analyst"),
    ("Growth Analyst", "data_analyst"),
    # data_engineer
    ("Data Engineer", "data_engineer"),
    ("Senior Data Engineer, Platform", "data_engineer"),
    ("Analytics Engineer", "data_engineer"),
    ("ETL Developer", "data_engineer"),
    ("Big Data Engineer", "data_engineer"),
    ("Software Engineer - Data Platform", "data_engineer"),
    ("Data Platform Engineer", "data_engineer"),
    ("Data Warehouse Developer", "data_engineer"),
    ("Data Engineering Intern", "data_engineer"),
    # skipped: no family
    ("Software Engineer", None),
    ("Backend Engineer (Go)", None),
    ("Frontend Developer", None),
    ("Product Manager", None),
    ("Financial Analyst", None),
    ("HR Business Partner", None),
    ("DevOps Engineer", None),
    ("Customer Support Executive", None),
    ("Graphic Designer", None),
    # skipped: excluded titles
    ("Director, Data Science", None),
    ("Vice President - Analytics", None),
    ("VP, Data Engineering", None),
    ("Head of Data Science", None),
    ("Head Of Machine Learning", None),
    ("Chief Data Officer", None),
    ("Principal Data Scientist", None),
    ("Distinguished Engineer, AI", None),
    ("Sales Engineer - Analytics", None),
    ("Pre-Sales Consultant, Data Platform", None),
    ("Technical Recruiter - AI/ML", None),
    ("Data Science Instructor", None),
    ("Account Executive, Data Analytics", None),
]


def test_the_real_roles_file_loads_through_the_loader(settings: Settings) -> None:
    cfg = load_roles_config()
    assert set(cfg.families) == FAMILIES
    assert {"director", "vice president", "vp", "head of", "chief", "principal"} <= set(
        cfg.exclude_titles
    )
    assert {"distinguished", "sales", "recruiter"} <= set(cfg.exclude_titles)


def test_section_12_4_phrases_are_included(roles_cfg: RolesConfig) -> None:
    included = {phrase for family in roles_cfg.families.values() for phrase in family.include}
    expected = {
        "data scientist",
        "data science",
        "decision scientist",
        "applied scientist",
        "machine learning",
        "ml engineer",
        "mlops",
        "ai engineer",
        "ai ml",
        "deep learning",
        "computer vision",
        "nlp",
        "genai",
        "generative ai",
        "llm",
        "prompt engineer",
        "data analyst",
        "business analyst",
        "product analyst",
        "analytics",
        "business intelligence",
        "bi developer",
        "data engineer",
        "analytics engineer",
        "etl",
        "big data",
        "data platform",
    }
    assert expected <= included


def test_at_least_60_titles_are_checked() -> None:
    assert len(TITLES) >= 60
    assert {family for _title, family in TITLES} == FAMILIES | {None}


@pytest.mark.parametrize(("title", "family"), TITLES)
def test_role_family(title: str, family: str | None, roles_cfg: RolesConfig) -> None:
    assert role_family(title, roles_cfg) == family


def test_phrases_match_whole_words_only(roles_cfg: RolesConfig) -> None:
    assert role_family("Retail Store Manager", roles_cfg) is None  # "etl" inside "retail"
    assert role_family("Payroll Specialist", roles_cfg) is None  # "llm" is not a word here
    assert role_family("Plumbing Contractor", roles_cfg) is None


def test_an_empty_title_has_no_family(roles_cfg: RolesConfig) -> None:
    assert role_family("#1234", roles_cfg) is None


def test_a_family_exclude_phrase_moves_on_to_other_families() -> None:
    cfg = RolesConfig.model_validate(
        {
            "families": {
                "data_scientist": {
                    "label": "DS",
                    "include": ["data scientist"],
                    "exclude": ["marketing"],
                },
                "data_analyst": {"label": "DA", "include": ["marketing data"]},
            }
        }
    )
    assert role_family("Data Scientist", cfg) == "data_scientist"
    assert role_family("Marketing Data Scientist", cfg) == "data_analyst"
    assert role_family("Marketing Scientist", cfg) is None


def test_a_tie_goes_to_the_family_listed_first() -> None:
    cfg = RolesConfig.model_validate(
        {
            "families": {
                "b_family": {"label": "B", "include": ["data"]},
                "a_family": {"label": "A", "include": ["data"]},
            }
        }
    )
    assert role_family("Data", cfg) == "b_family"


# ---------------------------------------------------------------- intake_decision


def _loc(raw: str, cfg: LocationsConfig) -> LocationInfo:
    return parse_location(raw, "unknown", cfg)


@pytest.mark.parametrize(
    ("title", "location", "decision"),
    [
        ("Data Scientist", "Pune, India", "keep"),
        ("Data Scientist", "Remote - India", "keep"),
        ("Data Scientist", "Remote", "keep"),  # unknown country: Phase 2 decides
        ("Data Scientist", "", "keep"),
        ("Data Scientist", "Bangalore or London", "keep"),
        ("Data Scientist", "London, UK", "skip_location"),
        ("Data Scientist", "Remote - US", "skip_location"),
        ("Data Scientist", "Singapore", "skip_location"),
        ("Software Engineer", "Pune", "skip_role"),
        ("Software Engineer", "London", "skip_role"),  # the role is checked first
        ("Head of Data Science", "Pune", "skip_role"),
    ],
)
def test_intake_decision(
    title: str,
    location: str,
    decision: str,
    roles_cfg: RolesConfig,
    locations_cfg: LocationsConfig,
) -> None:
    job = make_raw(title=title, location_raw=location)
    assert intake_decision(job, _loc(location, locations_cfg), roles_cfg) == decision
