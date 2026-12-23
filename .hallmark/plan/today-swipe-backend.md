# Today swipe view: backend plan

Author: senior-engineer. Status: plan only, nothing built yet. Rewritten on 2026-12-20 after the QC review (kept below as history) and the Lead's decisions.
Scope: the backend for the Today swipe view, the Saved jobs page and the restore controls. The screen plan is `today-swipe.md`. Both plans describe one contract. Where they ever differ, section 8 of this file wins for the API and `today-swipe.md` wins for the screen.

## Build split

Each file has one owner at a time. A file passes to the next owner only when the step before it is done. The hand-offs are listed below the table.

### Agents

| Agent | Who | What it builds |
| --- | --- | --- |
| **B** (backend) | senior-engineer | the table, the rules, the API, the config file and every backend test |
| **0** (system and shell) | builder, as in `README.md` section 23 | the shared parts in `today-swipe.md` section 15.1, on top of its own list |
| **T** (Today frontend) | builder | step T1: the client contract and the decision parts. Step T2: the Today and Saved pages and the route lines |
| **J** (Jobs), **D** (Job detail) | as in `README.md` section 23 | one small placement each (`today-swipe.md` section 10.4) |
| **Lead** | Lead | `docs/ARCHITECTURE.md`, `docs/PROGRESS.md`, the task cards of J and D, the note in `README.md` |
| **Z** (merge and sweep) | as in `README.md` section 23 | checks the whole frontend last |

### Files and owners

| File | Owner | New or edit |
| --- | --- | --- |
| `backend/jobhunter/db/models/tracker.py` | B | new |
| `backend/jobhunter/db/models/__init__.py` (export `TrackerEntry`) | B | edit |
| `backend/alembic/versions/0004_tracker_entries.py` | B | new |
| `backend/jobhunter/tracker/__init__.py`, `backend/jobhunter/tracker/decisions.py` | B | new |
| `backend/jobhunter/pipeline/config.py` (`TodayConfig`, `load_today_config`) | B | edit |
| `backend/jobhunter/pipeline/run.py` (`"today"` in `ConfigName`, `load_today`) | B | edit |
| `config/today.yaml` | B | new |
| `backend/jobhunter/api/today.py`, `backend/jobhunter/api/schemas_tracker.py` | B | new |
| `backend/jobhunter/api/schemas_jobs.py` (three fields on `JobOut`) | B | edit |
| `backend/jobhunter/api/jobs.py` (`decision` filter, fields in list, detail and manual add) | B | edit |
| `backend/jobhunter/main.py` (`today.router` in `ROUTERS`) | B | edit |
| `backend/tests/core/test_db.py` (`tracker_entries` in `test_all_tables_exist`) | B | edit |
| `backend/tests/api/test_jobs_api.py` (`test_the_job_shape_and_times` and new cases) | B | edit |
| `backend/tests/core/test_migration_0004.py` | B | new |
| `backend/tests/tracker/__init__.py`, `helpers.py`, `test_decisions.py`, `test_queue.py`, `test_today_config.py`, `test_merge_guard.py` | B | new |
| `backend/tests/pipeline/test_decision_follows_job.py` | B | new (it uses the `ingest` fixture of `tests/pipeline/conftest.py`) |
| `backend/tests/api/test_today_api.py` | B | new |
| `frontend/src/api/types.ts`, `frontend/src/api/client.ts` | T (T1) | edit |
| `frontend/src/test/fixtures.ts` | T (T1) | edit |
| `frontend/src/api/client.today.test.ts` | T (T1) | new |
| `frontend/src/components/decisions.tsx`, `frontend/src/components/decisions.test.tsx` | T (T1) | new |
| `frontend/src/pages/TodayPage.tsx`, `SavedPage.tsx`, `TodayPage.css`, `swipe.ts` | T (T2) | new |
| `frontend/src/pages/TodayPage.test.tsx`, `SavedPage.test.tsx` | T (T2) | new |
| `frontend/src/App.tsx` (the index route and the `saved` route, two imports) | T (T2), after Agent 0 | edit |
| `frontend/src/App.test.tsx` | T (T2) | edit (the one edited frontend test file) |
| `frontend/src/components/ui.tsx`, `index.css`, `tokens.css`, `navItems.ts`, `Layout.tsx` | 0 | edit or new, per `README.md` |
| `frontend/src/pages/JobsPage.tsx` (the Decision select, the row tag) | J | edit |
| `frontend/src/pages/JobsPage.decision.test.tsx` | J | new |
| `frontend/src/pages/JobDetailPage.tsx` (one `DecisionControl` element) | D | edit |
| `frontend/src/pages/JobDetailPage.decision.test.tsx` | D | new |
| `docs/ARCHITECTURE.md`, `docs/PROGRESS.md`, `.hallmark/plan/README.md` note | Lead | edit |

The Job detail restore control: **T owns the control** (`DecisionControl` in `components/decisions.tsx`, with its tests). **D owns the page** and places the control with one import and one element. So no file has two owners, and D keeps the rule "no new API client call in the page": the page itself calls nothing new. The Jobs filter works the same way: T gives `DECISION_FILTER_OPTIONS` and `DecisionTag`; J draws the select and the tag in its own page.

Hand-offs, one owner at a time:

- `frontend/src/App.tsx`: Agent 0 (wave 1, the not-found markup), then T (step T2, two route lines and two imports), then Z (the last step, as `README.md` section 23 says for every non-test file).
- Every frontend file T, J or D owns passes to Z at the end, as `README.md` section 23 already says.

New frontend test ids (the only three): `today-live` and `today-skeleton`, set by `TodayPage` (T); `undo-strip`, set by `UndoStrip` in `ui.tsx` (Agent 0). Everything else is found by role and name (`today-swipe.md` section 14.3).

### How this fits the redesign build order (`README.md` section 23)

1. **Before anything:** the backend QC that is running now finishes, and the owner commits Phase 1 (migration `0003` is not committed yet, and `0004` builds on it).
2. **Agent B** builds the backend. It does not wait for any frontend step, and no frontend step waits for it: the frontend tests mock the whole client. It must be done before Agent Z runs the app for the sweep, because the Today page needs the routes then.
3. **Agent 0** (wave 1) builds the system and the shell, plus the Today parts in `today-swipe.md` section 15.1.
4. **Agent T, step T1**, alone and short, right after Agent 0: `types.ts`, `client.ts`, `fixtures.ts`, `components/decisions.tsx` and their new tests. J and D need these before they start.
5. **Wave 2**: J, D, C, R, M, S as in `README.md`, and **T step T2** beside them. T2 owns only its own files, so it does not clash with the six.
6. **Agent Z** last, as in `README.md`. It also runs the Today and Saved pages against the real backend.

Exceptions to `README.md` section 0, settled by the Lead for this feature:

- Rule 3 (no test edits, no route changes): T edits `frontend/src/App.test.tsx`. It is the only edited existing frontend test file. The index route changes from the placeholder to `TodayPage`, and the route `saved` is added. On the backend, B edits `tests/core/test_db.py` and `tests/api/test_jobs_api.py`. Every other test is a new file.
- Rule 4 (no new client call): T1 adds four client calls. Every test that renders a page which calls them mocks them (`App.test.tsx` in `beforeEach`).
- `README.md` section 12: the Today rail row is no longer a page "not built yet", so it is not muted. Section 20.1: Jobs gets a sixth select. Section 20.2: Job detail gets a "Your choice" group in its rail. Section 26: Today is one card, not the Jobs ledger.

## 1. What the owner gets

- The Today page shows one open job at a time.
- The owner picks **Keep** or **Skip**.
- Keep saves the job to the tracker with the status `saved`. It does not apply, submit or send anything. Later phases add an apply pack and a Gmail draft, and the owner sends it by hand.
- Skip hides the job from the queue. The job row is never deleted.
- Undo takes back the last choice, and the job comes back to the queue.
- A closed job leaves the queue by itself.
- The Saved jobs page (`/saved`) lists the kept jobs. Remove takes a job off it, and it goes back to Today.
- Restore after the undo strip has moved on: the Jobs list has a Decision filter (Saved, Skipped, Not decided) and a small tag on decided rows. Skipped jobs stay in the Jobs list by default. The Job detail page shows the decision and one button: "Move back to Today" for a skipped job, "Keep" for an undecided one.

Word rules for every agent:

- The keep action is never called "Apply". The API codes are `keep` and `skip`. The tracker status is `saved`.
- No word "send" in any new product code: not in names, strings, routes or comments. `tests/hard_rules/test_no_send.py` scans `backend/jobhunter`, `backend/alembic`, `frontend/src` and `config/`.

## 2. What I found in the code (it shapes the design)

- **Dedupe never merges two stored job rows.** `pipeline/dedupe.py` only finds which stored job a new posting matches. `pipeline/store.py` then adds a `job_sources` row to that job (`_add_source`) or makes a new job (`_new_job`). No code deletes a job row or moves a source to another job. `grep` finds no `delete(` anywhere in `backend/jobhunter`.
- So a job id never disappears. A merge is the same row with one more source. A closed job is the same row with `status = closed`. A reopened job is the same row again (`_mark_open`, also when a merge hits a closed job). A second paste of the same manual job hits the same row.
- Result: a decision stored against `job_id` follows the job by itself.
- Two cases still give a new row: a missed merge and a re-post found after `posted_window_days`. Each comes into the queue as undecided. That is right: it is a new listing.
- `location_tier` is 1, 2, 3 or null. SQLite sorts nulls first in ascending order; PostgreSQL sorts them last. So the queue uses `coalesce(location_tier, 4)`.
- SQLite foreign keys are on (`db/session.py`), so the new foreign key is enforced in tests.
- `AppHeaderGuard` is middleware. Every new POST and DELETE needs `X-JobHunter: 1` with no extra code.
- `tests/api/test_jobs_api.py::test_the_job_shape_and_times` checks the exact keys of `JobOut` (`set(item) == {...}`). `tests/core/test_db.py::test_all_tables_exist` checks the exact set of tables. Both change in this build (Agent B).
- `with_config` in `api/meta.py` catches `RunConfigError` only. `RunConfigError` takes a `ConfigName`, a `Literal` in `pipeline/run.py`. So the new file needs `"today"` added to that `Literal`.
- `write_config_dir` in `tests/pipeline/test_run.py` copies only `sources`, `roles`, `locations` and `llm`. The Today API tests write their own `today.yaml` into the temp config folder.
- Frontend: the tests auto-mock `api/client`, so `ApiError` is a mock class there and `instanceof ApiError` is false. `fixtures.ts::apiError` makes a plain `Error` with a `status`. Every status check on the frontend reads `(e as { status?: unknown }).status`, never `instanceof`.

## 3. The table: `tracker_entries`

One row per job that the owner has decided on. Phase 4's tracker uses the same table and only adds status changes.

| Column | Type | Null | Meaning |
| --- | --- | --- | --- |
| `id` | Integer, primary key | no | |
| `user_id` | Integer, FK `users.id`, indexed | no | from `UserOwnedMixin` |
| `created_at`, `updated_at` | UTCDateTime | no | from `TimestampMixin` |
| `job_id` | Integer, FK `jobs.id` | no | the job |
| `decision` | String(40) | no | `keep` or `skip` |
| `tracker_status` | String(40) | yes | `saved` after keep (later statuses in Phase 4). Null after skip |
| `decided_at` | UTCDateTime | no | when the current decision was made. The Saved date |
| `tracker_status_changed_at` | UTCDateTime | yes | when `tracker_status` last changed. Null after skip |

The column is `tracker_status`, the same name as the API field, so nobody mixes it up with `jobs.status` (open or closed).

Constraints and indexes:

- `pk_tracker_entries` on `id`.
- `fk_tracker_entries_user_id_users` and `fk_tracker_entries_job_id_jobs`. No `ON DELETE CASCADE`. If some future code tries to delete a job that has a decision, the foreign key refuses it.
- `uq_tracker_entries_user_id_job_id`: unique on (`user_id`, `job_id`). Named by hand in the model. It also serves the queue lookup, so no extra index on `job_id`.
- `ix_tracker_entries_user_id`, from the mixin. `test_user_id_everywhere.py` and `test_db.py::test_every_table_has_standard_columns` need it.
- Portable types only (ADR-003): Integer, String, UTCDateTime. No JSON, no enum, no CHECK. Allowed values are checked in code and by Pydantic.

Tracker status codes (GAP_ANALYSIS question 9, stored lower case): `saved`, `tailored`, `drafted`, `applied`, `follow_up_due`, `replied`, `interview`, `offer`, `rejected`, `closed`. Phase 2 writes only `saved`. The full list is a `Literal` in code, so a later answer to question 9 needs no migration.

The fields stay true to each other:

- `decision = keep` means `tracker_status` is not null.
- `decision = skip` means `tracker_status` and `tracker_status_changed_at` are null.

The tracker status `closed` (the owner closed the entry) is not the job status `closed` (the posting is gone). A job that closes never changes its entry.

### Status history

No history table now (Lead decision). Phase 4 adds `tracker_events` (`user_id`, `job_id`, `from_status`, `to_status`, `happened_at`) in its own migration and backfills one event per row from `decided_at` and `tracker_status_changed_at`. Nothing is lost: before Phase 4 the only status is `saved`. The events key on `job_id`, so history survives an undo.

## 4. Model and migration

### Model: `backend/jobhunter/db/models/tracker.py`

```python
UNIQUE_JOB = "uq_tracker_entries_user_id_job_id"

class TrackerEntry(UserOwnedMixin, TimestampMixin, Base):
    """The owner's decision on one job (keep or skip) and its tracker status."""
    __tablename__ = "tracker_entries"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name=UNIQUE_JOB),)

    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("jobs.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(CODE_LENGTH), nullable=False)
    tracker_status: Mapped[str | None] = mapped_column(String(CODE_LENGTH), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    tracker_status_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
```

No relationship to `Job`: the queries join by hand, and a relationship invites lazy loads. Export `TrackerEntry` from `db/models/__init__.py` and its `__all__`.

### Migration: `backend/alembic/versions/0004_tracker_entries.py`

- `revision = "0004"`, `down_revision = "0003"`.
- Same helper style as 0003: `_standard_columns()`, `_owner_constraints("tracker_entries")`, `_time(...)` with `sa.DateTime(timezone=True)`.
- `upgrade()`: `op.create_table("tracker_entries", ...)` with the columns above, `sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_tracker_entries_job_id_jobs")`, `sa.UniqueConstraint("user_id", "job_id", name="uq_tracker_entries_user_id_job_id")`; then `op.create_index("ix_tracker_entries_user_id", "tracker_entries", ["user_id"])`.
- `downgrade()`: `op.drop_table("tracker_entries")`. The jobs tables are untouched.
- The schema matches the model exactly: `compare_metadata(...) == []` on SQLite and PostgreSQL.

## 5. Config: `config/today.yaml`

Limits live in config (CLAUDE.md), not in code.

```yaml
# Today queue. Read on every queue request.
batch_size: 20     # jobs in one queue answer when the page gives no limit
max_batch: 50      # the largest limit the page may ask for; a larger one is cut down to this
snippet_chars: 280 # the longest job snippet on a card, the ellipsis included
```

Loader, in the style of `load_sources`:

- `backend/jobhunter/pipeline/config.py`: `class TodayConfig(_Strict)` with `batch_size: int = Field(ge=1, le=200)`, `max_batch: int = Field(ge=1, le=200)`, `snippet_chars: int = Field(ge=40, le=2000)`, and a model validator: `batch_size <= max_batch`. `_Strict` refuses unknown keys. `def load_today_config() -> TodayConfig: return _load("today", TodayConfig)`.
- `backend/jobhunter/pipeline/run.py`: `ConfigName` gains `"today"`. `def load_today() -> TodayConfig: return _checked("today", load_today_config)`.
- `api/today.py` calls `with_config(load_today)`. A missing or broken file gives 500 with `{"detail": "config/today.yaml is missing or invalid."}`, like the other files.
- Only the queue route reads it. The decision, undo and tracker routes work with a broken `today.yaml`.

## 6. Service: `backend/jobhunter/tracker/decisions.py`

All rules live here, so the API stays thin and Phase 2 and 4 change one place. `backend/jobhunter/tracker/__init__.py` holds a docstring only.

```python
Decision = Literal["keep", "skip"]
DecisionFilter = Literal["keep", "skip", "none"]
TrackerStatus = Literal["saved", "tailored", "drafted", "applied", "follow_up_due",
                        "replied", "interview", "offer", "rejected", "closed"]
SAVED: Final = "saved"
CHANGEABLE: Final = frozenset({None, SAVED})  # statuses a flip or an undo may leave

class JobNotFound(Exception): ...     # no job with this id for this user
class DecisionLocked(Exception): ...  # the entry is past Saved

def decide(db, user_id, job_id, decision: Decision, now) -> TrackerEntry
def undo(db, user_id, job_id) -> None
def queue_conditions(user_id) -> list[ColumnElement[bool]]
def queue_order() -> list[ColumnElement[Any]]
def queue_left(db, user_id) -> int
def saved_count(db, user_id) -> int
def open_count(db, user_id) -> int
def entries_for(db, user_id, job_ids) -> dict[int, TrackerEntry]
def decision_filter(user_id, which: DecisionFilter) -> ColumnElement[bool]
```

### `decide`

1. Load the job with `Job.id == job_id and Job.user_id == user_id`. None: `JobNotFound`. A closed job is allowed (a run may close it between the queue read and the click).
2. Load the entry with `user_id` and `job_id`.
3. No entry: insert one. Keep sets `tracker_status = saved` and `tracker_status_changed_at = now`. Skip leaves both null. `decided_at = now`.
4. Same decision as stored: change nothing, not even the times. A double click or a retry gives the same state.
5. Other decision, and `tracker_status` is in `CHANGEABLE`: flip it. Keep to skip clears both status fields. Skip to keep sets `saved` and `now`. `decided_at = now`.
6. Other decision, and `tracker_status` is past Saved: `DecisionLocked`. Not reachable in Phase 2, but built and tested now, so Phase 4 cannot lose a real application to a stray click.
7. Never touch the `jobs` row.

Race: two quick clicks can both find no entry and both insert. The unique key stops the second. Catch `IntegrityError`, roll back, run steps 2 to 6 once more (the pattern of `_store` in `api/jobs.py`). A second failure gives 409 "Please try again."

### `undo`

- Job not found: `JobNotFound`.
- No entry: do nothing (idempotent).
- Entry status in `CHANGEABLE`: `db.delete(entry)`. This is the one delete call in `backend/jobhunter`, and the guard test allows exactly this one (section 10). The job is undecided again and comes back to the queue if it is open.
- Entry past Saved: `DecisionLocked`.

### Queue

`queue_conditions(user_id)`:

- `Job.user_id == user_id`
- `Job.status == "open"`
- `NOT EXISTS (tracker_entries where user_id == :user_id and job_id == Job.id)`. Both parts, always.

`queue_order()`, in this order:

1. `coalesce(Job.location_tier, 4)` ascending: tier 1, 2, 3, then unknown.
2. `Job.first_seen_at` descending: newest first inside a tier. Never null.
3. `Job.id` descending: a stable tie-break.

`queue_left` counts rows that pass `queue_conditions`. `saved_count` counts the user's entries with `tracker_status == "saved"` (the same rows the Saved page lists). `open_count` counts the user's open jobs, decided or not.

### Where Phase 2 slots in

- Score: Phase 2 outer-joins `job_scores` and puts `coalesce(score, -1)` descending first in `queue_order()`. No other code changes.
- Hard filters: Phase 2 adds conditions to `queue_conditions()`.
- "Why it matched": `QueueItemOut.match` exists now and is always null (section 8). Phase 2 fills it.

## 7. Rule for any future merge of two stored jobs

Not built now. When job B is merged into job A (A survives):

- Only B has an entry: set its `job_id` to A.
- Both have one: keep the entry that is further on (`keep` beats `skip`; a later status beats an earlier one; a tie keeps A's). Delete the other.
- Do it in the same transaction as the merge, before B is retired.
- Test it with: A undecided and B kept; A skipped and B kept; both kept with B at `applied`.
- The guard test in section 10 fails the day such code appears, and its message points here. The author then adds the step and one allowlist entry in review.

## 8. API

New router `backend/jobhunter/api/today.py` (`router = APIRouter()`), added to `ROUTERS` in `main.py`. Every query filters by `user_id` from `get_current_user_id()`.

### Shapes (`backend/jobhunter/api/schemas_tracker.py`)

```
DecisionIn    = { decision: "keep" | "skip" }                       extra fields refused (422)
DecisionOut   = { job_id: int,
                  decision: "keep" | "skip" | null,
                  tracker_status: TrackerStatus | null,
                  decided_at: datetime | null,                      sent as "...Z"
                  left: int }                                       jobs still in the queue
MatchOut      = { score: int, reasons: [str] }                     Phase 2
QueueItemOut  = JobOut + { snippet: str, match: MatchOut | null }   match is always null now
TodayQueueOut = { items: [QueueItemOut], left: int, saved: int, open_jobs: int }
```

- `left`: jobs in the queue now (all of them, not only this batch).
- `saved`: entries with `tracker_status = saved`.
- `open_jobs`: all open jobs of the user. The screen uses `left` and `open_jobs` to pick its empty words.
- `snippet`: built by `make_snippet(job.description_text, cfg.snippet_chars)` in `api/today.py`:

```python
def make_snippet(text: str, limit: int) -> str:
    """White space collapsed; cut at a word edge; "…" only when cut; never longer than limit."""
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 1]                 # one place kept for the ellipsis
    if flat[limit - 1] != " ":              # the cut falls inside a word
        edge = cut.rfind(" ")
        if edge > 0:
            cut = cut[:edge]                # one long word with no space: hard cut
    return cut.rstrip() + "…"
```

  Plain text. The UI shows it as text, never as HTML.

`JobOut` (in `schemas_jobs.py`) gains three fields. `JobDetailOut` and `ManualJobOut` get them by inheritance.

```
decision: "keep" | "skip" | null       (default None)
tracker_status: TrackerStatus | null   (default None)
decided_at: datetime | null            (default None)
```

`job_out(job, entry=None)`, `job_detail(job, entry=None)` and `_job_fields(job, entry)` in `api/jobs.py` fill them. The list loads the entries for the page's job ids with one query (`entries_for`), never one query per job. `get_job` and `add_manual` load the one entry.

### Routes

| Method | Path | Does | Answer | Errors |
| --- | --- | --- | --- | --- |
| GET | `/api/today/queue` | Query `limit` (int, at least 1, optional). No limit: `batch_size`. A limit over `max_batch` is cut down to `max_batch`. The next undecided open jobs in queue order | 200 `TodayQueueOut` | 422 for `limit` 0, -1 or "x"; 500 for a broken `today.yaml` |
| POST | `/api/jobs/{job_id}/decision` | `DecisionIn`. Runs `decide`. The same call twice gives the same answer | 200 `DecisionOut` | 404 "Job not found." (also another user's job); 422 bad body or bad id; 409 "This job is already further on in your tracker."; 409 "Please try again." after a lost race; 403 without `X-JobHunter: 1` |
| DELETE | `/api/jobs/{job_id}/decision` | Undo and restore. Runs `undo`. No decision stored: also 200 | 200 `DecisionOut` with `decision`, `tracker_status`, `decided_at` null | 404, 409 (past Saved), 403 without the header |
| GET | `/api/tracker` | Query `tracker_status` (any `TrackerStatus`, optional), `page` (1 to 100000, default 1), `page_size` (1 to 100, default 25; the same bounds as `/api/jobs`). Kept jobs (`decision = keep`), newest decision first (`decided_at` desc, then `Job.id` desc). Open and closed jobs both show; `status` on each item says which | 200 `JobPage` | 422 for a bad `tracker_status` or paging value |

- The Saved page calls `GET /api/tracker?tracker_status=saved`. The Saved date is `decided_at`.
- Undo uses the job id, not "the last decision". The same DELETE serves Undo on Today, Remove on Saved and "Move back to Today" on Job detail.
- The route is `/api/tracker`, not `/api/saved`, so Phase 4 does not rename it.

### Change to an existing route

`GET /api/jobs` gains `decision: "keep" | "skip" | "none"` (optional). UI labels: Saved, Skipped, Not decided. No value means all jobs, as today, so skipped jobs stay visible by default. Built with `decision_filter()`: an `EXISTS` (keep, skip) or `NOT EXISTS` (none) with `user_id`. A bad value gives 422.

`GET /api/jobs/{id}` and `POST /api/jobs/manual` now carry the three fields.

### Frontend client (owned by Agent T; listed here so both plans name the same calls)

| Call | Request | Answer |
| --- | --- | --- |
| `getTodayQueue(limit?: number)` | `GET /api/today/queue` (`?limit=` only when given) | `TodayQueueOut` |
| `decideJob(id: number, decision: Decision)` | `POST /api/jobs/{id}/decision`, body `{ decision }` | `DecisionOut` |
| `undoDecision(id: number)` | `DELETE /api/jobs/{id}/decision` | `DecisionOut` |
| `listTracker(query: TrackerQuery = {})` | `GET /api/tracker` with `tracker_status`, `page`, `page_size` | `JobPage` |

`listJobs` keeps its name; `JobQuery` gains `decision?: DecisionFilter`.

## 9. Rules, each with a test

- Skip never deletes or changes a job row. Undo deletes only the entry row.
- A skipped job can be restored: DELETE the decision (back to the queue) or POST keep.
- A closed job is never in the queue. A decided job keeps its decision when it closes and when it reopens. A reopened decided job does not come back to the queue.
- A decision follows its job through dedupe (same row, section 2).
- Nothing is sent. The new routes only read and write the database. No LLM call, no network call. The autouse network guard in `tests/conftest.py` fails any outside connection.
- Every read and write filters by `user_id`. Another user's job gives 404, and their entries never hide or show the owner's jobs.
- Limits come from `config/today.yaml`.

## 10. Tests to write (Agent B)

This is the one list of backend tests. The screen plan points here. Test files use made-up companies and people only (hard rule 6).

### `tests/core/test_db.py` (edit)

- `test_all_tables_exist`: add `"tracker_entries"` to the exact set.

### `tests/core/test_migration_0004.py` (new; the pattern of `test_migration_0003.py`)

The `url` fixture runs SQLite always and PostgreSQL when `JH_TEST_POSTGRES_URL` is set.

- Upgrade creates `tracker_entries` with `ix_tracker_entries_user_id`, the unique constraint and both foreign keys.
- `compare_metadata(...) == []` at head.
- A second row for the same user and job is refused (`IntegrityError`).
- A row with a job id that does not exist is refused.
- Deleting a job that has an entry is refused (no cascade).
- The model writes and reads a row; times come back aware UTC.
- `queue_conditions` + `queue_order` give tier 1, 2, 3, null on this database. This catches the null-order difference on PostgreSQL.
- Downgrade to 0003 drops the table and keeps the jobs rows; upgrade again works and the schema matches.

### `tests/tracker/test_decisions.py` (new; service level, fixed times; `helpers.py` holds `add_job`)

- Keep on a new job: `keep`, `saved`, both times equal `now`.
- Skip on a new job: `tracker_status` and `tracker_status_changed_at` null.
- The same decision twice: one row, times unchanged.
- Keep then skip, and skip then keep: the flip and its times.
- A row at `applied` (inserted directly): skip raises `DecisionLocked`; keep is a no-op; undo raises `DecisionLocked`.
- Undo removes the row; undo with no row does nothing.
- Unknown job id and another user's job: `JobNotFound`.
- The job row is unchanged after keep, skip and undo (all columns, `updated_at` too).
- A lost insert race (an `IntegrityError` forced once by a test double) ends in one row with the right decision.

### `tests/tracker/test_queue.py` (new)

- Order: tier 1 newest, tier 1 older, tier 2, tier 3, null tier; a tie on `first_seen_at` broken by `id` desc.
- Closed jobs, decided jobs and another user's jobs are not in the queue.
- Another user's entry for a job id does not hide the owner's job (insert the odd row directly).
- `queue_left`, `saved_count` and `open_count` match the rows.
- `decision_filter` for `keep`, `skip`, `none`, and it ignores another user's entries.

### `tests/tracker/test_today_config.py` (new)

- The real `config/today.yaml` loads: `batch_size <= max_batch`, `snippet_chars >= 40`.
- A broken file (`batch_size: [`), a missing file, an unknown key, `batch_size: 0`, `batch_size` over `max_batch` and `snippet_chars: 5` each raise `RunConfigError` with `name == "today"`, and `public_message == "config/today.yaml is missing or invalid."`.
- `make_snippet`: short text unchanged with no "…"; text of exactly `limit` characters unchanged; long text ends with "…", is at most `limit` long, and the part before "…" ends at a word edge of the collapsed text; one long word with no space is cut hard; white space (tabs, new lines, runs of spaces) is collapsed; `<b>x</b>` stays as the same characters; empty text gives "".

### `tests/tracker/test_merge_guard.py` (new; an AST scan, like `test_no_send.py`)

The scanner reads every `.py` file under `backend/jobhunter` with `ast` and reports `file:line: what`. It flags:

1. Every delete: a call to a name `delete(...)` (the SQLAlchemy construct), every `.delete(...)` method call, and every string that matches `\bdelete\s+from\b` (any case).
2. Every write to a job link: an assignment (`=`, `+=`, annotated) to an attribute named `job_id` or `job`; a `JobSource(...)` call with a `job=` or `job_id=` keyword; an `update(JobSource)` call; a `.values(...)` call with a `job_id=` or `job=` keyword. The one place that may do this is the `job=` keyword of the `JobSource(...)` call inside `pipeline/store.py::_add_source`.

The allowlist has exactly one entry: `jobhunter/tracker/decisions.py`, function `undo`, a `.delete(...)` call (it deletes a `TrackerEntry`). Each entry names the file, the function, the kind and the reason.

Tests:

- The real tree gives no finding. The failure message says: "A job row may be deleted or a source moved. Follow section 7 of .hallmark/plan/today-swipe-backend.md and add one allowlist entry in review."
- Self-test with planted samples (source text given to the scanner with a made-up path): `session.delete(job)` in `pipeline/x.py` is flagged; `delete(Job)` is flagged; `source.job_id = 3` is flagged; `JobSource(job=other)` in a function that is not `_add_source` is flagged; `"DELETE FROM jobs"` is flagged; `db.delete(entry)` in `tracker/decisions.py` inside `undo` is not flagged; the same call in `decisions.py` inside `decide` is flagged.
- The allowlist entry is used (a stale entry fails the test).

### `tests/pipeline/test_decision_follows_job.py` (new; the real `store.upsert_job`, the `ingest` fixture)

- Keep a job, then store the same opening from a second source (dedupe merges it): same job id, the entry is still there, the job is not in the queue.
- Skip a job, close it with two complete reads without it, reopen it with a third read: still skipped and not in the queue.
- Keep a manual job, paste the same text again: same job, still kept.

### `tests/api/test_today_api.py` (new; its `config_dir` fixture copies the repo files and writes `today.yaml`)

- Queue: empty (`left 0`, `saved 0`, `open_jobs 0`); order; `limit` caps the items, not `left`; no limit uses `batch_size` from the file (the test writes `batch_size: 3`); a limit of 999 gives at most `max_batch` items; 422 for `limit` 0 and "x".
- Counts: `left`, `saved` and `open_jobs` are true after keeps, skips and a closed job.
- Items: the `QueueItemOut` keys are the `JobOut` keys plus `snippet` and `match`; `match` is null; the three decision fields are null; `snippet` follows `snippet_chars` from the file (the test writes 40).
- A broken `today.yaml`: the queue gives 500 with the file name only; POST and DELETE decision and GET tracker still give 200.
- POST keep and skip: 200, the `DecisionOut` keys, times end with `Z`; the job leaves the queue; `left` goes down by one.
- POST the same decision twice: the same answer.
- POST with no body, `{"decision": "apply"}`, `{"decision": "saved"}`, an extra field: 422 with field paths only. `/api/jobs/abc/decision`: 422.
- POST and DELETE for an unknown id and for another user's job: 404.
- POST and DELETE without `X-JobHunter: 1`: 403, nothing written.
- DELETE: the job is back in the queue; DELETE again is 200 with nulls.
- 409 for skip and for DELETE on a row at `applied`.
- A decision on a closed job works, and the job is still not in the queue.
- Tracker: kept jobs only (skipped jobs never), newest decision first, paging, the `tracker_status=saved` filter, 422 for `tracker_status=gone` and `page_size=101`. A closed kept job is listed with `status: "closed"` and its `decided_at`.
- No row in `llm_calls` after any of these calls.
- No new route path has "send", "apply" or "submit" in it (read from `app.routes`).

### `tests/api/test_jobs_api.py` (edit)

- `test_the_job_shape_and_times`: add `decision`, `tracker_status`, `decided_at` to the expected keys; all null for a new job.
- New: the `decision` filter (`keep`, `skip`, `none`, no value lists all, 422 for `decision=maybe`); `GET /api/jobs/{id}` shows the decision after a keep; the manual add answer carries the three fields.

### Hard-rule tests that must keep passing (no edit)

- `hard_rules/test_no_send.py`: no "send" in the new code, strings, routes or `config/today.yaml`.
- `hard_rules/test_user_id_everywhere.py`: `tracker_entries` has an indexed, not-null `user_id` FK. No edit is needed.
- `hard_rules/test_privacy.py`, `test_personal_data_not_in_repo.py`, `test_rules_registry.py`, `api/test_request_safety.py`, `core/test_migration*.py` (they upgrade to head, so they run 0004 too), and the whole suite.

## 11. Known limits

- A re-post found after the dedupe window is a new row, so it is undecided and shows again. Phase 2 could hint "you skipped a similar job before".
- A missed merge shows the same opening twice. Dedupe quality is the real fix.
- Undo of a Remove on the Saved page keeps the job again with a new `decided_at`, so its Saved date becomes today.
- The queue is small (hundreds of jobs) and uses the existing `jobs` indexes. No new index on `jobs`.
- `left` in each `DecisionOut` is the server's count at that moment. The page keeps its own count and takes the server's number on each queue read.
- Owner questions still open: GAP_ANALYSIS question 9 (the tracker list). A different answer changes only the `Literal` list.

## Review

Reviewer: qc-reviewer. Plan review only. I read both plans, the code and the docs. I ran no tests, servers, npm, git or network calls.

**Verdict: not ready to build yet.** The two plans describe two different backends. Each plan is sound on its own. Fix the items marked "Blocking" in one pass over both plans, then build.

### What I checked and found true

- Dedupe never deletes a job row and never moves a source to another job. `grep` finds no `delete(` in `backend/jobhunter`. `store.py` only adds sources (`_add_source`) or makes new jobs (`_new_job`). So a decision keyed on `job_id` survives a merge, a close and a reopen.
- A merge into a closed job reopens it (`_mark_open`). The plan's rule "a decided job that reopens stays out of the queue" covers this.
- `AppHeaderGuard` is middleware, so new POST, PUT and DELETE routes need `X-JobHunter: 1` with no extra code. CORS has `allow_methods=["*"]`.
- The null-order note is right: `coalesce(location_tier, 4)` is needed.
- Hard rules hold in both plans. Nothing is sent. No control says "Apply". The card never shows `apply_url`. Every table has `user_id`. Only portable types are used. No new dependency is added.
- `tracker_entries` with a separate `decision` and `status` lets Phase 4 extend the table without a rewrite. The screen plan's `job_decisions` would need a data move into `applications` in Phase 4. Use `tracker_entries`.
- The App.test.tsx edits in the screen plan (13.1) are right. The `/` placeholder row must go, and `getToday` must be mocked in `beforeEach`.

### Problems and fixes

1. **Blocking. The screen and the API do not agree.** Different table (`job_decisions` / `tracker_entries`), codes (`saved`/`skipped` / `keep`/`skip`), routes (`GET /api/today` / `/api/today/queue`, `PUT` / `POST`, `/api/saved` / `/api/tracker`), DELETE reply (204 / 200 with a body), fields (`excerpt` / `snippet`, `remaining` / `left`) and Saved shape (`SavedItem.saved_at` / `JobPage` with `decided_at`).
   Fix: use one contract, this one, in both plans:
   - Table `tracker_entries`, migration `0004_tracker_entries` (this plan, section 3).
   - `GET /api/today/queue?limit=` gives `{ items: QueueItemOut[], left, saved, open_jobs }`. `QueueItemOut = JobOut + { snippet }`.
   - `POST /api/jobs/{id}/decision` takes `{ decision: "keep" | "skip" }` and gives 200 `DecisionOut`.
   - `DELETE /api/jobs/{id}/decision` gives 200 `DecisionOut` with nulls.
   - `GET /api/tracker` gives a `JobPage`. The Saved date is `decided_at`.
   - Client: `getTodayQueue(limit?)`, `decideJob(id, "keep" | "skip")`, `undoDecision(id): Promise<DecisionOut>`, `listTracker(query)`. Drop the `SavedItem` and `SavedPage` types. Drop the client test "resolves on 204 without reading a body".
   - The designer updates today-swipe.md sections 3, 6.5, 7.2, 9.3, 13.2 to 13.6 to match. The UI words stay the same: Keep, Skip, Saved jobs.
2. **Blocking. The empty states need two numbers the API does not give.** The screen picks "No open jobs yet." or "All caught up." from `open_jobs`, and the header shows the saved count. `TodayQueueOut` has only `left`.
   Fix: add `saved: int` (kept entries) and `open_jobs: int` (all open jobs of the user) to `TodayQueueOut`. Add tests for both counts in `test_today_api.py`.
3. **Blocking. Limits are written in code.** 280 characters, default `limit` 10 and maximum 50 are in code. CLAUDE.md says limits live in `config/*.yaml`.
   Fix: add `config/today.yaml` (`batch_size: 20`, `max_batch: 50`, `snippet_chars: 280`). Add a Pydantic loader in the style of `load_sources`, called through `with_config`, so a broken file gives the same 500 as the other config files. Add a test for a broken file. Agree one cut rule: at a word edge, at or under `snippet_chars`, with "…" only when cut (the screen plan's rule).
4. **Blocking. An existing test will fail.** `tests/core/test_db.py::test_all_tables_exist` checks for an exact set (`==`) of tables. A new table breaks it. Neither plan's edit list has this file.
   Fix: Agent C adds `"tracker_entries"` to that set. List it under "edit" in section 10.
5. **Blocking. The frontend JobOut type.** This plan adds `decision`, `tracker_status` and `decided_at` to `JobOut`. The screen plan says "`JobOut` itself does not change" and "`makeJob` stays".
   Fix: add the three fields to `JobOut` in `types.ts` as required `... | null` fields, and add them as `null` to `makeJob` in `fixtures.ts`. The existing tests spread `makeJob()`, so they keep passing.
6. **Should fix. Undo can be lost in a race.** The screen saves at once (optimistic) and Undo sends DELETE at once. If DELETE reaches the server before the POST, DELETE does nothing and the POST then stores the decision. The card is back on screen, but the server still holds the decision.
   Fix: the page keeps the in-flight `decideJob` promise for each job id. Undo waits for it to settle (success or failure) before it calls `undoDecision`. Add a TodayPage test with a deferred `decideJob` promise that checks the call order.
7. **Should fix. The save-failed text is wrong for most errors.** "The backend did not answer." is true only for status 0. A 404, 409 or 422 has its own server message.
   Fix: use that text only for `ApiError.status === 0`. Otherwise show `errorText(e)`. Add one test with a 409 and the server text.
8. **Should fix. The guard test in `test_merge_follow.py` is not exact.** A text scan for `session.delete(` will also hit `undo()`, which must delete a `TrackerEntry`.
   Fix: write it as an AST scan of `backend/jobhunter`. Flag every `delete(...)` construct and every `.delete(...)` call. Allow only one entry: `tracker/decisions.py` deleting `TrackerEntry`. Also flag any write to `.job_id` or `.job` on a `JobSource`, except the `job=` argument in `store._add_source`. Add a self-test that the scanner flags a planted bad sample, as `test_no_send.py` does.
9. **Should fix. No way back for a skipped job in this build.** This plan says the owner restores a skipped job from the Jobs page. The screen plan moves the Jobs filter and the job-page buttons to "Later". Once the undo strip has moved on, the UI cannot bring a skipped job back.
   Fix (smallest): on the job page, show the decision and one button. If the job is skipped, show "Move back to Today" (DELETE). If it is undecided, show "Keep" (POST keep). A Saved or Skipped badge on Jobs rows is optional. If the Lead cuts this, tell the owner.
10. **Should fix. The build order is not stated.** `PageHeader`, `TierTag`, `UndoStrip`, the date-only helper, the `kbd` style and the Cobalt tokens do not exist yet. `ui.tsx` has only `ErrorBox`, `Loading`, `Empty`, `Badge` and `ExternalLink`. The shell and jobs redesign plans are not built.
    Fix: say in today-swipe.md that the shell step builds those parts first. Or say that Today uses the parts that exist now and moves to the new ones later.
11. **Nit. Phase 2 slot names.** The screen plan puts `score` and `reasons` straight on `QueueItem`. This plan uses `match: { score, reasons } | null`.
    Fix: use `match` in both plans. In TypeScript, write it as `match?: { score: number; reasons: string[] } | null`.
12. **Nit. Where the order lives.** The screen plan puts `queue_order()` in `api/today.py`, and this plan puts it in `tracker/decisions.py`. Use `tracker/decisions.py`.
13. **Nit. The query name on `/api/tracker`.** `status` there means the tracker status, but `JobOut.status` means open or closed. Name the query `tracker_status`.
14. **Nit. Duplicate backend tests.** Section 13.6 of the screen plan lists backend tests for the old contract. Delete it and point to section 9 of this plan.
15. **Owner questions (not blocking).** GAP_ANALYSIS question 9 (the tracker list) and the choice between "Keep" and "Save" are still open. Only `saved` is written now, so a different answer later changes only the `Literal` list in code, with no migration.

### Done when

- Both plans name the same table, routes, codes, fields and replies (items 1 and 2).
- `config/today.yaml` holds the limits (item 3).
- `test_db.py` and `fixtures.ts` are in the edit lists (items 4 and 5).
- Items 6 to 10 are fixed in the plans, or the Lead records why one is cut.

## Fixes applied (2026-12-20)

By senior-engineer, from the review above and the Lead's decisions. Both plans were rewritten in one pass. "Backend" means this file, "screen" means `today-swipe.md`.

| Review item | What changed | Where it is now |
| --- | --- | --- |
| 1. Screen and API disagree (blocking) | One contract: table `tracker_entries` (migration `0004_tracker_entries`), codes `keep` and `skip`, `GET /api/today/queue`, `POST` and `DELETE /api/jobs/{id}/decision` (both 200 `DecisionOut`), `GET /api/tracker` giving `JobPage`, field `snippet`, field `left`, Saved date `decided_at`. Client calls `getTodayQueue`, `decideJob`, `undoDecision`, `listTracker`. `job_decisions`, `saved`/`skipped`, `PUT`, 204, `excerpt`, `remaining`, `SavedItem`, `SavedPage` and the 204 client test are gone | Backend 3, 8 (with the client table); screen 3, 6.5, 7.2, 9.3, 14.2 to 14.5 |
| 2. Empty states need two more numbers (blocking) | `TodayQueueOut` has `saved` and `open_jobs`; `saved_count` and `open_count` in the service; count tests | Backend 6 (Queue), 8 (Shapes), 10 (`test_today_api.py`, "Counts"); screen 3.2, 11 |
| 3. Limits in code (blocking) | `config/today.yaml` (`batch_size: 20`, `max_batch: 50`, `snippet_chars: 280`), `TodayConfig` with `load_today` through `with_config`, `"today"` in `ConfigName`, broken-file tests. One snippet rule: word edge, at most `snippet_chars`, "…" only when cut (`make_snippet`). A limit over `max_batch` is cut down, not refused | Backend 5, 8, 10 (`test_today_config.py`, `test_today_api.py`); screen 3.2 |
| 4. `test_db.py` will fail (blocking) | `tracker_entries` added to `test_all_tables_exist`, owned by Agent B | Backend Build split, 10 |
| 5. Frontend `JobOut` type (blocking) | `decision`, `tracker_status`, `decided_at` required and nullable in `types.ts`; `makeJob` sets them to null; `test_the_job_shape_and_times` updated by Agent B | Backend 8, 10; screen 3.2, 14.2 |
| 6. Undo can be lost in a race | `oneAtATime()` runs the calls for one job in order, so Undo waits for that job's `decideJob` to settle. Tested with a deferred promise and the call order | Screen 6.6, 7.2, 14.3 case 6, 14.6 |
| 7. Wrong save-failed text | `failText`: "The backend did not answer." only for status 0, else the server's message. The status is read from the error, not with `instanceof` (the client is auto-mocked in tests). 409 test added | Screen 3.3, 13, 14.3 cases 9 and 10, 14.6 |
| 8. Guard test not exact | AST scan of `backend/jobhunter`: every delete, every write to a job link; one allowlist entry (`tracker/decisions.py`, `undo`, `.delete`); the `job=` keyword in `store._add_source` is the one allowed link write; self-test with planted samples | Backend 10 (`test_merge_guard.py`), 6 (`undo`), 7 |
| 9. No way back for a skipped job | In scope now (Lead): Job detail "Move back to Today" (DELETE) and "Keep" (POST); Jobs Decision filter (Saved, Skipped, Not decided) and a row tag; skipped jobs visible by default. T owns the parts; J and D place them | Backend 1, 8 (`decision` filter), Build split; screen 10 |
| 10. Build order not stated | Agent 0 builds `PageHeader`, `TierTag`, `UndoStrip`, `formatIstParts`, the `kbd` style and the Cobalt tokens first; then T1; then wave 2 with T2; then Z. Backend on its own track after QC and the Phase 1 commit | Backend Build split; screen 15, 15.1 |
| 11. Phase 2 slot names (nit) | `match: MatchOut \| null` on `QueueItemOut`, always null now; TypeScript `match?: MatchOut \| null` | Backend 8; screen 3.2, 5.3 |
| 12. Where the order lives (nit) | `queue_order()` in `backend/jobhunter/tracker/decisions.py` only | Backend 6; screen 2.2 |
| 13. Query name on `/api/tracker` (nit) | `tracker_status`. The table column is also `tracker_status` (and `tracker_status_changed_at`), so no name means two things | Backend 3, 4, 8; screen 3.1, 3.2 |
| 14. Duplicate backend tests (nit) | The old screen section 13.6 is deleted. The screen points to backend section 10 | Screen 14.8; backend 10 |
| 15. Owner questions | "Keep" is the Lead's choice for the button. GAP_ANALYSIS question 9 stays open; only the `Literal` would change | Backend 11; screen 17 (risk 12) |

Lead decisions that were not review items:

| Decision | Where |
| --- | --- |
| No `tracker_events` table now; Phase 4 adds it with a backfill | Backend 3 (Status history) |
| Words: "Keep", "Saved jobs" at `/saved` from the Today header, no new rail row, `N left`, no daily cap | Screen 2.4, 9.3, 13 |
| Newest in a tier = `first_seen_at DESC`, then `id DESC` | Backend 6; screen 2.2 |
| Shortcuts K, S, U, O only, scoped to the body and the queue (the arrow keys are dropped) | Screen 6.1, 6.2, 6.3 |
| The Up next aside on desktop, cut first if time is short | Screen 5.4 |
| `App.test.tsx` is the one edited frontend test file; everything else is new files | Backend Build split; screen 14.1, 17 (risk 5) |
| No word "send" in new product code, strings or routes; `decideJob` does not use the old helper with that word in its name | Backend 1, 10; screen 3.1 |
| One owner per file, and the place in the `README.md` build order | Backend Build split |

Done-when check: both plans name the same table, routes, codes, fields and replies (items 1, 2); `config/today.yaml` holds the limits (item 3); `test_db.py` and `fixtures.ts` are in the edit lists (items 4, 5); items 6 to 10 are fixed in the plans, none cut.

## Re-check (2026-12-20)

Reviewer: qc-reviewer. Plan review only. I read both plans in full, `README.md`, `CLAUDE.md`, `docs/ARCHITECTURE.md` (the parts named) and the code the plans name: `api/meta.py`, `api/jobs.py`, `api/schemas_jobs.py`, `api/security.py`, `main.py`, `pipeline/config.py`, `pipeline/run.py`, `pipeline/store.py`, `db/base.py`, `db/models/job.py`, `db/session.py`, migration 0003, `tests/core/test_db.py`, `tests/core/test_migration*.py`, `tests/api/test_jobs_api.py`, `tests/hard_rules/test_no_send.py`, `tests/hard_rules/test_user_id_everywhere.py`, `tests/pipeline/test_run.py`, and on the frontend `api/client.ts`, `api/types.ts`, `test/fixtures.ts`, `App.tsx`, `App.test.tsx`, `components/ui.tsx`, `JobsPage.test.tsx`, `JobDetailPage.test.tsx`. I ran no tests, servers, npm, git or network calls. File times show that no code, test, doc or config file changed after `README.md`; only the two plan files did.

**Verdict: not ready to build yet. Two small blocking fixes remain.** Everything else from the first review is handled. The two plans now agree field by field. Both fixes are a few lines in this file. The rest needs no new review.

### The first review: each item

| Item | Status |
| --- | --- |
| 1. One contract (blocking) | Done. Same table, routes, codes, replies and client calls in both plans (table below) |
| 2. `saved` and `open_jobs` (blocking) | Done. In `TodayQueueOut`, the service and the tests |
| 3. Limits in config (blocking) | Done. `config/today.yaml`, `TodayConfig`, `with_config(load_today)`, broken-file tests. One new problem: who owns `pipeline/config.py` (problem B below) |
| 4. `test_db.py` (blocking) | Done. Agent B owns it |
| 5. Frontend `JobOut` (blocking) | Done. Three required, nullable fields; `makeJob` sets them to null; `test_the_job_shape_and_times` updated by B. I checked: no test builds a `JobOut` by hand, so tsc stays clean |
| 6. Undo race | Done. `oneAtATime()` and a deferred-promise test with call order, for both resolve and reject |
| 7. Save-failed text | Done. Status 0 only; else the server's message; a 409 test |
| 8. Guard test | Mostly done. One gap: it flags the plan's own DELETE route (problem A below) |
| 9. Restore | Done, and in scope: Job detail control, Jobs filter and tag, skipped jobs visible by default |
| 10. Build order | Done in both plans. Agent 0's list is in screen 15.1 |
| 11 to 14. Nits | Done |
| 15. Owner questions | "Keep" is chosen. Question 9 stays open; only the `Literal` changes |

### The two plans, field by field

| Item | Backend plan | Screen plan | Same |
| --- | --- | --- | --- |
| Table, migration | `tracker_entries`, `0004_tracker_entries` | named through the backend plan | yes |
| Columns | `decision`, `tracker_status`, `decided_at`, `tracker_status_changed_at` | `decision`, `tracker_status`, `decided_at` on `JobOut` | yes |
| Decision codes | `keep`, `skip` | `"keep" \| "skip"` | yes |
| Filter codes | `keep`, `skip`, `none` | `Decision \| "none"`; labels Saved, Skipped, Not decided | yes |
| Tracker statuses | `saved` … `closed` (10 values) | the same 10, same spelling | yes |
| Queue route | `GET /api/today/queue?limit=` | `getTodayQueue(limit?)`, `?limit=` only when given | yes |
| Queue reply | `{items, left, saved, open_jobs}` | `TodayQueueOut` with the same four | yes |
| Queue item | `JobOut + {snippet, match}`, `match` null | `QueueItemOut extends JobOut {snippet; match?: MatchOut \| null}` | yes |
| Match | `{score: int, reasons: [str]}` | `{score: number; reasons: string[]}` | yes |
| Decide | `POST /api/jobs/{job_id}/decision` `{decision}` → 200 `DecisionOut` | `decideJob(id, decision)` → `DecisionOut` | yes |
| Undo and restore | `DELETE /api/jobs/{job_id}/decision` → 200 `DecisionOut`, nulls | `undoDecision(id)` → `DecisionOut` | yes |
| `DecisionOut` | `job_id, decision, tracker_status, decided_at, left` | the same five | yes |
| Tracker | `GET /api/tracker?tracker_status=&page=&page_size=` → `JobPage` | `listTracker({tracker_status, page, page_size})` → `JobPage` | yes |
| Saved date | `decided_at` | `decided_at` | yes |
| Jobs filter | `GET /api/jobs?decision=` | `JobQuery.decision?: DecisionFilter` | yes |
| Order | `coalesce(tier,4)` asc, `first_seen_at` desc, `id` desc, in `tracker/decisions.py` | the same, "the page never sorts" | yes |
| Config | `batch_size 20`, `max_batch 50`, `snippet_chars 280` | the same three | yes |
| 404 text | "Job not found." (the existing `NOT_FOUND`) | the server's message | yes |
| 409 texts | "This job is already further on in your tracker.", "Please try again." | "Please try again." in the 409 test | yes |
| 403 | `X-JobHunter: 1` by `AppHeaderGuard` | "the client already adds it" | yes |
| Test ids | `today-live`, `today-skeleton` (T), `undo-strip` (Agent 0) | the same three, same setters | yes |
| Paging | `page_size` 1 to 100, default 25 | Saved asks `page_size: 25` | yes |

The route placeholder is `{job_id}` in one plan and `{id}` in the other. That is only a name in prose; the path is the same.

### The Lead's decisions

| # | Followed | Note |
| --- | --- | --- |
| 1 | yes | All of it, including `queue_order()` in `tracker/decisions.py` and no `tracker_events` now |
| 2 | yes | File, loader, `with_config`, broken-file tests. `make_snippet` cuts at a word edge, "…" only when cut, never over the limit. I traced it by hand for a cut on a space, inside a word, one long word, and empty text |
| 3 | yes | Agent B |
| 4 | yes | |
| 5 | yes | |
| 6 | partly | See problem A |
| 7 | yes | T owns `DecisionControl`, `DecisionTag` and the filter options; J and D place them |
| 8 | yes | Both plans state it. Screen 15.1 lists the parts |
| 9 | yes | Keep, Saved jobs at `/saved` from the header, no rail row, `N left`, no cap, K S U O scoped to body and queue, Up next cut first. Dropping the arrow keys matches decision 9 |
| 10 | yes | Said plainly in screen 14.1 and the Build split. See problem C for `fixtures.ts` |
| 11 | yes | `decideJob` avoids the old `sendJson` helper. I found no "send" in any new name, string, route or config value |
| 12 | yes | `tracker_status`; old 13.6 gone; 14.8 points here |

Hard rules in `CLAUDE.md`: none broken. Nothing is sent or submitted. No "Apply" control. The card never shows `apply_url`. `tracker_entries` has an indexed, not-null `user_id` FK. Portable types only. Limits are in config. Fixtures use made-up companies. No new package.

### Problems

**A. Blocking. The merge guard fails on the plan's own code.** Section 10 flags "every `.delete(...)` method call". Section 8 adds `DELETE /api/jobs/{job_id}/decision`, which is written `@router.delete(...)` in `api/today.py`. That is a `.delete(...)` call. Today `backend/jobhunter` has no `delete` at all (I checked), so this would be the first one, and it is not the allowed `undo` entry. The builder would have to add a second allowlist entry, which breaks decision 6.
Fix: the scanner skips a `.delete(...)` call that is a route decorator (a call in a function's `decorator_list`, on an `APIRouter` name such as `router`). Add two self-test samples: `@router.delete("/x")` above a function is not flagged; `router.delete(job)` in a function body is flagged. Also reword section 2: "no `delete(` anywhere" stays true only for the database.

**B. Blocking until the Lead says yes. `pipeline/config.py` is the Lead's file.** Its docstring says "The Lead owns this file". `docs/ARCHITECTURE.md` line 578 says builders must not change it and must tell the Lead. The Build split gives it to Agent B, so the file has two owners.
Fix, one of: (1) the Lead writes one line in the Build split: "B may add `TodayConfig` and `load_today_config` to `pipeline/config.py`, and update its docstring"; or (2) B puts `TodayConfig` and its loader in a new file, `backend/jobhunter/tracker/config.py`, and only adds `"today"` and `load_today` in `pipeline/run.py` (not on the Lead's list). Option 2 needs no Lead edit.

**C. Should fix. `fixtures.ts` is an edited test-support file too.** Decision 4 needs it. But the plans say "App.test.tsx is the one edited frontend test file", and the rule-3 exceptions in the Build split do not name `fixtures.ts`. A builder reading README rule 3 could stop.
Fix: add `frontend/src/test/fixtures.ts` (edited by T1, decision 4) to the rule-3 exceptions, and say "App.test.tsx is the one edited test file; fixtures.ts is edited test support".

**D. Should fix. The `kbd` style is a keycap.** Screen 15.1 gives it "a 2px bottom border in `rule-2`". README section 1 (Theme) says keycaps are not used and only the primary keeps a 2px bottom edge. The README wins.
Fix: a 1px `rule-2` border on all sides, no thicker bottom edge.

**E. Should fix. Wave 2 timing on `App.tsx`.** J, C, R, M and S all run `App.test.tsx` in wave 2. Once T2 points the index route at `TodayPage`, the old `["/", "Today", "Phase 2"]` row and the two tests that render `/` fail until T2's `App.test.tsx` edit lands.
Fix: T2 makes the `App.tsx` and `App.test.tsx` changes together, as its last step. Say in the Build split that a failure of the `/` rows in `App.test.tsx` during wave 2 belongs to T2, and the other agents note it and go on.

**F. Should fix. Gates before Agent 0 starts.** Agent 0 builds from `README.md`. `UndoStrip`, the `kbd` style, the not-muted Today row and the `undo-strip` test id are not in it. J's and D's asks (screen 10.4) are not in `jobs.md` or `job-detail.md`.
Fix: make it a written gate in the Build split: the Lead's `README.md` note and the J and D task-card lines are in place before Agent 0 starts. Add to J's ask: with six selects, the phone grid no longer spans Role family across both columns (README 20.1 says it does).

**G. Nits.**

1. `def load_today_config() -> TodayConfig: return _load(...)` returns `Any`, which `mypy --strict` refuses. Use the existing style: `result: TodayConfig = _load("today", TodayConfig)` then `return result`.
2. In `make_snippet`, the comment "one long word with no space: hard cut" sits on the `cut = cut[:edge]` line. That line is the word-edge case. Move the comment to an `else` note or drop it.
3. Screen 2.4 takes "the server's `left`, minus the decisions still in flight", and 6.6 says that number is "the count of tasks still running". An in-flight undo has the opposite sign: the server still holds the decision, but the page already added one back. Count in-flight decides minus in-flight undos.
4. TodayPage test case 2 checks `Acme Analytics` with `getByText`. If the test gives more than one item, Up next shows the company again and `getByText` finds two. Use one item, or query `within(article)`.

### Engineer's open choices

- A limit over `max_batch` is cut down, not refused. Fine. It is tested.
- A kept job on Job detail shows text only. Fine. Remove on Saved covers it.
- The build waits for the backend QC and the Phase 1 commit. Correct; 0004 needs 0003.

### Done when

- A is fixed in section 10 (decorator skip plus two self-test samples).
- B is settled by a Lead line or by moving the loader to `tracker/config.py`.
- C to F are fixed in the plans, or the Lead records why one is cut.
- Then the plans are ready to build. No further full review is needed; a quick check of A and B is enough.

## Lead decisions on the re-check (2026-12-21)

These settle every item of "## Re-check (2026-12-20)". Where this section and an earlier section disagree, this section wins. Builders follow it as written.

- **A (merge guard).** The AST guard skips a `.delete` attribute call when it is a decorator on a function and the object is an `APIRouter` name (for example `@router.delete(...)`). Every other `.delete(...)` call is flagged, except the one allowlist entry (tracker/decisions.py deleting a TrackerEntry). Add two self-test samples: a decorator `@router.delete("/x")` is not flagged; `router.delete(x)` inside a function body is flagged. The sentence in section 2 that says there is no `delete(` anywhere is wrong: read it as "no session or query delete outside the allowlist".
- **B (config loader).** `backend/jobhunter/pipeline/config.py` stays the Lead's file and is not edited. TodayConfig and its loader go in a new file `backend/jobhunter/tracker/config.py`, owned by Agent B, written in the typed-local style of the existing loaders (mypy --strict clean). Agent B may add only the "today" entry to `ConfigName` and the `load_today` hook in `pipeline/run.py`.
- **C (test-support files).** Two existing test-support files are edited, not one: `frontend/src/App.test.tsx` and `frontend/src/test/fixtures.ts`. Both are allowed for this feature only. No other existing test file is edited.
- **D (kbd style).** The `kbd` style has a 1px border on all sides from declared tokens. No 2px bottom edge: only the primary button has one.
- **E (App.tsx timing).** T2 changes `App.tsx` (the index route to TodayPage, the /saved route) and `App.test.tsx` in one step, as T2's last step. A failing "/" row in App.test.tsx during wave 2 belongs to T2, and no other agent touches it.
- **F (written gate).** Before Agent 0 starts, the Lead adds to `.hallmark/plan/README.md`: UndoStrip, the kbd style, the Today rail row shown as a normal page, the undo-strip test id, and the T1 step between Agent 0 and wave 2. The Lead adds to Agent J's task card the Decision select and DecisionTag (new file JobsPage.decision.test.tsx; with six selects, Role family no longer spans both columns of the phone grid), and to Agent D's card the DecisionControl (new file JobDetailPage.decision.test.tsx).
- **Shortcuts.** K, S, U and O, plus the left and right arrow keys (left = skip, right = keep), with the same focus rule.
- **Queue limit.** A limit above max_batch is cut down to max_batch, not refused. The kept state on Job detail shows text only.
- **Nits.** Fix all four as the re-check says: typed local in load_today_config; move the make_snippet comment to the right line; the counter subtracts in-flight undos; TodayPage test 2 queries inside the card article.

Status: ready to build after the Phase 1 commit. No further review round is needed for the plan; the build's own QC checks the code.

## Lead decisions after the build (2026-12-23)

- **Second merge-guard allowlist entry: accepted.** `pipeline/store.py::_move_to_new_job` already does `source.job = target` (unchanged since commit 0d27b06). It splits a source off to a new job only when the old job keeps other open sources, so it never merges two jobs. The old job keeps its decision; the new job comes into the queue undecided (pinned by `test_a_source_split_off_to_its_own_job_leaves_the_decision_on_the_old_job`). Section 2's "no code moves a source to another job" was wrong; section 10's "exactly one entry" now reads "two entries: the undo delete and this split".
- **`SEND_VERBS` import in `test_today_api.py`: accepted.** It reuses the hard-rule word list to check the new route paths; it is test code, not product code.
- **`DecisionRace`** (a second lost insert race, mapped to 409 "Please try again."): accepted as part of the service.
