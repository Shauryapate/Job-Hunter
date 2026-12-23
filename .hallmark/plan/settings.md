# Settings: redesign plan

Screen: Settings and status (`/settings`), file `frontend/src/pages/SettingsPage.tsx`.
Depth: full redesign, app screen. The shell stays. The route, the data call and every tested text stay.
Theme: Cobalt lends palette, faces, radius and surfaces only. No ASCII field, no hero, no keycaps, no cut corners past what the shared parts decide.

Picks row for this screen:
`Screen · status sheet with a label column and a quota line per AI provider · states: loading, error, full`

The CSS stamp for the build says `shape: app screen`.

## 1. What the owner does here

The owner comes here to check three things in a few seconds:
are the AI keys added, how much of today's free AI quota is used, and is the resume confirmed.
They also read the backend version when something looks wrong.

The screen is read-only today. It has no button, no field and no link.

## 2. What reads as generated today

| What | Where | Gate |
| --- | --- | --- |
| Three stacked cards of the same look, each with a border and a shadow | `SettingsPage.tsx:50,57,67`, `.card` in `index.css` | F24 (border or shadow, never both), 9, F7 |
| White cards on a tinted page | `index.css` body `bg-slate-50` under `.card` `bg-white` | craft 3, surface ladder |
| A whole card for one sentence (Resume, About) | `SettingsPage.tsx:57-70` | craft 3: a card is for content that is interactive or of another kind |
| Stock Tailwind slate and red written as literal classes, with `dark:` twins | `SettingsPage.tsx:13,16,44,52` | Floor 1 (48). Slate and the stock red box are framework defaults, not a brand |
| "added" and "not added yet" look the same. State is only in the words | `SettingsPage.tsx:9-11` | interaction and states: state needs a signal the eye can find |
| "3 of 100 calls used today" is loose grey text. The figures do not line up between rows | `SettingsPage.tsx:16-18` | F6 (tabular numerals on figures that compare) |
| Loading is bare text with three dots and no shape of what is coming | `SettingsPage.tsx:42` | app screens: four states |
| The page owns a private copy of the alert box and the loading line | `SettingsPage.tsx:42-47` against `ui.tsx:54-67` | one system, one recipe |
| Same `text-lg font-semibold` head in every card, same `space-y-4` between all parts | whole file | reads as a default rhythm |
| Content centred in the window (`mx-auto max-w-4xl`) | `Layout.tsx:111` | 6b: centre-biased is a default, not a choice |
| System font stack | `tailwind.config.js` | a framework default, replaced by the theme's faces |

What works and stays: the plain sentences, the hint that points to the owner's to-do file, and the fact that the page shows nothing false when the backend is down.

## 3. Signature

**The quota line.** One ruled line per AI provider.
Left: a state icon and the key sentence ("Gemini key: added").
Right: the usage sentence ("3 of 100 calls used today") over a thin meter of that same figure.
The two meters sit in one column, so the owner compares both providers at a glance.
The owner should remember this screen as "the two bars that tell me if AI still has room today".

The meter is a drawing of two numbers the page already shows. It adds no new figure.

## 4. Rules for the whole screen

- **Accent (cobalt) marks only:** the fill of the meter (state: how much is used), the focus ring, and the active "Settings" item in the shell. There is no primary action on this screen today, so there is no filled button.
- **State colours** come from system tokens (`--color-ok`, `--color-warn`, `--color-error`). The colour sits on the icon only. The sentence stays in ink. Never colour alone, never a filled chip, never a dot. Icon shapes: check (good), warning triangle (the owner must act), slashed circle (nothing here yet), cross (limit reached).
- **Surfaces:** no cards. Whitespace, then hairlines. `--color-rule-2` between regions, `--color-rule` between the lines inside a region. The only tinted shapes are the meter track and the skeleton bars (`--color-paper-3`).
- **Type:** `h1` display face 600, about 24px. `h2` display face 600, the shared `h2` size (about 18px). Line text 14px on desktop, 16px under 60rem. Key sentence weight 500, ink. Usage sentence weight 400, `--color-ink-2`, `tabular-nums`. Hint 13px (14px on a phone), `--color-muted`. Three weights in total: 400, 500, 600.
- **Mono:** not used on this screen today. The version and the file path sit inside sentences that must stay flat (section 8).
- **Motion:** none. The meter does not animate. No shimmer on the skeleton.
- **One DOM for all widths.** The phone layout is CSS only. Never render a second copy of a sentence (the tests use `getByText` and would find two).
- **Axis:** left-biased. The sheet starts at the left edge of the content area. It does not centre.

## 5. Composition

One sheet, capped at 56rem wide, left aligned. It is a list of regions, not a table and not cards.
Each region is a `section` with two columns on desktop: a label column (11rem) that holds the `h2`, and a content column (the rest).
This is the standard settings layout. Later regions with forms drop into the same two columns.

### Regions, top to bottom

1. **Title row** (shared page header). Left: `h1` "Settings". Right: empty today. While loading, the loading line sits at the right end of this row on desktop, so the skeleton and the real sheet share one position and nothing jumps.
2. **AI providers** (`h2`). The lead region. A ruled list (`ul`), one quota line (`li`) per provider: Groq first, then Gemini, as today.
3. **Resume** (`h2`). One line: state icon and the resume sentence.
4. **About** (`h2`). One line: "Backend version: 0.1.0".

Why a list and not a table for the providers: there are two rows, and the tests lock each row's text as whole sentences ("Groq key: added"), so the name and the key state cannot be split into two cells. It becomes a real table later, when more columns have data (section 9).

### The quota line (each `li`)

A grid with two zones on desktop: `minmax(0, 1fr)` and a fixed 16rem usage zone at the right.

| Zone | Content | Details |
| --- | --- | --- |
| Key zone (left) | 16px state icon, then the key sentence. Under it, only when the key is missing, the hint "See docs/OWNER_TODO.md" | Icon is `aria-hidden`, a sibling of the sentence element, never inside it. Check in `--color-ok` when added. Warning triangle in `--color-warn` when not added. The hint lines up with the sentence, not with the icon |
| Usage zone (right, 16rem) | The usage sentence on top. The meter under it, 4px below, as wide as the zone | Sentence is left aligned in the zone and uses tabular numerals, so both rows' figures line up |

The meter:
- A track 6px tall, `--color-paper-3`, radius 3px. A fill inside it, `--color-accent`.
- Fill width is `calls_today / daily_call_limit`, clamped to 0 to 100%. A limit of 0 draws an empty track.
- At or over the limit the fill turns `--color-error`, and a cross icon in the error colour leads the usage sentence. The sentence itself already says "100 of 100", so colour is never the only signal.
- When the key is not added, the usage sentence steps down to `--color-muted` and the track stays empty or as the data says.
- The meter is `aria-hidden`. The sentence beside it carries the same fact for screen readers. It has no text, no label and no role.

Density: each quota line is at least 44px tall, 12px padding above and below. The first line has no top padding and the last has no bottom padding. Regions have 24px above and below.

### Controls on this screen

None today. Nothing in the content area takes focus.
Sizes are fixed now so later controls match the other screens:
- A header action ("Check again"): secondary outlined button, 36px tall, 44px hit target.
- A line action ("Test key"): secondary button, 32px tall, 44px hit target, in a third zone at the right end of the quota line.
- A Save button in a later form region: the one filled primary, 36px tall.

### Line states (drawn from data the page has)

```
(v) Gemini key: added                    3 of 100 calls used today
                                         [#.............................]   accent fill

(!) Groq key: not added yet              0 of 500 calls used today          muted sentence
    See docs/OWNER_TODO.md               [..............................]   empty track

(v) Gemini key: added                (x) 100 of 100 calls used today
                                         [##############################]   error fill

(v) Your resume is read and confirmed.
(!) Your resume is read but not confirmed yet.
(/) No resume has been read yet.
```

(The third quota line shows the limit state. Its figures are an example of the layout only.)

## 6. Wireframes

### Desktop, 1280 wide (sidebar 240, sheet up to 896)

```
+----------+------------------------------------------------------------------------------+
| JobHunter|  Settings                                                                    |
|          |  ==========================================================================  |
| Today    |  AI providers    (!) Groq key: not added yet      0 of 500 calls used today  |
| Jobs     |                      See docs/OWNER_TODO.md       [........................] |
| Tracker  |                  ----------------------------------------------------------  |
| Companies|                  (v) Gemini key: added            3 of 100 calls used today  |
| Analytics|                                                   [#.......................] |
| Coach    |  ==========================================================================  |
| Resume   |  Resume          (!) Your resume is read but not confirmed yet.              |
| Runs     |  ==========================================================================  |
|[Settings]|  About           Backend version: 0.1.0                                      |
|          |  ==========================================================================  |
+----------+------------------------------------------------------------------------------+
```

`===` is the region hairline (`--color-rule-2`). `---` is the line hairline (`--color-rule`), in the content column only.
The figures above are the values in the test fixture. The build shows what the API returns.

### Desktop, loading

```
|  Settings                                                   Loading status…            |
|  ==========================================================================            |
|  [#######]       [##############]                         [###############]            |
|                                                           [........................]   |
|                  ----------------------------------------------------------            |
|                  [###########]                            [###############]            |
|                                                           [........................]   |
|  ==========================================================================            |
|  [#####]         [#########################]                                           |
|  ==========================================================================            |
|  [####]          [############]                                                        |
```

### Desktop, error

```
|  Settings                                                                              |
|  (x) Cannot reach the backend.                                                         |
```

### Phone, 390 wide

```
+--------------------------------------+
| [=] JobHunter                        |
+--------------------------------------+
| Settings                             |
| ==================================== |
| AI providers                         |
|                                      |
| (!) Groq key: not added yet          |
|     See docs/OWNER_TODO.md           |
| 0 of 500 calls used today            |
| [..................................] |
| ------------------------------------ |
| (v) Gemini key: added                |
| 3 of 100 calls used today            |
| [#.................................] |
| ==================================== |
| Resume                               |
|                                      |
| (!) Your resume is read but not      |
|     confirmed yet.                   |
| ==================================== |
| About                                |
|                                      |
| Backend version: 0.1.0               |
+--------------------------------------+
```

Under 60rem:
- The label column goes away. Each `h2` sits above its content.
- Under 40rem the quota line stacks: key sentence and hint, then the usage sentence, then the meter at full width. Between 40rem and 60rem the two zones stay side by side.
- Line text is 16px. Side gutters are 16px. Nothing scrolls sideways.
- DOM order equals reading order at every width: title, AI providers, Resume, About.

## 7. States

The whole sheet loads from one call (`getStatus`). So the states belong to the sheet, not to each region.

| State | Logic today | How it is drawn |
| --- | --- | --- |
| Loading | Yes (`loading`) | The loading line (`role="status"`, text starts with "Loading status") in muted 14px, at the right of the title row on desktop and under the title on a phone. Under the title, a skeleton in the shape of the sheet: three label bars, two quota lines (a bar and a track each), one bar for Resume, one for About. Static `--color-paper-3` bars. The skeleton is `aria-hidden`, has no text and no role |
| Error | Yes (`error`) | The shared inline alert (`role="alert"`) in the sheet's place, with the server's words. The `h1` stays. No skeleton, no regions, no second alert |
| Empty | No, and none is needed | The API always returns all three parts. "not added yet" and "No resume has been read yet." are line states (section 5), drawn in the line, not as an empty box |
| Full | Yes (`status`) | The sheet |

Not built, because the app has no logic for it today (for the owner):
- A "Try again" button on the error (the Resume page has one, this page does not).
- A refresh while the page stays open. The call count is read once, on load, and then goes stale.
- A "checked at" time.
- A warning before the limit (for example at 80%). The product has no such rule yet.

## 8. What must stay (tests pass with no test edits)

`getByText` matches the text that sits directly in ONE element. So each sentence below must stay flat in one element: no `<span>` around "added", no `<code>` around the file path, no `dt` and `dd` split for the version. Icons and the meter are siblings of the sentence element, never children with text.

### In `frontend/src/pages/SettingsPage.tsx`

| Keep | Line | Test query |
| --- | --- | --- |
| `getStatus()` in the effect, the `live` guard, the three state values, the "Unknown error" fallback | 24-37 | `api.getStatus.mockResolvedValue(...)`, `mockRejectedValue(...)`, `mockReturnValue(new Promise(() => {}))` |
| `h1` with exactly "Settings", shown in every state | 41 | content (the shell test reads the nav, not this head) |
| One `role="status"` element whose text starts with "Loading status", shown only while loading | 42 | `screen.getByRole("status")` then `toHaveTextContent("Loading status")` (`SettingsPage.test.tsx:25`) |
| Exactly one `role="alert"` with the error message, shown only on error | 43-47 | `screen.findByRole("alert")` then `toHaveTextContent("Cannot reach the backend.")` (`SettingsPage.test.tsx:65`), `screen.findByRole("alert")` (`ApiDown.test.tsx:36`) |
| No `role="status"` once loading ends | 42 | `screen.queryByRole("status")` is absent (`SettingsPage.test.tsx:67`) |
| The regions render only when `status` exists. No text with "key:" in the error or loading state | 48 | `screen.queryByText(/key:/)` is absent (`SettingsPage.test.tsx:66`) |
| `h2` "AI providers" | 51 | content |
| Key sentence `{label} key: added` or `{label} key: not added yet`, flat in one element, once per provider | 9-11 | `findByText("Groq key: not added yet")`, `getByText("Gemini key: added")` (`SettingsPage.test.tsx:31-32`, `App.test.tsx:68,70`), `findByText("Groq key: added")` (`SettingsPage.test.tsx:44`) |
| Hint "See docs/OWNER_TODO.md", these exact words alone in one element, only when the key is missing, once per such provider | 12-14 | `getByText("See docs/OWNER_TODO.md")` (`App.test.tsx:69`), `queryByText("See docs/OWNER_TODO.md")` is absent when both keys are added (`SettingsPage.test.tsx:45`) |
| Usage sentence `{calls_today} of {daily_call_limit} calls used today`, flat in one element, once per provider | 16-18 | `getByText("0 of 500 calls used today")`, `getByText("3 of 100 calls used today")` (`SettingsPage.test.tsx:33-34`) |
| Provider order and labels: "Groq" with `status.providers.groq`, then "Gemini" with `status.providers.gemini` | 53-54 | content |
| `h2` "Resume" and the three sentences, each flat in one element: "No resume has been read yet.", "Your resume is read but not confirmed yet.", "Your resume is read and confirmed." | 58-65 | `findByText(text)` for each (`SettingsPage.test.tsx:49-51,59`) |
| `h2` "About" and "Backend version: {version}" flat in one element, once on the page | 68-69 | `getByText(/Backend version: 0.1.0/)` (`App.test.tsx:71`) |
| `export default function SettingsPage` with no props | 23 | `render(<SettingsPage />)` |

### Outside the page file

- `frontend/src/App.tsx:60` the `settings` route. `frontend/src/components/navItems.ts:17` the Settings nav item (`App.test.tsx:77` reads the nav text "Settings").
- `frontend/src/api/client.ts:84` `getStatus`. `frontend/src/api/types.ts:87-97` `ProviderStatus` and `StatusOut`. No field is renamed.
- `frontend/src/components/ui.tsx:54` `ErrorBox` keeps `role="alert"`. `:65` `Loading` keeps `role="status"` and the text "Loading {what}". The page may switch to these shared parts (`<Loading what="status" />`, `<ErrorBox text={error} />`). The output is the same roles and words.

### Words that change

| Before | After | Why |
| --- | --- | --- |
| `Loading status...` | `Loading status…` | A true ellipsis, and only if the shared `Loading` part changes for all screens. The test reads "Loading status" and still passes |

Nothing else is reworded. Nothing is added: no new sentence, figure, link or button.

## 9. Places kept for later (not drawn now)

- **Health.** API and database state from `/api/health`. `getHealth` exists in `client.ts:80` but this page does not call it. Place: more flat lines in the About region ("Database: ok"), with the shared status mark. See risk 4 before wiring it.
- **AI budget in rupees.** Spend today and a daily or monthly cap. Place: one summary line at the foot of the AI providers region, with the same meter. Runs already carry `cost_inr`.
- **Models and limits per provider** (model for reading, model for writing, the "personal data allowed" flag, timeout). Place: the providers list becomes a real table with heads: Provider, Key, Model, Calls today, Cost. The quota line grammar stays inside the "Calls today" cell.
- **Test key** per provider. Place: a third zone at the right end of the quota line.
- **Check again** and a "checked at" time. Place: the right side of the title row.
- **Try again** on the error. Place: inside the alert, after the message.
- **Link to the Resume page** from the Resume line, when the resume is missing or not confirmed. Place: the end of that line.
- **Search settings**: location tiers (tier 1, 2, 3 city lists, with the shared tier tag), role families, the match score cut-off, the Today page size. Place: new regions between Resume and About, each in the same label column and content column, with fields and one Save.
- **Schedule** (when the daily run starts) and **Tracker statuses**. Place: the same slot, after Search.
- **Question Inbox** settings, if any. Place: the same slot.
- **Frontend version** and **last run**. Place: lines in About.
- **A section index** (a short list of links at the top of the label column). Only when the sheet has more than about six regions.

## 10. Shared parts this screen needs from the system

- Page header: title left, an empty action slot right, stacks under 60rem.
- Settings sheet recipe: region with a label column (11rem) and a content column, region hairlines, stacks under 60rem. Reused by later form regions.
- Status mark: icon plus words, tones ok, warn, error and muted. Inline SVG icons, all `aria-hidden`: check, warning triangle, cross, slashed circle.
- Meter: track, fill, an error tone. No motion.
- Inline alert (the new look of `ErrorBox`). Loading line (`Loading`) plus skeleton bars.
- Tokens: the Cobalt set (paper, paper-2, paper-3, ink, ink-2, muted, rule, rule-2, accent, focus), plus `--color-ok`, `--color-warn`, `--color-error`. A fixed app type scale. The spacing scale. A tabular numerals utility.
- One breakpoint at 60rem shared by the shell and the screens (the shell uses 64rem today).
- A decision on dark mode. The app follows the system setting today. Cobalt is a light theme.
- If the system widens the main container for table screens, this sheet keeps its own 56rem cap.

## 11. Files the build step would touch

- Edit: `frontend/src/pages/SettingsPage.tsx` only.
- Shared, owned by the system step: `frontend/src/components/ui.tsx`, `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/components/Layout.tsx`.
- No test file is edited. No file is deleted. No route changes. No new data call.

## 12. Risks

1. Wrapping any part of a tested sentence in its own element breaks a test. The likely slips: a status tag around "added", `<code>` around "docs/OWNER_TODO.md", a `dl` that splits "Backend version:" from "0.1.0".
2. A second copy of a tested sentence breaks a test: a phone copy of a line, a hidden label on the meter that repeats the usage sentence, the version shown again in the title row.
3. Any extra `role="status"` breaks two tests: a skeleton with a role, an `<output>` element, a live "checked at" line. Any second `role="alert"` breaks the error tests.
4. Calling `getHealth` to draw "health" breaks the tests as they stand. The tests mock the whole client, so `getHealth()` returns nothing and the page would crash. It is also new wiring. It waits for a later phase with its own tests.
5. Meter maths: a limit of 0, or more calls than the limit, must not give a broken width. Clamp to 0 to 100%.
6. The screen is thin today (three facts). Do not fill it with invented figures (uptime, latency, cost). Floor 8.
7. When a later region brings a filled Save button, check that the accent still reads as one signal. If the meters compete with the button, step their fill to `--color-ink-2`.
8. The plan names the state tokens `--color-ok`, `--color-warn`, `--color-error` like the Runs plan. The Companies plan says `--color-success` and `--color-warning`. The system step must pick one set.
9. Cobalt's faces (Familjen Grotesk, IBM Plex Sans) need font files stored in the project. That is a new asset and needs the owner's yes. Until then the tokens fall back to `system-ui`.
10. Dark mode: every colour here is a token, so the screen follows whatever the system step decides. Literal `dark:` classes must not come back.

## 13. Suggested tools (suggest only, nothing installed)

- `/hallmark`: already the method for this redesign.
- `/ponytail-review`: after the build, to check the page diff kept the wiring and added nothing.
