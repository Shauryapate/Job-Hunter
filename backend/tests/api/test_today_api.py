"""The Today queue, keep or skip, undo, and the tracker list (plan today-swipe-backend.md 8, 10).

The tests write their own config/today.yaml (batch_size 3, max_batch 6, snippet_chars 40) into a
temp config folder. No network: these routes only read and write the database. Every company
and person here is made up.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jobhunter.api import today
from jobhunter.api.schemas_jobs import JobOut
from jobhunter.api.today import make_snippet
from jobhunter.config import Settings, get_settings
from jobhunter.db.models import Job, LlmCall, TrackerEntry, User
from tests.api.app_client import APP_BASE_URL
from tests.api.test_jobs_api import T0, add_job, manual_text
from tests.hard_rules.test_no_send import SEND_VERBS
from tests.pipeline.test_run import ACME, write_config_dir
from tests.tracker.helpers import job_row

TODAY_YAML = "batch_size: 3\nmax_batch: 6\nsnippet_chars: 40\n"
BROKEN = "config/today.yaml is missing or invalid."
LOCKED = "This job is already further on in your tracker."
DECISION_KEYS = {"job_id", "decision", "tracker_status", "decided_at", "left"}


@pytest.fixture
def config_dir(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The repo config files plus a today.yaml with small, known limits."""
    folder = write_config_dir(tmp_path / "config", [ACME])
    (folder / "today.yaml").write_text(TODAY_YAML, encoding="utf-8")
    monkeypatch.setenv("JH_CONFIG_DIR", str(folder))
    get_settings.cache_clear()
    return folder


@pytest.fixture
def other_user(db: Session) -> int:
    db.add(User(id=2, display_name="Ravi Kumar"))
    db.commit()
    return 2


def job(db: Session, hours: int = 0, **fields: Any) -> int:
    """A stored open job first seen T0 + hours; any column can be given."""
    return add_job(db, seen=T0 + timedelta(hours=hours), **fields).id


def entry(db: Session, job_id: int, tracker_status: str | None = "saved", user_id: int = 1) -> None:
    """An entry written directly, for states the API does not write yet (applied)."""
    decision = "skip" if tracker_status is None else "keep"
    db.add(
        TrackerEntry(
            user_id=user_id,
            job_id=job_id,
            decision=decision,
            tracker_status=tracker_status,
            decided_at=T0,
            tracker_status_changed_at=None if tracker_status is None else T0,
        )
    )
    db.commit()


def queue(client: TestClient, **params: Any) -> dict[str, Any]:
    answer = client.get("/api/today/queue", params=params)
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def queue_ids(client: TestClient, **params: Any) -> list[int]:
    return [item["id"] for item in queue(client, **params)["items"]]


def keep(client: TestClient, job_id: int) -> dict[str, Any]:
    answer = client.post(f"/api/jobs/{job_id}/decision", json={"decision": "keep"})
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def skip(client: TestClient, job_id: int) -> dict[str, Any]:
    answer = client.post(f"/api/jobs/{job_id}/decision", json={"decision": "skip"})
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def rows(db: Session) -> list[tuple[int, int, str, str | None]]:
    """Every entry as (user_id, job_id, decision, tracker_status), read fresh."""
    db.expire_all()
    found = db.execute(
        select(
            TrackerEntry.user_id,
            TrackerEntry.job_id,
            TrackerEntry.decision,
            TrackerEntry.tracker_status,
        ).order_by(TrackerEntry.id)
    ).all()
    return [(row[0], row[1], row[2], row[3]) for row in found]


# ---------------------------------------------------------------- make_snippet


def test_a_short_text_is_unchanged() -> None:
    assert make_snippet("Build models.", 40) == "Build models."


def test_a_text_of_exactly_the_limit_is_unchanged() -> None:
    text = "a" * 18 + " " + "b" * 21
    assert len(text) == 40
    assert make_snippet(text, 40) == text


def test_a_long_text_is_cut_at_a_word_edge_with_an_ellipsis() -> None:
    text = "alpha beta gamma delta"
    assert make_snippet(text, 14) == "alpha beta…"  # the cut fell inside "gamma"
    assert make_snippet(text, 12) == "alpha beta…"  # the cut fell just before "gamma"
    assert make_snippet(text, 11) == "alpha beta…"  # the cut fell on the space
    assert make_snippet(text, 17) == "alpha beta gamma…"


@pytest.mark.parametrize("limit", range(2, 60))
def test_a_cut_never_breaks_a_word_and_never_passes_the_limit(limit: int) -> None:
    flat = "Acme Analytics builds   forecasting\tmodels for\nretail clients in Pune"
    collapsed = " ".join(flat.split())
    snippet = make_snippet(flat, limit)
    assert len(snippet) <= limit
    if len(collapsed) <= limit:
        assert snippet == collapsed
        return
    assert snippet.endswith("…")
    before = snippet[:-1]
    assert collapsed.startswith(before)
    hard_cut = " " not in collapsed[: limit - 1]  # the first word alone is too long
    assert hard_cut or collapsed[len(before)] == " "  # else it ends at a word edge


def test_one_long_word_with_no_space_is_cut_hard() -> None:
    assert make_snippet("x" * 100, 40) == "x" * 39 + "…"


def test_white_space_is_collapsed() -> None:
    assert make_snippet("  Build\t\tmodels \n\n for   Acme  ", 40) == "Build models for Acme"


def test_html_is_kept_as_plain_characters() -> None:
    assert make_snippet("<b>x</b>", 40) == "<b>x</b>"


def test_empty_text_gives_empty() -> None:
    assert make_snippet("", 40) == ""
    assert make_snippet(" \n\t ", 40) == ""


@pytest.mark.parametrize(
    "text",
    [
        "🙂 " * 60,
        "👩‍💻 डेटा वैज्ञानिक " * 20,
        "डेटा" * 50,
        "Acme 🚀🚀🚀 " + "ना" * 40,
    ],
)
def test_unicode_never_passes_the_limit(text: str) -> None:
    for limit in range(2, 80):
        snippet = make_snippet(text, limit)
        assert len(snippet) <= limit
        assert snippet.endswith("…") == (len(" ".join(text.split())) > limit)


# ---------------------------------------------------------------- the queue


def test_an_empty_queue(client: TestClient, config_dir: Path) -> None:
    assert queue(client) == {"items": [], "left": 0, "saved": 0, "open_jobs": 0}


def test_the_queue_order_is_tier_then_newest_then_id(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    unknown = job(db, 9, location_tier=None)
    tier3 = job(db, 8, location_tier=3)
    tier2 = job(db, 7, location_tier=2)
    tie_low = job(db, 1, location_tier=1)
    tie_high = job(db, 1, location_tier=1)
    newest = job(db, 2, location_tier=1)
    assert tie_low < tie_high
    expected = [newest, tie_high, tie_low, tier2, tier3, unknown]
    assert queue_ids(client, limit=6) == expected


def test_limit_caps_the_items_not_left(client: TestClient, config_dir: Path, db: Session) -> None:
    made = [job(db, hour) for hour in range(7)]
    newest = list(reversed(made))
    answer = queue(client, limit=2)
    assert [item["id"] for item in answer["items"]] == newest[:2]
    assert answer["left"] == 7 and answer["open_jobs"] == 7
    assert queue_ids(client) == newest[:3]  # no limit: batch_size 3 from the file
    assert queue_ids(client, limit=999) == newest[:6]  # cut down to max_batch 6


@pytest.mark.parametrize("limit", ["0", "-1", "x", "1.5"])
def test_a_bad_limit_gives_422(client: TestClient, config_dir: Path, limit: str) -> None:
    answer = client.get("/api/today/queue", params={"limit": limit})
    assert answer.status_code == 422
    assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])


def test_the_counts_are_true(client: TestClient, config_dir: Path, db: Session) -> None:
    waiting = [job(db, 1), job(db, 2)]
    kept, skipped = job(db, 3), job(db, 4)
    closed = job(db, 5, status="closed", closed_at=T0)
    closed_kept = job(db, 6, status="closed", closed_at=T0)
    keep(client, kept)
    skip(client, skipped)
    keep(client, closed_kept)
    answer = queue(client)
    assert sorted(item["id"] for item in answer["items"]) == waiting
    assert (answer["left"], answer["saved"], answer["open_jobs"]) == (2, 2, 4)
    assert closed not in [item["id"] for item in answer["items"]]


def test_another_users_jobs_and_entries_never_change_the_queue(
    client: TestClient, config_dir: Path, db: Session, other_user: int
) -> None:
    mine = job(db)
    job(db, user_id=other_user)
    entry(db, mine, user_id=other_user)  # an odd row: their entry on my job id
    answer = queue(client)
    assert [item["id"] for item in answer["items"]] == [mine]
    assert (answer["left"], answer["saved"], answer["open_jobs"]) == (1, 0, 1)


def test_a_queue_item_is_a_job_plus_snippet_and_match(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    job(db, description_text="Acme Analytics builds forecasting models  for\nretail " * 3)
    (item,) = queue(client)["items"]
    assert set(item) == set(JobOut.model_fields) | {"snippet", "match"}
    assert item["match"] is None
    assert (item["decision"], item["tracker_status"], item["decided_at"]) == (None, None, None)
    assert item["snippet"] == "Acme Analytics builds forecasting…"  # snippet_chars 40
    assert len(item["snippet"]) <= 40
    assert item["source_kinds"] == ["greenhouse"] and item["first_seen_at"].endswith("Z")


def test_the_snippet_follows_snippet_chars_from_the_file(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    job(db, description_text="word " * 100)
    (config_dir / "today.yaml").write_text(
        "batch_size: 3\nmax_batch: 6\nsnippet_chars: 60\n", encoding="utf-8"
    )
    (item,) = queue(client)["items"]
    assert item["snippet"] == "word " * 11 + "word…"
    assert len(item["snippet"]) == 60


@pytest.mark.parametrize(
    "text",
    [
        "batch_size: [",
        None,
        TODAY_YAML + "daily_cap: 5\n",
        "batch_size: 0\nmax_batch: 6\nsnippet_chars: 40\n",
        "batch_size: 9\nmax_batch: 6\nsnippet_chars: 40\n",
        "batch_size: 3\nmax_batch: 6\nsnippet_chars: 5\n",
    ],
    ids=["broken", "missing", "unknown-key", "zero-batch", "batch-over-max", "tiny-snippet"],
)
def test_a_bad_today_file_breaks_only_the_queue(
    client: TestClient, config_dir: Path, db: Session, text: str | None
) -> None:
    path = config_dir / "today.yaml"
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")
    kept, other = job(db, 1), job(db, 2)
    answer = client.get("/api/today/queue")
    assert answer.status_code == 500
    assert answer.json() == {"detail": BROKEN}
    assert keep(client, kept)["decision"] == "keep"
    assert skip(client, other)["decision"] == "skip"
    assert client.delete(f"/api/jobs/{other}/decision").status_code == 200
    tracker = client.get("/api/tracker")
    assert tracker.status_code == 200 and [item["id"] for item in tracker.json()["items"]] == [kept]


def test_the_real_today_file_serves_the_queue(
    client: TestClient, settings: Settings, db: Session
) -> None:
    """No config_dir fixture: the repo's own config/today.yaml (batch_size 20)."""
    made = [job(db, hour) for hour in range(21)]
    answer = queue(client)
    assert len(answer["items"]) == 20 and answer["left"] == 21
    assert answer["items"][0]["id"] == made[-1]


# ---------------------------------------------------------------- keep and skip


@pytest.mark.parametrize(
    ("decision", "status"), [("keep", "saved"), ("skip", None)], ids=["keep", "skip"]
)
def test_a_decision_answers_and_leaves_the_queue(
    client: TestClient, config_dir: Path, db: Session, decision: str, status: str | None
) -> None:
    first, second = job(db, 1), job(db, 2)
    assert queue(client)["left"] == 2
    answer = client.post(f"/api/jobs/{second}/decision", json={"decision": decision})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert set(body) == DECISION_KEYS
    assert (body["job_id"], body["decision"], body["tracker_status"]) == (
        second,
        decision,
        status,
    )
    assert body["decided_at"].endswith("Z")
    assert body["left"] == 1
    assert queue_ids(client) == [first]
    assert queue(client)["left"] == 1
    assert rows(db) == [(1, second, decision, status)]


def test_the_same_decision_twice_gives_the_same_answer(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    job_id = job(db)
    first = keep(client, job_id)
    assert keep(client, job_id) == first
    assert rows(db) == [(1, job_id, "keep", "saved")]
    skipped = skip(client, job_id)
    assert skipped["tracker_status"] is None and skipped["decided_at"].endswith("Z")
    assert skip(client, job_id) == skipped
    assert rows(db) == [(1, job_id, "skip", None)]


def test_keep_skip_and_undo_never_change_the_job_row(client: TestClient, db: Session) -> None:
    job_id = job(db)
    before = job_row(db, job_id)
    keep(client, job_id)
    skip(client, job_id)
    assert client.delete(f"/api/jobs/{job_id}/decision").status_code == 200
    db.expire_all()
    assert job_row(db, job_id) == before


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"decision": "apply"},
        {"decision": "saved"},
        {"decision": "KEEP"},
        {"decision": "keep", "note": "private words"},
    ],
    ids=["no-body", "empty", "apply", "saved", "upper", "extra-field"],
)
def test_a_bad_body_gives_422_with_field_paths_only(
    client: TestClient, db: Session, body: dict[str, Any] | None
) -> None:
    job_id = job(db)
    answer = client.post(f"/api/jobs/{job_id}/decision", json=body)
    assert answer.status_code == 422
    detail = answer.json()["detail"]
    assert detail and all(set(item) == {"loc", "msg"} for item in detail)
    for secret in ("apply", "saved", "KEEP", "private words"):
        assert secret not in answer.text  # the input is never echoed
    assert rows(db) == []


@pytest.mark.parametrize("method", ["post", "delete"])
def test_a_bad_job_id_gives_422(client: TestClient, method: str) -> None:
    answer = client.request(method.upper(), "/api/jobs/abc/decision", json={"decision": "keep"})
    assert answer.status_code == 422


@pytest.mark.parametrize("method", ["post", "delete"])
def test_an_unknown_or_another_users_job_is_404(
    client: TestClient, db: Session, other_user: int, method: str
) -> None:
    theirs = job(db, user_id=other_user)
    entry(db, theirs, user_id=other_user)
    for job_id in (12345, theirs):
        answer = client.request(
            method.upper(), f"/api/jobs/{job_id}/decision", json={"decision": "skip"}
        )
        assert answer.status_code == 404
        assert answer.json() == {"detail": "Job not found."}
    assert rows(db) == [(other_user, theirs, "keep", "saved")]


def test_a_write_without_the_app_header_is_403_and_writes_nothing(
    app: FastAPI, client: TestClient, db: Session
) -> None:
    bare = TestClient(app, base_url=APP_BASE_URL)
    fresh, kept = job(db, 1), job(db, 2)
    keep(client, kept)
    assert bare.post(f"/api/jobs/{fresh}/decision", json={"decision": "keep"}).status_code == 403
    assert bare.delete(f"/api/jobs/{kept}/decision").status_code == 403
    assert rows(db) == [(1, kept, "keep", "saved")]


def test_a_decision_on_a_closed_job_works_and_it_stays_out_of_the_queue(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    closed = job(db, status="closed", closed_at=T0)
    assert queue_ids(client) == []
    assert keep(client, closed)["left"] == 0
    assert queue_ids(client) == []
    found = db.get(Job, closed)
    assert found is not None
    found.status, found.closed_at = "open", None  # a later run reopens it
    db.commit()
    assert queue_ids(client) == []  # decided, so it does not come back
    assert queue(client)["open_jobs"] == 1


# ---------------------------------------------------------------- the lost race


def test_one_lost_insert_race_still_ends_in_one_row(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = job(db)
    real_commit = Session.commit
    calls: list[int] = []

    def flaky(self: Session) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise IntegrityError("INSERT INTO tracker_entries", {}, Exception("unique"))
        real_commit(self)

    monkeypatch.setattr(Session, "commit", flaky)
    body = keep(client, job_id)
    monkeypatch.undo()
    assert len(calls) == 2
    assert (body["decision"], body["tracker_status"]) == ("keep", "saved")
    assert rows(db) == [(1, job_id, "keep", "saved")]


def test_two_lost_races_give_409_please_try_again(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = job(db)

    def always(self: Session) -> None:
        raise IntegrityError("INSERT INTO tracker_entries", {}, Exception("unique"))

    monkeypatch.setattr(Session, "commit", always)
    answer = client.post(f"/api/jobs/{job_id}/decision", json={"decision": "keep"})
    monkeypatch.undo()
    assert answer.status_code == 409
    assert answer.json() == {"detail": "Please try again."}
    assert rows(db) == []


# ---------------------------------------------------------------- undo


def test_undo_puts_the_job_back_and_a_second_undo_is_200_with_nulls(
    client: TestClient, config_dir: Path, db: Session
) -> None:
    job_id = job(db)
    skip(client, job_id)
    assert queue_ids(client) == []
    nulls = {"job_id": job_id, "decision": None, "tracker_status": None, "decided_at": None}
    first = client.delete(f"/api/jobs/{job_id}/decision")
    assert first.status_code == 200 and first.json() == nulls | {"left": 1}
    assert queue_ids(client) == [job_id]
    assert rows(db) == []
    again = client.delete(f"/api/jobs/{job_id}/decision")
    assert again.status_code == 200 and again.json() == nulls | {"left": 1}


def test_a_kept_job_can_be_removed_and_a_skipped_one_kept(client: TestClient, db: Session) -> None:
    kept, skipped = job(db, 1), job(db, 2)
    keep(client, kept)
    skip(client, skipped)
    assert client.delete(f"/api/jobs/{kept}/decision").status_code == 200
    assert keep(client, skipped)["tracker_status"] == "saved"  # restore by keeping
    assert rows(db) == [(1, skipped, "keep", "saved")]


def test_an_entry_past_saved_is_locked(client: TestClient, config_dir: Path, db: Session) -> None:
    job_id = job(db)
    entry(db, job_id, "applied")
    answer = client.post(f"/api/jobs/{job_id}/decision", json={"decision": "skip"})
    assert answer.status_code == 409 and answer.json() == {"detail": LOCKED}
    removed = client.delete(f"/api/jobs/{job_id}/decision")
    assert removed.status_code == 409 and removed.json() == {"detail": LOCKED}
    same = keep(client, job_id)  # the same decision is a no-op
    assert (same["decision"], same["tracker_status"]) == ("keep", "applied")
    assert same["decided_at"] == "2026-12-10T04:00:00Z"
    assert rows(db) == [(1, job_id, "keep", "applied")]
    assert queue(client)["saved"] == 0


# ---------------------------------------------------------------- the tracker list


def tracker_ids(client: TestClient, **params: Any) -> list[int]:
    answer = client.get("/api/tracker", params=params)
    assert answer.status_code == 200, answer.text
    return [item["id"] for item in answer.json()["items"]]


def test_the_tracker_lists_kept_jobs_newest_decision_first(
    client: TestClient, db: Session, other_user: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, skipped, second, closed = job(db, 4), job(db, 3), job(db, 2), job(db, 1)
    theirs = job(db, user_id=other_user)
    entry(db, theirs, user_id=other_user)
    entry(db, first, user_id=other_user)  # their odd row on my job never shows it
    clock = iter(T0 + timedelta(minutes=n) for n in range(10))
    monkeypatch.setattr(today, "utcnow", lambda: next(clock))
    keep(client, first)
    skip(client, skipped)
    keep(client, closed)
    keep(client, second)
    assert tracker_ids(client) == [second, closed, first]
    assert tracker_ids(client, tracker_status="saved") == [second, closed, first]
    assert tracker_ids(client, tracker_status="applied") == []
    found = db.get(Job, closed)
    assert found is not None
    found.status, found.closed_at = "closed", T0
    db.commit()
    page = client.get("/api/tracker", params={"page": 2, "page_size": 1}).json()
    assert (page["total"], page["page"], page["page_size"]) == (3, 2, 1)
    (item,) = page["items"]
    assert item["id"] == closed and item["status"] == "closed"
    assert item["decision"] == "keep" and item["tracker_status"] == "saved"
    assert item["decided_at"] == "2026-12-10T04:02:00Z"
    assert tracker_ids(client, page=4, page_size=1) == []


def test_the_tracker_status_filter_picks_one_status(client: TestClient, db: Session) -> None:
    saved, applied = job(db, 1), job(db, 2)
    entry(db, saved)
    entry(db, applied, "applied")
    assert tracker_ids(client) == [applied, saved]  # same decided_at: job id desc
    assert tracker_ids(client, tracker_status="saved") == [saved]
    assert tracker_ids(client, tracker_status="applied") == [applied]


def test_an_empty_tracker(client: TestClient) -> None:
    answer = client.get("/api/tracker")
    assert answer.json() == {"items": [], "total": 0, "page": 1, "page_size": 25}


@pytest.mark.parametrize(
    "params",
    [{"tracker_status": "gone"}, {"page_size": 101}, {"page_size": 0}, {"page": 0}],
)
def test_bad_tracker_queries_give_422(client: TestClient, params: dict[str, Any]) -> None:
    answer = client.get("/api/tracker", params=params)
    assert answer.status_code == 422
    assert all(set(item) == {"loc", "msg"} for item in answer.json()["detail"])


# ---------------------------------------------------------------- hard rules


def test_nothing_calls_an_llm(client: TestClient, config_dir: Path, db: Session) -> None:
    kept, skipped = job(db, 1), job(db, 2)
    queue(client)
    keep(client, kept)
    skip(client, skipped)
    client.delete(f"/api/jobs/{skipped}/decision")
    client.get("/api/tracker")
    client.get("/api/jobs", params={"decision": "keep"})
    client.post("/api/jobs/manual", json=manual_text())
    assert db.scalar(select(func.count(LlmCall.id))) == 0


def test_the_new_routes_and_their_words(app: FastAPI) -> None:
    new = {
        (method, route.path)
        for route in today.router.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    assert new == {
        ("GET", "/today/queue"),
        ("POST", "/jobs/{job_id}/decision"),
        ("DELETE", "/jobs/{job_id}/decision"),
        ("GET", "/tracker"),
    }
    paths = list(app.openapi()["paths"])  # every route of the whole app, with /api
    assert "/api/today/queue" in paths and "/api/tracker" in paths
    banned = {*SEND_VERBS, "apply", "submit"}  # the mail verbs of hard rule 1, and two more
    for path in paths:
        flat = path.lower().replace("_", "")
        assert not any(word in flat for word in banned), path
