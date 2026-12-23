# Today swipe view: screen plan

Screens: `/` (Today) and `/saved` (Saved jobs). Also two small restore parts on `/jobs` and `/jobs/:id`.
Depth: new app screen inside the shell from `shell.md` and `README.md`. It reuses `PageHeader`, the tokens, the buttons, `TierTag`, `.card`, `UndoStrip`, `ErrorBox`, `Loading`, `Empty`, `Skeleton` and the `.ledger`.
Theme: Cobalt lends palette, faces, radius and surfaces only. No ASCII field, no hero, no cut corners.
Status: plan only. Nothing was built, run, rendered or linted. No network call was made. Rewritten on 2026-12-20 to match `today-swipe-backend.md` (one contract) and the Lead's decisions.

```
- Screen    · Today: one job card at a time with two keys, Skip and Keep · states: loading, empty (none yet), empty (all sorted), error, offline, save failed, undo failed, end of queue
- Before    · a placeholder ("Coming in Phase 2")
- Signature · the queue card: tier tag, title, a ruled fact strip, a snippet, and the two keys with their letters
- Files     · see section 15 and the "Build split" in today-swipe-backend.md (one owner per file)
- Hard rule · Keep only saves. Nothing is applied, submitted or sent. No control says "Apply"
```

## 1. What the owner does here

The owner opens the app in the morning and goes through new jobs one at a time.
For each job they decide: keep it (save it for later work) or skip it.
Kept jobs go to the Saved jobs page. In Phase 4 that page becomes the first column of the Tracker.
Later phases add a tailored resume, an apply pack and a Gmail draft for each saved job. The owner sends by hand.

Order of use: read the card (every job), decide (every job), undo a mistake (sometimes), open the full job (sometimes), look at the saved list (once a day).

Keep never applies or submits. It writes one row in our own database.

## 2. The queue

### 2.1 What is in it

- Open jobs of this user that have no decision yet.
- A closed job never enters the queue.
- A skipped job does not come back by itself, also when it reopens. It stays in the Jobs list (skipped jobs show by default), and the owner can bring it back (section 10).

### 2.2 Order

1. Location tier: 1, then 2, then 3, then no tier (`coalesce(location_tier, 4)`).
2. Newest first inside a tier: `first_seen_at DESC`.
3. Tie-break: `id DESC`.

All three keys live in `queue_order()` in `backend/jobhunter/tracker/decisions.py`. The page never sorts.

### 2.3 Order in Phase 2

Phase 2 puts the match score first in `queue_order()`. The screen does not change.

### 2.4 The counter

- The header shows `12 left`. The number is `left` from the server: open jobs with no decision.
- After each decision the page takes one off. After an undo it adds one back. On each queue read (first load, refill, retry) it takes the server's `left`, minus the decisions still in flight.
- Never an invented figure. No progress bar, no streak, no "great job".
- The words are `N left`. There is no daily cap now. One job: `1 left`.

## 3. Contract (read-only here)

The backend plan, section 8, is the source. This section only names what the page uses.

### 3.1 Routes

| Call in `client.ts` | Route | Answer |
| --- | --- | --- |
| `getTodayQueue(limit?: number)` | `GET /api/today/queue` (`?limit=` only when given; no limit means `batch_size` from `config/today.yaml`) | `TodayQueueOut` |
| `decideJob(id: number, decision: Decision)` | `POST /api/jobs/{id}/decision`, body `{ decision }` | 200 `DecisionOut` |
| `undoDecision(id: number)` | `DELETE /api/jobs/{id}/decision` | 200 `DecisionOut` with nulls |
| `listTracker(query: TrackerQuery = {})` | `GET /api/tracker?tracker_status=saved&page=&page_size=` | `JobPage` |
| `listJobs(query)` (kept) | `GET /api/jobs`, now with `decision` | `JobPage` |
| `getJob(id)` (kept) | `GET /api/jobs/{id}` | `JobDetailOut`, now with the three fields |

All POST and DELETE calls carry `X-JobHunter: 1` (the client already adds it). `decideJob` builds its request inline (`method: "POST"`, the JSON content type, `JSON.stringify({ decision })`). It does not call the old helper whose name holds the word "send", so the new code has no such word.

### 3.2 Types (`types.ts`)

```ts
export type Decision = "keep" | "skip";
export type DecisionFilter = Decision | "none";
export type TrackerStatus =
  | "saved" | "tailored" | "drafted" | "applied" | "follow_up_due"
  | "replied" | "interview" | "offer" | "rejected" | "closed";

// JobOut gains three required, nullable fields:
//   decision: Decision | null;
//   tracker_status: TrackerStatus | null;
//   decided_at: string | null;

export interface MatchOut { score: number; reasons: string[] }
export interface QueueItemOut extends JobOut { snippet: string; match?: MatchOut | null }
export interface TodayQueueOut { items: QueueItemOut[]; left: number; saved: number; open_jobs: number }
export interface DecisionOut {
  job_id: number;
  decision: Decision | null;
  tracker_status: TrackerStatus | null;
  decided_at: string | null;
  left: number;
}
export interface TrackerQuery { tracker_status?: TrackerStatus; page?: number; page_size?: number }
// JobQuery gains: decision?: DecisionFilter;
```

- `snippet`: plain text, at most `snippet_chars` (280) long, cut at a word edge, "…" only when cut. Built on the server.
- `match`: always null now. The card draws the Match slot only when it is set (Phase 2).
- `left`, `saved`, `open_jobs`: true counts. The empty state uses `left` and `open_jobs`; the header uses `saved`.
- The Saved date is `decided_at`.

### 3.3 Errors

- The tests auto-mock the client, so `ApiError` is a mock there. The page reads the status as `(e as { status?: unknown }).status`, never with `instanceof`.
- Status 0 (backend down): the page says `The backend did not answer.`
- Any other status: the page shows the server's message (`errorText(e)`), for example `Please try again.` for a 409.
- The helper is `failText(prefix, e)` in `components/decisions.tsx`: `failText("Could not save your choice.", e)` gives `Could not save your choice. The backend did not answer.` for status 0 and `Could not save your choice. Please try again.` for the 409.

## 4. Rules for the whole screen

- **Accent (cobalt) marks only:** the Keep key (the page's one primary), the focus ring, the hover underline of a link. The current rail row is the shell's use.
- **Surfaces:** the card is the one `.card` on the page: `paper` fill, 1px `rule` border, 8px radius, no shadow. Inside it: space and hairlines only. No card inside the card.
- **Type:** `h1` "Today" from `PageHeader`. The job title is an `h2` in the display face, 600, 23px (`xl`), `ink`. Body text 16px. Labels in `text-label`, `muted`, sentence case, never capitals.
- **Controls:** the shell sizes from `README.md` section 10.1: 40px at 960px and up with a 44px hit target, 44px under 960px. The two decision keys are 48px on a phone (a `TodayPage.css` rule).
- **One DOM for all widths.** Phone layout is CSS only.
- **No "Apply", "Send" or "Submit"** anywhere on Today or Saved. The card shows `url` as "Original posting". It never shows `apply_url`.
- **No emoji, no confetti, no sound, no vibration.**
- **Styles:** one stylesheet, `frontend/src/pages/TodayPage.css`, imported by `TodayPage.tsx` and `SavedPage.tsx` (the Runs pattern). Root classes `.pg-today` and `.pg-saved`. Plain CSS, tokens only (`README.md` section 5.3).

## 5. The card

An `<article aria-labelledby="today-title">`. One card at a time.

### 5.1 Regions, top to bottom

| # | Region | Content | Rules |
| --- | --- | --- | --- |
| 1 | Head row | Left: `TierTag` full ("Tier 1"). Right: the Match slot | No tier: nothing drawn. Match drawn only when `match` is set |
| 2 | Title | `<h2 id="today-title">` holding one `<Link to="/jobs/{id}">` with the title text only | Wraps, never cut off. `overflow-wrap: break-word; min-width: 0`. Max 40ch |
| 3 | Company | `company_name` in its own element, 16px, `ink-2` | Once |
| 4 | Fact strip | A `<dl>` of four pairs: `Place`, `Workplace`, `Source`, `Posted` or `Found` | See 5.2 |
| 5 | Why it matched | Phase 2 only | Not drawn now |
| 6 | Snippet | `snippet` in one `<p>`, 16px, `ink-2`, max 65ch | Plain text, never HTML |
| 7 | Links | `Read the full job` (internal link to `/jobs/{id}`), `Original posting` (`ExternalLink`, text look, new tab) | Ink text, `rule-2` underline, cobalt on hover. The external icon is an `aria-hidden` sibling |
| 8 | Keys | `Skip` (secondary, left), `Keep` (primary, right) | See section 6 |

Below the card, outside it: the undo strip (7.1) and the key hint line (6.3).

### 5.2 The fact strip

Label above value, four cells in one row on desktop, two by two on a phone. A hairline above and below. No middle dots.

| Label | Value | When |
| --- | --- | --- |
| `Place` | `cities` joined by ", ", else `location_raw` | always |
| `Workplace` | `remote`, `hybrid` or `onsite` (first letter raised by CSS) | left out when `unknown` |
| `Source` | `source_kinds` joined by ", ", as the API spells them | always |
| `Posted` | `formatIstParts(posted_at).date` ("1 Dec 2026") in `<time datetime>` | when `posted_at` is set |
| `Found` | the same, from `first_seen_at` | when `posted_at` is null |

Tabular numerals on dates.

### 5.3 Phase 2 slot (kept, not drawn)

- **Match:** head row, right edge. The figure (display face 600, 27.6px, tabular) over the label `Match`. Never the accent, never a ring chart.
- **Why it matched:** region 5. One sentence from `match.reasons[0]`, `ink-2`, then a `More reasons` disclosure when there are more.
- The card grid names both areas now (`grid-template-areas`). An empty area takes no space.

### 5.4 Up next (desktop only)

- At 960px and up, a narrow `<aside aria-label="Up next">` right of the card: the next 3 titles in memory, each with its tier numeral and company, plain text, not links.
- It shows that the queue is real and how it is ordered. It never lets the owner jump ahead.
- Under 960px it is `display: none`.
- It is the first thing to cut if build time is short. Nothing depends on it.

## 6. Decisions

### 6.1 The two keys

- `Keep`: `.btn-primary`. Right side. The page's only primary.
- `Skip`: `.btn-secondary`. Left side. Left and right match the swipe.
- Accessible names are exactly `Keep` and `Skip`. The letter inside each key (`<kbd>K</kbd>`, `<kbd>S</kbd>`) is `aria-hidden`. `aria-keyshortcuts="K"` and `aria-keyshortcuts="S"`.
- Desktop: both keys at least 8rem wide, 12px apart, at the card's foot.
- Phone: the key row is the `.phone-dock` (section 9.2).
- While a card is leaving, the keys stay enabled. A second press ends the first animation at once and acts on the next card.

### 6.2 Keyboard

| Key | Does | Notes |
| --- | --- | --- |
| `K` | Keep | |
| `S` | Skip | |
| `U` | Undo the last decision | Only when the strip shows Undo |
| `O` | Open the full job (`/jobs/{id}`) | |
| `Enter` | Native only | Focus sits on the title link after each decision, so Enter opens the job. Enter on a focused key presses it |

Where the shortcuts work:

- One `keydown` listener on `document`, added by `TodayPage` and removed on unmount.
- It acts only when focus is on `body` or inside the queue `<section>`.
- It does nothing when focus is in an input, textarea, select or `contenteditable`, when a `[role="dialog"]` is open (the phone menu), when Ctrl, Alt, Meta or Shift is held, or on a repeated key (`e.repeat`).
- Letters match in either case (`k` or `K`).
- This scoping keeps the single-letter keys within WCAG 2.1.4. No arrow keys (Lead decision).

### 6.3 Key hint line

- One quiet line under the card at 960px and up: `Keys:` then `<kbd>K</kbd> keep`, `<kbd>S</kbd> skip`, `<kbd>U</kbd> undo`, `<kbd>O</kbd> open`. `text-label`, `muted`.
- `kbd` is the shared style Agent 0 adds (section 15.1).
- On a touch screen (`@media (hover: none) and (pointer: coarse)`) the line reads `Swipe right to keep, left to skip.` instead. Both texts are in the DOM once each; CSS shows one. No test reads them by exact text.

### 6.4 Touch swipe (an extra, never the only way)

- Pointer events on the card, only for `pointerType === "touch"` or `"pen"`. A mouse drag does nothing.
- `touch-action: pan-y` on the card, so a vertical scroll still scrolls.
- The gesture starts only when the move is mostly sideways (`|dx| > |dy|` after 10px).
- While dragging: `transform: translateX(dx)` and opacity `1 - |dx| / width * 0.4`. A word shows on the edge it moves toward: `Keep` on the right, `Skip` on the left, in `ink`. Text, never colour alone. These two edge words are `aria-hidden`.
- Release commits when `|dx| >= min(120px, 35% of the card width)`, or when the speed is over 0.5 px/ms and `|dx| >= 48px`. Else the card goes back to 0 over 150ms.
- A commit calls the same `decide()` as the keys.
- The maths is one pure function, `swipeOutcome({ dx, dy, ms, width })` in `frontend/src/pages/swipe.ts`, returning `"keep" | "skip" | "none"`. Tests cover it directly.
- Under reduced motion the card still follows the finger, but the return and the exit are instant.

### 6.5 What a decision does, in order

1. The card gets `data-leaving="keep"` or `"skip"` and starts its exit (section 8).
2. The page calls `decideJob(id, "keep" | "skip")` at once (optimistic), through the per-job order rule (6.6).
3. After the exit time (0 under reduced motion), the next card shows.
4. Focus moves to the next card's title link.
5. The counter goes down by one. On keep, the header's saved count goes up by one.
6. The live region says `Saved Data Scientist. 11 left.` or `Skipped Data Scientist. 11 left.`
7. The undo strip shows `Saved Data Scientist.` or `Skipped Data Scientist.` with `Undo`.
8. When fewer than 5 cards are left in memory and `left` is larger than that, the page calls `getTodayQueue()` again in the background. It adds only ids it does not hold and has not decided on this visit.

If `decideJob` fails: that job comes back as the current card (no animation; a card shown after it goes back to second place), the counters go back, focus returns to its title, and the strip shows the alert `failText("Could not save your choice.", e)` with `Try again`. Try again calls `decideJob` again with the same arguments.

### 6.6 One call at a time per job

- `components/decisions.tsx` exports `oneAtATime()`. It returns `run(jobId, task)`. A task for a job id starts only after the last task for that id has settled (success or failure). Tasks for other ids do not wait.
- Today, Saved and `DecisionControl` each make one `run` and pass every `decideJob` and `undoDecision` through it.
- So Undo waits for that job's `decideJob` to settle before it calls `undoDecision`. A DELETE can never reach the server before its POST. If the POST failed, the DELETE still runs; it finds no decision and answers 200, which is harmless.
- The count of tasks still running is the "in flight" number the counter uses (2.4).

## 7. Undo

### 7.1 The undo strip

- The shared `UndoStrip` from `ui.tsx` (Agent 0, section 15.1), under the card. Its slot is always there (`min-height` 44px desktop, 48px phone), so nothing jumps when it fills.
- Filled: `Saved Data Scientist.` or `Skipped Data Scientist.`, then an `Undo` button (`.btn-secondary`).
- Only the last decision can be undone. A new decision replaces the text.
- No timer. The strip stays until the next decision or until the owner leaves the page (WCAG 2.2.1).
- No modal and no toast.

### 7.2 What Undo does

1. Puts that job back as the current card at once. It enters from the side it left (section 8).
2. Calls `undoDecision(id)` through `run` (6.6), so it waits for the in-flight `decideJob` of that job.
3. Counter up by one (and the saved count down by one after a keep). Focus to its title link.
4. Live region: `Moved back: Data Scientist. 12 left.`
5. The strip clears. There is no undo of an undo.

If undo fails: the card stays on screen, and the strip shows the alert `failText("Could not undo.", e)` with `Try again`. Until it works the server still holds the decision, so a refill skips this job; the page keeps it in memory as current.

## 8. Motion

Durations from the tokens. Only `transform` and `opacity`. Never `transition: all`.

| Moment | Motion | Time and easing | Reduced motion |
| --- | --- | --- | --- |
| Keep exit | `translateX(40px)`, opacity to 0 | 180ms, `--ease-in` | instant |
| Skip exit | `translateX(-40px)`, opacity to 0 | 180ms, `--ease-in` | instant |
| Next card enter | opacity 0 to 1 | 120ms (`--dur-micro`), `--ease-out` | none |
| Undo return | from `translateX(±40px)` and opacity 0 to rest | 180ms, `--ease-out` | none |
| Swipe drag | follows the finger | live | follows the finger |
| Swipe cancel | back to 0 | 150ms, `--ease-out` | instant |

- The exit time is one constant, `EXIT_MS = 180`. The page reads `window.matchMedia?.("(prefers-reduced-motion: reduce)")`. When it matches, or when `matchMedia` does not exist (jsdom), the time is 0.
- No rotation, no scale, no spring, no stacked cards behind the current one. The counter does not animate.

## 9. Layout

### 9.1 Desktop, 1280

Rail 232px. Content 984px. The card is 44rem (704px), left-aligned with the header. Up next takes the right side (40px gap, 15rem).

```
0                     232                                                               1280
+---------------------+--------------------------------------------------------------------+
| JobHunter           |                                                                    |
|                     |  Today                                          [ Saved jobs  4 ]  |
| [#] Today           |  12 left                                                           |
| ( ) Jobs            |  ----------------------------------------------------------------  |
| ( ) Tracker         |                                                                    |
| ------------------- |  +--------------------------------------------------+   Up next    |
| ( ) Companies       |  | [Tier 1]                                         |              |
| ( ) Runs            |  |                                                  |   1  ML Engineer
| ------------------- |  | Data Scientist                                   |      Example Labs
| ( ) Resume          |  | Acme Analytics                                   |   2  Data Analyst
| ( ) Analytics       |  |                                                  |      Sample Retail
| ( ) Coach           |  | ------------------------------------------------ |   3  AI Engineer
|                     |  | Place     Workplace   Source       Posted        |      Demo Corp
|                     |  | Pune      Hybrid      greenhouse   1 Dec 2026    |              |
|                     |  | ------------------------------------------------ |              |
|                     |  | We are looking for a data scientist to build     |              |
|                     |  | forecasting models for retail clients. You will  |              |
|                     |  | work with Python and SQL and present results…    |              |
|                     |  |                                                  |              |
|                     |  | Read the full job      Original posting [^]      |              |
|                     |  |                                                  |              |
|                     |  | [ Skip   S ]                        [ Keep   K ] |              |
|                     |  +--------------------------------------------------+              |
|                     |  ------------------------------------------------------           |
|                     |  Saved ML Engineer.   [ Undo ]                                     |
|                     |  Keys: [K] keep  [S] skip  [U] undo  [O] open                      |
| ( ) Settings        |                                                                    |
+---------------------+--------------------------------------------------------------------+
  [#] current page (accent wash). No "Phase N" markers (README section 12).
  [ Keep K ] is the only cobalt key. [^] is the external-link icon (aria-hidden).
```

Phase 2, the same card with its two new areas:

```
|  +--------------------------------------------------+
|  | [Tier 1]                                   82    |
|  |                                         Match    |
|  | Data Scientist                                   |
|  | Acme Analytics                                   |
|  | ------------------------------------------------ |
|  | Place     Workplace   Source       Posted        |
|  | Pune      Hybrid      greenhouse   1 Dec 2026    |
|  | ------------------------------------------------ |
|  | Why it matched                                   |
|  | Python, SQL and forecasting are in your resume.  |
|  | > More reasons                                   |
|  | We are looking for a data scientist to build …   |
```

### 9.2 Phone, 390

16px gutters. The card is full width. The key row takes the shared `.phone-dock` class (fixed to the bottom, `paper`, hairline on top, safe-area padding). The page root takes `.has-phone-dock`. Each key is half the width and 48px tall.

```
 at rest                                   while dragging right
+--------------------------------------+  +--------------------------------------+
| [=]  JobHunter                       |  | [=]  JobHunter                       |
+--------------------------------------+  +--------------------------------------+
| Today                                |  | Today                                |
| 12 left                              |  | 12 left                              |
| [ Saved jobs  4 ]                    |  | [ Saved jobs  4 ]                    |
| ------------------------------------ |  | ------------------------------------ |
| +----------------------------------+ |  |      +----------------------------------+
| | [Tier 1]                         | |  |      | [Tier 1]                   Keep  |
| | Data Scientist                   | |  |      | Data Scientist                   |
| | Acme Analytics                   | |  |      | Acme Analytics                   |
| | -------------------------------- | |  |      | -------------------------------- |
| | Place          Workplace         | |  |      | Place          Workplace         |
| | Pune           Hybrid            | |  |      | Pune           Hybrid            |
| | Source         Posted            | |  |      | ...                              |
| | greenhouse     1 Dec 2026        | |  |      +----------------------------------+
| | -------------------------------- | |  |  (card follows the finger, "Keep" fades
| | We are looking for a data        | |  |   in on the right edge, page stays put)
| | scientist to build forecasting…  | |  |                                      |
| | Read the full job                | |  |                                      |
| | Original posting [^]             | |  |                                      |
| +----------------------------------+ |  |                                      |
| Swipe right to keep, left to skip.   |  |                                      |
| ------------------------------------ |  |                                      |
| Saved ML Engineer.        [ Undo ]   |  |                                      |
+--------------------------------------+  +--------------------------------------+
| [      Skip      ] [      Keep     ] |  | [      Skip      ] [      Keep     ] |
+--------------------------------------+  +--------------------------------------+
  phone dock, keys 48px
```

### 9.3 Saved jobs, 1280 and 390

`/saved` is reached from the `Saved jobs` link in the Today header. No rail row is added.

It uses the shared `.ledger` (a `<ul>` drawn as a table, `README.md` section 14.2). Columns: `Tier` (`TierTag compact`), `Job` (title link over company), `Place`, `Saved` (`formatIstParts(decided_at).date`). The last cell holds a `.btn-ghost .btn-sm` button `Remove`.

```
|  Back to Today                                                      |
|  Saved jobs                                                         |
|  4 saved                                                            |
|  ----------------------------------------------------------------   |
|  Tier  Job                           Place        Saved             |
|  ----------------------------------------------------------------   |
|  [1]   Data Scientist                Pune         20 Dec 2026  Remove
|        Acme Analytics                                               |
|  ----------------------------------------------------------------   |
|  [2]   ML Engineer   (x) closed      Hyderabad    19 Dec 2026  Remove
|        Example Labs                                                 |
|  ----------------------------------------------------------------   |
|  Removed Data Analyst.  [ Undo ]                                    |
|  Page 1 of 1                                   [ Previous ] [ Next ]|
```

- Data: `listTracker({ tracker_status: "saved", page, page_size: 25 })`. The count line is `{total} saved`.
- A saved job that closed later stays, with the "closed" `Badge` (slate, minus-circle).
- `Remove` calls `undoDecision(id)` through `run`. The row goes at once; the count goes down. The strip shows `Removed Data Analyst.` with `Undo`.
- Undo there calls `decideJob(id, "keep")` through `run` (so it waits for the Remove), then reads the page again with `listTracker`. The job comes back with today's date (a known limit in the backend plan).
- A failed Remove puts the row back and shows `failText("Could not remove it.", e)` with `Try again`.
- Phone: the ledger's stacked rows; `Remove` on the last line, 44px.
- No primary key on this page.
- Phase 4: `/saved` redirects to the Tracker's Saved column.

## 10. Restore outside Today

After the undo strip has moved on, the owner can still bring a job back. All parts live in `frontend/src/components/decisions.tsx` (Agent T). The pages only place them.

### 10.1 Job detail: `DecisionControl({ job }: { job: JobOut })`

A group at the top of the Job detail rail, above Record. It holds its own state, starting from `job.decision`, `job.tracker_status` and `job.decided_at`, and resets when `job.id` changes.

| Stored | Line (one `<p aria-live="polite">`) | Button |
| --- | --- | --- |
| no decision | `Not decided yet.` | `Keep` (`.btn-secondary`): `decideJob(id, "keep")` |
| `skip` | `Skipped on 20 Dec 2026.` | `Move back to Today` (`.btn-secondary`): `undoDecision(id)` |
| `keep`, `saved` | `Saved on 20 Dec 2026.` | none |
| `keep`, past saved (Phase 4) | `In your tracker: applied.` | none |

- Heading: `<h2>` `Your choice`, the rail's group heading style.
- The button is secondary. `Apply link` stays the page's one primary.
- While busy: `aria-busy="true"` on the button, same width. No `role="status"` (Job detail tests need exactly one while loading, and the control is not drawn then).
- On success the line and button follow the answer (`DecisionOut`). "Move back to Today" leads to `Not decided yet.` and `Keep`.
- On failure: one `role="alert"` under the button with `failText("Could not save your choice.", e)`. The button stays for a second try.
- Calls go through its own `run` (6.6).

### 10.2 Jobs list: the Decision filter

- `DECISION_FILTER_OPTIONS` in `decisions.tsx`: `[{ value: "", label: "Any decision" }, { value: "keep", label: "Saved" }, { value: "skip", label: "Skipped" }, { value: "none", label: "Not decided" }]`.
- Agent J draws a sixth native select in toolbar row 2, labelled exactly `Decision`, with the same `.field`, `.label` and `.select-wrap` as the other five, and `data-active` when set.
- Its change calls the page's `change({ decision: value || undefined })`. The first filter state stays `{ status: "open" }`, so `JobsPage.test.tsx:60` still sees only `status`, `page` and `page_size`.
- No value lists every job, skipped ones too.
- Desktop: six equal columns. Phone: the two-column grid has no odd last select now.

### 10.3 Jobs list: the row tag

- `DecisionTag({ decision }: { decision: Decision | null })` in `decisions.tsx`: nothing for null; `Badge tone="slate" icon="check-circle"` with the word `Saved` for keep; `Badge tone="slate" icon="slash-circle"` with the word `Skipped` for skip. Never the accent.
- Agent J places it on line 2 of the Job cell, after the company and the "closed" badge.

### 10.4 Asks for Agent J and Agent D (the Lead adds them to their task cards)

- **J**, in `JobsPage.tsx`: import `DECISION_FILTER_OPTIONS` and `DecisionTag` from `../components/decisions`; the select in 10.2; the tag in 10.3. New test file `frontend/src/pages/JobsPage.decision.test.tsx`: picking `Skipped` calls `listJobs` with `decision: "skip"` and page 1; a row with `decision: "keep"` shows `Saved`; a row with null shows neither word.
- **D**, in `JobDetailPage.tsx`: import `DecisionControl`; render `<DecisionControl job={job} />` as the first rail group. New test file `frontend/src/pages/JobDetailPage.decision.test.tsx`: a skipped job shows `Move back to Today`; an undecided one shows `Keep`. (The control's logic is tested by T in `decisions.test.tsx`.)
- Neither page calls a new client function itself. `DecisionControl` calls only on a click, so the existing page tests, which never click it, need no new mock.

## 11. States

| State | When (logic) | What shows |
| --- | --- | --- |
| Loading | first `getTodayQueue()` in flight | `PageHeader` with no meta. `Loading what="the queue"` (`role="status"`, `Loading the queue…`). Under it a skeleton in the card's shape inside `<div data-testid="today-skeleton">` (`Skeleton`, `aria-hidden`, shown after 200ms): a tag bar, two title bars, a company bar, four label and value pairs, three text lines, two key shapes |
| Empty, no jobs at all | `left == 0` and `open_jobs == 0` | `No open jobs yet.`, hint `Start a run on the Runs page to find some.`, action link `Go to Runs` |
| Empty, all sorted | `left == 0`, `open_jobs > 0` | `All caught up.`, hint `You have sorted every open job.`, links `Saved jobs` and `All jobs` |
| End of queue | the last card of this visit was just decided | `All caught up.`, hint `You kept 4 and skipped 8 this visit.` (real counts from this page), the same two links. The undo strip stays |
| Load error | `getTodayQueue()` rejects | `ErrorBox` with `errorText(e)`, then `Try again` (`.btn-secondary`, outside the alert) which calls `getTodayQueue()` again |
| Offline | the client's error with status 0 | the same, with the client text ("Cannot reach the backend. …") |
| Save failed | `decideJob()` rejects | card back, alert in the strip, `Try again` (6.5) |
| Undo failed | `undoDecision()` rejects | alert in the strip, `Try again` (7.2) |
| Refill failed | a background `getTodayQueue()` rejects | silent while cards are left. When the cards run out and `left > 0`: the load error state |
| Full | items present | the card, the strip, the hint line, Up next |

- Only one `role="alert"` at a time. The strip alert and a load alert never show together.
- The Saved page has the same loading, empty, error and full states: `Loading what="saved jobs"`; empty `No saved jobs yet.` with hint `Keep a job on the Today page to save it here.` and link `Go to Today`; `ErrorBox` and `Try again`.

## 12. Accessibility

- **Landmarks:** the queue is `<section aria-label="Queue">`. The card is `<article aria-labelledby="today-title">`. The aside is `aria-label="Up next"`.
- **Focus after a decision:** to the next card's title link. After the last card: to the `All caught up.` text (a `<span tabIndex={-1}>` inside the `Empty` text). After undo: to the returned card's title link. On first load focus does not move.
- **Live region:** one `<div aria-live="polite" aria-atomic="true" class="sr-only" data-testid="today-live">`, rendered from the start and never removed. No `role`, so it never clashes with `Loading`. Messages: `Saved {title}. {n} left.`, `Skipped {title}. {n} left.`, `Moved back: {title}. {n} left.`, `All caught up.`
- **Focus ring:** every key, link, `Undo`, `Try again`, `Remove`, `Keep` and `Move back to Today` shows the shell's 2px `focus` outline at once.
- **Hit targets:** 44px for every control. Phone keys 48px.
- **Not colour alone:** keep and skip are words on the keys, in the strip, on the swipe edge and in the Jobs tag.
- **Shortcuts:** scoped (6.2). Listed visibly (6.3) and in `aria-keyshortcuts`.
- **Text:** the title wraps fully. The snippet is capped by the server, not by `line-clamp`.

## 13. Exact strings

| Where | Text |
| --- | --- |
| `h1` | `Today` |
| Header meta | `{n} left` |
| Header action | `Saved jobs` and the count in its own `<span>` (name: `Saved jobs 4`) |
| Loading | `Loading the queue…` |
| Keys | `Keep`, `Skip` |
| Card links | `Read the full job`, `Original posting` |
| Hint | `Keys:` … `keep`, `skip`, `undo`, `open`; touch: `Swipe right to keep, left to skip.` |
| Strip | `Saved {title}.`, `Skipped {title}.`, `Removed {title}.`, button `Undo` |
| Save failed | `Could not save your choice.` + `The backend did not answer.` (status 0) or the server's message; button `Try again` |
| Undo failed | `Could not undo.` + the same rule; button `Try again` |
| Remove failed | `Could not remove it.` + the same rule; button `Try again` |
| Empty, none | `No open jobs yet.` / `Start a run on the Runs page to find some.` / link `Go to Runs` |
| Empty, sorted | `All caught up.` / `You have sorted every open job.` / links `Saved jobs`, `All jobs` |
| End | `All caught up.` / `You kept {k} and skipped {s} this visit.` |
| Saved `h1` | `Saved jobs` |
| Saved back link | `Back to Today` |
| Saved meta | `{n} saved` |
| Saved empty | `No saved jobs yet.` / `Keep a job on the Today page to save it here.` / link `Go to Today` |
| Saved row action | `Remove` plus sr-only ` {title} from saved` (name: `Remove Data Scientist from saved`) |
| Job detail group | `h2` `Your choice`; `Not decided yet.`, `Skipped on {date}.`, `Saved on {date}.`, `In your tracker: {status}.`; buttons `Keep`, `Move back to Today` |
| Jobs filter | label `Decision`; options `Any decision`, `Saved`, `Skipped`, `Not decided` |
| Jobs tag | `Saved`, `Skipped` |

## 14. Tests

### 14.1 `frontend/src/App.test.tsx` (the one edited existing frontend test file)

The Lead allows this one edit. Every other frontend test in this plan is a new file.

Change:

- Remove `["/", "Today", "Phase 2"]` from the `placeholders` table.
- `beforeEach` adds `api.getTodayQueue.mockResolvedValue(makeTodayQueue([]))`. `vi.resetAllMocks()` clears every mock, and three tests render `/` (the sidebar test, the phone menu test, the new Today test).
- Add `"/ renders the Today page"`: `api.getTodayQueue.mockResolvedValue(makeTodayQueue([makeQueueItem()]))`; expect `getByRole("heading", { level: 1, name: "Today" })`; `await findByRole("heading", { level: 2, name: "Data Scientist" })`; `expect(screen.queryByText(/Coming in Phase/)).toBeNull()`.
- Add `"/saved renders the Saved jobs page"`: `api.listTracker.mockResolvedValue(makeJobPage([]))`; expect `heading level 1 "Saved jobs"`; `await findByText(/No saved jobs yet/)`.
- Import `makeJobPage`, `makeQueueItem`, `makeTodayQueue`.

Stays: the three other placeholder rows, the Jobs, Companies, Runs, Run 11, Resume and Settings tests, the sidebar test (nine labels; no rail row for Saved), the phone menu test (the Today listener ignores keys while the dialog is open). If the two tests that render `/` print "not wrapped in act" warnings, end each with `await screen.findByText(/All caught up|No open jobs yet/)`.

### 14.2 Fixtures (`frontend/src/test/fixtures.ts`, Agent T1)

- `makeJob` adds `decision: null, tracker_status: null, decided_at: null`. Existing tests spread `makeJob()`, so they keep passing.
- `makeQueueItem(overrides)`: `makeJob()` plus `snippet: "We are looking for a data scientist to build forecasting models…"` and `match: null`.
- `makeTodayQueue(items, overrides)`: `{ items, left: items.length, saved: 0, open_jobs: items.length, ...overrides }`.
- `makeDecision(overrides)`: `{ job_id: 7, decision: "keep", tracker_status: "saved", decided_at: "2026-12-20T04:00:00Z", left: 0, ...overrides }`.
- Saved rows use `makeJob({ decision: "keep", tracker_status: "saved", decided_at: "2026-12-20T04:00:00Z" })` and the existing `makeJobPage`.

### 14.3 `frontend/src/pages/TodayPage.test.tsx` (new, Agent T2)

Render inside `MemoryRouter` with routes for `/`, `/jobs/:id` and `/saved`.

Roles and names:

| Query | Element |
| --- | --- |
| `getByRole("heading", { level: 1, name: "Today" })` | page title |
| `getByRole("region", { name: "Queue" })` | the queue section |
| `getByRole("article")` | the one card |
| `getByRole("heading", { level: 2, name })` | card title |
| `getByRole("link", { name: "Data Scientist" })`, `href="/jobs/7"` | title link, gets focus after a decision |
| `getByRole("link", { name: "Read the full job" })`, `href="/jobs/7"` | internal link |
| `getByRole("link", { name: "Original posting" })`, `href=url`, `target="_blank"` | external link |
| `getByRole("button", { name: "Keep" })`, `getByRole("button", { name: "Skip" })` | the two keys |
| `getByRole("button", { name: "Undo" })` | undo |
| `getByRole("button", { name: "Try again" })` | retry |
| `getByRole("link", { name: /Saved jobs/ })`, `href="/saved"` | header link |
| `getByRole("status")` text `Loading the queue` | loading line |
| `getByRole("alert")` | load or save error |
| `getByText("3 left")` | counter, one element whose whole text is that |
| `getByText("Tier 1")` | tier tag |

Test ids (only where no role fits; the same three names everywhere):

| `data-testid` | Element | Set by |
| --- | --- | --- |
| `today-live` | the polite live region | `TodayPage` |
| `today-skeleton` | the skeleton wrapper | `TodayPage` |
| `undo-strip` | the strip slot | `UndoStrip` in `ui.tsx` (Agent 0) |

Cases:

1. Loading: `status` has `Loading the queue`; `today-skeleton` is in the DOM.
2. Full card: title heading and link, `Acme Analytics`, `Tier 1`, `Pune`, `Hybrid`, `greenhouse`, `Posted`, the snippet, both links, `3 left`. With `posted_at: null` the label is `Found`. With `workplace: "unknown"` there is no `Workplace` label. With `location_tier: null` there is no `Tier` text. With `match: null` there is no `Match` text.
3. Keep by button: `decideJob` called with `(7, "keep")`; the next title shows; its link `toHaveFocus()`; `today-live` has `Saved Data Scientist. 2 left.`; `undo-strip` has `Saved Data Scientist.`; counter `2 left`; the header link name has `Saved jobs 1`.
4. Keys: `userEvent.keyboard("s")` calls `decideJob(…, "skip")`; `"k"` calls `"keep"`; `"K"` works too.
5. Undo by button and by `"u"`: `undoDecision(7)` called; the first card is back; counter back; focus on its title; `today-live` has `Moved back: Data Scientist. 3 left.`; the strip is empty.
6. Undo waits: `decideJob` returns a deferred promise. Press Keep, then Undo. `undoDecision` is not called yet. Resolve the deferred promise. Then `undoDecision` is called once, and `decideJob.mock.invocationCallOrder[0] < undoDecision.mock.invocationCallOrder[0]`. Repeat with the deferred promise rejected: `undoDecision` is still called after it settles.
7. Shortcuts are ignored: with Ctrl held, with Shift held, while focus is in a text field rendered in the test, while focus is on the header link (outside the queue), and while a `role="dialog"` element is open.
8. `"o"` opens `/jobs/7`.
9. Save fails, backend down: `decideJob` rejects with `apiError("Cannot reach the backend. …", 0)`; the same card is back; `alert` has `Could not save your choice. The backend did not answer.`; `Try again` calls `decideJob` again with the same arguments.
10. Save fails, server answer: `decideJob` rejects with `apiError("Please try again.", 409)`; `alert` has `Could not save your choice. Please try again.` and not `did not answer`.
11. Empty, none: `makeTodayQueue([], { open_jobs: 0 })` shows `No open jobs yet.` and `Go to Runs` to `/runs`.
12. Empty, sorted: `makeTodayQueue([], { open_jobs: 5, saved: 2 })` shows `All caught up.` and links to `/saved` and `/jobs`.
13. End of queue: one item; press Keep; `All caught up.` and `You kept 1 and skipped 0 this visit.`; `Undo` still works.
14. Load error and offline: `getTodayQueue` rejects with `apiError("Cannot reach the backend. Start it with ./jh.ps1 dev or ./jh.ps1 up.", 0)`; `alert` holds the text; `Try again` calls `getTodayQueue` a second time.
15. Refill: 6 items, `left: 30`; after 2 decisions `getTodayQueue` is called again; a returned item with an id already held or decided is not shown twice.
16. No apply wording: every `button` and `link` name on the page fails `/apply|submit|send/i`. (Only controls. The snippet is job text and may say "how to apply".)
17. `swipeOutcome` (from `./swipe`): under the threshold gives `"none"`; past it right gives `"keep"`, left gives `"skip"`; a fast short flick past 48px commits; a mostly vertical move gives `"none"`.

### 14.4 `frontend/src/pages/SavedPage.test.tsx` (new, Agent T2)

- `listTracker` called with `{ tracker_status: "saved", page: 1, page_size: 25 }`.
- `heading level 1 "Saved jobs"`; `getByRole("list")` holds the rows; `link "Data Scientist"` to `/jobs/7`; `getByText("1 saved")`; the date `20 Dec 2026`.
- `button "Remove Data Scientist from saved"` calls `undoDecision(7)`; the row goes; `undo-strip` has `Removed Data Scientist.`; `Undo` calls `decideJob(7, "keep")` after the remove has settled, then `listTracker` a second time.
- Remove fails with status 0: the row is back; `alert` has `Could not remove it. The backend did not answer.`
- Empty: `No saved jobs yet.` and `Go to Today` to `/`.
- Error: `alert` and `Try again`.
- A closed saved job shows `closed`.

### 14.5 `frontend/src/api/client.today.test.ts` (new, Agent T1)

A new file, because `client.test.ts` is not edited. Same fetch stub pattern as `client.test.ts`.

- `getTodayQueue()` calls `/api/today/queue`; `getTodayQueue(20)` calls `/api/today/queue?limit=20`.
- `decideJob(7, "keep")` uses `POST /api/jobs/7/decision`, body `{"decision":"keep"}`, `Content-Type: application/json` and `X-JobHunter: 1`, and returns the parsed `DecisionOut`.
- `undoDecision(7)` uses `DELETE /api/jobs/7/decision` with `X-JobHunter: 1` and returns the parsed `DecisionOut`.
- `listTracker({ tracker_status: "saved", page: 2 })` calls `/api/tracker?tracker_status=saved&page=2`.
- `listJobs({ decision: "none" })` calls `/api/jobs?decision=none`.
- A 409 with `{"detail": "Please try again."}` rejects with that message and `status` 409.

### 14.6 `frontend/src/components/decisions.test.tsx` (new, Agent T1)

- `oneAtATime`: two tasks for one id run in order, the second only after the first settles (deferred promises), also when the first rejects; tasks for two ids do not wait for each other.
- `failText`: status 0 gives `… The backend did not answer.`; status 409 with a message gives that message; an error with no status gives its message.
- `DecisionTag`: null draws nothing; keep shows `Saved`; skip shows `Skipped`.
- `DecisionControl` (client mocked): undecided shows `Not decided yet.` and `Keep`; a click calls `decideJob(7, "keep")` and then shows `Saved on 20 Dec 2026.` with no button. Skipped shows `Skipped on 20 Dec 2026.` and `Move back to Today`; a click calls `undoDecision(7)` and then shows `Not decided yet.` and `Keep`. A failure shows one `alert` with the `failText` words. A job at `applied` shows `In your tracker: applied.` and no button. No control name matches `/apply|submit|send/i` (the line text `In your tracker: applied.` is not a control).

### 14.7 Placement tests (new, Agents J and D)

See 10.4: `JobsPage.decision.test.tsx` (J) and `JobDetailPage.decision.test.tsx` (D).

### 14.8 Backend tests

See `today-swipe-backend.md`, section 10. It is the one list.

## 15. Build order and files

Ownership and the order are in the "Build split" at the top of `today-swipe-backend.md`. In short: Agent 0 first (with the parts below), then Agent T step T1, then wave 2 (with T step T2), then Agent Z. The backend agent works on its own track.

### 15.1 Shared parts Agent 0 builds first, for Today

Agent 0 builds these in wave 1, in its own files. The Today agent uses them and does not write them.

- **Cobalt tokens** in `tokens.css` and the Tailwind mapping (`README.md` sections 3 and 4).
- **`PageHeader`** in `ui.tsx` with `title`, `back`, `meta` and `actions` (`README.md` section 13). Today uses `title`, `meta` and `actions`; Saved uses `back`, `title` and `meta`.
- **`TierTag`** in `ui.tsx`, full and compact (`README.md` section 11.2).
- **`UndoStrip`** in `ui.tsx` (new):

  ```tsx
  UndoStrip({ text, onUndo, alert, onRetry }: {
    text: string | null;          // "Saved Data Scientist."
    onUndo?: () => void;          // draws the Undo button when text is set
    alert?: string | null;        // replaces text and Undo while set
    onRetry?: () => void;         // the Try again button beside the alert
  })
  ```

  Markup: `<div class="undo-strip" data-testid="undo-strip">`, always rendered, `min-height` 44px (48px under 60rem), a `rule` hairline on top. Text mode: `<p>` with the text (`text-ui`, `ink-2`) and `<button class="btn-secondary" type="button">Undo</button>`. Alert mode: `<ErrorBox text={alert} />` and, outside it, `<button class="btn-secondary" type="button">Try again</button>`. Empty mode: the empty slot. No timer. No router import.
- **The date helper** `formatIstParts(iso)` in `ui.tsx` (`README.md` section 17): `{ date: "2 Dec 2026", time: "9:30 am IST" }`.
- **The `kbd` style** in `index.css`: `paper-2` fill, 1px `rule-2` border, `--radius-tag` (4px), the mono face, `text-label`, a 2px bottom border in `rule-2`. Only declared tokens (no key-face token: `README.md` section 3.1 does not declare one).
- Already in Agent 0's list and used here: `.card`, `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.btn-sm`, `.link`, `ExternalLink` text look, `Badge` with `icon`, `Empty` with `hint` and `action`, `ErrorBox`, `Loading`, `Skeleton` and `.skel`, `.ledger`, `.row-link`, `.phone-dock` and `.has-phone-dock`, the `external`, `check-circle`, `slash-circle` and `minus-circle` icons.
- **The rail:** the Today row is a built page now, so it is not muted. No "Phase N" marker anywhere (`README.md` section 12).

If Agent 0 has not built one of these, T asks Agent Z for it in its report and does not write it into a shared file itself.

### 15.2 Step T1 (alone, right after Agent 0)

`types.ts`, `client.ts`, `fixtures.ts`, `client.today.test.ts`, `components/decisions.tsx`, `components/decisions.test.tsx`. Checks: `npx tsc --noEmit`, `npx vitest run src/api/client.today.test.ts src/components/decisions.test.tsx`, and the whole `npm test` once, because `makeJob` changed.

### 15.3 Step T2 (in wave 2)

`pages/TodayPage.tsx`, `pages/SavedPage.tsx`, `pages/TodayPage.css`, `pages/swipe.ts`, their two test files, `App.tsx` (the index route becomes `<TodayPage />`; add `<Route path="saved" element={<SavedPage />} />`; two imports) and `App.test.tsx` (14.1). Checks: `npx tsc --noEmit`, `npx vitest run src/pages/TodayPage.test.tsx src/pages/SavedPage.test.tsx src/App.test.tsx`.

Other wiring:

- `navItems.ts` (Agent 0): no new row.
- `PlaceholderPage.tsx`: unchanged. Its Today use goes away.

## 16. Later (a place is kept, nothing is built now)

- **Phase 2:** score first in `queue_order()`; the Match figure and Why it matched (5.3); a daily cap in `config/today.yaml` and the words `N left today`; Up next may show the score.
- **Phase 4:** Saved becomes the Tracker's first column; `/saved` redirects there. Today adds a second region: follow-ups due. `DecisionControl` grows into the tracker status select.
- **A skip reason** (wrong city, too senior) to teach the score. Optional, one tap.
- **The rail's right-edge slot** shows the `left` count on the Today row.
- **A setting to turn off the letter shortcuts.**
- **Undo of older decisions on Today** (more than the last one).

## 17. Risks

1. **Single-letter shortcuts (WCAG 2.1.4).** Scoped to the body and the queue (6.2). If they get in a screen-reader user's way, a Settings switch is needed (Later).
2. **Swipe cannot be tested well in jsdom.** The maths is a pure function with unit tests. The gesture needs one manual check on a phone.
3. **`matchMedia` does not exist in jsdom.** The page uses `window.matchMedia?.(…)` and treats a missing one as reduced motion.
4. **Optimistic writes and refill can race.** The refill may return a job whose decision is still in flight. The page drops any id it holds or decided this visit. `oneAtATime` keeps POST and DELETE for one job in order.
5. **This feature edits tests.** `App.test.tsx` on the frontend; `test_db.py` and `test_jobs_api.py` on the backend. The Lead allowed these three. All other tests are new files.
6. **The shell plan expects Today to be a placeholder.** `shell.md` sections 5.1, 5.5, 7 and 9 show it so. This plan wins for the Today row, as section 15.1 says.
7. **`jobs.md` section 9 and `README.md` section 26 say Today reuses the job line as rows.** This plan replaces that with one card. The ledger is used on Saved instead.
8. **Migration 0004 needs 0003 committed first**, and the backend QC now running must finish.
9. **The first visit may show a large number** (for example `340 left`). It is true. Phase 2's score and cap fix it. Until then the tier order puts the closest jobs first.
10. **Only the last decision can be undone on Today.** An older slip uses the Jobs filter, the Job detail control or the Saved page.
11. **The phone dock** can sit under the iOS safe area. `.phone-dock` handles the inset. There is no text field on this page, so the keyboard does not cover it.
12. **"Keep" on the key, "Saved" on the list.** The strip text (`Saved {title}.`) links the two words. The Lead chose "Keep".
13. **Fonts** depend on the owner. Until then the system font is used and the layout holds.
14. **Nothing here was rendered.** The build needs a real look at 1280 and 390, light and dark, and with reduced motion on.
15. **J and D get two small asks** (10.4) that are not in `jobs.md` or `job-detail.md`. The Lead adds them to their task cards; until then they would build without them.
