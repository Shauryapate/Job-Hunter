# Companies screen: redesign plan

Hallmark, full redesign, app screen. Theme: Cobalt (palette, faces, radius and surfaces only).
Planning only. No code is changed by this file.

- Route: `/companies` (stays).
- File to edit later: `frontend/src/pages/CompaniesPage.tsx`. Tests: `frontend/src/pages/CompaniesPage.test.tsx` and `frontend/src/App.test.tsx`. No test is edited.
- Picks row: `Screen · companies watchlist table with an inline toolbar · states: loading, empty, error, full`

## 1. What the owner does here

The owner keeps a list of about 150 companies whose careers pages the app reads.
He comes here to see which companies are read without trouble and which need a fix.
He fixes a careers link, pauses or removes a company, adds a new one, or starts a check for one company.

So the screen must be fast to scan. Problems must stand out. Healthy rows must stay quiet.

## 2. The read of the screen today

**What works and stays**

- Plain words. Times in India time. Links that are not http or https are not clickable.
- Remove asks first, inside the row, with no pop-up window. Edit also opens inside the row.
- Add company is a disclosure, not a pop-up.

**What reads as generated**

- Every company is a white rounded card with a border and a shadow, on a grey page. At 150 companies that is 150 cards. Hallmark asks for a table before cards, and never a border and a shadow together (F24).
- Three more cards sit above the list (add, filters). The content starts late.
- Colours are stock Tailwind slate and indigo-600, written as literal classes in the markup. Floor 1 wants every colour to come from a token (gate 48).
- Status is shown as pastel pill badges. Watch, check status and hiring system are three pills in a row with no labels, so they look the same. Cobalt says status is text with one icon, never a filled chip, and never a pill.
- Two filled indigo buttons are always on screen ("Search" and "Add company"). Hallmark allows one filled primary (F4).
- Each row has four full-size outlined buttons, one of them red. That is about 600 buttons, and Remove is the loudest thing on the page. Delete should be quiet until it is confirmed.
- Loading is one bare line of text. Empty is one bare line. No shape, no next step.
- The page sits in a 56rem text-width column. A data list needs more room.
- "Loading companies..." uses three dots, not a real ellipsis.

**What is broken or weak**

- On a wide screen the row is a 4-column grid with no column heads. The owner must guess what "4 open" or the grey line means.
- The error kind hides at the end of a grey line in brackets.

## 3. The new composition

Order on the page, top to bottom:

1. **Title row**: the heading and the "Add company" opener.
2. **Add panel**: only when opened. It opens under the title row and pushes the rest down.
3. **Toolbar**: search, Watch filter, Check status filter. One line on desktop.
4. **Results line**: one short line of text. The loading message uses the same place.
5. **Message line**: only when an action failed.
6. **Watchlist table**: the main object. It leads the screen. On a 1280 screen the first row starts about 200px from the top.

No cards. The page is paper. Regions are parted by white space and 1px hairlines.

### 3.1 Signature

**The watchlist row with its check line.**

The check line is the "Check status" cell. Line 1 is an icon with its own shape and the status word. Line 2 is the time of the last check in India time, and the error kind in the mono face.
It is the only place in the table that uses a state colour. Healthy rows are ink and grey. A failed row is the one thing with colour. The owner sees the few broken ones in a list of 150 at once.

### 3.2 Title row

| Part | Detail |
| --- | --- |
| Heading | `<h1>` with the text `Companies` and nothing else inside. Display face, weight 600, about 24px, one line. |
| Add opener | The `<summary>` of the `<details>`. Text `Add company` as a direct text node, with a small plus icon before it (`aria-hidden`). Secondary style (outlined), 40px high. Sits at the right end of the title row. |

How to place it: the heading and the `<details>` share one grid cell. The `<details>` is full width. Its `<summary>` is `width: fit-content` and pushed right. So the opener sits on the title row, and the panel opens full width under it. No logic changes.

The opener is not filled. It only opens a panel. Filled cobalt is kept for the button that commits.
When the panel is open the opener shows a pressed look (`details[open] > summary`, one step darker paper).

### 3.3 Add panel (open state of the disclosure)

- Surface: a tinted well (`--color-paper-2`), no border, `--radius-card`, 16px padding.
- Desktop: one line. `Company name` field (1 part), `Careers link (optional)` field (1.5 parts), then the submit button, bottom-aligned with the fields.
- Fields: label above the field, 4 to 8px gap. Inputs 40px high, `--radius-input`, 1px `--color-muted` border, focus ring inset.
- Submit: `Add company`, **filled cobalt**, 40px. This is the one filled button of the panel. While the request runs it is disabled and shows a small spinner before the label (the form already has its own `busy` flag). The width does not jump.
- Message line under the fields: keeps one line of height free. The server error appears here with `role="alert"`, an error icon and the message text. Never colour alone.
- Phone: fields stack, full-width submit.

### 3.4 Toolbar

A `<form role="search">` with no card around it.

| Control | Type | Size | Notes |
| --- | --- | --- | --- |
| Search field | `<input type="search">`, `aria-label="Search companies"`, placeholder `Search by name` | 40px high, up to 20rem wide | Search icon inside on the left (`aria-hidden`). Applies on submit only, as today. |
| Search | `<button type="submit">` | 40px, same height as the field | **Secondary** (outlined). It was filled. It is not the primary action. |
| Watch | native `<select>` with a visible `<label>` `Watch` | 40px, about 11rem | Label sits left of the select on desktop, above it on a phone. Applies on change, as today. |
| Check status | native `<select>` with a visible `<label>` `Check status` | 40px, about 11.5rem | Same. |

Selects stay native, with one custom chevron. Option texts and values stay exactly as they are.
All controls: 44px hit target (a pseudo-element grows the 40px control by 2px each way). On a touch screen they are 44px high with a 48px target, and the text in fields is 16px.

### 3.5 Results line

One line of small grey text (`--color-muted`, label size) between the toolbar and the table.

- While loading: the shared loading message, `role="status"`, text `Loading companies…`.
- When loaded and not empty: `150 companies.` Then, only if there are any in the list shown: `4 failed, 9 need a manual check.` These are counted from the rows on screen. No new data call, no new state.
- The counts are text. They are not links today (see "Later").

Rules for the wording here: never start with "No companies". Never print a bare `active`, `verified` or `failed` as its own element (see section 6).

### 3.6 Message line (action error)

When Pause, Resume, Restore, Check now, Save or Remove fails, the app has one page-level error text (`actionError`). It is drawn as one line just above the table: error icon, the message, error colour, `role="alert"`. The table stays. It is not a toast.

### 3.7 The watchlist table

A real `<table>`. Full width. No outer border, no card, horizontal hairlines only. Head texts are sentence case and never wrap. The head sticks to the top of the page while the list scrolls (CSS only).

One `<tbody>` per company. It holds the main row, and a second full-width row when Edit or Remove is open. So the state stays inside `CompanyRow`, as today.

| # | Head | Width (wide layout) | Align | Cell content |
| --- | --- | --- | --- | --- |
| 1 | Company | flexible, at least 14rem | left | Line 1: the name, body face weight 500, ink, may wrap. Line 2: the `Careers page` link (ink with a hairline underline, cobalt underline on hover) or grey `No careers link`. After it, the hiring system as a small source tag (for example `greenhouse`), only when there is one. |
| 2 | Watch | 6rem | left | One icon and the word: `active` (eye, ink), `paused` (pause bars, grey), `removed` (eye with a stroke, grey). No fill, no pill. |
| 3 | Check status | 14.5rem | left | **The check line.** Line 1: icon and word. `verified` (tick in a circle, success colour on the icon, ink word). `needs manual check` (triangle, warning colour on the icon, ink word, weight 500). `failed` (cross in a circle, error colour on icon and word, weight 500). `not checked yet` (dashed circle, all grey). Line 2, small and grey, tabular figures: `Checked 15 Dec 2026, 9:30 am IST` or `Never checked`. If there is an error kind it follows in the mono face, without brackets. |
| 4 | Jobs | 4rem | right | `4 open`, tabular figures, as one piece of text. `0 open` is grey. |
| 5 | Actions (head is visually hidden) | 16.5rem | right | Row actions, see below. |

Row: at least 56px high, 10px padding top and bottom, 16px between columns. The first cell has no left padding and the last has no right padding, so the text lines up with the page edges. Hover (mouse only): the row takes `--color-paper-2`. Rows are not clickable.

**Row actions** (small size: 32px high, at least 44px wide, 44px hit target through a pseudo-element; on touch 40px high with a 48px target)

| Shown when | Buttons, in this order | Style |
| --- | --- | --- |
| watch is active | `Check now`, `Edit`, `Pause`, `Remove` | `Check now` is outlined (the useful one). The other three are quiet text buttons in ink. |
| watch is paused | `Check now`, `Edit`, `Resume`, `Remove` | Same. |
| watch is removed | `Restore` | Outlined. |

- `Remove` is not red at rest. Red appears only in the confirm step.
- Each button's name stays the bare word (tests need that). Each button gets `aria-describedby` pointing at the company name cell, so a screen reader still hears which company.
- While any action runs, the app's one `busy` flag disables Pause, Resume, Restore and Check now in every row, as today. Disabled look: 0.55 opacity, not-allowed cursor, the native attribute.

**Remove confirm (opens in a second row under the company)**

- The action buttons leave the row (today's logic). A full-width row opens below: a tinted well (`--color-paper-2`), text on the left, two small buttons on the right.
- Container: `role="alertdialog"` with `aria-label="Remove <name>"`, as today.
- Text: `Remove <name> from the watchlist? You can restore it later.`
- Buttons: `Yes, remove` (outlined, error colour text and border) and `Keep it` (outlined, ink). 32px.

**Edit (opens in a second row under the company)**

- The company row and its edit row take the cobalt wash (`--color-accent-wash`). This is the "current selection". It is the only wash on the page.
- Desktop: one line. `Careers link` (2 parts, `type="url"`), `Hiring system` (native select, 10rem), `Board token` (1 part, mono face for the value if the system loads the mono face), then `Save` and `Cancel`, bottom-aligned.
- Labels above the fields. Fields 40px. `Save` is **filled cobalt**, 40px. `Cancel` is outlined, 40px.
- Phone: fields stack. Save and Cancel sit side by side, full width.

### 3.8 What the accent (cobalt) marks on this screen

| Use | Where |
| --- | --- |
| Primary action | The filled commit button of an open form: `Add company` (submit) or `Save`. With no form open, nothing on the page is filled. |
| Current selection | The wash on the row being edited. (The current page in the sidebar belongs to the shell.) |
| State | The focus ring on every control. The underline of a link on hover. |

Nothing else is cobalt. Check status uses the state colours (success, warning, error), always with an icon and a word. Cobalt stays under 5% of the screen.

### 3.9 Three layouts by the width of the table's own box

Use plain CSS container queries on the table wrapper (no new Tailwind plugin).

| Box width | Layout |
| --- | --- |
| 60rem and up | **Wide.** Five columns on one line, as in the table above. |
| 40rem to 60rem | **Mid.** Four columns (Company, Watch, Check status, Jobs). The actions drop to a second line in the same row, right-aligned. |
| under 40rem | **Phone.** Each company is a labelled block. The head row is visually hidden. Line 1: name on the left, `4 open` on the right. Line 2: careers link and source tag. Then `Watch` and `Check status` as two labelled lines (the labels come from a `data-label` attribute and CSS, not from `<label>` or `aria-label`). Last: the actions, wrapped in one row, full size for touch. The name and the actions are always in view (F25). |

Because the rows change `display`, keep the table meaning with explicit roles (`table`, `rowgroup`, `row`, `columnheader`, `cell`).

Under a 60rem screen the shell's sidebar is already a menu. The toolbar stacks: the search field and Search on one line, then the two selects side by side with labels above. Small text steps up one size on a phone.

## 4. Wireframes

### Desktop, 1280 wide (sidebar 240, content about 992)

```
+-----------+-------------------------------------------------------------------------------------------+
| JobHunter |  Companies                                                               [ + Add company ]|
|           |                                                                                           |
|  Today    |  [o Search by name........ ] [ Search ]    Watch [All except removed v]  Check status [Any v]
|  Jobs     |                                                                                           |
|  Tracker  |  150 companies. 4 failed, 9 need a manual check.                                          |
| >Companies|  -----------------------------------------------------------------------------------------|
|  Analytics|  Company                     Watch      Check status                      Jobs            |
|  Coach    |  -----------------------------------------------------------------------------------------|
|  Resume   |  Acme Analytics              (o) active (v) verified                    4 open  [Check now] Edit Pause Remove
|  Runs     |  Careers page  greenhouse               Checked 15 Dec 2026, 9:30 am IST                  |
|  Settings |  -----------------------------------------------------------------------------------------|
|           |  Beta Labs                   (o) active (x) failed                      0 open  [Check now] Edit Pause Remove
|           |  Careers page  lever                    Checked 15 Dec 2026, 9:31 am IST  http_404        |
|           |  -----------------------------------------------------------------------------------------|
|           |  Gamma Data                  (=) paused (!) needs manual check          2 open  [Check now] Edit Resume Remove
|           |  No careers link                        Never checked                                     |
|           |  -----------------------------------------------------------------------------------------|
+-----------+-------------------------------------------------------------------------------------------+

Add panel open (under the title row):
|  Companies                                                               [ + Add company ] (pressed)  |
|  +---------------------------------------------------------------------------------------------------+|
|  | Company name                  Careers link (optional)                                             ||
|  | [...........................] [.........................................]  [[ Add company ]]      ||
|  | (!) That link cannot be used.                                                                     ||
|  +---------------------------------------------------------------------------------------------------+|

Edit open (row and edit row on the cobalt wash; action buttons hidden):
|  Acme Analytics              (o) active (v) verified                    4 open                        |
|  Careers page  greenhouse               Checked 15 Dec 2026, 9:30 am IST                              |
|    Careers link                          Hiring system     Board token                                |
|    [https://careers.example.com/acme..]  [Greenhouse  v]   [acme........]   [[ Save ]] [ Cancel ]     |

Remove confirm open (tinted well under the row; action buttons hidden):
|  Acme Analytics              (o) active (v) verified                    4 open                        |
|  Careers page  greenhouse               Checked 15 Dec 2026, 9:30 am IST                              |
|    Remove Acme Analytics from the watchlist? You can restore it later.   [ Yes, remove ] [ Keep it ]  |

[[ x ]] filled cobalt    [ x ] outlined    plain word = quiet text button    (v)(x)(!)(o)(=) = icons
```

### Phone, 390 wide

```
+--------------------------------------+
| [=] JobHunter                        |
+--------------------------------------+
| Companies          [ + Add company ] |
|                                      |
| [o Search by name.....] [ Search ]   |
| Watch              Check status      |
| [All except re.. v] [Any          v] |
|                                      |
| 150 companies. 4 failed, 9 need a    |
| manual check.                        |
| ------------------------------------ |
| Acme Analytics                4 open |
| Careers page  greenhouse             |
| Watch         (o) active             |
| Check status  (v) verified           |
|               Checked 15 Dec 2026,   |
|               9:30 am IST            |
| [Check now]  Edit   Pause   Remove   |
| ------------------------------------ |
| Beta Labs                     0 open |
| Careers page  lever                  |
| Watch         (o) active             |
| Check status  (x) failed             |
|               Checked 15 Dec 2026,   |
|               9:31 am IST  http_404  |
| [Check now]  Edit   Pause   Remove   |
| ------------------------------------ |
+--------------------------------------+

Edit open on a phone:
| Careers link                         |
| [https://careers.example.com/acme  ] |
| Hiring system                        |
| [Greenhouse                       v] |
| Board token                          |
| [acme                              ] |
| [[     Save     ]] [    Cancel     ] |
```

## 5. States

| State | Logic today | How it is drawn |
| --- | --- | --- |
| Loading, first time (`loading` and no items yet) | yes | The results line shows `Loading companies…` with `role="status"`. Below it: the table head and 8 skeleton rows in the shape of real rows (a name bar, a short bar, two bars, a short bar). The skeleton is `aria-hidden`. It fades in after about 200ms by CSS, so a fast answer does not flash. It is still under reduced motion. |
| Loading again (after a filter change or an action; old rows still there) | yes | Rows stay in place. Only the results line changes to the loading message. No skeleton, no jump. |
| Empty (`items.length === 0`) | yes | No table. In its place, on plain paper under a hairline: line 1 `No companies match.` (ink, weight 500, its own element). Line 2, grey, its own element: `Change the search or the filters, or add a company.` No picture, no new button. |
| Load error (`error`) | yes | No table. One `role="alert"` line in its place: error icon, the message, error colour. |
| Action error (`actionError`) | yes | One `role="alert"` line above the table. The table stays. |
| Add error | yes | `role="alert"` in the message line of the add panel. |
| Busy (`busy`) | yes | Pause, Resume, Restore, Check now, Yes remove and Save are disabled in all rows. |
| Add in flight | yes | Submit disabled with a spinner before the label. |
| Full | yes | The table. |
| Retry after a load error | no | Listed for the owner. Not built. |
| Busy shown on the one row that was pressed | no | Listed. Not built. |
| Success message after an action | no | Not needed. The row itself changes after the reload. No toast. |
| Undo after remove | no | Listed. The confirm step stays (a test needs it). |

## 6. What must stay (so the tests pass with no test edits)

Line numbers are in `frontend/src/pages/CompaniesPage.tsx` unless another file is named.

**Heading**

- L262 `<h1>` with exactly `Companies`. Test: `getByRole("heading", { level: 1, name: "Companies" })` (`App.test.tsx:50`). No count or icon text inside the heading. Only one `h1`.

**Add company (L162 to L203)**

- L185 `<details>` and L186 `<summary>Add company</summary>`. Test: `findByText("Add company", { selector: "summary" })` (test L150). The words must be a direct text node of the `<summary>`, not inside a `<span>`.
- L188 to L191 label `Company name`, input `required`. Test: `getByLabelText("Company name")` (L151).
- L192 to L195 label `Careers link (optional)`, input `type="url"`. Test: `getByLabelText("Careers link (optional)")` (L152).
- L196 to L198 `<button type="submit">Add company</button>`, `disabled={busy}`. Test: `getByRole("button", { name: "Add company" })` (L153, L158). There must be exactly one button with this name. The `<summary>` must not get `role="button"`.
- L199 the error with `role="alert"`. Test: `findByRole("alert")` has text `That link cannot be used.` (L154).
- L168 to L182 the `submit` handler: trims, sends `careers_url` only when filled, clears both fields, calls `onAdded`.

**Toolbar (L264 to L297)**

- L264 to L271 `<form role="search">` and its `onSubmit` (sets the query from the trimmed text).
- L273 `<input type="search" aria-label="Search companies" placeholder="Search by name">`. Test: `getByLabelText("Search companies")` (L76).
- L274 to L276 `<button type="submit">Search</button>`. Test: `getByRole("button", { name: "Search" })` (L77).
- L278 to L286 `<label>` `Watch` with a native `<select>`, option values `""`, `active`, `paused`, `removed`. Test: `selectOptions(getByLabelText("Watch"), "removed")` (L74).
- L287 to L296 `<label>` `Check status` with a native `<select>`, option values `""`, `unverified`, `verified`, `needs_manual_check`, `failed`. Test: `selectOptions(getByLabelText("Check status"), "failed")` (L75).
- Option texts keep their capital first letter (`Active`, `Verified`, `Needs manual check`, `Failed`). See the uniqueness rules below.
- Result checked by the test: `listCompanies` last called with `{ q: "acme", watch: "removed", check_status: "failed" }` (L78 to L80). The effect at L218 to L233 stays as it is.

**Load states (L299 to L302, and `frontend/src/components/ui.tsx`)**

- L299 `<Loading what="companies" />`: one element with `role="status"` whose text contains `Loading companies` (`ui.tsx:65`). Test: `getByRole("status")` (L33). Exactly one `role="status"` on the page. Do not use an `<output>` element anywhere (it also has that role).
- L300 and L301 `<ErrorBox>` with `role="alert"` (`ui.tsx:54`). Tests: `findByRole("alert")` has `Cannot reach the backend.` (L61) and `A run is already in progress.` (L144).
- L302 the text `No companies match.` as the whole own text of one element. Tests: `findByText("No companies match.")` (L55) and `findByText(/No (jobs|companies|runs)/)` (`App.test.tsx:51`). Only one element may match that pattern.
- The conditions at L299 to L303 stay as they are.

**Row content (L70 to L92)**

- L77 the name as the whole own text of one element. Test: `findByText("Acme Analytics")` (L38, L67, L73).
- L79 `<ExternalLink url={c.careers_url}>Careers page</ExternalLink>` from `ui.tsx:39`, with `target="_blank"` and `rel="noopener noreferrer"`. Tests: `getByRole("link", { name: "Careers page" })` has that `rel` (L43). For a `javascript:` link there is no such link (L68). The visible words stay `Careers page`. `No careers link` stays for no link.
- L83 the watch word `{c.watch}` in its own element, lower case in the DOM. Test: `getByText("active")` (L39).
- L84 the check words from `CHECK_LABEL` (L8 to L13), lower case, in their own element. Tests: `getByText("verified")` (L40), `findByText("needs manual check")` (L49).
- L85 the hiring system value `{c.ats}`, only when there is one.
- L87 `{c.open_jobs} open` in one element. Test: `getByText("4 open")` (L41). Do not split the number and the word into two elements.
- L88 to L91 `Checked ` and the `formatIst` time in one element, or `Never checked`. Test: `getByText(/Checked 15 Dec 2026, 9:30 .*IST/i)` (L42). `formatIst` (`ui.tsx:14`) is not changed.
- L305 to L307 `key={c.id}` on each company.

**Row actions (L94 to L125)**

- Buttons with these exact names, all `type="button"`: `Pause` (L97), `Resume` (L102), `Restore` (L107), `Check now` (L113), `Edit` (L116), `Remove` (L119). Tests: `findByRole("button", { name: "Pause" })` (L85), `"Resume"` (L92), `"Restore"` (L110), `"Check now"` (L135, L143), `"Edit"` (L116), `"Remove"` (L98, L102).
- They are in the page without opening any menu first. No "more" menu.
- No `aria-label` that changes a name (not `Pause Acme Analytics`). Use `aria-describedby` for the company.
- Which buttons show for which watch state (L96 to L123), and that they hide while Edit or Remove is open (L94).
- `disabled={busy}` on Pause, Resume, Restore, Check now.
- Handlers: `onPatch` (L249 to L253) with `{ watch: "paused" }`, `{ watch: "active" }`; `onCheck` (L254 to L258), which calls `startRun({ only: [c.slug] })` and goes to `/runs/<id>`. Tests check `patchCompany(3, …)` (L86, L93, L111), `startRun({ only: ["acme-analytics"] })` (L136) and the text `Run page 11` (L137).

**Remove confirm (L126 to L146)**

- L127 `role="alertdialog"` and `aria-label={`Remove ${c.name}`}`.
- L128 the sentence `Remove <name> from the watchlist? You can restore it later.`
- L130 to L140 `Yes, remove` (`disabled={busy}`, closes then patches `{ watch: "removed" }`). L141 to L143 `Keep it`. Tests: `getByRole("button", { name: "Keep it" })` (L100), `"Yes, remove"` (L103), and `patchCompany` is not called before the confirm (L99, L101).

**Edit form (L22 to L61, L147 to L157)**

- L34 to L37 label `Careers link`, input `type="url"`. Test: `getByLabelText("Careers link")` (L117).
- L38 to L46 label `Hiring system`, native `<select>`, option values `""`, `greenhouse`, `lever`, `ashby`. Test: `selectOptions(getByLabelText("Hiring system"), "lever")` (L120).
- L47 to L50 label `Board token`. Test: `getByLabelText("Board token")` (L121).
- L52 `<button type="submit">Save</button>` with `disabled={busy}`. Test: `getByRole("button", { name: "Save" })` (L124). L55 `Cancel`.
- L29 to L32 the submit sends all three trimmed values. Test expects `patchCompany(3, { careers_url: "https://careers.example.com/new", ats: "lever", ats_token: "acme2" })` (L125 to L129).

**Uniqueness rules the new markup must respect**

These come from how the tests look things up. Each one can break a test without any logic change.

1. `getByText` must find exactly one element. So `active`, `verified`, `needs manual check`, `4 open` and the company name may each be the whole text of only one element per row, and of no other element on the page. The results line, column heads and filter options must use other strings (`Active` with a capital in the option is fine, `1 failed` is fine, a bare lower-case `verified` is not).
2. Icons are `aria-hidden="true"` and have no `<title>`. A `<title>verified</title>` would be a second match.
3. Label text is the whole text of the `<label>`. Do not put a hint, a star or the word "required" inside a label. Hints go outside, tied with `aria-describedby`.
4. `Watch` and `Check status` may label only the two filter selects. No other `<label>`, `aria-label` or `aria-labelledby` with those words. Column heads (`<th>`) and `data-label` attributes are safe.
5. `Careers link` (edit) and `Careers link (optional)` (add) stay two different exact texts.
6. One `role="status"` only, and only while loading. `role="alert"` only on real errors.
7. No second element whose text matches `No companies`, `No jobs` or `No runs`.

## 7. Words that change

Only these. Everything else is kept as found.

| Before | After | Why |
| --- | --- | --- |
| `Loading companies...` | `Loading companies…` | Real ellipsis (copy rule). The shared `Loading` part changes for all screens. Tests still match. |
| `No companies match.` | `No companies match.` plus a second line `Change the search or the filters, or add a company.` | Hallmark: never a bare "no results". |
| `Checked … IST (http_404)` | `Checked … IST` then `http_404` in the mono face | The error kind is a machine value. It is easier to spot. |
| (nothing) | `150 companies. 4 failed, 9 need a manual check.` | New results line, counted from the rows on screen. For the owner to accept or drop. |
| (nothing) | Column heads: `Company`, `Watch`, `Check status`, `Jobs`, `Actions` (hidden) | A table needs heads. |

Style changes with no word change: `Search` goes from filled to outlined. `Remove` goes from red outline to a quiet text button. Status pills become an icon and a word.

## 8. Shared parts and tokens this screen needs from the system

- **Tokens**: Cobalt paper, ink, muted, rule, accent, accent wash, focus. State colours `--color-success`, `--color-warning`, `--color-error` with enough contrast on paper. An app type scale (fixed sizes, ratio 1.125 to 1.2). Spacing scale. `--radius-card`, `--radius-input`. Durations `--dur-micro` and `--dur-short`.
- **Page header**: heading on the left, one action slot on the right.
- **Wide container for list screens**: the shell's main column is 56rem today (`Layout.tsx:111`). This table needs about 62rem at a 1280 screen, capped near 72rem. If the shell stays narrow, the table falls back to the mid layout.
- **Data table**: hairline rows, sticky head, sentence-case heads, the three container layouts (wide, mid, labelled blocks), an expandable second row.
- **Filter bar / toolbar**: search field with a submit button, inline labelled selects, stacking on a phone.
- **Buttons**: two sizes only, 40px and 32px, each with the 44px hit target (48px on touch). Three looks: filled (commit), outlined (secondary), quiet text. A danger variant of outlined. All eight states.
- **Field and select**: 40px, constant border width, inset focus ring, native select with one chevron, a message line that keeps its height.
- **Status text**: one icon and a word, used for Watch and Check status here (and for run status and job status elsewhere). Never a filled chip.
- **Source tag**: the small tag for a hiring system or a job source (`greenhouse`, `lever`). Same part as on the Jobs screen.
- **Tier tag**: not used here today. Reserved for later (see below).
- **Inline disclosure panel** (tinted well) and **inline confirm row**.
- **Inline alert line** (`ErrorBox`), **loading status with skeleton rows** (`Loading`), **empty block** (`Empty`).
- **External link** style (`ExternalLink`): ink text, hairline underline, cobalt on hover.
- **Icon set**: one outline set drawn as inline SVG, 16px, `currentColor`. Needed here: plus, search, chevron, eye, pause, eye-off, tick-circle, warning triangle, cross-circle, dashed circle, small spinner.
- **Mono face** for machine values (error kind, board token). If the system does not load one, use the body face.
- **One breakpoint at 60rem** shared by the shell and the screens (the shell uses Tailwind `lg`, 64rem, today).

## 9. Later (places kept free, nothing built now)

| Later part | Its place on this screen |
| --- | --- |
| Company cities and a tier tag (tier 1, 2, 3). The data field `cities` exists but is not shown today. | Line 2 of the Company cell, after the source tag. On wide screens it can become its own `Cities` column between Company and Watch. |
| Category and origin (seed or added by the owner) | Line 2 of the Company cell, as plain grey text. |
| `detected_system` hint when a check needs a manual look ("looks like Lever") | Line 2 of the check line, with a way to open Edit filled in. |
| `4 open` as a link to the Jobs screen for this company | The Jobs cell. Needs the Jobs screen to read filters from the URL first. |
| Match score: best score among the company's open jobs, and "new today" | A new column between Jobs and Actions. |
| Tracker: how many of this company's jobs the owner is tracking | The same new column, or a second line in the Jobs cell. |
| Filters in the URL (search, watch, check status), and a "Clear filters" control | The toolbar. |
| More filters: hiring system, city or tier, category, has open jobs | The toolbar. A "More filters" disclosure when it passes four controls. |
| Counts in the results line that filter when pressed | The results line. |
| Sorting by name, open jobs or last check | The column heads. |
| Select rows and "Check selected" (the run API already takes a list) | A checkbox column before Company, and a bulk bar in the results line. |
| More fields when adding (hiring system, board token, region, category, cities) | A second line in the add panel. |
| Retry after a load error | Inside the error line. |
| Busy shown on the one row, why a button is disabled | The row's Actions cell. |
| Undo after remove in place of the confirm | The message line above the table. |
| Focus moves into the confirm and the edit row, Escape closes, focus returns | The second row. |

## 10. Risks

1. **Width.** The five-column layout needs a wider main column than the shell has today. This is a shell decision. The mid layout is the fallback.
2. **One filled primary.** If the owner opens the add panel and an edit row at once, two filled buttons show. This is rare and accepted. The other choice, a filled opener in the title row, would show two filled buttons far more often.
3. **Confirm, not undo.** Hallmark prefers undo for an action that can be reversed. The test at L96 to L105 needs the confirm step, so it stays.
4. **Restacked table.** CSS that changes `display` on table parts can drop the table meaning for screen readers. The explicit roles are required, not optional.
5. **Strings that look harmless.** A lower-case `verified` in a tooltip, an icon `<title>`, a hint inside a label or a second "No companies" line each break a test. Section 6 lists the rules.
6. **`<summary>` styled as a button.** Do not add `role="button"` to it. That would make two buttons named "Add company".
7. **Fonts and icons.** Cobalt names Familjen Grotesk, IBM Plex Sans and JetBrains Mono. Adding font files or an icon package needs the owner's yes. This plan needs no new package: icons are inline SVG and container queries are plain CSS.
8. **Dark mode.** The app follows the system dark setting today with literal dark classes. The plan is drawn on light paper. The system must give a dark token set or drop dark mode. Nothing on this screen uses a literal colour.
9. **Old logic quirk, for the owner.** If a company has a hiring system that is not in the edit list (not Greenhouse, Lever or Ashby), the edit form shows "None" and Save clears it. This is logic, not design. It is not touched.
10. **Global busy flag.** One action disables buttons in all rows. On a slow call the whole table looks locked. Drawn as it is. A per-row flag is in "Later".
