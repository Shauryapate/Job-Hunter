# Runs: redesign plan

Screens: the Runs list (`/runs`) and the Run detail (`/runs/:id`).
Depth: full redesign, app screen. The shell stays. Routes, handlers and test hooks stay.
Theme: Cobalt lends palette, faces, radius and surfaces only. No ASCII field, no hero, no keycap ornament past what the shared button decides.

Picks row for this screen:
`Screen · run ledger table with a start-run header, and a run page with a stat strip and a company log · states: loading, empty, error, full`

## 1. What the owner does here

The owner comes here to answer one question: did the search run today, and did it find anything.
They also start a run by hand, and open one run to see which companies failed and why.

## 2. What reads as generated today

| What | Where | Gate |
| --- | --- | --- |
| Eight equal grey stat tiles in a 2 by 4 grid, number over label | `RunDetailPage.tsx:10-17`, `:84-93` | app screens: "not four stat cards"; no hairline stat row (craft 3) |
| Every section is the same white card, border and shadow together | `index.css` `.card`, used at `RunsPage.tsx:51,68`, `RunDetailPage.tsx:68,95,110,149` | F24, F7, 9 |
| White cards on a tinted page | `index.css` body `bg-slate-50` under `.card` `bg-white` | craft 3, surface ladder |
| Each run is its own card in a list. The data is columns | `RunsPage.tsx:66-82` | app screens: tables before cards |
| A table inside a card | `RunDetailPage.tsx:110-147` | craft 9: no outer border or card on a table |
| Filled pill badges in five stock tints | `ui.tsx:73-82`, `.chip` | Cobalt: status is text with one icon, never a filled chip, never a pill |
| Stock Tailwind indigo and slate as literal classes, no tokens | all three files | Floor 1 (48). Indigo is a framework default, not a brand |
| Controls at 44px tall everywhere | `index.css` `.btn` | 39b: app controls are 32 to 40px with a 44px hit target |
| Figures do not line up, no tabular numerals | both pages | F6 |
| Loading is bare text with three dots, no shape of what is coming | `ui.tsx:65-67` | app screens: four states |
| Bulleted error list, three-dot text, plain "Back" link in indigo | `RunDetailPage.tsx:61,154` | reads as a default |
| Narrow `max-w-4xl` container squeezes a 7 column table | `Layout.tsx:111` | app screens: a table may run wide |

What works and stays: the plain wording, India time on every date, the per-company table, and the "still going" notice.

## 3. Signature

**The run line.** One ruled line per run: a status word with its icon, the start time in India time, how long it took, what started it, and the result sentence ("6 new, 1 updated, 2 closed, 2 companies").
The list page is a ledger of run lines. The run page uses the same grammar one level down: one ruled line per company.
The owner should remember this screen as "the log I read top to bottom in five seconds".

## 4. Rules for the whole screen

- **Accent (cobalt) marks only:** the Run now button, the running state (status word, the "still going" strip, the running row's wash), the focus ring, and a link underline on hover. The active "Runs" item in the shell is the current selection.
- **State colours** are tokens the system must add (`--color-ok`, `--color-warn`, `--color-error`). Never colour alone: every status is an icon plus a word. Each status has its own icon shape (check, warning triangle, cross, progress ring, slashed circle). No dots.
- **Surfaces:** no cards on this screen. Whitespace, then hairlines (`--color-rule`), then one tinted well for empty states. One accent wash for the running state.
- **Type:** h1 in the display face 600, about 24px. h2 about 18px. Table text 14px on desktop. Table heads and labels 13px, muted, sentence case, not tracked, never mono. Figures use `tabular-nums`.
- **Mono (the outlier face)** is only for values a machine made: company slug, source kind, error kind.
- **Motion:** only the small spinner on the running state, and colour steps on hover. The spinner stops under reduced motion (a still ring). No row reveal, no skeleton shimmer.
- **One DOM for all widths.** Phone layouts are CSS only. Never render a desktop copy and a phone copy of the same text (the tests use `getByText` and would find two).

## 5. Runs list (`/runs`)

### Regions, top to bottom

1. **Page header** (shared page header). Left: `h1` "Runs". Right: the start-run group.
   - Checkbox row: native checkbox, 16px box, `accent-color` from the accent token. Label text stays "Dry run (look, but save nothing)". The row is 44px tall for the hit target. Text 14px.
   - **Run now**: the one filled primary. 36px tall, 16px side padding, 44px hit target through a pseudo element. A small play icon leads the label. While the request is in flight the icon becomes a spinner, the label stays "Run now", the width does not change, and the button is disabled (opacity 0.55, `not-allowed`, the native attribute). `type="button"` stays.
   - Order: checkbox first, then the button, so the option is set before the action.
2. **Start error line.** Directly under the header. The shared inline alert (`role="alert"`), full width. Shows the server text, for example "A run is already in progress."
3. **The run ledger.** A real `<table>`, full width, no card, no outer border, horizontal hairlines only. This is a table, not a list.

### Columns (desktop, in order)

| # | Head | Width | Content | Notes |
| --- | --- | --- | --- | --- |
| 1 | Status | 10rem | status icon + word (`running`, `ok`, `partial`, `failed`, `abandoned`). A neutral outlined tag "dry run" after it when the run was dry | `running` in accent, `failed` in error colour, `partial` icon in warn colour with ink word, `ok` in ink-2 with a check, `abandoned` muted |
| 2 | Started | 15rem | the link, text is the India start time, weight 500, ink | the only link in the row. It fills the cell and is 44px tall. Underline in `--color-rule-2`, cobalt on hover |
| 3 | Took | 7rem | duration, for example "1 min 5 s" | alone in its cell. Empty while running |
| 4 | Trigger | 7rem | `schedule`, `manual` or `cli`, ink-2 | moves out of the result sentence into its own column |
| 5 | Result | rest | the sentence "6 new, 1 updated, 2 closed, 2 companies" | flat text in one element, tabular numerals. See section 8 for why it is not split into number columns |

- Row height 44px. Row hover: one step to `--color-paper-2`.
- A row whose status is `running` sits on `--color-accent-wash`.
- Newest first, as the API sends it. The API returns at most 50 runs, so there is no pagination.
- No filters today. A filter row has a reserved place between the header and the table (section 9).

### Wireframe, desktop 1280

```
+----------+------------------------------------------------------------------------------+
| JobHunter|  Runs                          [ ] Dry run (look, but save nothing) [> Run now]|
|          |                                                                              |
| Today    |  Status          Started                    Took       Trigger  Result       |
| Jobs     |  ------------------------------------------------------------------------   |
| Tracker  |  (o) running     16 Dec 2026, 9:00 am IST              schedule 2 new, 0 upd |  <- accent wash
| Companies|  ------------------------------------------------------------------------   |
| Analytics|  (v) ok          15 Dec 2026, 9:30 am IST   1 min 5 s  manual   6 new, 1 upd |
| Coach    |  ------------------------------------------------------------------------   |
| Resume   |  (!) partial     14 Dec 2026, 9:00 am IST   2 min 12 s schedule 3 new, 0 upd |
|[Runs]    |  ------------------------------------------------------------------------   |
| Settings |  (v) ok [dry run] 13 Dec 2026, 6:41 pm IST  48 s       manual   4 new, 0 upd |
|          |  ------------------------------------------------------------------------   |
|          |  (x) failed      13 Dec 2026, 9:00 am IST   9 s        schedule 0 new, 0 upd |
+----------+------------------------------------------------------------------------------+
```

(The sample rows above show the layout only. The build shows real rows from the API.)

### Wireframe, phone 390

```
+--------------------------------------+
| [=] JobHunter                        |
+--------------------------------------+
| Runs                                 |
| [ ] Dry run (look, but save nothing) |
| [>          Run now               ]  |   44px tall, full width
| ------------------------------------ |
| (v) ok                    1 min 5 s  |
| 15 Dec 2026, 9:30 am IST             |   the link, 16px, 500
| manual  6 new, 1 updated, 2 closed,  |
|         2 companies                  |
| ------------------------------------ |
| (!) partial              2 min 12 s  |
| 14 Dec 2026, 9:00 am IST             |
| schedule  3 new, 0 updated, ...      |
| ------------------------------------ |
```

Under 60rem each table row restacks as a block with CSS grid:
line 1 status (left) and took (right), line 2 the start time link, line 3 trigger then the result sentence.
The table head is hidden from sight but stays for screen readers. The button and the checkbox row go full width, and the button is 44px tall.

## 6. Run detail (`/runs/:id`)

### Regions, top to bottom

1. **Back link.** "Back to runs", a quiet text link, 14px, 44px hit target. No arrow glued to the text.
2. **Run header.** No card.
   - Line 1: `h1` "Run 11". After it, outside the `h1`: the status icon and word, then neutral outlined tags for the trigger (`manual`) and, when true, `dry run`.
   - Line 1, right side (desktop only): the running notice. `role="status"`, text "This run is still going. The page updates by itself.", a small spinner before it, on the accent wash. It sits on the right so the page does not jump when it goes away. On a phone it is its own line under the tags.
   - Line 2: the sentence "Started 15 Dec 2026, 9:30 am IST, finished 15 Dec 2026, 9:31 am IST (1 min 5 s)". Flat text in one element, ink-2, tabular numerals.
   - Line 3, only when the run was limited: "Only: acme-analytics, beta-labs".
3. **Totals** (`section aria-label="Totals"`). One ruled strip, not tiles. A `<dl>`: each stat is a figure (display face 600, about 24px, tabular) over its label (13px, muted). Siblings part with a vertical hairline. No icon, no box, no trend arrow.
   - Order, in three groups with a wider seam between groups: **companies, failed** | **read, kept** | **new, updated, closed, merged**.
   - The labels and figures are the same eight as today. Only the order changes ("failed" moves next to "companies", because it counts failed companies).
   - The "failed" figure turns the error colour only when it is above 0.
4. **Two short lists, side by side.** A vertical hairline between them. No cards.
   - **By source** (`h2`). One ruled line per source: the shared source tag (same mark as on the job row), then the sentence "20 read, 4 new, 2 closed" in one element. Empty: "Nothing yet."
   - **Errors** (`h2`). One ruled line per error, flat text "beta-labs: http_404" in mono, an error icon before it. No bullets. Empty: "No errors." as one muted line.
5. **Companies** (`h2`). The company log: a real `<table>`, full width, no card, horizontal hairlines only. The head sticks to the top on desktop while the owner scrolls a long run.

### Company log columns (desktop, in order, heads unchanged)

| # | Head | Width | Content | Notes |
| --- | --- | --- | --- | --- |
| 1 | Company | rest, at least 14rem | slug, mono, ink | the slug is the only text in the cell |
| 2 | Source | 9rem | source kind or "-" | mono, ink-2 |
| 3 | Result | 13rem | icon + `ok`, `failed` or `skipped`, then " (error kind)" when there is one | failed in error colour, skipped muted. Full cell text stays "failed (http_404)" |
| 4 | Read | 4.5rem | number | right aligned, tabular |
| 5 | Kept | 4.5rem | number | right aligned |
| 6 | New | 4.5rem | number | right aligned |
| 7 | Closed | 4.5rem | number | right aligned |

- Row height 36px (rows hold no controls). A zero is drawn muted so real numbers stand out. The "0" text stays.
- Order as the API sends it. No sort or filter today.
- While the run is running, new rows simply appear on the 3-second refresh. Nothing flashes, and the skeleton is not shown again.

### Wireframe, desktop 1280

```
+----------+------------------------------------------------------------------------------+
| JobHunter|  Back to runs                                                                |
|          |                                                                              |
| Today    |  Run 11  (v) ok  [manual]                 (o) This run is still going. The   |
| Jobs     |                                               page updates by itself.        |
| Tracker  |  Started 15 Dec 2026, 9:30 am IST, finished 15 Dec 2026, 9:31 am IST (1 min 5 s)
| Companies|  ------------------------------------------------------------------------   |
| Analytics|   2        | 0      ||  30    | 10    ||  6    | 1       | 2      | 0         |
| Coach    |  companies | failed ||  read  | kept  ||  new  | updated | closed | merged    |
| Resume   |  ------------------------------------------------------------------------   |
|[Runs]    |  By source                          |  Errors                                |
| Settings |  greenhouse  20 read, 4 new, 2 closed|  (x) beta-labs: http_404              |
|          |  ----------------------------------- |  ----------------------------------   |
|          |                                                                              |
|          |  Companies                                                                   |
|          |  Company            Source      Result              Read  Kept   New Closed  |
|          |  ------------------------------------------------------------------------   |
|          |  acme-analytics     greenhouse  (v) ok                20     6     4      1  |
|          |  ------------------------------------------------------------------------   |
|          |  beta-labs          -           (x) failed (http_404)  0     0     0      0  |
+----------+------------------------------------------------------------------------------+
```

(The running notice shows only while the status is `running`. It is drawn here to show its place.)

### Wireframe, phone 390

```
+--------------------------------------+
| [=] JobHunter                        |
+--------------------------------------+
| Back to runs                         |
| Run 11                               |
| (v) ok  [manual]                     |
| Started 15 Dec 2026, 9:30 am IST,    |
| finished 15 Dec 2026, 9:31 am IST    |
| (1 min 5 s)                          |
| ------------------------------------ |
|  2       | 0      | 30     | 10      |
| companies| failed | read   | kept    |
| ------------------------------------ |
|  6       | 1      | 2      | 0       |
|  new     | updated| closed | merged  |
| ------------------------------------ |
| By source                            |
| greenhouse  20 read, 4 new, 2 closed |
| ------------------------------------ |
| Errors                               |
| (x) beta-labs: http_404              |
| ------------------------------------ |
| Companies                            |
| acme-analytics                (v) ok |
| greenhouse  20 read 6 kept 4 new     |
|             1 closed                 |
| ------------------------------------ |
| beta-labs       (x) failed (http_404)|
| -           0 read 0 kept 0 new ...  |
+--------------------------------------+
```

Under 60rem:
- The stat strip becomes 4 columns by 2 rows (4 + 4, no orphan). The hairline pattern resets for the new column count.
- By source and Errors stack. DOM order equals reading order at every width: header, totals, by source, errors, companies.
- Each company row restacks as a block. Line 1: slug (left) and result (right). Line 2: source, then the four counts with their words ("20 read", "6 kept", "4 new", "1 closed"). The words come from CSS (`td::after` reading a `data-label`), never from extra DOM text. The Company and Result cells get no label.
- The table head is hidden from sight but stays for screen readers. No sticky head on a phone.

## 7. States

| Region | Loading | Empty | Error | Full |
| --- | --- | --- | --- | --- |
| Runs list | Logic exists. Keep `<Loading what="runs" />` (`role="status"`) as a small muted line. Under it draw 6 skeleton rows in the shape of the table. The skeleton is `aria-hidden`, has no text and no role | Logic exists. One tinted well (`--color-paper-2`, no border) with the line "No runs yet. Press Run now to look for jobs." The action is the Run now button in the header. No second button | Logic exists. The shared inline alert, in the table's place | The ledger |
| Start a run | Logic exists (`busy`). Spinner in the button's icon slot, button disabled | none | Logic exists (`startError`). Inline alert under the header | Goes to the new run page |
| Run detail, first load | Logic exists. Keep `<Loading what="the run" />`. Under it a skeleton: a title bar, the 8 stat strip, 5 table rows. `aria-hidden` | none | Logic exists: "Not found", or "This run link is not valid." Inline alert under the Back link. The Back link is the way out | The run page |
| Run detail, running | Logic exists. Refresh every 3 seconds with no skeleton. The notice and the spinner show the state | By source: "Nothing yet." Companies: "No companies checked yet." Errors: "No errors." Each is one muted line under its `h2` | Logic exists. A failed refresh shows the alert above the header. The last good data stays on screen | Numbers change in place. Tabular numerals and fixed column widths stop any jump |

Not built, because the app has no logic for it today (listed for the owner):
- A retry button on a failed load.
- Refresh of the list page while a run is running (today the row says "running" until a reload).
- Clearing a refresh error once a later refresh works (today the alert stays).
- A progress figure ("12 of 80 companies") and a "last updated" time.
- A way to stop a run.

## 8. What must stay (tests pass with no test edits)

`getByText` matches the text that sits directly in ONE element. So several sentences must stay flat in one element, with no `<span>` around the numbers. That is why the result is a sentence and not four number columns.

### RunsPage (`frontend/src/pages/RunsPage.tsx`)

| Keep | Line | Test query |
| --- | --- | --- |
| `export const RUN_TONE` (read by `RunDetailPage.tsx:6`) | 7 | import |
| `listRuns()` effect, `runNow` handler, `startRun({ dry_run })`, `navigate('/runs/' + id)` | 24-46 | `expect(api.startRun).toHaveBeenCalledWith({ dry_run: false })`, `{ dry_run: true }`, `findByText("Run detail page")` |
| `h1` with exactly "Runs", shown at first paint, nothing else inside it | 50 | `getByRole("heading", { level: 1, name })` (`App.test.tsx:50`) |
| One button named exactly "Run now", `type="button"`, `disabled={busy}`, `onClick={runNow}`. Icons `aria-hidden`. No second "Run now" anywhere | 52-54 | `findByRole("button", { name: "Run now" })`, `getByRole("button", { name: "Run now" })` |
| Checkbox inside its label, label text "Dry run (look, but save nothing)" | 55-58 | `findByRole("checkbox", { name: /Dry run/ })` |
| Start error in `ErrorBox` (`role="alert"`) | 60 | `findByRole("alert")` has "A run is already in progress." |
| `<Loading what="runs" />`, the only `role="status"` while loading | 62 | `getByRole("status")` has "Loading runs" |
| List error in `ErrorBox` | 63 | `findByRole("alert")` has "Cannot reach the backend." |
| Empty text "No runs yet. Press Run now to look for jobs." in one element | 64 | `findByText(/No runs yet/)`, `findByText(/No (jobs|companies|runs)/)` (`App.test.tsx:51`) |
| One link per row, `to={'/runs/' + r.id}`, name is `formatIst(r.started_at)`. No other link may carry the start time | 73-75 | `findByRole("link", { name: /15 Dec 2026, 9:30 .*IST/i })`, `toHaveAttribute("href", "/runs/11")` |
| Duration alone in its own element, once | 76 | `getByText("1 min 5 s")` |
| Sentence "{new} new, {updated} updated, {closed} closed, {companies} companies" flat in one element | 78 | `getByText(/6 new, 1 updated, 2 closed, 2 companies/)` |
| Status word, "dry run" text, trigger word, `key={r.id}` | 68-78 | content |

### RunDetailPage (`frontend/src/pages/RunDetailPage.tsx`)

| Keep | Line | Test query |
| --- | --- | --- |
| `export const POLL_MS = 3000` and the `pollMs` prop | 8, 19 | `<RunDetailPage pollMs={pollMs} />` |
| First load effect, `getRun(num)`, "This run link is not valid." | 27-44 | `expect(api.getRun).toHaveBeenCalledWith(11)` |
| Polling effect, runs only while `status === "running"` | 47-56 | `getRun.mock.calls.length` checks, `toHaveBeenCalledTimes(1)` |
| Link `to="/runs"` with text "Back to runs" | 61-63 | wiring |
| `<Loading what="the run" />`, the only `role="status"` while loading | 64 | `getByRole("status")` has "Loading the run" |
| `ErrorBox` | 65 | `findByRole("alert")` has "Not found" |
| `h1` with exactly "Run {id}". Status and tags sit outside the `h1` | 69 | `findByRole("heading", { level: 1, name: "Run 11" })` (also `App.test.tsx:57`) |
| Status, "dry run" and trigger texts | 71-73 | content |
| `<p role="status">` "This run is still going. The page updates by itself." in one element, only while running, only once | 75 | `findByText(/still going/)`, `queryByText(/still going/)` |
| "Started {time}" and the time flat in one element. Do not split into `dt` and `dd` | 76-80 | `getByText(/Started 15 Dec 2026, 9:30 .*IST/i)` |
| "Only: a, b" line | 81 | content |
| `section aria-label="Totals"` and the eight labels: companies, read, kept, new, updated, closed, merged, failed | 84-92 | aria label, figures |
| `h2` "By source", "Nothing yet.", and "{fetched} read, {new} new, {closed} closed" flat in one element, `key={kind}` | 96-105 | `getByText(/20 read, 4 new, 2 closed/)` |
| `h2` "Companies" and "No companies checked yet." | 111, 113 | `findByText("No companies checked yet.")` |
| A real table with `td` cells. Heads: Company, Source, Result, Read, Kept, New, Closed. Slug alone in its cell. Result cell text `status` + ` (error_kind)`. `c.kind ?? "-"`. `key={c.slug}` | 116-144 | `getByRole("cell", { name: "acme-analytics" })`, `getByRole("cell", { name: "failed (http_404)" })` |
| `h2` "Errors", "No errors.", and "{slug or run}: {kind}" flat in one element | 150-158 | `getByText("No errors.")`, `getByText("beta-labs: http_404")` |

### Shared pieces this screen reads

- `frontend/src/components/ui.tsx:14` `formatIst`, `:20` `formatDuration` (do not change the date format, no "today" or "2 h ago"), `:54` `ErrorBox` with `role="alert"`, `:65` `Loading` with `role="status"` and the text "Loading {what}", `:69` `Empty`, `:73` `Badge` (keep the `tone` prop names so `RUN_TONE` still works; change only what it draws).
- `frontend/src/App.tsx:61-62` routes `runs` and `runs/:id`. `frontend/src/components/navItems.ts:16` the Runs nav item.
- `frontend/src/pages/CompaniesPage.tsx:256-257` "Check now" lands on `/runs/:id` with `only` set. The "Only:" line serves it.

## 9. Places kept for later (not drawn now)

- **Filter row** between the list header and the table: status, trigger, dry run. State in the URL.
- **Cost and AI calls.** `llm_calls` and `cost_inr` are already in the data but not shown. Place: two more stats at the end of the totals strip, and a last column in the ledger, when Phase 2 makes them non-zero.
- **Why jobs were skipped.** `skipped_role`, `skipped_location`, `skipped_invalid`, `skipped_expired`, `unchanged`, `reopened`. Place: a disclosure line right under the totals strip, between "read" and "kept".
- **New jobs by tier.** A tier 1, 2, 3 split of the "new" figure, using the shared tier tag. Place: under the totals strip.
- **Scoring step** (Phase 2): a "scored" stat, and a link from a finished run to the Today page. Place: the right side of the run header, where the running notice sits while a run is going.
- **Links out of the log:** slug to the company, "6 new" to the Jobs list filtered by run. Needs new wiring.
- **Question Inbox:** an error line can link to its question. Place: the end of the error line.
- **Schedule note** ("Next run 9:00 am IST") in the list header, left of the checkbox.
- Owner items from section 7: retry, list refresh, progress, stop a run.

## 10. Shared parts this screen needs from the system

- Page header: title left, actions right, stacks under 60rem.
- Data table: ruled, dense, sentence-case heads, optional sticky head, right-aligned number columns, phone restack with CSS labels.
- Status mark: icon plus word. Tones for ok, partial or warn, failed, running, abandoned or skipped. Fed by the existing tone names.
- Neutral outlined tag (dry run, trigger). Source tag (shared with the job row). Tier tag (later).
- Stat strip: a `dl` with hairline dividers and tabular figures.
- Inline alert (the new look of `ErrorBox`). Loading line plus skeleton rows. Empty well.
- Primary button with an icon slot that can hold a spinner. Checkbox row. Text link.
- Tokens: the Cobalt set, plus `--color-ok`, `--color-warn`, `--color-error` and their washes, `--color-accent-wash`, a tabular numerals utility, the mono outlier face.
- Inline SVG icons: check, warning, cross, progress ring, slashed circle, play. All `aria-hidden`.
- A wider container for table screens (about 72rem). Today it is `max-w-4xl` in `Layout.tsx:111`.
- A decision on dark mode. The app follows the system setting today. Cobalt is a light theme.

## 11. Files the build step would touch

- Edit: `frontend/src/pages/RunsPage.tsx`, `frontend/src/pages/RunDetailPage.tsx`.
- Shared, owned by the system step: `frontend/src/components/ui.tsx`, `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/components/Layout.tsx`.
- No test file is edited. No file is deleted. No route changes.

## 12. Risks

1. Wrapping a number in a `<span>` inside any sentence in section 8 breaks a test. Keep those sentences flat.
2. Any second copy of a tested text breaks a test (a "latest run" banner, a phone copy of a row, a second "Run now").
3. A skeleton with `role="status"` or with text breaks the loading tests.
4. Changing `display` on table parts for the phone layout can drop table meaning in some browsers. Add matching `role` attributes (`table`, `row`, `cell`, `columnheader`) when restacking. The cell names must stay exact.
5. A sticky table head does not work inside an `overflow-x-auto` wrapper. Drop the wrapper on desktop.
6. The 7 column table needs the wider container. If the shell keeps `max-w-4xl`, the Result column wraps.
7. Cobalt has no ok, warn or error colours. They must be added and checked for contrast (4.5:1 for text).
8. The fonts and icon set are not approved yet. This plan works with the system font stack and inline SVG, so it does not wait on that answer.
9. Existing behaviour that may look like a design fault after the redesign: the list does not refresh while a run is going, and a refresh error stays after a later refresh works. Both are logic, listed for the owner, not fixed here.
