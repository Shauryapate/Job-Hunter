"""pipeline/seed_fixes.py and config/seed_fixes.yaml (design 5.2 and 5.3).

The real fix list is checked against config/companies.yaml. Every other company here is made up.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.config import Settings
from jobhunter.db.models import Company, Job, User
from jobhunter.pipeline import seed_fixes
from jobhunter.pipeline.config import CompaniesFile, PipelineConfigError
from jobhunter.pipeline.seed_fixes import (
    PlannedFix,
    SeedFix,
    SeedFixesFile,
    apply,
    load_seed_fixes,
    plan,
)
from tests.pipeline.conftest import CONFIG, USER_ID, Ingest, make_raw


def fix(slug: str, field: str, was: str | None, now: str | None) -> SeedFix:
    return SeedFix.model_validate(
        {"slug": slug, "field": field, "was": was, "now": now, "why": "test"}
    )


LINK = fix(
    "acme-analytics", "careers_url", "https://acme.example/careers", "https://acme.example/jobs"
)
NOTE = fix("acme-analytics", "ats", "oracle", "oraclecloud")
TOKEN = fix("globex-labs", "ats_token", None, "globexlabs")
DROP_FEED = fix("initech", "ats", "workable", None)


def add_row(session: Session, slug: str, **fields: Any) -> Company:
    """A seed row, already read once: verified, with a detected system."""
    data: dict[str, Any] = {
        "user_id": USER_ID,
        "name": slug.replace("-", " ").title(),
        "slug": slug,
        "origin": "seed",
        "check_status": "needs_manual_check",
        "last_error_kind": "no_jobs_found",
        "detected_system": "oraclecloud",
    }
    data.update(fields)
    company = Company(**data)
    session.add(company)
    session.flush()
    return company


def statuses(planned: list[PlannedFix]) -> list[str]:
    return [item.status for item in planned]


# ---------------------------------------------------------------- the real lists


def real_fixes() -> SeedFixesFile:
    data = yaml.safe_load((CONFIG / "seed_fixes.yaml").read_text(encoding="utf-8"))
    return SeedFixesFile.model_validate(data)


def real_seeds() -> CompaniesFile:
    data = yaml.safe_load((CONFIG / "companies.yaml").read_text(encoding="utf-8"))
    return CompaniesFile.model_validate(data)


def test_the_list_has_27_fixes_18_links_7_notes_2_feeds() -> None:
    fixes = real_fixes().fixes
    links = [f for f in fixes if f.field == "careers_url"]
    notes = [f for f in fixes if f.field == "ats" and f.now is not None]
    feeds = [f for f in fixes if f.slug in {"hugging-face", "tiger-analytics"}]
    assert (len(fixes), len(links), len(notes), len(feeds)) == (27, 18, 7, 2)


def test_every_fix_now_is_the_seed_value_and_changes_something() -> None:
    seeds = {seed.slug: seed for seed in real_seeds().companies}
    for item in real_fixes().fixes:
        assert item.was != item.now, item.slug
        assert getattr(seeds[item.slug], item.field) == item.now, item.slug


def test_the_real_file_loads_through_the_loader(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "config_dir", CONFIG)
    assert load_seed_fixes() == real_fixes()


def test_only_the_tiger_analytics_ats_change_resets_among_the_ats_fixes() -> None:
    resetting = {f.slug for f in real_fixes().fixes if f.field == "ats" and f.resets_status()}
    assert resetting == {"tiger-analytics"}


@pytest.mark.parametrize(
    ("entries", "why"),
    [
        ([{"slug": "a", "field": "ats", "was": "x", "now": "x", "why": "w"}], "unchanged"),
        (
            [
                {"slug": "a", "field": "ats", "was": "x", "now": "y", "why": "w"},
                {"slug": "a", "field": "ats", "was": "y", "now": "z", "why": "w"},
            ],
            "same field twice",
        ),
        ([{"slug": "a", "field": "name", "was": "x", "now": "y", "why": "w"}], "unknown field"),
        ([{"slug": "a", "field": "ats", "now": "y", "why": "w"}], "was missing"),
        ([{"slug": "a", "field": "ats", "was": "x", "now": "y", "why": "w", "x": 1}], "extra"),
    ],
)
def test_a_bad_fix_list_is_refused(entries: list[dict[str, Any]], why: str) -> None:
    with pytest.raises(ValueError):
        SeedFixesFile.model_validate({"fixes": entries})


def test_a_bad_file_names_the_file_only(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "seed_fixes.yaml").write_text(
        "fixes:\n- {slug: secret-slug, field: ats, was: x, now: x, why: w}\n", encoding="utf-8"
    )
    monkeypatch.setattr(settings, "config_dir", folder)
    with pytest.raises(PipelineConfigError) as caught:
        load_seed_fixes()
    message = str(caught.value)
    assert "seed_fixes.yaml" in message
    assert "secret-slug" not in message and str(folder) not in message


@pytest.mark.parametrize(
    "body", [b"fixes: [unclosed\n", b"fixes: \xff\xfe\n", b"- just a list\n"],
    ids=["yaml", "utf8", "not-a-mapping"],
)  # fmt: skip
def test_a_file_that_cannot_be_read_is_a_config_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: bytes
) -> None:
    (tmp_path / "seed_fixes.yaml").write_bytes(body)
    monkeypatch.setattr(settings, "config_dir", tmp_path)
    with pytest.raises(PipelineConfigError) as caught:
        load_seed_fixes()
    message = str(caught.value)
    assert message.startswith("config/seed_fixes.yaml could not be read:")
    assert "unclosed" not in message and "just a list" not in message


def test_a_missing_file_is_a_config_error(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "config_dir", tmp_path)
    with pytest.raises(PipelineConfigError):
        load_seed_fixes()


OLD_SEED_ROWS = Path(__file__).resolve().parents[1] / "fixtures" / "pipeline" / "old_seed_rows.yaml"


def store_old_seed_rows(session: Session) -> list[str]:
    """The 26 changed companies as the old config/companies.yaml (commit 65ca07a) stored them,
    kept apart from the fix list, so a wrong `was` in the list is caught. Stored as seed sync
    stored them then; today's seed schema would refuse two of them (a Workable note without a
    token), which is why they are fixed. Returns the slugs."""
    rows = yaml.safe_load(OLD_SEED_ROWS.read_text(encoding="utf-8"))["companies"]
    for row in rows:
        session.add(
            Company(
                user_id=USER_ID,
                **row,
                ats_region="global",
                origin="seed",
                watch="active",
                check_status="unverified",
            )
        )
    session.flush()
    return [row["slug"] for row in rows]


def test_a_database_built_from_the_old_seeds_plans_all_27_as_apply(store_db: Session) -> None:
    """Acceptance 22: on a database built from the old seed rows (the fixture, not the fix
    list), all 27 fixes are planned `apply`; applied, each field holds the new seed value of
    config/companies.yaml, and a second plan finds all 27 `done`."""
    fixes = real_fixes().fixes
    slugs = store_old_seed_rows(store_db)
    assert sorted(slugs) == sorted({item.slug for item in fixes})

    planned = plan(store_db, USER_ID, fixes)

    assert statuses(planned) == ["apply"] * 27
    assert apply(store_db, planned) == 27
    assert statuses(plan(store_db, USER_ID, fixes)) == ["done"] * 27
    seeds = {seed.slug: seed for seed in real_seeds().companies}
    rows = {row.slug: row for row in store_db.scalars(select(Company))}
    for item in fixes:
        assert getattr(rows[item.slug], item.field) == getattr(seeds[item.slug], item.field)


def test_a_wrong_was_value_is_caught_on_the_old_seed_rows(store_db: Session) -> None:
    """The fixture stands on its own: a fix whose `was` is not the old seed value is planned
    `owner_changed` (never written), so the test above would fail on such a list."""
    store_old_seed_rows(store_db)
    acko = next(item for item in real_fixes().fixes if item.slug == "acko")
    wrong = acko.model_copy(update={"was": "https://www.acko.com/jobs-old/"})

    assert statuses(plan(store_db, USER_ID, [acko, wrong])) == ["apply", "owner_changed"]


# ---------------------------------------------------------------- plan statuses


def test_plan_gives_each_status_and_writes_nothing(store_db: Session) -> None:
    add_row(store_db, "acme-analytics", careers_url=LINK.was, ats="oraclecloud")
    add_row(store_db, "globex-labs", watch="removed")
    owner = add_row(store_db, "initech", ats="greenhouse", ats_token="initech")
    planned = plan(
        store_db, USER_ID, [LINK, NOTE, TOKEN, DROP_FEED, fix("umbrella", "ats", "a", "b")]
    )
    assert statuses(planned) == ["apply", "done", "removed", "owner_changed", "missing"]
    assert planned[3].current == "greenhouse" and planned[3].company_id == owner.id
    assert not store_db.dirty


def test_a_row_the_owner_edited_is_never_written(store_db: Session) -> None:
    row = add_row(store_db, "acme-analytics", careers_url="https://acme.example/owner-page")
    planned = plan(store_db, USER_ID, [LINK])
    assert statuses(planned) == ["owner_changed"]
    assert apply(store_db, planned) == 0
    assert row.careers_url == "https://acme.example/owner-page"
    assert row.check_status == "needs_manual_check"


def test_a_row_the_owner_added_is_never_written(store_db: Session) -> None:
    row = add_row(store_db, "acme-analytics", careers_url=LINK.was, origin="manual")
    planned = plan(store_db, USER_ID, [LINK])
    assert statuses(planned) == ["owner_changed"]
    assert apply(store_db, planned) == 0
    assert row.careers_url == LINK.was


def test_apply_checks_the_value_again_before_it_writes(store_db: Session) -> None:
    row = add_row(store_db, "acme-analytics", careers_url=LINK.was)
    planned = plan(store_db, USER_ID, [LINK])
    row.careers_url = "https://acme.example/edited-after-the-plan"
    assert apply(store_db, planned) == 0
    assert row.careers_url == "https://acme.example/edited-after-the-plan"


def test_plan_reads_only_this_users_rows(store_db: Session) -> None:
    store_db.add(User(id=2, display_name="Ravi Kumar"))
    store_db.flush()
    add_row(store_db, "acme-analytics", user_id=2, careers_url=LINK.was)
    assert statuses(plan(store_db, USER_ID, [LINK])) == ["missing"]


# ---------------------------------------------------------------- what apply resets


def test_a_link_change_resets_the_three_check_fields(store_db: Session) -> None:
    row = add_row(store_db, "acme-analytics", careers_url=LINK.was)
    assert apply(store_db, plan(store_db, USER_ID, [LINK])) == 1
    assert row.careers_url == LINK.now
    assert (row.check_status, row.last_error_kind, row.detected_system) == (
        "unverified",
        None,
        None,
    )


def test_a_token_change_resets_the_three_check_fields(store_db: Session) -> None:
    row = add_row(store_db, "globex-labs", ats="workable", ats_token=None)
    assert apply(store_db, plan(store_db, USER_ID, [TOKEN])) == 1
    assert (row.ats, row.ats_token) == ("workable", "globexlabs")
    assert (row.check_status, row.last_error_kind, row.detected_system) == (
        "unverified",
        None,
        None,
    )


def test_an_ats_change_off_a_read_system_resets_the_three_check_fields(store_db: Session) -> None:
    row = add_row(store_db, "initech", ats="workable", detected_system="workable")
    assert apply(store_db, plan(store_db, USER_ID, [DROP_FEED])) == 1
    assert row.ats is None
    assert (row.check_status, row.last_error_kind, row.detected_system) == (
        "unverified",
        None,
        None,
    )


def test_a_note_only_ats_change_keeps_the_detected_system(store_db: Session) -> None:
    row = add_row(store_db, "acme-analytics", ats="oracle", careers_url="https://acme.example/c")
    assert apply(store_db, plan(store_db, USER_ID, [NOTE])) == 1
    assert row.ats == "oraclecloud" and row.careers_url == "https://acme.example/c"
    assert (row.check_status, row.last_error_kind, row.detected_system) == (
        "needs_manual_check",
        "no_jobs_found",
        "oraclecloud",
    )


def test_apply_never_touches_jobs(store_db: Session, ingest: Ingest) -> None:
    row = add_row(store_db, "acme-analytics", careers_url=LINK.was)
    ingest(make_raw(), company_id=row.id)
    store_db.flush()
    before = [(j.id, j.title, j.status, j.updated_at) for j in store_db.scalars(select(Job))]
    apply(store_db, plan(store_db, USER_ID, [LINK]))
    after = [(j.id, j.title, j.status, j.updated_at) for j in store_db.scalars(select(Job))]
    assert before == after and len(after) == 1


# ---------------------------------------------------------------- no network


def test_the_module_imports_nothing_that_can_reach_the_network() -> None:
    tree = ast.parse(Path(seed_fixes.__file__).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    banned = ("httpx", "requests", "urllib", "socket", "http", "jobhunter.sources.http")
    assert not [n for n in names for b in banned if n == b or n.startswith(f"{b}.")]
    assert not [
        n for n in names if n.startswith("jobhunter.sources.") and n != "jobhunter.sources.base"
    ]
