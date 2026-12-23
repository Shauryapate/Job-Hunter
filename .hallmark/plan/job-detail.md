# Job detail: redesign plan

Screen: `/jobs/:id`. File: `frontend/src/pages/JobDetailPage.tsx`.
Depth: full redesign, app screen, inside the shell it has.
Theme: Cobalt lends palette, faces, radius and surfaces only. No ASCII field, no hero, no marketing parts.
This is a plan. Nothing is built yet. `sloplint` was not run in this step (no node in the planning step).

```
- Redesign  · full · 1 app screen (/jobs/:id)
- Before    · four equal white cards, pill badges in four colours, no primary action; the facts and the plain-text description are right and stay
- Keeps     · every link, handler, heading, label and fallback text listed in section 8
- Files     · edit: frontend/src/pages/JobDetailPage.tsx · needs from the system: index.css tokens, ui.tsx parts · create: none · delete: none · tests: not edited
- Screen    · job header with one action, a fact strip, description beside a record rail · states: loading, error, full
- Signature · the fact strip
```

## 1. What the owner does here

He opens one job from the list. He decides in a few seconds: is it open, is it near home, how fresh is it.
Then he reads the description. Then he goes out to the posting and applies there by hand.
The app never applies. Every link on this screen only opens another site in a new tab.

## 2. What reads as generated today

| What | Where | Hallmark gate |
| --- | --- | --- |
| Four white cards of equal weight, stacked. Each has a border and a shadow. | `JobDetailPage.tsx:50,74,87,92`, `index.css:19` | surface ladder, F24, white cards on a tinted page |
| Two tinted boxes inside a card for the placeholders. | `JobDetailPage.tsx:87-90` | Floor 11 (card in a card), gate 4 |
| Filled pill badges in green, blue and amber. Tier is amber for no reason. | `JobDetailPage.tsx:54-56`, `ui.tsx:73-82` | gate 23 (accent is a signal), Cobalt: status is text with one icon, never a pill |
| Stock `slate-*` and `indigo-*` classes. No tokens. | whole file, `index.css` | Floor 1, gate 48 |
| No primary action. The apply link is a small underlined link at the end of a label list. It looks the same as "Open posting". | `JobDetailPage.tsx:64-70` | F4 |
| All facts in one flat label list. Status, workplace and tier float above it with no labels. | `JobDetailPage.tsx:53-71` | no lead, no signature |
| Raw values shown as copy: `open`, `hybrid`. | `JobDetailPage.tsx:54-55` | craft 6 |
| Description at 14px across the full width (about 100 characters a line). | `JobDetailPage.tsx:94` | gate 25 (16px, 45 to 75ch) |
| Loading is one bare line of text. No skeleton. Three dots, not a real ellipsis. | `JobDetailPage.tsx:46`, `ui.tsx:66` | flow.md four states, craft 6 |
| Headings are body size with `font-semibold`. Weak order. | `JobDetailPage.tsx:75,93` | type scale |
| Every link is underlined indigo. | `JobDetailPage.tsx:43`, `ui.tsx:47` | accent used as a fill for all links |

## 3. The new composition

No cards on this screen. The page is paper. Parts are split by space and by 1px hairlines.

Order, top to bottom:

1. **Back row.** The link "Back to jobs".
2. **Job header.** Title and company on the left. The one primary action on the right.
3. **Fact strip.** One ruled line of facts: Status, Cities with the tier tag, Workplace, Posted. This is the signature.
4. **Two columns.**
   - Left, main: **Description**. The long read.
   - Right, rail (19rem, sticky): **Record** (first seen, last seen, closed), **Sources**, **Reserved** (the two placeholders).

DOM order is: back row, header, fact strip, description, rail. It is the same order on desktop and phone. No reordering with CSS.

### 3.1 Back row

- One text link: `Back to jobs`, to `/jobs`. Words stay.
- A small chevron-left icon before it. Inline SVG, `aria-hidden="true"`.
- Size: label size (13px desktop, 14px phone), 32px line box, 44px hit target (padding or a `::before` inset).
- Colour: `--color-ink-2`. Underline in the accent on hover only. Focus ring at once.
- The shell keeps "Jobs" marked as the current page in the nav. That is the accent's "current selection" use.

### 3.2 Job header

A grid: `minmax(0, 1fr) auto`, gap `--space-lg`, items aligned to the top.

Left:
- `h1` = the job title. Only the title text inside it. Display face, weight 600, 28px desktop, 23px phone, line-height 1.15, tracking -0.02em, `overflow-wrap: break-word; min-width: 0; text-wrap: balance`. One weight, one colour.
- Company name under it. Body face, 16px, weight 500, `--color-ink-2`.

Right, the action block (about 15rem wide):
- **`Apply link`**: the one filled primary on the page. It is an `<a>`, not a button. It opens the posting's apply page in a new tab.
  - 40px high, 16px side padding, radius `--radius-input` (6px), `--color-accent` fill, `--color-accent-ink` text, body face weight 500.
  - External-link icon after the text, 16px, `aria-hidden="true"`, 8px gap. It is its own element, not an arrow typed into the text.
  - Hit target 44px (a `::before` inset of 2px).
  - States: hover one step darker (`--color-accent-deep`) or a 1px lift, press a 1px drop, focus ring 2px `--color-focus` at 2px offset. No transition on size or position.
- Under it, one quiet line, 13px, `--color-muted`: `Opens the posting in a new tab. You apply there yourself.` The link points at it with `aria-describedby`. This is the only new line of words on the screen. It makes the hard rule plain: the app does not apply.
- When there is no safe link: the block shows the plain text `No apply link` in `--color-muted`, 14px. No button. No helper line.
- When the job is closed: the same link takes the secondary style (outlined, paper fill, ink text). No filled primary on a closed job. The logic does not change, only the class.

The old `Apply` label row goes away, because the link is now the control. The link text stays `Apply link`.

### 3.3 Fact strip (the signature)

A `<dl>` between two hairlines (`1px --color-rule` above and below), 16px padding top and bottom.
Each fact is a `<div>` with a `<dt>` and a `<dd>`.

| Cell | dt | dd | Shown when | Width |
| --- | --- | --- | --- | --- |
| 1 | `Status` | status tag: one icon and the word (`open` or `closed`, first letter raised by CSS) | always | auto |
| 2 | `Cities` | the cities joined by commas, or `location_raw`, or `Not stated`. The tier tag (`Tier 1`) sits beside the cities. | always; tier tag only when `location_tier` is not null | `1 1 0`, `min-width: 0`, wraps |
| 3 | `Workplace` | `remote`, `hybrid` or `onsite`, first letter raised by CSS | only when not `unknown` (as today) | auto |
| 4 | `Posted` | `formatIst(posted_at)` or `Not stated`, tabular numerals | always | auto |

- Desktop: the cells sit in one row (flex). A vertical hairline parts them. No leading padding on the first cell, no trailing padding on the last. 24px padding between.
- `dt`: body face, 13px, weight 500, `--color-muted`, sentence case, no tracking, no capitals. `dd`: body face, 16px, weight 400, `--color-ink`.
- Status tag: text with one icon, no filled chip, no dot. Open: check-in-circle icon, ink. Closed: minus-in-circle icon, word in weight 500. No green and no red here. The word carries the state.
- Tier tag: a small neutral tag, 24px high, radius 6px, 13px text. Rank is shown by line weight, not hue: Tier 1 has an ink border and ink text, Tier 2 a `--color-rule-2` border and ink-2 text, Tier 3 a `--color-rule` border and muted text. Never the accent. The tag must be the same part the Jobs list uses.
- Why it is the signature: it answers the four questions the owner has in one line. Is it open. Where is it and how close to home. How do I work. How fresh. The place with its tier is the thing this app knows that a job board does not.

### 3.4 Description (main column)

- `h2` `Description`. Display face, weight 600, 19px.
- The text block: body face, 16px, line-height 1.6, `--color-ink`, max width 72ch, `overflow-wrap: break-word`.
- It stays one element with the raw text as its only child and the inline style `white-space: pre-wrap`. Never HTML. No splitting into paragraphs. No "show more" (the screen has no logic for it).
- No card, no well. It sits on paper.

### 3.5 Rail (right column)

`<aside>`, 19rem wide, `position: sticky; top: var(--space-lg); align-self: start` on desktop. So the links out stay in view while he reads a long description. Three groups, parted by hairlines, 16px padding each.

**Record** (a `<dl>`, no heading):
- Rows: `First seen`, `Last seen`, and `Closed` only when `closed_at` is set (as today).
- Each row: `dt` left (13px, weight 500, muted), `dd` right (14px, tabular numerals, ink). Row height 36px. Hairline between rows.

**Sources** (`h2` `Sources`, then a list, `<ul>`):
- This is a list, not a table. Each source has three short fields and the rail is narrow. A table would need a sideways scroll.
- Each `<li>`, key unchanged:
  - Line 1: source tag on the left (`s.kind`, a neutral tag, radius 6px, `--color-paper-2` well, 13px, body face, never a pill). On the right: the link `Open posting` with the external-link icon (14px, `aria-hidden`), or the text `No link` in muted.
  - Line 2: `last seen {date}`, 13px, muted, tabular numerals.
- `Open posting` is a text link, secondary: ink text, `--color-rule-2` underline, accent underline on hover. 32px line box, 44px hit target. It must never look louder than `Apply link`.
- Hairline between items.

**Reserved** (two plain lines, no heading):
- `<p>Score (Phase 2)</p>` and `<p>Tailored resume (Phase 3)</p>`. Exact text, each in its own element.
- 13px, `--color-muted`. No box, no well, no dashed outline. They read as notes, not as content.

### 3.6 Sizes and density

- Type scale (fixed, ratio 1.2 from 16px, no fluid sizes): 13, 16, 19, 23, 28. System token names win.
- Faces: Familjen Grotesk only on `h1` and `h2`. IBM Plex Sans on everything else (labels, links, buttons, data). No mono on this screen. Three weights: 400, 500, 600.
- Controls: one button size (40px). Links are 32px line boxes. Every one has a 44px hit target.
- Spacing from the scale only: 8, 12, 16, 24, 40.
- Two columns: `grid-template-columns: minmax(0, 1fr) 19rem`, gap 40px. In today's shell (content 864px wide) the description column is about 520px, near 60 characters a line. If the shell gets wider, the description stops at 72ch and the rail may grow to 20rem.

### 3.7 What the accent marks

Only three things: the filled `Apply link`, the focus ring, and the underline on a hovered link. Plus "Jobs" as the current page in the shell nav. Nothing else is cobalt: no tag, no icon, no heading, no rule.

### 3.8 Phone, under 60rem

- One column, in DOM order: back row, header, fact strip, description, record, sources, reserved.
- `h1` 23px. Body stays 16px. Labels step up to 14px.
- Fact strip becomes ruled rows: `dt` left, `dd` right, 44px minimum row height, a horizontal hairline between rows. The vertical hairlines are reset.
- `Apply link` is pinned to the bottom edge: one bar, paper background, hairline on top, 8px padding plus `env(safe-area-inset-bottom)`. The link is full width and 44px high. It is the same DOM node as on desktop (`position: fixed` under 60rem, static above). Never a second copy. The helper line is visually hidden on phone but still describes the link.
- The page gets bottom padding equal to the bar height while the bar shows. The bar sits under the shell's menu dialog in z-order.
- When there is no safe link, there is no bar. `No apply link` stays in the header as plain text.
- The rail is not sticky on phone.

## 4. States

| State | App logic today | How it is drawn |
| --- | --- | --- |
| Loading | Yes. `<Loading what="the job" />` | The status line stays: `role="status"`, text "Loading the job...", 14px muted. Under it a skeleton in the shape of the page: a title bar (28px high, 60% wide), a company bar (40%), a strip of four blocks, eight text lines on the left, three blocks on the right. The skeleton is `aria-hidden="true"`, static `--color-paper-3` wells, no shimmer. It must not carry `role="status"`. |
| Error: bad id | Yes. "This job link is not valid." No API call. | The back row stays. Below it the error box: `role="alert"`, 1px `--color-error` border, paper fill, alert icon and the message in ink. No header, no strip. The back link is the way out. |
| Error: load failed | Yes. `errorText(e)`, for example "Not found". | Same error box. |
| Full | Yes | Sections 3.1 to 3.5. |
| Full, closed job | Yes (`status`, `closed_at`) | Status tag says Closed. `Closed` row shows in the record. `Apply link` drops to the secondary style. |
| Missing facts | Yes | `Not stated` for cities and posted. Workplace cell and tier tag are left out. `No apply link`. `No link` for a source. All as plain muted text. |
| Empty | No logic | Not drawn. See "For the owner". |

For the owner (no logic today, so not built):
- No retry on a failed load.
- No line for a job with zero sources or an empty description. The heading would stand alone.
- When the id changes while the page is open, the old job stays on screen under the loading line. Not changed here.

## 5. Later phases: where each part goes

Not built now. The layout leaves a clear place for each.

| Later part | Its place |
| --- | --- |
| Match score (Phase 2) | A new first cell in the fact strip ("Match", a figure in tabular numerals). The `Score (Phase 2)` line leaves the reserved group. |
| "Why it matched" | First group in the rail, above the record. A short list. |
| AI job details: skills, years, seniority | A block at the top of the main column, above the description. Years and seniority as a `dl`, skills as neutral tags. |
| Tailored resume (Phase 3) | A secondary button in the header action block, under `Apply link`. It makes a draft. Its label says "draft". The `Tailored resume (Phase 3)` line leaves the reserved group. |
| Other drafts (cover note, message) | Same action block, secondary. Named "Draft ...". Never "Send", never "Apply now". |
| Tracker status and dates (Phase 4) | A status select in the header action block. The record `dl` in the rail grows into a dated list (saved, applied, interview). |
| Question Inbox | A "Questions" group at the foot of the main column, or a count link in the rail. |
| Link from the company name to its Companies row | The company line in the header. Not added now: the page has no such link today. |
| What each tier means | A short note or tooltip on the tier tag. Needs the tier cities from the server, not typed into the page. |
| More filters, Today page | Other screens. |

## 6. Shared parts this screen needs from the system

- Tokens in `index.css` and as Tailwind theme names: paper (3 steps), ink, ink-2, muted, rule, rule-2, accent, accent-deep, accent-ink, focus, error, radius (6px, 8px), the spacing scale, the type scale, z levels. No `slate-*` or `indigo-*` class left in the page.
- Page header: back link, `h1`, one sub line, an action slot on the right.
- Fact strip (`dl` with hairlines, row on desktop, ruled rows on phone).
- Status tag (text and one icon). Tier tag (1, 2, 3 by line weight). Source tag.
- `ExternalLink` with two looks: `primary` (the filled 40px key) and `text` (the default). Same `href`, `target`, `rel` and `safeHttpUrl` guard as today. Add a prop, do not rename one.
- Secondary button style (for the closed-job case and later actions).
- Error box (`role="alert"`). Loading line (`role="status"`) and skeleton blocks.
- Ruled list and key-value `dl` rows.
- Icons as inline SVG, all `aria-hidden`: chevron-left, external link, check-in-circle, minus-in-circle, alert.
- Main-plus-rail grid recipe. Pinned bottom action bar recipe for phone.
- The 60rem breakpoint as a named Tailwind screen (the shell uses 64rem today).

## 7. Wireframes

Desktop, 1280 wide. Sidebar 240, content column 864 today. `[^]` is the external-link icon, `(v)` the status icon.

```
+-----------+------------------------------------------------------------------------+
| JobHunter |  < Back to jobs                                                        |
|           |                                                                        |
| Today     |  Data Scientist                              +---------------------+   |
| Jobs    * |  Acme Analytics                              |   Apply link   [^]  |   |
| Tracker   |                                              +---------------------+   |
| Companies |                                              Opens the posting in a    |
| Analytics |                                              new tab. You apply there  |
| Coach     |                                              yourself.                 |
| Resume    |  --------------------------------------------------------------------  |
| Runs      |  Status     | Cities               | Workplace  | Posted               |
| Settings  |  (v) Open   | Pune  [Tier 1]       | Hybrid     | 1 Dec 2026, 9:30 am  |
|           |  --------------------------------------------------------------------  |
|           |                                                                        |
|           |  Description                            First seen   2 Dec 2026, 9:30  |
|           |                                         -----------------------------  |
|           |  Line one                               Last seen   15 Dec 2026, 9:30  |
|           |  <b>not bold</b>                        -----------------------------  |
|           |  Line three                             Sources                        |
|           |  ...                                    [greenhouse]  Open posting [^] |
|           |  (16px, max 72ch, plain text)           last seen 15 Dec 2026, 9:30 am |
|           |                                         -----------------------------  |
|           |                                         Score (Phase 2)                |
|           |                                         Tailored resume (Phase 3)      |
+-----------+------------------------------------------------------------------------+
   240            main column, about 520                   rail, 19rem, sticky
```

Phone, 390 wide.

```
+--------------------------------------+
| [=]  JobHunter                       |
+--------------------------------------+
| < Back to jobs                       |
|                                      |
| Data Scientist                       |
| Acme Analytics                       |
| ------------------------------------ |
| Status                      (v) Open |
| ------------------------------------ |
| Cities                Pune  [Tier 1] |
| ------------------------------------ |
| Workplace                     Hybrid |
| ------------------------------------ |
| Posted       1 Dec 2026, 9:30 am IST |
| ------------------------------------ |
|                                      |
| Description                          |
| Line one                             |
| <b>not bold</b>                      |
| Line three                           |
| ...                                  |
| ------------------------------------ |
| First seen   2 Dec 2026, 9:30 am IST |
| Last seen   15 Dec 2026, 9:30 am IST |
| ------------------------------------ |
| Sources                              |
| [greenhouse]        Open posting [^] |
| last seen 15 Dec 2026, 9:30 am IST   |
| ------------------------------------ |
| Score (Phase 2)                      |
| Tailored resume (Phase 3)            |
|                                      |
+======================================+
| [          Apply link  [^]         ] |   pinned, same DOM node
+--------------------------------------+
```

## 8. What must stay (tests pass with no test edits)

Test file: `frontend/src/pages/JobDetailPage.test.tsx`. Tests run in jsdom with `css: false`, so only markup and inline styles count.

Queries the tests use, and what each one forces:

| Query (test line) | What must stay |
| --- | --- |
| `screen.getByRole("status")` has text `"Loading the job"` (29) | `<Loading what="the job" />` (`JobDetailPage.tsx:46`, `ui.tsx:66`). Exactly one `role="status"` on the page while loading. The skeleton is `aria-hidden` and has no role. |
| `findByRole("heading", { level: 1, name: "Data Scientist" })` (35, 61) | An `h1` whose only content is `job.title` (`:51`). No tag, icon text or hidden words inside the `h1`. |
| `expect(api.getJob).toHaveBeenCalledWith(7)` (36) | `Number(id)` and `getJob(num)` (`:24,32`). |
| `getByRole("link", { name: "Open posting" })` with `href`, `target="_blank"`, `rel="noopener noreferrer"` (37-40) | `<ExternalLink url={s.url}>Open posting</ExternalLink>` per source (`:80`, `ui.tsx:43-46`). Name is exactly "Open posting": the icon is `aria-hidden`, no `aria-label`, no hidden words. No second "Open posting" link anywhere else (for example not in the header). |
| `getByRole("link", { name: "Apply link" })` with the apply `href` (41) | `<ExternalLink url={job.apply_url ?? job.url}>Apply link</ExternalLink>` (`:66`). Exactly one in the DOM: no extra copy for the phone bar. Name is exactly "Apply link". |
| `getByText("Score (Phase 2)")`, `getByText("Tailored resume (Phase 3)")` (42-43) | Each text alone in its own element, once (`:88-89`). |
| `getByText(/Line one/)` then `toHaveStyle({ whiteSpace: "pre-wrap" })`, `textContent` contains `<b>not bold</b>`, `querySelector("b")` is null (44-47) | One element that holds `{job.description_text}` as its direct text, with the inline `style={{ whiteSpace: "pre-wrap" }}` (`:94-96`). Never `dangerouslySetInnerHTML`. No splitting. |
| `queryByRole("link", { name: "Open posting" })` and `{ name: "Apply link" }` are absent; no `a[href^="javascript"]`; `getByText("No apply link")` (62-65) | The `safeHttpUrl(...)` checks (`:65,80`, `ui.tsx:28-36`). The text `No apply link` once, alone in its element. The text `No link` for a source with no safe URL. |
| `findByRole("alert")` has text `"Not found"` (71) | `<ErrorBox text={error} />` (`:47`, `ui.tsx:54-63`). Exactly one `role="alert"`. |
| `findByRole("alert")` has text `"not valid"`, `getJob` not called (76-77) | The integer check and the message "This job link is not valid." (`:27-31`). |

Also kept, though no test reads them:
- Route `jobs/:id` (`App.tsx:27`). `useParams`, the `live` guard, the effect on `[id]` (`:17-39`).
- `<Link to="/jobs">Back to jobs</Link>` (`:43-45`).
- Company name (`:52`). Status text from `job.status` (`:54`). Workplace only when not `unknown` (`:55`). `Tier {n}` only when not null (`:56`).
- Labels and fallbacks: `Cities`, `Posted`, `First seen`, `Last seen`, `Closed`, `Not stated` (`:59-63`).
- `h2` `Sources` (`:75`), `h2` `Description` (`:93`). List item key `${s.kind}-${s.source_key}` (`:78`). `last seen {formatIst(...)}` (`:81`).
- `formatIst` output is not changed (`ui.tsx:14-18`).
- There is no `data-testid`, form, field or `id` on this screen today.

Words that change (for the handoff):
- Added: `Opens the posting in a new tab. You apply there yourself.`
- Added labels for facts that had none: `Status`, `Workplace`.
- Removed: the label `Apply` (the link is now the header control).

## 9. Risks

1. A second "Apply link" or "Open posting" in the DOM breaks `getByRole`. One node each. The phone bar is CSS on the same node.
2. Any hidden text, `aria-label` or tag inside the `h1` or the two links changes their names and breaks the tests.
3. The skeleton must not add a second `role="status"`.
4. The description must stay one text node with the inline style. No clamp, no paragraph split.
5. Fonts: Familjen Grotesk and IBM Plex Sans must be stored in the project. That is a new dependency or new font files. The owner has not said yes. Until then the tokens fall back to `system-ui`, which the app scope allows. Icons are inline SVG, so no icon package is needed.
6. The shell container is `max-w-4xl` (`Layout.tsx:111`). This plan fits it. If the shell plan changes the width, the 72ch cap and the rail width in 3.6 apply.
7. The pinned phone bar needs bottom padding on the page, the safe-area inset, and a z level under the menu dialog.
8. The closed-job style change and the one added helper line need the owner's OK.
9. Tier tag, status tag and source tag must match the Jobs list plan. Other planners write in parallel; the system step must settle one version.
10. Long values: a title with no spaces, a long `location_raw`, many cities. The header and the Cities cell wrap (`min-width: 0`, `overflow-wrap: break-word`). The Posted cell needs about 12rem.
11. Dark mode: the app follows the system setting today with `dark:` classes. The token set needs a derived dark block, or dark mode is dropped. Owner's call.
12. Breakpoint: Hallmark says 60rem. The shell switches at 64rem today. Between the two, the page is two columns with no sidebar. It fits (864px).
13. A sticky rail taller than the window (many sources) would cut off. Then drop sticky for that case.
