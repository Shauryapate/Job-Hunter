"""Normalising titles, companies, levels and locations (jobhunter.pipeline.normalise)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from rapidfuzz import fuzz

from jobhunter.config import Settings
from jobhunter.pipeline.config import LocationsConfig, RolesConfig, load_locations_config
from jobhunter.pipeline.intake import intake_decision, role_family
from jobhunter.pipeline.normalise import (
    LocationInfo,
    city_spellings,
    comparable_title,
    content_hash,
    level_tokens,
    normalise_company,
    normalise_job,
    normalise_title,
    parse_location,
    title_cities,
)
from tests.pipeline.conftest import make_raw

SEED_CITIES = [
    "Ahmedabad",
    "Gandhinagar",
    "GIFT City",
    "Pune",
    "Bangalore",
    "Hyderabad",
    "Mumbai",
    "Delhi",
    "Gurgaon",
    "Noida",
    "Chennai",
    "Kolkata",
    "Kochi",
    "Jaipur",
    "Indore",
    "Chandigarh",
    "Coimbatore",
    "Vadodara",
    "Surat",
    "Thiruvananthapuram",
    "Nagpur",
    "Bhubaneswar",
    "Mysore",
    "Visakhapatnam",
    "Lucknow",
]


# ---------------------------------------------------------------- the config file


def test_the_real_locations_file_loads_through_the_loader(settings: Settings) -> None:
    cfg = load_locations_config()
    assert cfg.tier1 == ["Ahmedabad", "Gandhinagar", "GIFT City", "Pune", "Bangalore"]
    assert cfg.tier2 == ["Hyderabad"]


def test_every_seed_research_city_has_aliases(locations_cfg: LocationsConfig) -> None:
    assert set(SEED_CITIES) <= set(locations_cfg.aliases)
    for city in SEED_CITIES:
        assert city.lower() in [a.lower() for a in locations_cfg.aliases[city]]


def test_section_12_4_aliases_are_present(locations_cfg: LocationsConfig) -> None:
    assert {"bangalore", "bengaluru", "blr"} <= set(locations_cfg.aliases["Bangalore"])
    assert {"gift city", "gift-city", "giftcity"} <= set(locations_cfg.aliases["GIFT City"])
    assert {"gurgaon", "gurugram"} <= set(locations_cfg.aliases["Gurgaon"])
    assert "trivandrum" in locations_cfg.aliases["Thiruvananthapuram"]


def test_markers_and_words(locations_cfg: LocationsConfig) -> None:
    markers = set(locations_cfg.india_markers)
    assert {"india", "gujarat", "maharashtra", "karnataka", "telangana", "tamil nadu"} <= markers
    assert len(markers) >= 30
    foreign = set(locations_cfg.foreign_markers)
    expected = {"san francisco", "new york", "london", "singapore", "dubai", "berlin"}
    assert expected | {"toronto", "sydney", "united states"} <= foreign
    assert {"remote", "work from home", "wfh", "anywhere"} <= set(locations_cfg.remote_words)
    assert locations_cfg.hybrid_words == ["hybrid"]


def test_no_marker_is_also_a_city_spelling(locations_cfg: LocationsConfig) -> None:
    spellings = city_spellings(locations_cfg)
    assert not spellings & set(locations_cfg.foreign_markers)
    assert not spellings & set(locations_cfg.india_markers)
    assert not set(locations_cfg.india_markers) & set(locations_cfg.foreign_markers)


# ---------------------------------------------------------------- titles


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Data Scientist", "senior data scientist"),
        ("  DATA   Scientist ", "data scientist"),
        ("Data Scientist (R-12345)", "data scientist"),
        ("Data Scientist [JR123]", "data scientist"),
        ("Data Scientist #123", "data scientist"),
        ("Data Scientist - Req ID: 4567", "data scientist"),
        ("Data Scientist REQ-20391", "data scientist"),
        ("Data Scientist (Job ID: 4567)", "data scientist"),
        ("Data Scientist JR104455", "data scientist"),
        ("Data Scientist JR-0012345", "data scientist"),
        ("Data Scientist (12345)", "data scientist"),
        ("Analytics & Insights Lead", "analytics and insights lead"),
        ("AI/ML Engineer", "ai ml engineer"),
        ("Sr. Data Engineer, Platform", "sr data engineer platform"),
        ("Ｄａｔａ Ｓｃｉｅｎｔｉｓｔ", "data scientist"),  # full-width letters (NFKC)
        ("Data Scientist II", "data scientist ii"),
        ("Data Scientist 2", "data scientist 2"),
        # a code needs a marker: short or bare tokens stay (they are level marks, ADR-013)
        ("Software Engineer (L3)", "software engineer l 3"),
        ("Data Scientist [L4]", "data scientist l 4"),
        ("Data Scientist 12345", "data scientist 12345"),
        ("Data Scientist #12", "data scientist 12"),
        ("Data Scientist Grade 10A", "data scientist grade 10 a"),
        ("Data Scientist (2024 Batch)", "data scientist 2024 batch"),
        # one spelling for one level: letters and digits split, no leading zeros
        ("Data Scientist L4", "data scientist l 4"),
        ("Data Scientist L-04", "data scientist l 4"),
        ("Data Scientist L.4", "data scientist l 4"),
        ("Data Scientist L/4", "data scientist l 4"),
        ("Data Scientist L–4", "data scientist l 4"),
        ("Data Scientist Ｌ４", "data scientist l 4"),
        ("Data Scientist L٤", "data scientist l 4"),  # an Arabic-Indic digit
        ("SDE2 Data Platform", "sde 2 data platform"),
        ("Data Scientist 0", "data scientist 0"),
        # QC3 B4 (ADR-013 "Level marks inside codes"): only a pure id is a code
        ("Data Scientist REQ-12345-01", "data scientist"),
        ("Data Scientist (R-12345-Sr)", "data scientist sr"),
        ("Data Scientist [REQ12345-SDE2]", "data scientist sde 2"),
        ("Data Scientist (2025-IC4)", "data scientist 2025 ic 4"),
        ("Data Scientist (1234)", "data scientist 1234"),  # 4 digits alone are no code
        ("Data Scientist (ABC-12345)", "data scientist abc 12345"),  # no marker
        ("Data Scientist R12345", "data scientist r 12345"),  # the R marker needs a hyphen
        ("Data Scientist #1234abc", "data scientist 1234abc"),
        # a word with a digit stays whole, apart from a short prefix and one letter
        ("Data Scientist L4AB", "data scientist l 4ab"),
        ("Python3 Data Engineer", "python3 data engineer"),
        ("Data Engineer Python03", "data engineer python3"),
    ],
)
def test_normalise_title(title: str, expected: str) -> None:
    assert normalise_title(title) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Data Scientist - Pune", "data scientist"),
        ("Data Scientist – Bengaluru", "data scientist"),
        ("Data Scientist (Bangalore)", "data scientist"),
        ("Data Scientist, Gurugram", "data scientist"),
        ("Data Scientist - Bangalore/Pune", "data scientist"),
        ("Data Scientist (Pune or Hyderabad)", "data scientist"),
        ("Data Engineer, Pune and Mumbai", "data engineer"),
        ("Data and Pune Analytics", "data and analytics"),
        ("Data Scientist - NLP - Pune", "data scientist nlp"),
        ("Data Scientist - NLP", "data scientist nlp"),
        ("Data Scientist (Remote)", "data scientist remote"),
        ("Pune", "pune"),  # a title that is only a city keeps it
        ("In Pune", "in pune"),
        ("Data Scientist - Pune, Maharashtra", "data scientist maharashtra"),
        # QC2 B5: a city anywhere in the title, before a code, after "@" or "in"
        ("Pune | Data Scientist", "data scientist"),
        ("Pune - Data Scientist", "data scientist"),
        ("Pune: Data Scientist", "data scientist"),
        ("(Pune) Data Scientist", "data scientist"),
        ("Data Scientist @ Pune", "data scientist"),
        ("Data Scientist in Pune", "data scientist"),
        ("Data Scientist at Pune", "data scientist"),
        ("Data Scientist Pune", "data scientist"),
        ("Data Scientist - Pune - JR12345", "data scientist"),
        ("Data Scientist - Pune | REQ-20391", "data scientist"),
        ("Data Scientist - Pune (R-12345)", "data scientist"),
        ("Data Scientist, Pune Team", "data scientist team"),
        ("Data Scientist - Navi Mumbai", "data scientist"),
        ("Data Analyst - GIFT City", "data analyst"),
        ("Data Scientist - Punekar", "data scientist punekar"),  # whole words only
    ],
)
def test_normalise_title_drops_a_known_city_anywhere(
    title: str, expected: str, locations_cfg: LocationsConfig
) -> None:
    assert normalise_title(title, city_spellings(locations_cfg)) == expected


def test_without_cities_a_city_is_kept() -> None:
    assert normalise_title("Data Scientist - Pune") == "data scientist pune"


def test_normalise_title_is_idempotent(locations_cfg: LocationsConfig) -> None:
    cities = city_spellings(locations_cfg)
    for title in [
        "Sr. Data Scientist (R-1234) - Pune",
        "AI & ML Lead #12",
        "Data Analyst II",
        "Data Scientist L-04 Grade 10A",
        "Req Pune 4567 Data Scientist",  # the code shows only once the city is dropped
    ]:
        once = normalise_title(title, cities)
        assert normalise_title(once, cities) == once
        assert normalise_title(once) == once
    assert normalise_title("Req Pune 4567 Data Scientist", cities) == "data scientist"


# ---------------------------------------------------------------- companies


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Acme Analytics Pvt. Ltd.", "acme analytics"),
        ("Acme Analytics Private Limited", "acme analytics"),
        ("Acme Analytics Pvt Ltd", "acme analytics"),
        ("Acme Analytics Ltd", "acme analytics"),
        ("Acme Analytics Limited", "acme analytics"),
        ("Acme Analytics, Inc.", "acme analytics"),
        ("Acme Analytics LLC", "acme analytics"),
        ("Acme Analytics LLP", "acme analytics"),
        ("Acme Analytics PLC", "acme analytics"),
        ("Acme Analytics GmbH", "acme analytics"),
        ("Acme Analytics Corp.", "acme analytics"),
        ("Acme Analytics Corporation", "acme analytics"),
        ("Acme Analytics Co.", "acme analytics"),
        ("Acme & Co.", "acme"),
        ("Blue Heron Technologies Pvt Ltd", "blue heron technologies"),
        ("Blue Heron Labs", "blue heron labs"),
        ("Blue Heron India Private Limited", "blue heron india"),
        ("Limited Edition Labs", "limited edition labs"),  # suffix words only at the end
        ("Inc", "inc"),  # a name that is only a suffix is kept
        ("ＡＣＭＥ Analytics", "acme analytics"),
    ],
)
def test_normalise_company(name: str, expected: str) -> None:
    assert normalise_company(name) == expected


def test_normalise_company_keeps_real_words() -> None:
    for word in ("technologies", "labs", "india", "solutions", "systems", "software"):
        assert normalise_company(f"Acme {word.title()}").split()[-1] == word


# ---------------------------------------------------------------- level marks


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Data Scientist", set()),
        ("Data Science Intern", {"intern"}),
        ("Graduate Trainee - Analytics", {"trainee"}),
        ("Junior Data Analyst", {"junior"}),
        ("Jr. Data Analyst", {"junior"}),
        ("Associate Data Scientist", {"associate"}),
        ("Senior Data Scientist", {"senior"}),
        ("Sr Data Scientist", {"senior"}),
        ("Lead Data Engineer", {"lead"}),
        ("Staff ML Engineer", {"staff"}),
        ("Principal Data Scientist", {"principal"}),
        ("Analytics Manager", {"manager"}),
        ("Director, Data Science", {"director"}),
        ("Head of Analytics", {"head"}),
        ("Data Scientist I", {"1"}),
        ("Data Scientist II", {"2"}),
        ("Data Scientist III", {"3"}),
        ("Data Scientist IV", {"4"}),
        ("Data Scientist X", {"10"}),
        ("Data Scientist 2", {"2"}),
        ("Data Scientist 02", {"2"}),
        ("Senior Data Scientist II", {"senior", "2"}),
        ("Data Scientist (R-12345)", set()),  # a requisition code is not a level mark
        ("Data Scientist - Pune - JR12345", set()),
        # every word with a digit, joined with a short word before it (ADR-013 point 2)
        ("Data Scientist L4", {"l4"}),
        ("Data Scientist (L4)", {"l4"}),
        ("Data Scientist L-4", {"l4"}),
        ("Data Scientist L 04", {"l4"}),
        ("IC3 Data Scientist", {"ic3"}),
        ("Data Scientist E5", {"e5"}),
        ("Data Scientist - P2", {"p2"}),
        ("Analytics Manager M1", {"manager", "m1"}),
        ("L2 Support Engineer", {"l2"}),
        ("SDE2 - Data Platform", {"sde2"}),
        ("SDE-2 Data Platform", {"sde2"}),
        ("SDE II Data Platform", {"sde2"}),
        ("Software Engineer SWE2", {"swe2"}),
        ("Data Engineer MTS3", {"mts3"}),
        ("Data Engineer T5", {"t5"}),
        ("Data Scientist L4A", {"l4a"}),
        ("Engineer III-A", {"3a"}),
        ("S3 Engineer", {"s3"}),
        ("M365 Administrator", {"m365"}),
        ("Data Scientist 12345", {"12345"}),
        ("Lead 2 Data Engineer", {"lead", "2"}),  # a level word never joins a number
        ("Data Scientist V2", {"5", "2"}),  # nor does a roman numeral
        ("Data Scientist Band 4.1", {"band 4", "4", "1"}),  # nor does a number
        # grade, band and level with the value next to them, before or after
        ("Data Scientist Grade B", {"grade b"}),
        ("Data Scientist (B Grade)", {"grade b"}),
        ("Data Scientist Grade 10A", {"grade 10a", "10a"}),
        ("Data Scientist, Band 3", {"band 3", "3"}),
        ("Data Analyst Level II", {"level 2", "2"}),
        ("Data Analyst Grade C1", {"grade c1", "c1"}),
        ("Level Two Data Analyst", {"level two"}),  # no level-like value: the words around
        ("Entry Level Data Analyst", {"level entry", "level data"}),
        ("Grade", {"grade"}),
        # look-alikes without a mark
        ("IC Design Engineer", set()),
        ("E-commerce Data Analyst", set()),
        ("Data Scientist - A Team", set()),
        # QC3 B4: marks inside brackets count; a word with a digit is one whole mark
        ("Data Scientist (2025-IC4)", {"2025", "ic4"}),
        ("Data Scientist (R-12345-Senior)", {"senior"}),
        ("Data Scientist [REQ12345-SDE2]", {"sde2"}),
        ("Data Scientist (12345-L4)", {"12345", "l4"}),
        ("Data Scientist (2026)", {"2026"}),
        ("Data Scientist L4AB", {"l4ab"}),
        ("Data Scientist L-4AB", {"l4ab"}),
        ("Python3 Data Engineer", {"python3"}),
        ("Data Scientist R100", {"r100"}),
        ("Assistant Manager - Analytics", {"assistant", "manager"}),
        ("Deputy Manager - Analytics", {"deputy", "manager"}),
    ],
)
def test_level_tokens(title: str, expected: set[str]) -> None:
    assert level_tokens(title) == frozenset(expected)


@pytest.mark.parametrize(
    ("low", "high"),
    [
        ("Data Scientist L4", "Data Scientist L5"),
        ("Data Scientist IC3", "Data Scientist IC4"),
        ("Data Scientist E5", "Data Scientist E6"),
        ("Data Scientist P1", "Data Scientist P2"),
        ("Engineering Manager M1", "Engineering Manager M2"),
        ("Data Scientist Grade B", "Data Scientist Grade C"),
        ("Data Scientist Band 3", "Data Scientist Band 4"),
        ("L2 Support Engineer", "L3 Support Engineer"),
        ("Data Scientist L4", "Data Scientist IC4"),
        ("Data Scientist L4", "Data Scientist"),
        ("Data Scientist Grade 2", "Data Scientist 2"),
        # QC2 B4: the forms the round-2 list missed
        ("Data Scientist (B Grade)", "Data Scientist (C Grade)"),
        ("Data Scientist Grade 10A", "Data Scientist Grade 10B"),
        ("Data Scientist L4A", "Data Scientist L4B"),
        ("Software Engineer SWE2 Data", "Software Engineer SWE3 Data"),
        ("Data Engineer MTS2", "Data Engineer MTS3"),
        ("Data Engineer T4", "Data Engineer T5"),
        ("Data Scientist", "Data Scientist 2"),
        ("Analyst I", "Analyst II"),
        ("Engineer 3", "Engineer III-A"),
        # more of the same class
        ("Data Scientist Level Two", "Data Scientist Level Three"),
        ("Data Scientist Band 4.1", "Data Scientist Band 4.2"),
        ("Data Scientist Band 7A", "Data Scientist Band 7B"),
        ("Data Scientist - 10A", "Data Scientist - 10B"),
        ("Data Scientist [L4]", "Data Scientist [L5]"),
        ("Data Scientist 12345", "Data Scientist 12346"),
        ("Entry Level Data Analyst", "Mid Level Data Analyst"),
        ("Senior Data Scientist", "Sr. Data Scientist II"),
        ("Data Scientist (R-12345) L4", "Data Scientist (R-12346) L5"),
        ("Data Scientist - X Team", "Data Scientist - Y Team"),  # "x" only splits
        # QC3 B4: level marks inside codes, whole words with a digit, years
        ("Data Scientist (2025-IC4)", "Data Scientist (2025-IC5)"),
        ("Data Scientist (R-12345-Sr)", "Data Scientist (R-12346-Lead)"),
        ("Data Scientist (R-12345-Senior)", "Data Scientist (R-12346-Lead)"),
        ("Data Scientist [REQ12345-SDE2]", "Data Scientist [REQ12345-SDE3]"),
        ("Data Scientist (12345-L4)", "Data Scientist (12345-L5)"),
        ("Data Scientist L4AB", "Data Scientist L4AC"),
        ("Data Science Intern (2026)", "Data Science Intern (2027)"),
        ("Graduate Trainee (Batch 2025)", "Graduate Trainee (Batch 2026)"),
        ("Data Scientist R100", "Data Scientist R200"),
        ("Data Scientist (1001)", "Data Scientist (1002)"),
        ("Assistant Manager - Analytics", "Manager - Analytics"),
        ("Deputy Manager - Analytics", "Manager - Analytics"),
    ],
)
def test_different_level_codes_are_different_levels(low: str, high: str) -> None:
    assert level_tokens(low) != level_tokens(high)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Data Scientist L4", "Data Scientist (L-4)"),
        ("Data Scientist L4", "Data Scientist L.4"),
        ("Data Scientist L4", "Data Scientist L/4"),
        ("Data Scientist L4", "Data Scientist L 4"),
        ("Data Scientist L4", "Data Scientist L–4"),
        ("Data Scientist L4", "Data Scientist L04"),
        ("Data Scientist L4", "Data Scientist Ｌ４"),
        ("SDE2", "SDE-2"),
        ("SDE2", "SDE II"),
        ("ML Engineer IC-2", "ML Engineer IC II"),
        ("Analyst Grade B", "Analyst - GRADE B"),
        ("Analyst Grade B", "Analyst, B Grade"),
        ("Analyst (Grade: B)", "Analyst Grade-B"),
        ("Data Engineer (Level 3)", "Data Engineer Level III"),
        ("Sr Data Scientist", "Senior Data Scientist"),
        ("Data Scientist L4", "Data Scientist L4 (R-12345)"),
        ("Data Scientist Ⅱ", "Data Scientist 2"),
        ("Data Scientist L4AB", "Data Scientist L-4AB"),
        ("Senior Data Scientist (R-12345)", "Data Scientist (R-12345-Senior)"),
        ("Data Scientist REQ-12345-01", "Data Scientist"),
        ("Data Scientist (12345)", "Data Scientist [JR-0012345]"),
    ],
)
def test_one_level_in_any_spelling_is_one_level(one: str, other: str) -> None:
    assert level_tokens(one) == level_tokens(other)


def test_roman_and_plain_numbers_are_the_same_level() -> None:
    assert level_tokens("Data Scientist II") == level_tokens("Data Scientist 2")
    assert level_tokens("Data Scientist I") != level_tokens("Data Scientist II")


@pytest.mark.parametrize("spelling", ["L-4", "L.4", "L/4", "L 4", "L–4", "L04", "(L4)", "L 04"])
def test_the_title_score_uses_one_spelling_of_a_level(spelling: str) -> None:
    """QC2 B4-a: "L.4" and "L4" used to score 91.4, below title_similarity."""
    one = comparable_title(normalise_title("Data Scientist L4"))
    other = comparable_title(normalise_title(f"Data Scientist {spelling}"))
    assert fuzz.token_sort_ratio(one, other) == 100
    sde = [comparable_title(normalise_title(t)) for t in ("SDE II", "SDE2", "SDE-2")]
    assert len(set(sde)) == 1


def test_comparable_title_spells_levels_once() -> None:
    assert comparable_title("sr data scientist ii") == "senior data scientist 2"
    assert comparable_title("jr data analyst") == "junior data analyst"


def test_comparable_title_writes_out_short_forms_and_drops_the_company() -> None:
    assert comparable_title("ml engineer") == comparable_title("machine learning engineer")
    assert comparable_title("bi developer") == "business intelligence developer"
    company = "acme analytics"
    assert comparable_title("data scientist acme analytics", company) == "data scientist"
    assert comparable_title("acme analytics data scientist", company) == "data scientist"
    assert comparable_title("data acme analytics scientist", company) == (
        "data acme analytics scientist"
    )
    assert comparable_title("acme analytics", company) == "acme analytics"  # never empty
    assert comparable_title("data scientist", "") == "data scientist"


# ---------------------------------------------------------------- locations


def _loc(raw: str, cfg: LocationsConfig, hint: str = "unknown") -> LocationInfo:
    return parse_location(raw, hint, cfg)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raw", "city"),
    [
        ("Bengaluru", "Bangalore"),
        ("BLR", "Bangalore"),
        ("Gurugram, Haryana", "Gurgaon"),
        ("GIFT-City", "GIFT City"),
        ("GiftCity, Gandhinagar", "GIFT City"),
        ("Trivandrum", "Thiruvananthapuram"),
        ("Bombay", "Mumbai"),
        ("New Delhi", "Delhi"),
        ("Mysuru", "Mysore"),
        ("Vizag", "Visakhapatnam"),
    ],
)
def test_aliases(raw: str, city: str, locations_cfg: LocationsConfig) -> None:
    info = _loc(raw, locations_cfg)
    assert info.cities[0] == city
    assert info.country == "IN"
    assert info.workplace == "onsite"


def test_several_cities_in_one_string(locations_cfg: LocationsConfig) -> None:
    info = _loc("Pune; Bengaluru | Hyderabad / Chennai • Noida\nKolkata", locations_cfg)
    assert info.cities == ["Pune", "Bangalore", "Hyderabad", "Chennai", "Noida", "Kolkata"]
    assert info.tier == 1


def test_a_city_is_listed_once(locations_cfg: LocationsConfig) -> None:
    assert _loc("Bangalore, Bengaluru, BLR", locations_cfg).cities == ["Bangalore"]


def test_cities_match_whole_words_only(locations_cfg: LocationsConfig) -> None:
    info = _loc("Punekar Street, Indiana", locations_cfg)
    assert info.cities == []
    assert info.country == "unknown"


def test_remote_india(locations_cfg: LocationsConfig) -> None:
    info = _loc("Remote, India", locations_cfg)
    assert info == LocationInfo(cities=[], country="IN", workplace="remote", tier=2)


def test_work_from_home_in_a_state(locations_cfg: LocationsConfig) -> None:
    info = _loc("Work from home - Karnataka", locations_cfg)
    assert (info.country, info.workplace, info.tier) == ("IN", "remote", 2)


def test_remote_us(locations_cfg: LocationsConfig) -> None:
    info = _loc("Remote - US", locations_cfg)
    assert info == LocationInfo(cities=[], country="other", workplace="remote", tier=None)


def test_remote_without_a_country(locations_cfg: LocationsConfig) -> None:
    info = _loc("Remote", locations_cfg)
    assert info == LocationInfo(cities=[], country="unknown", workplace="remote", tier=None)


def test_bangalore_or_london_is_india(locations_cfg: LocationsConfig) -> None:
    info = _loc("Bangalore or London", locations_cfg)
    assert info.cities == ["Bangalore"]
    assert info.country == "IN"
    assert info.tier == 1


@pytest.mark.parametrize(
    "raw", ["London, UK", "San Francisco, CA", "New York", "Singapore", "Dubai", "Berlin"]
)
def test_foreign_places(raw: str, locations_cfg: LocationsConfig) -> None:
    info = _loc(raw, locations_cfg)
    assert info.country == "other"
    assert info.tier is None


def test_hybrid(locations_cfg: LocationsConfig) -> None:
    info = _loc("Hybrid - Pune", locations_cfg)
    assert (info.cities, info.workplace, info.tier) == (["Pune"], "hybrid", 1)


def test_hybrid_wins_over_remote(locations_cfg: LocationsConfig) -> None:
    assert _loc("Hybrid / Remote, India", locations_cfg).workplace == "hybrid"


def test_unknown(locations_cfg: LocationsConfig) -> None:
    for raw in ("", "Head office", "Multiple locations"):
        info = _loc(raw, locations_cfg)
        assert info == LocationInfo(cities=[], country="unknown", workplace="unknown", tier=None)


def test_the_feed_hint_wins(locations_cfg: LocationsConfig) -> None:
    assert _loc("Pune", locations_cfg, hint="remote").workplace == "remote"
    assert _loc("Remote", locations_cfg, hint="hybrid").workplace == "hybrid"
    assert _loc("Pune", locations_cfg, hint="remote").tier == 1


@pytest.mark.parametrize(
    ("raw", "tier"),
    [
        ("Ahmedabad", 1),
        ("Gandhinagar", 1),
        ("GIFT City", 1),
        ("Hyderabad", 2),
        ("Hyderabad or Pune", 1),
        ("Mumbai", 3),
        ("Chennai, Tamil Nadu", 3),
        ("Gujarat, India", 3),
        ("Remote - India", 2),
        ("Mumbai (Remote)", 2),  # remote with country IN is tier 2 by rule
    ],
)
def test_tiers(raw: str, tier: int, locations_cfg: LocationsConfig) -> None:
    assert _loc(raw, locations_cfg).tier == tier


# ---------------------------------------------------------------- hash and whole job


def test_content_hash_changes_with_each_part() -> None:
    base = make_raw()
    same = make_raw(departments=["Data"], employment_type="Full-time")
    assert content_hash(base) == content_hash(same)
    for change in (
        {"title": "Data Scientist II"},
        {"location_raw": "Mumbai"},
        {"apply_url": "https://acme.example/apply/1"},
        {"description_text": "Other text."},
    ):
        assert content_hash(make_raw(**change)) != content_hash(base)
    assert len(content_hash(base)) == 64


def test_content_hash_cannot_be_fooled_by_moving_text() -> None:
    a = make_raw(title="Data Scientist", location_raw="Pune Remote")
    b = make_raw(title="Data Scientist Pune", location_raw="Remote")
    assert content_hash(a) != content_hash(b)


@pytest.mark.parametrize(
    ("title", "cities"),
    [
        ("Data Scientist - Bangalore", ["Bangalore"]),
        ("Data Analyst (Hyderabad)", ["Hyderabad"]),
        ("Data Analyst (Pune / Hyderabad)", ["Pune", "Hyderabad"]),
        ("Data Scientist, Payments (Bengaluru)", ["Bangalore"]),
        ("Pune | Data Scientist", ["Pune"]),
        ("Data Scientist @ Pune", ["Pune"]),
        ("Data Scientist - Pune - JR12345", ["Pune"]),
        ("Data Scientist (Pune 12345)", ["Pune"]),  # read before the code is dropped
        ("Data Scientist - Navi Mumbai", ["Mumbai"]),
        ("Data Scientist - Pune12", ["Pune"]),
        ("Data Scientist", []),
        ("Data Scientist - Payments", []),
        ("Data Scientist - Punekar", []),
    ],
)
def test_title_cities_are_read_anywhere_in_the_title(
    title: str, cities: list[str], locations_cfg: LocationsConfig
) -> None:
    assert title_cities(title, locations_cfg) == cities


def test_a_city_only_in_the_title_is_the_place(locations_cfg: LocationsConfig) -> None:
    norm = normalise_job(
        make_raw(title="Data Scientist - Bangalore", location_raw=""), None, locations_cfg
    )
    assert norm.title == "data scientist"
    assert norm.location.cities == ["Bangalore"]
    # B5-a: the country comes from the location text only
    assert norm.location == LocationInfo(
        cities=["Bangalore"], country="unknown", workplace="onsite", tier=1
    )


def test_a_title_city_keeps_the_location_words(locations_cfg: LocationsConfig) -> None:
    job = make_raw(title="Data Analyst (Hyderabad)", location_raw="Remote")
    location = normalise_job(job, None, locations_cfg).location
    assert location.cities == ["Hyderabad"]
    assert location.workplace == "remote"


def test_title_cities_come_after_the_location_cities(locations_cfg: LocationsConfig) -> None:
    job = make_raw(title="Pune | Data Scientist - Bangalore", location_raw="Bangalore, India")
    assert normalise_job(job, None, locations_cfg).location.cities == ["Bangalore", "Pune"]


@pytest.mark.parametrize(
    ("title", "location"),
    [
        ("Data Scientist - Pune", "London, United Kingdom"),
        ("Pune | Data Scientist", "London, United Kingdom"),
        ("Data Scientist - Bangalore", "Remote - United States"),
    ],
)
def test_a_title_city_never_changes_the_country(
    title: str, location: str, locations_cfg: LocationsConfig, roles_cfg: RolesConfig
) -> None:
    """QC2 B5-a: a job abroad with an Indian city in its title is still skipped."""
    job = make_raw(title=title, location_raw=location)
    norm = normalise_job(job, role_family(job.title, roles_cfg), locations_cfg)
    assert norm.location.country == "other"
    assert norm.location.tier is None
    assert intake_decision(job, norm.location, roles_cfg) == "skip_location"


def test_parse_location_adds_title_cities(locations_cfg: LocationsConfig) -> None:
    info = parse_location("India", "unknown", locations_cfg, ["Pune", "Hyderabad"])
    assert info == LocationInfo(
        cities=["Pune", "Hyderabad"], country="IN", workplace="onsite", tier=1
    )
    assert parse_location("Pune", "unknown", locations_cfg, ["Pune"]).cities == ["Pune"]


def test_normalise_job(locations_cfg: LocationsConfig) -> None:
    job = make_raw(
        title="Sr. Data Scientist - Bengaluru (R-12345)",
        company_name="Acme Analytics Pvt Ltd",
        location_raw="Bengaluru, India",
        url="https://Boards.Greenhouse.io/acmeanalytics/jobs/1001/?utm_source=x#apply",
        posted_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    norm = normalise_job(job, "data_scientist", locations_cfg)
    assert norm.title == "sr data scientist"
    assert norm.company == "acme analytics"
    assert norm.family == "data_scientist"
    assert norm.location.cities == ["Bangalore"]
    assert norm.canonical_url == "https://boards.greenhouse.io/acmeanalytics/jobs/1001"
    assert norm.content_hash == content_hash(job)
