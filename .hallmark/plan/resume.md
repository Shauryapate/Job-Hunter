# Resume screen: redesign plan

Hallmark, full redesign, app screen. Theme: Cobalt (palette, faces, radius and surfaces only).
Route `/resume`. Files the build step will edit: `frontend/src/pages/ResumePage.tsx`,
`frontend/src/components/FactsView.tsx`, `frontend/src/components/EditText.tsx`.
No test file is edited. No logic, prop, handler or API call changes.

Picks line: `Screen · resume facts ledger with a sticky review head · states: loading, empty, error, full`

All sample text in this plan is made up.

---

## 1. What the owner does here

The owner comes here to check what the app read from the resume PDF.
Every line the app later writes about the owner must come from this list of facts.
So the job is: read the PDF, look at every fact, fix or remove the wrong ones, then confirm.
After that the owner comes back only to correct a fact or to read a new PDF.

## 2. The read of the current screen

- **What it is for.** One owner checks parsed facts and confirms them. The one action is "Confirm, this is correct".
- **What works and stays.** The five sections in resume order. One page-wide edit mode with Save and Cancel. The fact id shown beside every fact. The ask before a re-read. The plain wording.
- **What reads as generated.**
  - A stack of six equal white cards with a border and a shadow on a grey page (`index.css:19`, craft 3 surface ladder).
  - Bullets are bordered boxes inside a section card: a card inside a card (`FactsView.tsx:50` inside `FactsView.tsx:14`, Floor 11, gate 4).
  - Stock Tailwind indigo and slate written as utility colours, no tokens (Floor 1, gate 48).
  - Filled pill badge for status and pill chips (`ResumePage.tsx:30`, `index.css:39`). Cobalt says status is text with one icon.
  - Every control is 44px tall with 14px text: marketing sizes in a work screen (gate 39b).
  - The action row is a card holding four buttons of the same weight. The primary sits second.
  - A red bordered "Remove" button on every row in edit mode. Twenty red buttons are louder than the one primary (craft 9).
  - Field labels repeat the section name: "Contact name", "Education 1 institution" (`FactsView.tsx:119`, `:163`).
  - Yellow, amber and red tinted alert boxes with coloured borders: the stock alert look.
  - Loading is one line of text. There is no skeleton.
  - Three dots typed as "..." in "Loading your resume..." and "Reading..." (F2).
  - Numbers and terms look the same. Only a hover tooltip tells them apart.
- **What is broken.**
  - The buttons scroll away. After editing a bullet far down the page the owner must scroll up to save.
  - An error after Save or Confirm shows at the top of the page, out of view.
  - A long read gives no feedback except greyed buttons.
  - The hidden file input and its button are two tab stops with the same name.
  - Empty values show a faint "-" with low contrast (`EditText.tsx:13`).

## 3. The signature

**The fact line.** One ruled row: the fact id in a mono gutter on the left, the sentence beside it,
and under the sentence the numbers and terms the app pulled out of it.

```
exp1.b1    Cut report time by 40% using Python
           [40%] [Python]
```

The whole screen is a ledger of these lines. The owner remembers that every claim has an address.
Later phases point at these addresses (a match reason, a tailored bullet), so the id column is the thing to make exact.
The id is a machine value, so mono is allowed for it. Nothing else on the screen is mono except the pulled numbers.

## 4. Composition

One column inside the shell's content area. No cards. Whitespace and hairlines do the grouping.
The page is left-aligned. The ledger is designed for a content width of 896 to 1040px.

### Regions, top to bottom

**A. Review head** (sticky on desktop)

- One row, 56px tall. Paper background and a bottom hairline when it is stuck.
- Left: `h1` "Resume", 24px, display face, weight 600. The accessible name must stay exactly "Resume".
- Beside it: the status, as text with one leading icon. Not a pill, no fill. It keeps `data-testid="status-badge"` and is a sibling of the `h1`, never a child.
  - "Parsed, needs your check": the icon is in the accent colour, the text is ink.
  - "Confirmed on 5 Mar 2026" (sample): a check icon in the ok colour, the text is ink-2.
- Right: the **review actions**, 40px buttons, the primary always last (far right).
  - Read mode: `Edit` (secondary), then `Confirm, this is correct` (primary, only while status is parsed).
  - Edit mode: `Cancel` (secondary), then `Save changes` (primary).
- While editing, the head takes the accent wash as its background. That is the only mark of edit mode besides the fields.
- While `busy` is true, a 2px progress line runs along the bottom edge of the head. Under reduced motion it is a still bar.

**B. Action error** (only when there is one)

- The existing `role="alert"` element. It is `position: sticky` just under the head (under the shell bar on a phone).
  So a failed Save is seen even when the owner is far down the ledger. CSS only.
- Drawn as one line: an error icon, then the message. Paper-2 well, error colour on the icon and a 1px error-colour edge. No tinted red box.

**C. Source strip**

- One hairline-ruled row, 48px. Not a card.
- Left: "Source file: example_resume.pdf". The file name is in mono (a machine value), the label is muted.
- Right: `Read resume again` and `Upload a different PDF`, both 32px quiet buttons (outlined, never filled).
- They are hidden while editing, as today. The row keeps its height so nothing jumps.
- The hidden file input stays exactly as it is.

**D. Re-read confirm** (only while `pending` is set)

- Inline, straight under the source strip, where the click happened. It keeps `role="alertdialog"` and `aria-label="Confirm re-read"`. It is not a modal.
- One row in a paper-2 well: the sentence on the left, then `Keep my edits` (secondary) and `Yes, replace` (primary), both 40px.
- A dialog counts as its own page, so its one filled button is allowed beside the head's primary.

**E. Parse warnings** (only when the list is not empty)

- The existing `role="note"` with `aria-label="Parse warnings"`. A paper-2 well, no border.
- A warn-colour icon, the line "Some things need a look" in weight 500, then the warnings as a plain list.
- It sits above the ledger because it is about the whole read.

**F. The facts ledger**

Five sections in the same order: Contact, Education, Experience, Projects, Skills.

- Each section opens with its `h2` (18px, display face, weight 600) and a hairline in `--color-rule-2` under it. 40px of space above each section.
- This is a ruled list, not a `<table>`: the rows have different shapes. It follows the table rules anyway: horizontal rules only, no outer border, no card, full width.
- Markup: fields are a `<dl>`. Facts and bullets stay `<ul>` and `<li>`.

**Ledger columns** (desktop, one grid for every row, 16px gap):

| Column | Width | Holds |
| --- | --- | --- |
| 1. Id gutter | 7.5rem | The fact id or the entry id, mono 13px, muted. Empty for plain fields. |
| 2. Field | 7.5rem | The field name or the fact kind, label face 14px, muted, sentence case. |
| 3. Value | the rest | The text, body face 16px, ink. In edit mode, the input. |
| 4. Row action | auto | `Remove` in edit mode, where the app has a remove handler. Empty in read mode. |

**Row kinds:**

| Row | Column 1 | Column 2 | Column 3 | Column 4 |
| --- | --- | --- | --- | --- |
| Field (name, email, company, degree) | entry id on the first row of an entry, else empty | short label: "Name", "Company", "Start" | value, or "-" in muted when empty | none |
| Fact (link, language, tool) | fact id | kind: "Link", "Language", "Tool" | text | `Remove` for tools only (as today) |
| Bullet | fact id | spans columns 2 and 3: the sentence, capped at 68ch. Under it the numbers and terms. | | `Remove` |
| Skill group head | group id | spans 2 and 3: the group name, weight 500 | | none |
| Skill item | fact id | spans 2 and 3: the text | | `Remove` |

- A hairline (`--color-rule`) sits above every row that has an id, and above every entry. Field rows inside one entry have no rules between them. They read as one block.
- Skill items flow in two columns at 60rem and wider (CSS columns, so reading and tab order go down, then across). Skills are short, and this halves the longest list.
- The visible field labels are shortened: "Contact name" becomes "Name", "Education 1 institution" becomes "Institution". The `aria-label` on every input stays as it is today, so tests and screen readers do not change.
- Numbers and terms under a bullet are small tags, 24px tall, 13px, not clickable:
  - a number: mono, tabular figures, paper background, 1px `--color-rule-2` edge;
  - a term: body face, paper-2 fill, no edge.
  - Each keeps its `title` ("number" or "term"). Each value is shown once. Numbers are never highlighted inside the sentence (see section 7).
- A section with nothing in it shows the existing line "Nothing found." in muted, in the value column.

### Density and sizes

- Read mode: rows are 32px for one line of text. Bullets grow with their text.
- Edit mode: inputs are 32px tall. Rows are spaced so each row takes 44px, which gives every `Remove` and every input its 44px hit target without overlap.
- Buttons: two sizes only. 40px (head, dock, confirm, empty state) and 32px (source strip, `Remove`). The 32px ones grow their hit area to 44px with a pseudo element.
- `Remove` is a quiet text button: no border, ink-2 text. On hover the text steps to the error colour. One hover signal only.
- Bullet textarea: `field-sizing: content`, minimum 4.5rem, `resize: vertical`. The recipe says 6rem; a bullet is one or two lines, so 4.5rem keeps the ledger dense. Record this choice in the stamp.
- Inputs: 1px `--color-muted` border that never changes width, inset focus outline, paper-2 on hover. Add `type="text"` and `autoComplete="off"` on the inputs. No other attribute changes.
- Type: body 16px, labels 14px, ids and number tags 13px mono. Three weights at most: 400, 500, 600.

### What the accent colour marks

Only these:

1. The one primary button in view: `Confirm, this is correct`, or `Save changes`, or `Read my resume`, or `Yes, replace` inside the confirm.
2. The focus ring, and so the field being edited.
3. State: the accent wash on the review head while editing, the "needs your check" status icon, and the busy progress line.

Nothing else is cobalt. Ok, warn and error are separate state colours, always with an icon and words.

### Desktop wireframe (1280)

```
+---------+-----------------------------------------------------------------------------+
| shell   | Resume  (i) Parsed, needs your check          [Edit] [Confirm, this is correct] |  sticky, 56px
| sidebar |-----------------------------------------------------------------------------|
| 240px   | Source file: example_resume.pdf     [Read resume again] [Upload a different PDF] |  48px
|         |-----------------------------------------------------------------------------|
|         | (!) Some things need a look                                                 |  only with warnings
|         |     - Dropped one line                                                      |
|         |                                                                             |
|         | Contact                                                                     |
|         | =========================================================================== |
|         |             Name        Riya Example                                        |
|         |             Email       riya@example.com                                    |
|         |             Phone       +91 90000 00000                                     |
|         |             Location    Pune, India                                         |
|         | --------------------------------------------------------------------------- |
|         | link.1      Link        https://example.com/riya                            |
|         | --------------------------------------------------------------------------- |
|         | lang.1      Language    English                                             |
|         |                                                                             |
|         | Experience                                                                  |
|         | =========================================================================== |
|         | exp1        Company     Example Analytics                                   |
|         |             Title       Data Intern                                         |
|         |             Start       Jan 2024                                            |
|         |             End         Jun 2024                                            |
|         | --------------------------------------------------------------------------- |
|         | exp1.b1     Cut report time by 40% using Python                             |
|         |             [40%] [Python]                                                  |
|         | --------------------------------------------------------------------------- |
|         | exp1.b2     Built dashboards for the sales team                             |
|         |                                                                             |
|         | Skills                                                                      |
|         | =========================================================================== |
|         | skill.lang  Languages                                                       |
|         | skill.lang.1  Python                   skill.lang.2  SQL                    |
+---------+-----------------------------------------------------------------------------+

Edit mode, one bullet row:
| exp1.b2     [ Built dashboards for the sales team                    ]      Remove  |
```

### Mobile wireframe (390, everything under 60rem)

```
+--------------------------------------+
| [=] JobHunter                        |  shell bar (the shell's own)
+--------------------------------------+
| Resume                               |
| (i) Parsed, needs your check         |
|--------------------------------------|
| Source file: example_resume.pdf      |
| [Read resume again]                  |
| [Upload a different PDF]             |
|--------------------------------------|
| Contact                              |
|======================================|
| Name       Riya Example              |
| Email      riya@example.com          |
| Phone      +91 90000 00000           |
| Location   Pune, India               |
|--------------------------------------|
| link.1                               |
| Link       https://example.com/riya  |
|                                      |
| Experience                           |
|======================================|
| exp1                                 |
| Company    Example Analytics         |
| Title      Data Intern               |
|--------------------------------------|
| exp1.b1                              |
| Cut report time by 40% using Python  |
| [40%] [Python]                       |
|--------------------------------------|
| exp1.b2                      Remove  |  edit mode: id line holds Remove
| [ Built dashboards for the sales   ] |
| [ team                             ] |
+--------------------------------------+
| [Edit]    [Confirm, this is correct] |  fixed dock, 44px buttons
+--------------------------------------+
```

Mobile rules:

- The id gutter folds away. The id becomes its own small line above its row. In edit mode `Remove` sits at the right end of that id line.
- Field rows keep two columns: label 6.5rem, value the rest.
- Skills go back to one column. In read mode a skill is one line: text left, id right.
- The review actions become a dock fixed to the bottom edge: the secondary at its natural width, the primary fills the rest. Same DOM node as on desktop, moved by CSS. The page gets bottom padding for the dock and the safe area.
- The head is not sticky on a phone. The action error still sticks under the shell bar.
- Controls are 44px tall and inputs use 16px text. Labels step up to 15px.
- Source buttons sit side by side when they fit and wrap to two rows when they do not.
- Nothing shown on desktop is hidden on a phone.

## 5. States

The app has logic for all four page states. All four are drawn.

| State | When (existing logic) | How it is drawn |
| --- | --- | --- |
| Loading | `loading` is true | The `role="status"` line stays ("Loading your resume…"), small and muted. Below it, only when no resume is on screen yet, a skeleton in the shape of the ledger: one 48px strip, then three blocks of a heading bar and four rows (a short bar in the gutter, a longer bar in the value column). The skeleton is `aria-hidden`, appears after 200ms by CSS, and pulses in opacity. Under reduced motion it is still. On a reload with a resume already shown (the 409 case), only the status line shows. |
| Empty | not loading, no error, no resume | Left-aligned, no card. The two existing sentences: the first in ink, the second in muted. Then `Read my resume` (primary, 40px) and `Upload a different PDF` (secondary, 40px). Under them, five faint ruled rows with the section names, `aria-hidden`, to show what will fill the page. While `busy`, those rows pulse and the button reads "Reading…" with a spinner beside the label. The button has a fixed minimum width so it does not jump. |
| Error, load | `loadError` is set | The `role="alert"` line (error icon, the server's message) and the `Try again` button (secondary, 40px) on the same row. The button stays outside the alert element. Nothing else renders below. |
| Error, action | `actionError` is set | Region B above: one sticky alert line. The ledger stays on screen. |
| Full | a resume is loaded | Regions A to F. |

Smaller states the app already has:

- **Busy** (`busy`): buttons take the three disabled channels (opacity 0.55, `not-allowed`, the native attribute). The progress line on the head says something is running.
- **Edit mode** (`draft` is set): values become inputs, `Remove` appears, the head shows `Cancel` and `Save changes` on the accent wash, the source buttons hide.
- **Confirmed**: the status reads "Confirmed on" and the date. `Confirm, this is correct` is gone. `Edit` is then the only review action and stays secondary. No primary is shown, which is right: nothing is waiting.
- **Section empty**: "Nothing found."
- **Empty value**: "-" in `--color-muted` (4.5:1), not in a faint grey.

## 6. Copy changes (complete list)

| Where | Before | After | Why |
| --- | --- | --- | --- |
| `ResumePage.tsx:158` | Loading your resume... | Loading your resume… | F2, true ellipsis |
| `ResumePage.tsx:83` | Reading... | Reading… | F2, true ellipsis |
| `FactsView.tsx:99` visible label only | Contact name, Education 1 institution, Experience 1 company, Project 1 name (and the rest) | Name, Institution, Company, Name (and the rest) | the section heading already says it; `aria-label` unchanged |
| `FactsView.tsx:222` | "Tools" line above the tool rows | "Tool" in the field column of each tool row | same column as "Link" and "Language" |

No other word changes. No test reads any of these strings.

## 7. What must stay so the tests pass with no test edits

Queries are quoted from `ResumePage.test.tsx`, `App.test.tsx` and `ApiDown.test.tsx`.

**Headings and roles**

- `findByRole("heading", { level: 1, name: "Resume" })` (`App.test.tsx:62`). The `h1` text is exactly "Resume" (`ResumePage.tsx:154`). The status is not inside it.
- `findByRole("alert")` with "Cannot reach the backend.", "changed somewhere else", "Could not confirm.", "Database is down." (`ResumePage.test.tsx:33`, `:126`, `:148`, `ApiDown.test.tsx:21`, `:31`). Keep `role="alert"` (`ResumePage.tsx:18`). There must be only one alert on screen in these flows: no new element may take `role="alert"`.
- `findByRole("note", { name: "Parse warnings" })` and `queryByRole("note", { name: "Parse warnings" })` absent with no warnings (`:54`, `:48`). Keep `role="note"`, `aria-label="Parse warnings"`, and render nothing when the list is empty (`ResumePage.tsx:37` to `:39`).
- `role="alertdialog"` with `aria-label="Confirm re-read"` (`ResumePage.tsx:205`). Not queried, but keep.
- `role="status"` on the loading line (`ResumePage.tsx:158`). Keep.

**Buttons, by exact name. Each must exist once only.**

- `"Read my resume"` (`:24`, `:35`, `App.test.tsx:63`, `ApiDown.test.tsx:25`). Its click calls `onParse()` with no argument: the test checks `parseResume` was called with `undefined` (`:25`). Do not pass the click event through.
- `"Try again"` (`:34`, `ApiDown.test.tsx:22`, `:24`).
- `"Edit"` (`:63`, `:79`, `:92`, `:124`, `:129`). Exact match, so no second button may be named just "Edit". No per-row or per-section Edit.
- `"Save changes"` (`:67`, `:82`, `:125`), `"Cancel"` (`:94`).
- `"Confirm, this is correct"` (`:105`, `:115`, `:147`), and it is absent once confirmed (`:108`).
- `"Read resume again"` (`:136`), `"Yes, replace"` (`:139`).
- `"Remove skill skill.lang.2"` and `"Remove bullet exp1.b1"` (`:80`, `:81`). These are the `aria-label` values built at `FactsView.tsx:61` and `:86`. Keep the label formulas.
- Not queried but kept: `"Upload a different PDF"` button and file input label (`ResumePage.tsx:59`, `:67`), `"Keep my edits"` (`:211`).

**Fields**

- `getByLabelText("Bullet exp1.b2")` (`:64`, `:93`), then `clear` and `type`. Keep the `aria-label` from `FactsView.tsx:54` on a real `<textarea>` (`EditText.tsx:18`).
- `queryByLabelText("Bullet exp1.b2")` is absent after save (`:72`). So in read mode no element may carry that `aria-label`. Do not label read-mode rows with it.
- All other `aria-label` formulas stay: `Contact ${k}`, `Education ${n} ${k}`, `Experience ${n} ${k}`, `Project ${n} ${k}`, `Skill group ${n} name`, `Link ${id}`, `Language ${id}`, `Tool ${id}`, `Skill ${id}` (`FactsView.tsx:83`, `:119`, `:163`, `:183`, `:214`, `:260`).

**Text, by exact match. `getByText` fails when two elements hold the same text.**

- `findByText("Asha Mehta")` (`:26`). The contact name is shown once. No second copy in the head.
- `findByText("Cut report time by 40% using Python")` (`:41`) and `getByText("Built dashboards for the sales team")` (`:95`). A bullet's sentence is the whole text of one element. Do not split it into spans. Do not wrap the number inside it.
- `getByText(id)` for `"exp1.b1"`, `"exp1.b2"`, `"proj1.b1"`, `"proj1.t1"`, `"skill.lang.1"`, `"edu1"` (`:42` to `:44`). Each id is the whole text of one element, shown once (`FactsView.tsx:64`, `:84`, `:159`, `:179`, `:210`, `:266`). No index, tooltip or second column may repeat an id as text.
- `getByText("40%")` and `getByText("92%")` (`:45`, `:46`). Each tag is one element whose whole text is the value (`FactsView.tsx:34`).
- `getByText(/This replaces your edits/)` (`:137`). One element (`ResumePage.tsx:206`).
- `findByText(/Confirmed on/)` (`:107`). One element. The status is not repeated anywhere.

**Test ids**

- `getByTestId("status-badge")` has text "Parsed, needs your check" (`:47`). Keep `data-testid="status-badge"` on the element that holds the status words (`ResumePage.tsx:30`, `:31`). An icon inside it is fine.

**Wiring**

- Every handler and its condition: `load`, `run`, `startEdit`, `cancelEdit`, `edit`, `save`, `confirm`, `doParse`, `askReparse` (`ResumePage.tsx:102` to `:149`).
- The checks the tests make on calls: `saveResumeFacts(draft, resume.updated_at)` (`:69`, `:127`), `confirmResume(resume.updated_at)` (`:116`), `getResume` called twice after a 409 (`:128`), `parseResume` not called until "Yes, replace" (`:138`).
- The file input: `type="file"`, `accept="application/pdf,.pdf"`, `aria-label`, `disabled`, and the `onChange` that resets the value (`ResumePage.tsx:54` to `:66`).
- `FactsView` props `facts`, `editing`, `onEdit`. `EditText` props `label`, `value`, `editing`, `onChange`, `multiline`, `className`. Every React `key`.
- All five `h2` texts: Contact, Education, Experience, Projects, Skills (`FactsView.tsx:114`, `:154`, `:174`, `:205`, `:253`).

**One rule for the builder:** jsdom does not apply CSS. A control rendered twice (once for desktop, once for a phone, one of them hidden by a class) is found twice and breaks every query above. Every control is one DOM node, placed by CSS.

## 8. Shared parts this screen needs from the system

- Tokens: paper, paper-2, ink, ink-2, muted, rule, rule-2, accent, accent-wash, accent-ink, focus. State colours with ink pairs: ok, warn, error (Cobalt does not define them). Fonts: display, body, mono. Spacing, radius, durations, easing, the z scale. A derived dark block, since the app follows the system setting today.
- `--shell-top`: the height of any sticky shell bar, so the sticky head and the sticky alert sit under it.
- Page header: title, a status slot, an actions slot, sticky on desktop.
- Action dock for phones (the actions slot, fixed to the bottom).
- Button: primary, secondary and quiet, at 40px and 32px, with all eight states and the hit-target rule.
- Input and textarea, per the field recipe.
- Status text: an icon and words, in tones todo (accent), ok, warn, error. Replaces the filled badge.
- Notice: one well with an icon, in tones error and warn. The role (`alert` or `note`) is passed in. `ResumePage` has its own `ErrorBox` (`ResumePage.tsx:16`); it takes the same class as the shared one in `ui.tsx`.
- Inline confirm row (also used by Companies).
- Tag: a number variant (mono) and a plain variant. The `.chip` class is also used by Jobs, Job detail, Companies and Run detail, so it changes in the system, not here.
- `.fact-id`: the mono id style.
- Property list (`dl`) and ruled list rows with the four ledger columns.
- Skeleton bar and the busy progress line.
- One icon set: check circle, info circle, warning triangle, error circle, spinner.

## 9. Later (reserved, not built now)

| Later part | Its place on this screen |
| --- | --- |
| "Used in" or "matched by" counts per fact (match score, tailored drafts) | Column 4 of each fact row in read mode. It is empty today. |
| Answers from the Question Inbox that become facts | A sixth section after Skills, same row shape. |
| Tailored resume versions per job, and the master marker (`is_master` is in the data, not shown) | Right side of the source strip. |
| Add a fact by hand (edit mode can only change and remove today) | A foot row at the end of each section in edit mode. |
| A warning tied to one fact | A warn icon in column 4 of that row. Warnings are plain strings today. |
| Changed-field marks and undo for a removed row | The id gutter of the row (a mark), and the row itself (an undo line). Cancel is the only undo today. |
| A guard when leaving with unsaved edits | The review head. |
| Read date and time (`created_at`, `updated_at` are in the data, not shown) | The source strip, after the file name. |
| A spinner inside the button that was pressed | Needs a new "which action" state. |
| Drag and drop of a PDF, file checks, upload progress | The empty state and the source strip. |
| Focus moved into the re-read confirm and back | Needs new logic. |
| A section index or a search over facts | The left edge of the ledger, once the list grows. |
| A better empty line than "Nothing found." | Needs the add-a-fact action first. |

## 10. Risks

1. **Duplicate text breaks tests.** The name, every id, every number tag, the status and each bullet must appear once. No inline number highlight, no name in the head.
2. **Duplicate controls break tests.** One DOM node per button. The dock is the same node as the head's action group.
3. **One alert only.** Warnings stay `role="note"`. No new `role="alert"`.
4. **Sticky and fixed need a clean ancestor chain.** No `overflow: hidden` or `auto`, `transform`, `filter` or `contain` on the shell around `main`. Floor 4 (`overflow-x: clip`) is safe.
5. **Shell coupling.** The sticky offset and the dock's z level depend on the shell plan. The phone menu must open above the dock.
6. **Width.** Four ledger columns need about 720px. Use a container query on the ledger, not the viewport, so a narrower shell folds it early.
7. **Long ids and long links.** `overflow-wrap: anywhere` and `min-width: 0` on columns 1 and 3.
8. **Fonts and icons are not approved yet.** The owner was asked and has not answered that part. The plan uses tokens only, so it works with the system stack and inline SVG icons until the owner says yes. Nothing is installed.
9. **The date in the status** uses the browser's locale (`ResumePage.tsx:13`). Other screens use India time. Left as it is; the owner decides.
10. **The file input is a second tab stop** with the same name as its button. `tabIndex={-1}` on the input would fix it. It is a wiring-adjacent change, so it goes to the owner first.
11. **Dirty git tree.** Phase 1 is not committed. The redesign should start from a clean tree so it is one diff.
12. **No "before" record yet.** This step did not run Node. The build step runs `sloplint --before --scope app` on `/resume` first, then `--kept` after.
13. **Textarea height** is below the recipe's 6rem on purpose. Stamp it.

Tools that help the build step, all already installed: Hallmark's `sloplint` sweep, `design:accessibility-review` after the build, `ponytail-review` on the diff. Nothing new is needed.
