# Jobs list: redesign plan

Screen: `/jobs`. File: `frontend/src/pages/JobsPage.tsx`.
Depth: full redesign, app screen, inside the shell it has. Routes, handlers, labels and test hooks stay.
Theme: Cobalt lends palette, faces, radius and surfaces only. No ASCII field, no hero, no marketing parts.
This is a plan. Nothing is built yet. `sloplint` was not run in this step (no node in the planning step).

```
- Redesign  · full · 1 app screen (/jobs)
- Before    · a stack of equal white cards: an add card, a filter card, then one card per job; three filled buttons at once; pill badges; no tier shown. The filters, the paging and the add form work well and stay
- Keeps     · every link, form, field, handler, label, role and text listed in section 8
- Files     · edit: frontend/src/pages/JobsPage.tsx · needs from the system: index.css tokens, ui.tsx parts, a wider container · create: none · delete: none · tests: not edited
- Screen    · job ledger (a ruled list drawn as a table) under a two-row filter bar, with an add-a-job disclosure in the header · states: loading, refetch, empty, error, full
- Signature · the job line, led by its tier mark
```

## 1. What the owner does here

The owner comes here to scan the open jobs fast and open the ones worth reading.
They narrow the list with search and five filters, page through it, and sometimes add a job by hand that the runs did not find.

Order of use: scan the rows (every visit), change a filter (often), page (often), add a job (rare).
The layout follows that order. The list leads. Add a job is one button in the header, not the first block on the page.

## 2. What reads as generated today

| What | Where | Hallmark rule |
| --- | --- | --- |
| One bordered, shadowed, rounded card per job. 25 cards in a column | `JobsPage.tsx:13`, `index.css:18` (`.card` has a border and a shadow) | App screens: tables before cards. F24: a border or a shadow, never both |
| Everything is the same card: add panel, filter form, each job, the empty line. No lead, no order | `JobsPage.tsx:72,180,13`, `ui.tsx:70` | Surface ladder (craft 3): white cards on a tinted page |
| Three filled indigo buttons can show at once: Search, the chosen add mode, Add job | `JobsPage.tsx:76,79,107,189` | F4: one filled primary a page |
| The add-mode toggle uses the primary fill to show "chosen" | `JobsPage.tsx:76-81` | accent is for the primary action; Cobalt: options are keys on a tray, the chosen one pressed |
| Filled pill badges (blue workplace, slate closed) and pill chips for the source | `JobsPage.tsx:22-27`, `ui.tsx:73-82`, `index.css:39` | Cobalt: status is text with one icon, never a filled chip; never a pill |
| Every title is an underlined stock indigo link. 25 accent links a page | `JobsPage.tsx:15,114` | Floor 1 and gate 48 (no tokens, literal palette classes); gate 23 (accent is a signal, under 5%) |
| Stock `slate-*` and `indigo-*` classes, system font, no tokens | whole file, `index.css:9-45` | Floor 1, gate 48. A framework default is not a brand |
| All controls are 44px tall, the marketing size | `index.css:21,33` | 39b: app controls 32 to 40px with a 44px hit target |
| Loading is one bare line of text. No skeleton | `JobsPage.tsx:221`, `ui.tsx:65-67` | App screens: a skeleton in the shape of what is coming |
| The filter grid is 2 + 2 + 1 at tablet width | `JobsPage.tsx:193` | F20: no orphan on a last row |
| Previous and Next sit at the two far edges with the page text in the middle | `JobsPage.tsx:234-244` | centre-biased default (6b); long pointer travel |
| The tier is in the data (`JobOut.location_tier`) but the row does not show it. The row is a generic card with no object of its own | `JobsPage.tsx:11-33`, `types.ts:124` | App screens: the signature is owed |
| Add a job is the first block on the page, above the filters and the list | `JobsPage.tsx:177` | the rare action leads the screen |
| Three typed dots in "Loading jobs..." and "Adding..." | `ui.tsx:66`, `JobsPage.tsx:108` | craft 6: a true ellipsis |

What works and stays: the filter set, native selects, the paging logic, the two ways to add a job, the plain wording, one DOM for all widths.

## 3. Signature

**The job line, led by its tier mark.**
Each job is one ruled line. It opens with the tier numeral in a small cut-corner mark. Then the title over the company, the place over the workplace, the source, and the date found.
The owner should remember the screen as "the column of 1s, 2s and 3s down the left edge, next to the titles".
The tier is the thing this app knows that a job board does not: how close to home the job is.

The tier mark:
- A 28px square mark with the numeral 1, 2 or 3. Display face, weight 600, tabular. Cut on two corners where the browser supports it (the Cobalt cut), 6px radius otherwise.
- Rank is shown by weight, never by hue, and never by the accent.
  - Tier 1: solid `--color-ink` fill, numeral in `--color-paper`.
  - Tier 2: `--color-paper-3` fill, numeral in `--color-ink`.
  - Tier 3: no fill, 1px `--color-rule-2` edge, numeral in `--color-muted`.
  - No tier (`location_tier` is null): the cell is empty. No dash, no "n/a".
- Markup: `<span class="tier" data-tier="1" title="Tier 1"><span class="sr-only">Tier </span>1</span>`. Screen readers hear "Tier 1".
- This must be the same part the Job detail plan calls the tier tag. That plan shows the full word ("Tier 1") with an ink border for tier 1. The system step must settle one version. I ask for the solid fill on tier 1, because in a column of 25 rows the 1s must be found at a glance.

## 4. Rules for the whole screen

- **Accent (cobalt) marks only:**
  1. the one filled primary: `Add a job` in the header when the panel is closed, `Add job` inside the panel when it is open;
  2. a filter that is set to something other than its default (accent edge and `--color-accent-wash` fill on that select or on the search field);
  3. the focus ring;
  4. the underline of a hovered title link.
  "Jobs" as the current page in the shell nav is the shell's use. Nothing else is cobalt: no tier, no tag, no icon, no heading.
- **Surfaces:** no cards in the list. Whitespace, then hairlines (`--color-rule`) between rows. The filter bar sits on the paper with no box. The open add panel is the only bordered panel (1px rule, no shadow). The empty state is the shared tinted well.
- **Type:** `h1` in the display face, 600, the system's page-title step (about 24px). Job titles in the display face, 500, 16px, `--color-ink`. Second lines and cells in the body face at the system's small step (13 or 14px), `--color-ink-2`. Column heads and field labels 13px, `--color-muted`, sentence case, not tracked, never mono. Figures and dates use `tabular-nums`.
- **Controls:** one size. 36px tall on desktop, 44px under 60rem and on coarse pointers. Every control has a 44px hit target (a pseudo element on buttons; the label plus field block for selects). Inputs match the button beside them. Disabled uses three channels: opacity 0.55, `cursor: not-allowed`, the native attribute.
- **Buttons:** `Search`, `Previous`, `Next` are secondary keys (key face, hairline edge). No arrows typed into the text.
- **Motion:** colour steps on hover only. The skeleton is still. Nothing moves on load.
- **One DOM for all widths.** Phone layouts are CSS only. Never render a desktop copy and a phone copy of the same text. The tests use `getByText`, `getByRole("list")` and `getByRole("button", { name: "Next" })` and would find two.
- **No "Apply" or "Send" control anywhere.** The app never applies. The row opens the job page and nothing else.

## 5. The new composition

Regions, top to bottom.

### 5.1 Page header

- Left: `h1` "Jobs". Text only. No count and no tag inside the `h1`.
- Right: the `Add a job` control. It is the `<summary>` of the same `<details>` the page has today, drawn as the filled primary key, 36px, with a small plus icon (inline SVG, `aria-hidden`) before the text. The default disclosure triangle is hidden by CSS.
- When the panel is open (`details[open]`), CSS turns the summary into a quiet pressed key (key face, inset shadow, ink text). The filled primary is then `Add job` inside the panel. So one filled primary shows at any time, with no new logic.
- How the summary sits on the title row while the panel opens full width below: the header is a two-row grid. The `h1` takes row 1, column 1. The `<details>` spans both rows and the full width. Its summary is `width: fit-content; margin-left: auto` and has the height of row 1. The form is row 2. The `h1` and the summary do not overlap, because one is left and one is right.

### 5.2 Add a job panel (open state)

A bordered panel under the title row, full width, 16px padding (24px on desktop). It pushes the filter bar down. It is a disclosure, not a modal.

Inside, top to bottom:

1. **Mode switch.** The group "How to add" stays (`role="group"`, `aria-label="How to add"`). It becomes a segmented control: a sunken tray (`--color-paper-3`, 40px tall, 2px padding) with two 36px keys, `From a link` and `Paste the text`. The chosen key is pressed (key face, inset shadow, ink text, weight 500). The other is flat on the tray in ink-2. No accent fill. `aria-pressed` stays as the state.
2. **Fields.** Label above each field, 6px gap. The label text is exact and holds nothing else (no "required" word inside the `<label>`).
   - Link mode: one field, `Link to the job`, `type="url"`, capped at 36rem wide.
   - Text mode, desktop: two columns. Left column (about 22rem): `Job title`, `Company`, `Location (optional)`, `Link to the job (optional)`. Right column (the rest): `Job text`, a textarea that is as tall as the left column (min 160px, `resize: vertical`).
   - Text mode, phone: one column in the same order.
   - DOM order in text mode becomes: Job title, Company, Location (optional), Link, Job text. Today the link input comes last. Moving the textarea block after the link label keeps the link input as one element in one stable place, so its value still survives a mode switch. This makes tab order match what the eye sees. It is a markup move inside `AddJobPanel`, not a logic change.
3. **Action row.** `Add job`, the filled primary, 36px, left. While busy the text is "Adding…", the button is disabled and its width does not change (reserve the wider label's width).
4. **Result line.** Beside the button on desktop, under it on phone. It has a reserved height of one line so nothing jumps.
   - Error: the shared inline alert (`role="alert"`), alert icon and the server text. For example "This site cannot be read by the app. Paste the job text instead."
   - Done: the `role="status"` line stays as is: "Job added. " or "This job was already known. Details were merged. " and the link `Open it`. Plain ink text. The link is a text link with a rule-coloured underline that turns cobalt on hover. No toast, no green box.

### 5.3 Filter bar

The same `<form role="search">` as today. No box around it. Two rows on desktop.

- **Row 1, search.** A search field, 36px, up to 28rem wide, with a magnifier icon inside its left edge (`aria-hidden`). It keeps `type="search"`, `aria-label="Search jobs"` and the placeholder "Search title or company". Right beside it, 8px gap: the `Search` button, a secondary key, 36px, `type="submit"`. The rest of row 1 is empty. The axis is left-biased.
- **Row 2, five filters.** Five native selects in one row of five equal columns, 12px gap. In order: `Status`, `Source`, `City`, `Workplace`, `Role family`. Each has its label above it (13px, muted) and a custom chevron drawn on the wrapper. Select text is the small step, ink.
- **A set filter is marked.** When a select is not on its default (Status is not Open, or any other select is not on its "Any…" option), it gets `--color-accent` on its 1px edge and `--color-accent-wash` as fill. Same for the search field while `filters.q` is not empty. The border width never changes. This is a `data-active` attribute read by CSS. It uses values the page already holds.
- Status stays a select. It must not become tabs or a segmented control (the tests call `selectOptions` on it).
- Gap under the bar: 24px.

### 5.4 Results bar

One line between the filter bar and the list.

- Left: the count, "60 jobs". Small step, ink-2, tabular numerals. Shown when there are rows, as today.
- Right after it (or alone on first load): the loading line, `role="status"`, text "Loading jobs…", muted, with a small still ring icon.
- This line is where sort will go later (right edge).

### 5.5 The job ledger

A list drawn as a table. It is a `<ul>` with one `<li>` per job, because the test asks for exactly one `list` on the page. It is not a `<table>`. It looks and scans like one.

- Full width of the content column. No card, no outer border. A hairline above the first row, between rows, and under the last row.
- **Column head row:** a `<div aria-hidden="true">` above the `<ul>`, on the same grid as the rows. Heads: `Tier`, `Job`, `Place`, `Source`, `Found`. 13px, muted, sentence case. It is hidden from screen readers because each cell names itself (see below). It is not a list and has no role.
- **Grid:** the head row and every row use the same column template, so the columns line up without a table:
  `2.5rem minmax(0, 1fr) 10rem 7rem 6.5rem`, column gap 16px.
- **Rows:** min-height 56px, 10px padding top and bottom, cells aligned to the top line. 8px side padding with a matching negative margin, so the hover wash runs a little past the text.

Columns, desktop, in order:

| # | Head | Width | Line 1 | Line 2 | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Tier | 2.5rem | the tier mark (numeral) | none | empty when the tier is null |
| 2 | Job | the rest, `minmax(0, 1fr)` | the title link, display face 500, 16px, ink. Wraps, never cut off (`overflow-wrap: break-word`) | company name, small step, ink-2, in its own element. When the job is closed: the status tag "closed" (one icon and the word) after the company, 12px gap | the link holds the title text only |
| 3 | Place | 10rem | cities joined by ", " or `location_raw` | workplace (`remote`, `hybrid`, `onsite`) in muted. Left out when `unknown` | plain text, no badge |
| 4 | Source | 7rem | the source kinds as plain lowercase text, as the API sends them ("greenhouse"). More than one: joined by ", " | none today | no pill, no box. See risk 9 on the shared source tag |
| 5 | Found | 6.5rem | the date ("2 Dec 2026") in a `<time>` | the time ("9:30 am IST") in muted | needs a small date helper that returns the two parts. Without it: one line and a 10.5rem column |

- **Cell names for screen readers.** Tier has the hidden word "Tier ". Found keeps the word "Found " before the date (hidden by CSS on desktop where the head says it, shown on phone). Source gets a hidden word "Source ".
- **The whole row opens the job.** The title link gets a stretched `::after` that covers the row (`li` is `position: relative`). The link's accessible name stays the title alone. Later, any other control in a row sits above it with `position: relative; z-index: 1`.
- **Row states.**
  - Hover: background one step to `--color-paper-2`, and the title's underline turns cobalt.
  - Focus: the link shows the system focus ring at once. The row also takes the paper-2 step (`li:focus-within`).
  - Active: one step darker (`--color-paper-3`).
  - Visited: a title the owner has already opened drops to `--color-ink-2` (`a:visited`, colour only). Free, CSS only, and useful on a daily scan.
  - Closed job: the title is ink-2, and the "closed" status tag shows on line 2. Never colour alone.
- **Refetch** (a filter or page changed and old rows are on screen): the `<ul>` gets `aria-busy="true"` and drops to 60% opacity after a 200ms delay. Rows stay in place. No skeleton over real rows.

### 5.6 Pager

The same `<nav aria-label="Pages">`, under the list, 16px gap.

- Left: the text "Page 1 of 3" in one `<span>`, small step, ink-2, tabular numerals.
- Right: `Previous` then `Next`, side by side, 8px gap, secondary keys, 36px.
- Both buttons stay on screen when there is one page. They are disabled, and "Page 1 of 1" beside them says why.
- One pager only. No second pager above the list.

### 5.7 Width and breakpoints

- The list wants a wide column. At 1280 with the 240px sidebar the content can be about 990px. Today the shell caps it at 56rem (`Layout.tsx:111`), which leaves the Job column about 385px. The plan works at that cap. It is better at about 72rem, which the Runs plan also asks for.
- The list decides its layout from its own width, with a plain CSS container query (no plugin): table layout when the list box is 46rem or wider, stacked blocks under that.
- The filter bar and the add panel switch at the same point.

### 5.8 Phone and narrow widths (under 60rem)

Under 60rem the shell has no sidebar. On phones the list box is under 46rem, so:

- **Header:** `h1` left, `Add a job` right, 44px tall. The open panel is full width, one column. The mode tray is full width with two equal keys. `Add job` is full width.
- **Search:** field and `Search` button on one row, full width, 44px, 16px text (no zoom on iOS).
- **Filters:** the five selects become one strip that scrolls sideways. Labels stay above each select. Each select is 44px tall and at least 8.5rem wide. The strip bleeds to the screen edge, snaps softly, and has 4px padding top and bottom so focus rings are not cut. The part-shown third select tells the owner the strip scrolls. No wrap, so no 2 + 2 + 1 orphan.
- **Rows:** each row restacks as a block on a two-column grid, `2.25rem minmax(0, 1fr)`. The tier mark stays in the left column and still leads the row. The right column holds four lines: title, company (and "closed"), place and workplace on one line with an 8px gap, then source and "Found 2 Dec 2026 9:30 am IST" on one line with a 12px gap (they wrap if they must). The head row is hidden. Title 16px. Row padding 12px top and bottom.
- **Pager:** text left, the two buttons right, 44px tall.
- Nothing scrolls sideways except the filter strip. `html` and `body` keep `overflow-x: clip`.

## 6. States

| Region | Loading | Empty | Error | Full |
| --- | --- | --- | --- | --- |
| Job list, first load | Logic exists (`loading`, no `data`). The line "Loading jobs…" (`role="status"`) in the results bar. Under it 8 skeleton rows on the list grid: a 28px square, two bars in the Job column, one or two bars in each other column, all `--color-paper-3`. The skeleton is a `<div aria-hidden="true">`, with no text, no role and no `<ul>`. It fades in after 200ms so a fast load shows nothing. Still, no shimmer | Logic exists. The shared tinted well, in the list's place, left aligned: "No jobs match." in ink 500, then "Change the filters, or start a run on the Runs page." in ink-2. Same words as today. The filter bar above is the way out | Logic exists. The shared inline alert (`role="alert"`) in the list's place: alert icon and the message, for example "Cannot reach the backend. Start it with ./jh.ps1 dev or ./jh.ps1 up." The filter bar stays usable. The old rows are hidden, as today | The ledger, the count, the pager |
| Job list, refetch | Logic exists (`loading` with `data`). The same status line beside the count. Old rows stay, dimmed, `aria-busy` | as above | as above | as above |
| Filter options | `getMeta` has no loading or error state. Until it answers (or if it fails) Source, City and Role family hold only their "Any…" option. Draw them as normal selects. Do not disable them | none | none (the failure is silent today) | options from the API |
| Add a job | Logic exists (`busy`). "Adding…" in the button, disabled, same width | none | Logic exists. Inline alert in the result line | Logic exists. The status line with `Open it`. The list reloads behind it |

Not built, because the app has no logic for it today. Listed for the owner:

- A `Try again` button on a failed load.
- A `Clear filters` button in the empty state, and a link on the words "Runs page".
- Filters and page number in the URL (a reload or the Back button from a job page loses them today).
- Scroll back to the top of the list after `Next` or `Previous`.
- "1 jobs" when the total is one (`JobsPage.tsx:228`). A one-word fix, the owner's call.
- A message when the filter options fail to load.
- Marking the link field as invalid (`aria-invalid`) after a 422, and a one-click switch to "Paste the text".
- Closing the add panel, or clearing the form, after a job is added.

## 7. Wireframes

Desktop, 1280 wide. Sidebar 240. `[1]` is the tier mark. `(o)` is the magnifier. `v` is the select chevron. `*` marks a set filter (accent edge and wash).

```
+------------+---------------------------------------------------------------------------------+
| JobHunter  |  Jobs                                                           [+ Add a job ]  |
|            |                                                                                 |
|  Today     |  [(o) Search title or company         ] [ Search ]                              |
| >Jobs      |                                                                                 |
|  Tracker   |  Status        Source         City          Workplace        Role family        |
|  Companies |  [Open     v]  [Any source v] [Pune     v]* [Any workplace v] [Any role     v]  |
|  Analytics |                                                                                 |
|  Coach     |  60 jobs                                                                        |
|  Resume    |  Tier  Job                                   Place         Source      Found    |
|  Runs      |  -------------------------------------------------------------------------------|
|  Settings  |  [1]   Data Scientist                        Pune          greenhouse  2 Dec 2026|
|            |        Acme Analytics                        hybrid                    9:30 am IST|
|            |  -------------------------------------------------------------------------------|
|            |  [2]   Machine Learning Engineer             Hyderabad     lever       1 Dec 2026|
|            |        Example Labs                          onsite                    6:05 pm IST|
|            |  -------------------------------------------------------------------------------|
|            |  [3]   Data Analyst                          Jaipur        greenhouse, 1 Dec 2026|
|            |        Sample Retail   (x) closed                          manual      8:00 am IST|
|            |  -------------------------------------------------------------------------------|
|            |  ... 25 rows ...                                                                |
|            |  -------------------------------------------------------------------------------|
|            |  Page 1 of 3                                            [ Previous ] [ Next ]   |
+------------+---------------------------------------------------------------------------------+
```

Desktop, add panel open, text mode. The summary is now the quiet pressed key. `Add job` is the filled primary.

```
|  Jobs                                                           [+ Add a job ]  |
|  +---------------------------------------------------------------------------+  |
|  | [ From a link | Paste the text ]                                          |  |
|  |                                                                           |  |
|  | Job title                      Job text                                   |  |
|  | [                          ]   [                                        ] |  |
|  | Company                        [                                        ] |  |
|  | [                          ]   [                                        ] |  |
|  | Location (optional)            [                                        ] |  |
|  | [                          ]   [                                        ] |  |
|  | Link to the job (optional)     [                                        ] |  |
|  | [                          ]   [                                        ] |  |
|  |                                                                           |  |
|  | [ Add job ]   Job added. Open it                                          |  |
|  +---------------------------------------------------------------------------+  |
|  [(o) Search title or company         ] [ Search ]                              |
```

Phone, 390 wide. The filter strip scrolls sideways.

```
+--------------------------------------+
| [=]  JobHunter                       |
+--------------------------------------+
| Jobs                  [+ Add a job ] |
|                                      |
| [(o) Search title or co...] [Search] |
|                                      |
| Status      Source        City       |
| [Open   v]  [Any source v] [Pune  v]*| >> scrolls
|                                      |
| 60 jobs                              |
| ------------------------------------ |
| [1]  Data Scientist                  |
|      Acme Analytics                  |
|      Pune  hybrid                    |
|      greenhouse                      |
|      Found 2 Dec 2026 9:30 am IST    |
| ------------------------------------ |
| [2]  Machine Learning Engineer       |
|      Example Labs                    |
|      Hyderabad  onsite               |
|      lever  Found 1 Dec 2026 6:05 pm |
| ------------------------------------ |
| ...                                  |
| Page 1 of 3     [Previous] [ Next ]  |
+--------------------------------------+
```

## 8. What must stay (tests pass with no test edits)

Test file: `frontend/src/pages/JobsPage.test.tsx`. Also `frontend/src/App.test.tsx:40-52`.
There is no `data-testid` on this screen. The tests read roles, label text and visible text.

### Queries the tests use, and what each one needs

| Test query (test line) | What must stay in the page |
| --- | --- |
| `screen.getByRole("heading", { level: 1, name: "Jobs" })` (`App.test.tsx:50`) | One `h1` whose only content is "Jobs" (`JobsPage.tsx:175`). No count, tag or hidden words inside it |
| `screen.getByRole("status")` has text "Loading jobs" (34) | While loading there is exactly one `role="status"` on the page and its text contains "Loading jobs" (`JobsPage.tsx:221`, `ui.tsx:65-67`). The skeleton has no role. No second live region with `role="status"` (for example on the count) |
| `findByRole("link", { name: "Data Scientist" })` with `href="/jobs/7"` (39-40, 59) | `<Link to={`/jobs/${job.id}`}>` whose name is the title only (`:15-17`). No tier, company, icon text or `aria-label` inside the link. One such link per job |
| `screen.getByText("Acme Analytics")` (41) | The company name alone in its own element, once (`:18`). No other text in that element. No second copy for phone |
| `screen.getByRole("list")` has text "greenhouse" (42) | Exactly one list on the page: the `<ul>` of jobs (`:229`). No other `<ul>`, `<ol>` or `<menu>` in the page (not for filters, chips, the pager or the skeleton). Each source kind is printed as text inside the list, spelled as the API sends it (`:24-28`) |
| `findByText(/No jobs match/)` (48), `findByText(/No (jobs|companies|runs)/)` (`App.test.tsx:51`) | The empty text starts with "No jobs match" in one element, once (`:223-225`) |
| `findByRole("alert")` has "Cannot reach the backend." (54) | One `role="alert"` holding the load error text (`:222`, `ui.tsx:54-63`). No other alert on screen at that time |
| `lastQuery()` equals `{ status: "open", page: 1, page_size: 25 }` (60) | First call of `listJobs` has only these keys (`:8,140,157`). No new default key (no sort, no tier) |
| `screen.getByLabelText("Search jobs")` (62) | The search input keeps `aria-label="Search jobs"` (`:188`). One element with that label |
| `screen.getByRole("button", { name: "Search" })` (63) | A submit button named exactly "Search" inside the form (`:189-191`). The form keeps `onSubmit` and sends `q: search.trim()` (`:182-185`) |
| `selectOptions(getByLabelText("Status"), "all")` (66), `"closed"` (91) | A native `<select>` labelled exactly "Status" with option values `open`, `closed`, `all` (`:194-203`) |
| `selectOptions(getByLabelText("Workplace"), "remote")` (67) | Native select labelled "Workplace", values `""`, `remote`, `hybrid`, `onsite` (`:206-211`) |
| `findByRole("combobox", { name: "City" })`, option "Pune" (68) | Native single select (role combobox) named exactly "City", options from `meta.cities` (`:205`). It must be reachable at all times (not inside a closed disclosure) |
| `selectOptions(getByLabelText("Source"), "lever")` (69) | Native select labelled "Source", options from `meta.source_kinds` (`:204`) |
| `selectOptions(getByLabelText("Role family"), "data_scientist")` (70) | Native select labelled "Role family", option value is the family key, text is the family label (`:212-217`) |
| `lastQuery()` equals `{ q, status, workplace, city, source, family, page: 1, page_size: 25 }` (71-82) | `change()` merges the patch and resets the page to 1 (`:166-169`). No extra keys |
| `findByText("Page 1 of 3")` (88) | One element whose whole text is "Page {page} of {pages}" (`:238-240`). No bold numbers in child tags, no count in the same element |
| `getByRole("button", { name: "Next" })` (89) | One button named exactly "Next" (`:241-243`). And one named "Previous" (`:235-237`). One pager only. No `aria-label` such as "Next page" |
| `userEvent.click(screen.getByText("Add a job"))` (99, 109, 124, 148) | One element whose own text is "Add a job": the `<summary>` (`:73`). Keep the text straight inside the `<summary>`; the icon is a sibling SVG. No heading or second button with the same words. Keep `<details>` and `<summary>` |
| `getByLabelText("Link to the job")` (100, 149) | In link mode the label text is exactly "Link to the job"; input `type="url"`, required (`:103-106`) |
| `getByRole("button", { name: "Add job" })` (101, 114, 131, 150) | Submit button named "Add job" when not busy (`:107-109`). `disabled={busy}` |
| `addManualJob` called with `{ url }` (102) | Link mode sends only the trimmed url (`:52-54`) |
| `findByRole("link", { name: "Open it" })` with `href="/jobs/9"` (103) | The link `Open it` to `/jobs/${added.id}` inside the `role="status"` line (`:111-118`) |
| `getByRole("button", { name: "Paste the text" })` (110, 125) | Mode button named "Paste the text", `type="button"`, `aria-pressed` (`:79-81`). And "From a link" (`:76-78`). Group `role="group"` `aria-label="How to add"` (`:75`) |
| `getByLabelText("Job title")`, `("Company")`, `("Job text")` (111-113, 126-129) | Labels with exactly these texts (`:85-100`). Only one control on the page is labelled "Company" |
| `getByLabelText("Location (optional)")` (128), `("Link to the job (optional)")` (130) | Exact label texts (`:93-96`, `:104`) |
| `addManualJob` called with `{ title, company, text }`, and with `location` and `url` when filled (115-117, 132-140) | Body building as today (`:52-61`): empty optional fields are left out |
| `findByText(/already known/)` (118) | "This job was already known. Details were merged. " (`:113`) |
| `findByRole("alert")` has "Paste the job text instead." (151) | Add error in `ErrorBox`, `role="alert"` (`:110`). The only alert at that time |

### Wiring that stays

- `PAGE_SIZE = 25` (`:8`). `WORKPLACES` (`:9`). First filter `{ status: "open" }` (`:140`).
- `getMeta()` once on mount, silent on failure (`:149-151`). `listJobs({ ...filters, page, page_size })` with the `live` guard (`:153-164`). `onAdded` bumps `reloads` (`:177`).
- `Previous` disabled on page 1, `Next` disabled on the last page (`:235,241`).
- `key={j.id}` on rows (`:231`), `key={k}` on sources (`:25`), `key={o.value}` on options (`:130`).
- `type="button"` on the mode buttons and the pager buttons. `type="submit"` on `Search` and `Add job`. `required` on Job title, Company, Job text, and on the link in link mode.
- Imports from `../api/client` stay `addManualJob`, `getMeta`, `listJobs` (`:4`). The tests mock the whole client. Any new client call on this page would return `undefined` in the tests and crash.
- `formatIst`, `errorText`, `Loading`, `ErrorBox`, `Empty` from `components/ui` keep their names and props (`:6`). `Badge` may stop being used on this page; it is not deleted.
- The placeholder "Search title or company" stays. No test reads it, but it is the page's own wording.

### Words that change

- "Loading jobs..." to "Loading jobs…" and "Adding..." to "Adding…" (a true ellipsis, craft 6). Safe for these tests (they match "Loading jobs"). "Loading" lives in the shared `ui.tsx`, so the system step makes that change once and checks the other pages' tests.
- Nothing else is reworded.

## 9. Places kept for later (not drawn now)

- **Match score.** A `Match` column, 3.5rem, right after `Tier`, a tabular figure. Tier and Match then lead the row as a pair: where, then how well. On phone it sits under the tier mark in the left column.
- **Why it matched.** One muted line under the company in the Job cell (line 3). The row grows to about 76px.
- **AI job details** (skills, years, seniority). The same line 3 of the Job cell: years and seniority first, then up to three skills as plain text.
- **More filters** (tier, seniority, years, minimum match, posted within). A `More filters` disclosure at the end of filter row 2 that opens a third row. On phone they join the strip. A tier filter also gives the place to say what each tier means.
- **Company filter.** `JobQuery.company_id` exists (`types.ts:172`) and the API takes it, but this page has no control for it and does not read the URL. Place: a removable token in the results bar ("Company: Acme Analytics") when the owner arrives from the Companies page. It must not be labelled just "Company" (see risk 4).
- **Sort** (newest, best match). Right edge of the results bar.
- **Filters and page in the URL.** No visual change. Needed before the Companies page and the Runs page can link into a filtered list.
- **Tracker status and dates.** A last column `Tracking` (status word with icon, and a date). A small `Track` control at the row end, above the stretched link.
- **New since last visit.** A "new" word with an icon on line 2, by the company. It replaces the `:visited` trick.
- **Today page.** It reuses this job line as is, 15 rows, with Match shown. So the build step should keep `JobRow` easy to move into a shared file later.
- **Question Inbox.** Nothing on this screen. At most a "question waiting" word in the Tracking column.
- **Posted date and closing date.** `posted_at` and `closed_at` are in the data and not shown. Place: line 2 of the Found column.
- **Link to the posting.** `url` and `apply_url` are in the data. They stay on the job page. The list never shows "Apply".
- Owner items from section 6: retry, clear filters, scroll to top, the "1 jobs" wording, invalid-field marking.

## 10. Shared parts this screen needs from the system

- Tokens in `index.css` and as Tailwind theme names: paper (3 steps), ink, ink-2, muted, rule, rule-2, accent, accent-wash, accent-ink, focus, error, radius (6px, 8px), the spacing scale, the fixed type scale, a tabular numerals utility. No `slate-*` or `indigo-*` class left in the page.
- Page header: `h1` left, action slot right. It must allow a `<details>` whose summary sits in the action slot and whose body opens full width below.
- Buttons: filled primary key and secondary key at 36px (44px under 60rem), with an icon slot, the eight states, and a "pressed" look that a `<summary>` and an `aria-pressed` button can use.
- Segmented control: tray plus keys, driven by `aria-pressed`.
- Field parts: text input, search input with a left icon slot, textarea, native select with a chevron wrapper, label above, a reserved helper line. A `data-active` look for a set filter.
- Filter bar recipe: a row of labelled selects that becomes a sideways strip when narrow.
- Row list: a `<ul>` drawn as a table. Per-screen column template through one CSS variable, an `aria-hidden` head row on the same grid, hairlines, hover and focus-within states, the stretched row link, the stacked layout under a container width. Skeleton rows on the same grid.
- Tier mark (1, 2, 3 by weight, never the accent). Shared with Job detail, Today and Tracker.
- Status tag (one icon and a word) for "closed". Source tag with a plain-text look for lists.
- Pager: page text left, Previous and Next right.
- Inline alert (the new look of `ErrorBox`). Loading line (the new look of `Loading`, same role and text). Empty well (the new look of `Empty`).
- Text link: rule-coloured underline, cobalt on hover, ink-2 when visited.
- Date helper next to `formatIst` that returns the date and the time as two parts.
- Inline SVG icons, all `aria-hidden`: plus, magnifier, chevron-down, minus-in-circle (closed), alert, loading ring.
- A wider container for table screens (about 72rem). Today it is `max-w-4xl` in `Layout.tsx:111`.
- A decision on dark mode. The app follows the system setting today (`tailwind.config.js:4`). Cobalt is a light theme.

## 11. Files the build step would touch

- Edit: `frontend/src/pages/JobsPage.tsx` only.
- Shared, owned by the system step: `frontend/src/components/ui.tsx`, `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/components/Layout.tsx`.
- No test file is edited. No file is deleted. No route changes.

## 12. Risks

1. **A real `<table>` breaks a test.** `getByRole("list")` needs the `<ul>`. The ledger must stay a list with a presentational head row.
2. **A second list breaks the same test.** No `<ul>` or `<ol>` for chips, the filter strip, the skeleton or the pager inside this page.
3. **Any second copy of a tested text breaks a test:** a phone copy of a row, a top pager (two "Next"), a panel heading "Add a job", the company name in a tooltip element, a second `role="status"` while loading, a second `role="alert"`.
4. **Label clashes later.** `getByLabelText("Company")` must find one control. A future company filter labelled "Company" would break the add-form tests. The same goes for a second "Status", "Source", "City", "Workplace" or "Location (optional)" label.
5. **Text inside a `<label>` must be exact.** No "required" word, hint or icon text inside a label. Hints go outside, tied with `aria-describedby`.
6. **The filters must not sit inside a closed disclosure.** `findByRole("combobox", { name: "City" })` skips hidden elements. That is why the phone layout is a strip and not a "Filters" drawer.
7. **The stretched row link** covers the row. Any later control in a row needs a higher `z-index`, or it cannot be clicked. Text in a row cannot be selected with the mouse; that is the usual trade for a clickable row.
8. **The summary as a header button** needs the grid overlap in 5.1. If it fights the shared page header, fall back to the `<details>` as its own row right under the title, summary left. The tests pass either way.
9. **Three plans describe the tier and source tags differently.** Job detail: tier with the word and a border ladder, source as a tinted tag. Runs: source kind in mono. This plan: tier as a numeral with a fill ladder, source as plain text. The system step must settle one part with two looks (full and compact).
10. **Container queries** are plain CSS here. Tailwind 3.4 needs a plugin for container classes. Do not add the plugin without the owner's yes; write the two rules in the stylesheet.
11. **The 16 to 13px type steps** differ between the sibling plans (one uses 14px table text). System token names win. The row needs a title step and a small step, nothing more.
12. **Fonts and icons are not approved yet.** Familjen Grotesk and IBM Plex Sans would be new files or a new package. This plan works with the system font stack and inline SVG, so it does not wait on that answer.
13. **`:visited` colour** depends on browser history. It is a bonus, not a state the app owns. Drop it if it looks uneven.
14. **Behaviour that may look like a design fault after the redesign:** filters are lost on reload or on Back from a job page, the page does not scroll up after Next, and a failed options load is silent. All three are logic. They are listed for the owner, not fixed here.
15. **Dark mode.** The page has `dark:` classes today. Tokens need a derived dark block, or dark mode is dropped. Owner's call.
