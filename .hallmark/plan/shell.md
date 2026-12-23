# Shell and shared controls: redesign plan

Screen: the app shell (rail, phone menu, page header, API-down state, placeholder pages) and the shared kit in `ui.tsx` and `index.css`.
Depth: full redesign, app scope. Theme: Cobalt (palette, faces, radius and surfaces only).
Status: plan only. Nothing in `frontend/` was changed. Nothing was run, rendered or linted.

## 1. What the owner does here

The owner never "visits" the shell. They use it to get to a page in one click and to know where they are.
It also sets the look of every button, field, tag and table on every other page.

## 2. The read

**Works and stays**

- A left rail with nine pages. Nine is more than seven, so a rail is earned. It stays.
- The phone menu logic: one button opens it, a link or the backdrop closes it, a route change closes it.
- Error text is plain and says what to do ("Cannot reach the backend. Start it with ...").
- Every shared helper in `ui.tsx` (`formatIst`, `safeHttpUrl`, `ExternalLink`) is correct. Only its look changes.

**Reads as generated**

- White cards with a border and a soft shadow on a grey page. Every list is a stack of these cards.
- Stock Tailwind slate and indigo, typed as class names in about 100 places. No tokens.
- Pastel pills (`rounded-full`) for every status, tier and workplace.
- Every control is 44px tall. That is a marketing size. An app is 32 to 40px.
- One flat list of nine equal links. The active one is an indigo pill.
- All content sits in one 896px centred column, so tables are squeezed.
- No type scale. Sizes and `font-semibold` are picked page by page.
- The placeholder page is the default "coming soon" card: title, grey line, grey pill.
- Loading is a bare line of text. Empty is a card with one sentence. Error is a pink box.
- Links are indigo and underlined everywhere, so the accent marks nothing.

**Broken or weak**

- `.card` has a border and a shadow together.
- The focus ring is a box-shadow with a fixed white offset. It is wrong on dark surfaces.
- The same error box is written three times (`ui.tsx:54`, `ResumePage.tsx:16`, `SettingsPage.tsx:44`).
- The home page `/` is a placeholder, so the first screen is nearly empty. This cannot be fixed by design alone (see Later).

## 3. Decisions in one block

- **Redesign** · full · app scope · shell plus shared kit
- **Shell** · the rail stays. It becomes a menu under 60rem (960px).
- **Theme** · Cobalt. Cool near-white paper, blue-grey ink, hairlines, one cobalt signal. No ASCII field, no cut corners, no graphite bands, no hero.
- **Signature** · the rail. A quiet paper-2 column. The current page is the only cobalt thing on it. Each row has a right-edge slot: today it shows the phase of a page that is not built, later it shows counts.
- **Accent** · three uses only: the one primary key of a page, the current selection (active rail row, pressed option), and state (a run that is running). Plus the focus ring. Links are ink, not cobalt.
- **States** · the shell loads no data. The shared kit draws loading, empty, error and full for every page.

## 4. Tokens

All colours and fonts go through tokens at `:root`. No `slate-*`, `indigo-*`, `bg-white`, `bg-[#...]` or `dark:` class is left anywhere after the build.

Files: `frontend/src/tokens.css` and `frontend/src/base.css`, written by the Hallmark scaffold for Cobalt with app scope. `index.css` imports both above the `@tailwind` lines. `tailwind.config.js` maps names to `var()`.

### Colour (light, from Cobalt)

| Role | Token | Used for |
| --- | --- | --- |
| Page | `--color-paper` | the canvas, panels, fields |
| Second neutral | `--color-paper-2` | rail, filter bar, table head, row hover |
| Third neutral | `--color-paper-3` | tags, pressed state, skeleton bars |
| Text | `--color-ink` | headings, row names, values |
| Text 2 | `--color-ink-2` | body in tables, labels, rail links |
| Quiet text | `--color-muted` | meta, table heads, field borders |
| Hairline | `--color-rule` | row lines, rail edge, header line |
| Strong line | `--color-rule-2` | button borders, link underlines |
| Signal | `--color-accent` | primary key, focus ring |
| Signal dark | `--color-accent-deep` | key hover, active rail text and icon |
| Signal edge | `--color-accent-edge` | the key's bottom edge |
| Signal wash | `--color-accent-wash` | active rail row, selected table row |
| On signal | `--color-accent-ink` | text on the primary key |
| State | `--color-success`, `--color-error` | status icons, error border and text |

New tokens to declare by role in `tokens.css`:

- `--color-warn: oklch(52% 0.12 75)` for the amber status icon.
- `--color-scrim: oklch(21% 0.028 262 / 0.45)` for the menu backdrop.
- `--radius-tag: 4px`, `--rail-w: 232px`, `--control-h: 36px`.
- `--shadow-key: 0 2px 0 0 var(--color-accent-edge)`.

Tailwind colour names: `paper`, `paper-2`, `paper-3`, `ink`, `ink-2`, `muted`, `rule`, `rule-2`, `accent` (`DEFAULT`, `deep`, `edge`, `wash`, `ink`), `focus`, `error`, `success`, `warn`, `scrim`.
Opacity suffixes such as `bg-ink/50` will not work with `var()` colours. Use the scrim token.

### Dark mode

The app follows the system setting today (`darkMode: "media"`). That stays. No toggle is added.
Dark is a second token block in `tokens.css`, not `dark:` classes:

```css
@media (prefers-color-scheme: dark) { :root:not([data-mode]) { /* tokens below */ } }
[data-mode="dark"] { /* same tokens */ }
```

Starting values, to be checked for contrast at build:

| Token | Dark value |
| --- | --- |
| paper, paper-2, paper-3 | `oklch(16% 0.012 258)`, `19%`, `22.5%` (lighter as it rises) |
| ink, ink-2, muted | `oklch(94% 0.008 250)`, `oklch(80% 0.014 255)`, `oklch(66% 0.018 256)` |
| rule, rule-2 | `oklch(28% 0.014 256)`, `oklch(36% 0.016 256)` |
| accent, accent-deep (hover) | `oklch(62% 0.16 258)`, `oklch(68% 0.15 258)` |
| accent-edge, accent-wash | `oklch(48% 0.14 260)`, `oklch(26% 0.05 258)` |
| accent-ink | `oklch(16% 0.012 258)` (dark text on the lighter key) |
| focus | `oklch(66% 0.17 258)` |
| error, success, warn | `oklch(72% 0.15 27)`, `oklch(76% 0.13 150)`, `oklch(78% 0.12 80)` |

In dark, `--shadow-card` is `none`. The hue never moves.

### Type

| Role | Face | Size at 960px and up | Under 960px | Weight |
| --- | --- | --- | --- | --- |
| Wordmark | display | 19.2px | 19.2px | 600 |
| Page title `h1` | display | 27.6px, line 1.15 | 23px | 600 |
| Section `h2` | display | 19.2px, line 1.25 | 19.2px | 600 |
| Prose | body | 16px, line 1.55 | 16px | 400 |
| Table cells, controls, rail links | body | 14px | 16px | 400, 500 for names and buttons |
| Labels, table heads, tags, meta | body | 12px | 14px | 500 |
| Ids and machine values (`.fact-id`) | mono | 12px | 13px | 400 |

- Faces: `--font-display: "Familjen Grotesk", system-ui, sans-serif`. `--font-body: "IBM Plex Sans", system-ui, sans-serif`. `--font-outlier: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`.
- The display face is only on the wordmark, `h1`, `h2` and large figures. Never on labels, buttons or data.
- Three weights in total: 400, 500, 600.
- Labels are sentence case, not tracked, never capitals, never mono.
- All numbers that compare use `tabular-nums` (class `num`).
- Fixed scale, ratio 1.2. No fluid sizes.

### Shape, space, motion

- Radius: 8px panels, 6px buttons and fields, 4px tags. No pills.
- Space: 2, 4, 8, 12, 16, 24, 40, 64. Nothing off this scale.
- Motion: only colour, `transform` and `opacity`. 120ms for a press, 220ms for hover and the menu. Never `transition-all`. `base.css` turns motion off for reduced-motion users.
- Layers: sticky top bar 300, menu 400.
- Breakpoint: one new screen `desk: "960px"`. Declare the full `screens` list in px and in order (`sm 640, md 768, desk 960, lg 1024, xl 1280, 2xl 1536`) so old classes keep working while pages are rebuilt.

## 5. The shell, region by region

### 5.1 Rail (960px and up)

- Element: the same `<aside>`. Width 232px. Sticky, full height (`100dvh`). Background `paper-2`. One hairline on the right. No shadow.
- It is a flex column: wordmark row, then `<nav aria-label="Main">` which fills the rest.
- **Wordmark row**: 64px tall, 16px side padding. "JobHunter" as plain text, display face, 19.2px, 600. No logo mark. Not a link (Today sits right below it).
- **Nav**: three groups and a pinned last row. Groups are split by 12px of space and one hairline. No group titles.
  1. Today, Jobs, Tracker (the daily loop)
  2. Companies, Runs (where jobs come from)
  3. Resume, Analytics, Coach (the owner)
  4. Settings, pushed to the bottom with `margin-top: auto`, still inside the nav
- **Row**: 40px tall, 4px gap between rows (44px pitch, so the hit target is 44px). 12px side padding, 6px radius. 18px icon, 12px gap, label in body 14px, weight 500. One weight in every state.
- **Row states**
  - Rest: `ink-2` text and icon, no background.
  - Hover: `paper-3` background.
  - Current page: `accent-wash` background, `accent-deep` text and icon. This is the only cobalt on the rail. `aria-current="page"` comes from `NavLink`.
  - Focus: 2px `focus` outline, offset -2px, shown at once.
  - Pressed: `paper-3`, 1px down.
- **Right-edge slot**: each row can hold one short item on the right, 12px, `muted`, tabular.
  - Today it shows `Phase 2`, `Phase 4`, `Phase 5`, `Phase 6` on Today, Tracker, Analytics and Coach. Those rows use `muted` text for the label too. The owner sees at a glance which pages work.
  - The text must be `Phase N`. It must never be `Coming in Phase N` (a test reads that string once on the page).
  - Later it shows counts.
- **Icons**: the same inline SVG paths in `navItems.ts`. No icon package. The paths may be redrawn on one grid with a 1.6 stroke.
- **Foot**: empty today. Reserved (see Later).

### 5.2 Main column

- `<main>` keeps the `<Outlet />`.
- One container for every page: max width 1120px, centred in the space right of the rail, 32px side gutters (16px under 960px), 20px top padding, 64px bottom.
- At 1280 the content is 984px wide. At 1920 the gutters grow and the content stays 1120px.
- The page is left-biased: titles, text, filters and tables all start on the same left edge.
- Prose and forms cap themselves inside the container: text at 65ch, single fields at 28rem. Tables use the full width.
- No footer.

### 5.3 Page header (new shared component `PageHeader` in `ui.tsx`)

Every page opens with the same block. It replaces the bare `<h1 className="text-2xl font-semibold">`.

```tsx
PageHeader({ title, back?, tags?, meta?, actions? })
```

- `back`: the page's own link, for example "Back to jobs". 14px, `ink-2`, underlined. Sits above the title.
- `title`: goes inside the `<h1>`. Nothing else goes inside the `<h1>`. Max width 40ch, balanced wrap, long words break.
- `tags`: status tags on the same line as the title, after it. Outside the `<h1>`.
- `meta`: one quiet line under the title. A count or a time. 14px, `muted`, tabular.
- `actions`: right side, bottom-aligned with the title. At most one `.btn-primary` per page. Others are `.btn-secondary`.
- A hairline closes the block. 16px above it, 24px below it.
- Under 960px the actions drop under the title, left-aligned.
- `PageHeader` must not import anything from `react-router-dom`. Two tests render pages with no router.

### 5.4 Top bar and menu (under 960px)

- **Top bar**: 56px, sticky, `paper` background, hairline below. 8px left padding.
  - Menu button: 44 by 44px icon button, `aria-label="Open menu"`, `aria-expanded`. Ghost style.
  - Wordmark beside it. Nothing on the right today.
- **Menu**: the same conditional block (`menuOpen && ...`) with `role="dialog" aria-modal="true" aria-label="Menu"`.
  - Backdrop: the same full-screen button, `aria-label="Close menu"`, `scrim` colour.
  - Panel: left side, 280px, at most 85% of the width, full height, `paper-2`, hairline on the right, no shadow.
  - Head row: 56px. Wordmark left. Close button right, 44 by 44px, `aria-label="Close menu"`.
  - Rows: the same groups as the rail. 44px tall, 4px gap, 16px text.
  - Enters with a 220ms fade and an 8px slide (`transform` and `opacity`). No exit animation, it unmounts.
  - It must stay unmounted when closed. Hiding it with CSS would break two tests.
- **Two small additions** the dialog pattern asks for, both in `Layout.tsx`:
  - Escape closes the menu.
  - Focus moves to the Close button on open and back to the menu button on close.
  If the build step must add no logic at all, move these two to the owner's list.

### 5.5 Placeholder pages (Today, Tracker, Analytics, Coach)

- No card.
- `PageHeader` with the page name as the title.
- "Coming in Phase N" sits in the `tags` slot: one element, text only, 14px, `muted`, with one small clock icon (`aria-hidden`). Not a pill.
- The summary sentence sits under the hairline: 19.2px, `ink-2`, max 52ch.
- Nothing else. No ghost layout of the future page, no drawing, no invented numbers.

### 5.6 Page not found

- Same pattern, no card. `h1` "Page not found". One line: "Use the menu to pick a page."

### 5.7 API-down state

- The shell has no logic for this today. Each page shows its own error.
- It is drawn by the shared `ErrorBox` (class `.alert`), placed right under the page header:
  - `paper` background, 1px `error` border, 6px radius, 12px padding.
  - One alert icon in `error` colour, then the message in `ink`, 14px. No pink fill.
  - `role="alert"` stays on the element that holds the text. One alert per page.
- Where a page has a retry today (Resume: "Try again"), the button is `.btn-secondary` and sits beside the alert on the right, or under it on a phone. It stays outside the `role="alert"` element.
- `ResumePage.tsx:16` and `SettingsPage.tsx:44` keep their own markup and take the `.alert` class, so all three look the same.

## 6. Shared controls

One control height: **36px** at 960px and up, **44px** under it. Buttons, fields and selects in one row always match.
At 36px each control gets a 44px hit target with a `::before` that extends 4px above and below. Keep 8px or more between controls.

### Buttons (`index.css`, class names kept)

| Class | Look | Use |
| --- | --- | --- |
| `.btn` | base: 36px, 12px side padding, 6px radius, 14px weight 500, 8px gap, no wrap | never alone |
| `.btn-primary` | the cobalt key: `accent` fill, `accent-ink` text, 2px `accent-edge` bottom edge | one per page, the main action |
| `.btn-secondary` | `paper` fill, 1px `rule-2` border, `ink` text, flat | all other actions |
| `.btn-danger` | as secondary, text in `error` | delete, remove |
| `.btn-ghost` (new) | no border, `ink-2` text | row actions, quiet actions |
| `.btn-icon` (new) | square, 36 by 36px (44 on a phone), needs an `aria-label` | menu, close |

States for every button:

- Hover: one colour step (primary to `accent-deep`, others to `paper-2`).
- Focus: 2px `focus` outline, 2px offset, instant.
- Pressed: primary moves down 2px and loses its edge. Others go to `paper-3`.
- Disabled: `opacity: 0.55`, `cursor: not-allowed` and the native `disabled`.
- Busy: `aria-busy="true"` shows a 14px spinner before the label. The label stays. The width does not jump.
- Pressed option (`aria-pressed="true"` on a `.btn-secondary`): `paper-3` fill, `ink` text, 1px `ink-2` border. A choice between two modes uses this, never the primary key (today `JobsPage.tsx:76-79` swaps to `.btn-primary`).
- No button says "Apply now" or "Send". The app only makes drafts.

### Fields

- `.input` (kept): 36px, full width, 6px radius, 1px `muted` border, `paper` fill, 10px side padding, 14px text (16px on a phone).
  - Hover: `paper-2` fill. Focus: inset 2px `focus` outline, border width never changes.
  - Error: `error` border plus `aria-invalid` plus a message. Disabled: the three channels above.
- Textarea: `.input` with `min-height: 6rem`, `resize: vertical`.
- Select: native `<select class="input">`. Native arrow.
- Checkbox: native, `accent-color: var(--color-accent)`. Its label row is 36px tall (44 on a phone).
- `.label` (new): 12px, weight 500, `ink-2`, 4px above the field.
- Helper and error text: 12px, one line reserved under the field only where a field can show one.

### Tags

| Part | What it is | Look |
| --- | --- | --- |
| `.chip` (kept) | a property: source kind, ATS, skill, workplace | 22px tall, `paper-3` fill, no border, 4px radius, 12px weight 500, `ink-2` |
| `Badge` (kept, same props) | a state | text plus one 14px icon, no fill, no border. Icon colour by tone |
| `TierTag` (new) | location tier | a small key with the words "Tier 1", "Tier 2", "Tier 3" |

`Badge` tones (the `tone` prop keeps its five values):

- `green`: check icon in `success`. Text `ink-2`.
- `amber`: alert icon in `warn`. Text `ink-2`.
- `red`: cross icon in `error`. Text in `error` too.
- `blue`: open ring icon in `accent`. Text `ink-2`. For "running" only.
- `slate`: no icon. Text `muted`.

`TierTag` shows rank by weight, not by hue:

- Tier 1: `ink` fill, `paper` text.
- Tier 2: `paper` fill, 1px `ink-2` border, `ink` text.
- Tier 3: `paper` fill, 1px `rule-2` border, `muted` text.
- No tier: nothing is drawn.

### Surfaces

- `.card` (kept): a panel. `paper` fill, 1px `rule` border, 8px radius, 16px padding (20px at 960px and up). **No shadow.** Only for content of a different kind, such as a form. Never for a row in a list. Never inside another `.card`.
- `.well` (new): `paper-2` fill, no border, 8px radius, 12 to 16px padding. For a filter bar or a toolbar.
- Order of choice: space first, then a hairline, then a well, then a card.

### Lists of records: the table recipe (`.table`, new)

Jobs, companies and runs are tables, not card stacks.

- Full width. No outer border. No card around it.
- Head: 12px, weight 500, `muted`, sentence case, no wrap, `paper-2` band, `rule-2` line below.
- Rows: at least 48px tall, hairline between rows, hover `paper-2`. A selected row uses `accent-wash`.
- First column names the row: weight 500, `ink`, a link with an underline on hover only.
- Numbers and dates: tabular, right-aligned for numbers.
- Last column holds the row's action.
- Under 960px each row becomes a labelled block. The name and the action stay in view.

### Filter bar recipe (new)

- A `.well`. Search field and its button on the first line. Selects below in a grid, each with a `.label`.
- Under 960px the selects fold into two columns.
- Filter state stays in the URL, as it is today.

### Links

- `.link` and `ExternalLink`: `ink` text, 1px underline in `rule-2`, underline turns `accent` on hover. No arrow glyph. `target` and `rel` stay.

### Loading, empty, error

- `Loading` keeps `<p role="status">Loading {what}...</p>`. It is drawn 12px, `muted`.
  - New optional prop `shape` (`"rows"`, `"detail"`, `"form"`): draws grey bars in the shape of what is coming, under the status line.
  - The bars are `aria-hidden` and hold no text. They are `paper-3`, still, and appear after 200ms.
  - There is still exactly one `role="status"`.
- `Empty` keeps one `<p>` that holds the sentence. No card. 16px, `ink-2`, max 52ch, 40px of space above and below, left-aligned.
  - New optional prop `action`: one button or link the page already has.
- `ErrorBox`: see 5.7.
- No toast. Success is the result itself, shown in place.

## 7. Wireframes

### Desktop, 1280

```
0                      232                                                    1280
+----------------------+------------------------------------------------------+
| JobHunter            |                                                      |
|                      |    Jobs                              [ Add a job ]   |
| ( ) Today    Phase 2 |    128 jobs                                          |
| [#] Jobs             |    ------------------------------------------------  |
| ( ) Tracker  Phase 4 |    +- filter bar (well) --------------------------+  |
| -------------------- |    | [ Search title or company        ] [Search]  |  |
| ( ) Companies        |    | Status   Source   City   Workplace   Role    |  |
| ( ) Runs             |    +----------------------------------------------+  |
| -------------------- |    Title            City       Tier    Found         |
| ( ) Resume           |    ------------------------------------------------  |
| ( ) Analytics Phase 5|    Data analyst     Pune       Tier 1  20 Dec        |
| ( ) Coach    Phase 6 |    ------------------------------------------------  |
|                      |    ML engineer      Remote     Tier 2  19 Dec        |
|                      |    ------------------------------------------------  |
| ( ) Settings         |    [ Previous ]      Page 1 of 6          [ Next ]   |
+----------------------+------------------------------------------------------+
  rail: paper-2, 232px     main: one container, max 1120px, 32px gutters
  [#] = current page       page header, then the page's own regions
  (accent wash)            (the rows and the action are a sketch, the Jobs plan owns them)
```

Placeholder page at 1280:

```
+----------------------+------------------------------------------------------+
| JobHunter            |                                                      |
|                      |    Today   (clock) Coming in Phase 2                 |
| [#] Today    Phase 2 |    ------------------------------------------------  |
| ( ) Jobs             |    Your daily list: the best new jobs and what       |
| ( ) Tracker  Phase 4 |    needs a follow-up.                                |
| ...                  |                                                      |
+----------------------+------------------------------------------------------+
```

### Phone, 390

```
 closed                              menu open
+------------------------------+    +----------------------+-------+
| [=]  JobHunter               |    | JobHunter        [x] | scrim |
+------------------------------+    |                      |       |
|                              |    | [#] Today    Phase 2 |       |
|  Jobs                        |    | ( ) Jobs             |       |
|  128 jobs                    |    | ( ) Tracker  Phase 4 |       |
|  [ Add a job ]               |    | -------------------- |       |
|  --------------------------  |    | ( ) Companies        |       |
|  [ Search...      ] [Search] |    | ( ) Runs             |       |
|  Status      Source          |    | -------------------- |       |
|  City        Workplace       |    | ( ) Resume           |       |
|  --------------------------  |    | ( ) Analytics Phase 5|       |
|  Data analyst                |    | ( ) Coach    Phase 6 |       |
|  Acme, Pune     Tier 1       |    |                      |       |
|  Found 20 Dec                |    | ( ) Settings         |       |
|  --------------------------  |    +----------------------+-------+
+------------------------------+      280px panel, rows 44px
  top bar 56px, sticky
  16px gutters, controls 44px
```

## 8. States

| Region | Loading | Empty | Error | Full |
| --- | --- | --- | --- | --- |
| Rail and top bar | none, loads no data | none | none | drawn |
| Phone menu | none | none | none | closed and open, both drawn |
| Placeholder pages | none | none | none | static, drawn |
| Any page's data region | `Loading`: status line plus skeleton | `Empty`: sentence plus optional action | `ErrorBox` under the header | the page's own |
| API down | per page | per page | `ErrorBox` with the client's message. Retry only on Resume | per page |

No logic today, so not built, listed for the owner:

- A shell-level "backend not reachable" notice.
- "Try again" on Jobs, Companies, Runs, Settings and the two detail pages.
- A route error boundary (a page that crashes shows a blank main area).

## 9. What must stay (tests pass with no test edits)

### `frontend/src/App.test.tsx`

- `screen.getByRole("navigation", { name: "Main" })` then `toHaveTextContent` for `Today, Jobs, Tracker, Companies, Analytics, Coach, Resume, Runs, Settings`.
  - Keep `<nav aria-label="Main">` in the rail (`Layout.tsx:60`).
  - There must be exactly one such nav while the menu is closed. All nine labels, Settings too, stay inside it.
- `screen.getByRole("button", { name: "Open menu" })`. Keep `aria-label="Open menu"`, `aria-expanded` and the click handler (`Layout.tsx:67-73`). Exactly one such button.
- `screen.getByRole("dialog", { name: "Menu" })`. Keep `role="dialog" aria-modal="true" aria-label="Menu"` and the `menuOpen &&` render (`Layout.tsx:81-82`).
- `dialog.querySelector('a[href="/tracker"]')`. Keep `NavLink to={item.to}`, `end` on `/` and `onClick={onNavigate}` (`Layout.tsx:27-30`).
- `screen.queryByRole("dialog")` is null after the click. Keep the unmount on close and the `useEffect` on `pathname` (`Layout.tsx:52-54`). No other `role="dialog"` in the shell.
- `screen.getByRole("heading", { level: 1, name })` for `Today`, `Tracker`, `Analytics`, `Coach`. Keep one `<h1>` whose only content is the name (`PlaceholderPage.tsx:10`). The wordmark is never a heading.
- `` screen.getByText(`Coming in ${phase}`) `` for `Phase 2`, `Phase 4`, `Phase 5`, `Phase 6`. Keep one element whose own text is exactly `Coming in Phase N` (`PlaceholderPage.tsx:12-14`). It must appear once on the page. The rail marker reads `Phase N` only.
- `screen.getByRole("heading", { level: 1, name })` for `Jobs`, `Companies`, `Runs`, `Run 11`, `Resume`. `PageHeader` must put the title, and only the title, in the `<h1>`.
- `screen.findByText(/No (jobs|companies|runs)/)`. `Empty` keeps the sentence as text in one element (`ui.tsx:69-71`). The shell adds no text that matches.
- `screen.findByRole("button", { name: "Read my resume" })`, `findByText("Groq key: not added yet")`, `getByText("See docs/OWNER_TODO.md")`, `getByText("Gemini key: added")`, `getByText(/Backend version: 0.1.0/)`. These belong to Resume and Settings. The shell must not repeat any of them.

### `frontend/src/pages/ApiDown.test.tsx`

- `render(<ResumePage />)` and `render(<SettingsPage />)` run with **no router**. `PageHeader`, `Empty`, `ErrorBox`, `Loading`, `Badge`, `TierTag` must not use `Link`, `NavLink` or any router hook.
- `screen.findByRole("alert")`. One alert only. `ErrorBox` keeps `role="alert"` (`ui.tsx:57`). The shell adds no `role="alert"`.
- `findByRole("alert")` with `toHaveTextContent("Database is down.")`. The message stays as text inside the alert.
- `screen.getByRole("button", { name: "Try again" })`. Stays a button with that name.

### Other page tests that read shared parts

- `screen.getByRole("status")` with `toHaveTextContent("Loading jobs" | "Loading runs" | "Loading companies" | "Loading the job" | "Loading the run" | "Loading status")`. `Loading` keeps `role="status"` and the words `Loading {what}` (`ui.tsx:65-67`). Skeleton bars are `aria-hidden`. The shell adds no `role="status"`.
- `ExternalLink` keeps `href`, `target="_blank"`, `rel="noopener noreferrer"`, and plain text for unsafe URLs (`ui.tsx:39-52`; `JobDetailPage.test.tsx:38-41, 64`).

### Wiring that stays

- `navItems.ts:8-18`: the `NAV_ITEMS` export, every `to` and `label`, the `icon` field. New fields are optional (`group`, `phase`).
- `App.tsx:14-75`: every route, every `PlaceholderPage` prop (`name`, `summary`, `phase`), the `*` route with `h1` "Page not found".
- `ui.tsx`: `errorText` (:3), `formatIst` (:14), `formatDuration` (:20), `safeHttpUrl` (:28) are untouched. `Badge` keeps `tone` and `children` (:73).
- `index.css:18-41`: class names `.card`, `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-danger`, `.input`, `.fact-id`, `.chip` all stay. Pages use them in about 90 places.
- `Layout.tsx:83-88` and `:95-99`: both "Close menu" buttons and their handlers. `Layout.tsx:111-112`: `<main>` and `<Outlet />`.
- `index.html`: `<title>JobHunter</title>`, `#root`. `tailwind.config.js:3-4`: content globs and `darkMode: "media"`.

## 10. Later (a place is reserved, nothing is built now)

- **Rail right-edge slot**: counts. New jobs on Today, follow-ups due on Tracker, open questions on the Question Inbox.
- **Question Inbox**: a tenth row in group 1, after Tracker.
- **Rail foot**: last run time in IST and its result, and the backend state from `/api/status`.
- **Top of main**: a strip for "backend not reachable" once the shell checks it.
- **Page header `meta` and `actions` slots**: "updated at", sort, a tier legend.
- **`TierTag`**: a hint that lists the cities of each tier, once `/api/meta` sends them.
- **Match score**: a shared figure with a "why it matched" disclosure. It uses the tag and disclosure styles here.
- **Skills, years, seniority**: `.chip` for skills, plain labelled values for the rest.
- **Tracker statuses**: `Badge` gets more states. Same text-plus-icon rule.
- **Search across pages** (Ctrl K): under the wordmark in the rail.
- **Undo strip** for destructive actions, in place of a confirm.
- **A light and dark switch**: the token block already supports `data-mode`.
- **Home page**: `/` is a placeholder until Phase 2. A link from it to Jobs would help, but it is new content, so it is the owner's call.

## 11. Files

- Edit: `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/components/Layout.tsx`, `frontend/src/components/navItems.ts`, `frontend/src/components/ui.tsx`, `frontend/src/pages/PlaceholderPage.tsx`, `frontend/src/App.tsx` (only the markup of the not-found element).
- Create: `frontend/src/tokens.css`, `frontend/src/base.css`. Font files only after the owner says yes.
- Delete: none. Tests edited: none.
- First lines of `index.css`: the Hallmark stamp with `shape: app screen`, `theme: Cobalt`, `redesign: full`, `nav: rail, kept`, `signature: the rail with its right-edge slot`, `states: loading, empty, error`. Then the critique line. Then the two imports. Then the `@tailwind` lines.

## 12. Notes for the other screens

- Use `PageHeader` for the title. One `.btn-primary` per page. Today Jobs has 4, Resume 4, Companies 3.
- A two-way choice ("How to add" on Jobs) uses `.btn-secondary` with `aria-pressed`, not the primary key.
- `Badge` is for state only. "Tier N" (`JobDetailPage.tsx:56`) moves to `TierTag`. Workplace (`JobsPage.tsx:22`, `JobDetailPage.tsx:55`) moves to `.chip`. If they stay on `Badge`, they get a status icon.
- Lists of jobs, companies and runs use the table recipe, not `.card` per row.
- Remove every `dark:` class and every `slate-*` or `indigo-*` class. Use token names.
- Use `desk:` for the one layout switch at 960px.

## 13. Risks and open questions

1. **Fonts need a yes.** Cobalt uses Familjen Grotesk and IBM Plex Sans. Both are free. The README says the app loads no fonts or CDNs, so the files must sit in the project. The owner was asked about Inter and Heroicons and has not answered. Inter is not part of this theme. Heroicons are not needed, the icons are inline. Until the owner agrees, the tokens fall back to the system font and the layout still holds.
2. **Tests cannot see CSS.** Vitest runs with `css: false`. A broken import or token will pass every test. The build needs a real look in a browser and the Hallmark lint.
3. **`@import ... layer(base)` with Tailwind 3** must be checked once in Vite.
4. **`base.css` sets `h1 { max-width: 20ch }`.** `PageHeader` must set its own width or long job titles wrap early.
5. **Mixed look while pages are rebuilt.** The shell and the class names change first. Old pages keep slate classes until each is done.
6. **Dark values are a first pass.** Each pair needs a contrast check.
7. **Escape and focus in the menu are new logic.** Small, but new.
8. **Two buttons are both named "Close menu".** Kept as wiring. A screen reader hears it twice.
9. **Phase markers in the rail are the one new piece of text.** They repeat a fact from `App.tsx`. Drop them if the owner wants zero additions. The rows then only turn muted.
10. **The error text names `./jh.ps1`.** The owner is on Linux and uses `make`. The words live in `client.ts:69` and are the owner's to change.
11. **The working tree is not clean.** Hallmark wants one readable diff. Build after the Phase 1 commit.
12. **No outside site was opened for this plan.** This step makes no network calls. The structure comes from the brief.
