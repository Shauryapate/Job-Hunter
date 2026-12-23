# JobHunter redesign: the merged plan

Lead designer's merge of the seven screen plans in this folder (`shell.md`, `jobs.md`, `job-detail.md`, `companies.md`, `runs.md`, `resume.md`, `settings.md`).
This file is the rule. Where a screen plan and this file disagree, this file wins. Section 21 lists every disagreement and how it was settled.

Status: plan only. Nothing in `frontend/` was changed. Nothing was run, rendered or linted.

---

## 0. Rules every build agent follows

1. Read this file, then your own screen plan. Build from both. This file wins.
2. Hallmark binds: `~/.claude/skills/hallmark/SKILL.md` (The Floor), `references/flow.md` (App screens), `references/redesign.md` (full depth), `references/craft.md` § 9, `references/interaction-and-states.md`.
3. No test file is edited. No file is deleted. No route, prop name, handler, `name`, `id`, `key`, `type`, `href`, `aria-*` or `data-testid` changes.
4. No new API client call. The tests mock the whole client; a new call returns `undefined` and crashes them.
5. One DOM node per control and per tested text. Phone layouts are CSS only. Never a desktop copy and a phone copy.
6. Text a test reads stays a direct text node of one element. Icons are siblings, `aria-hidden="true"`, with no `<title>`.
7. One `role="status"` while loading, one `role="alert"` on error. Skeletons are `aria-hidden` and hold no text and no role.
8. No literal colour or font anywhere past `tokens.css`. No `slate-*`, `indigo-*`, `red-*`, `bg-white`, `dark:` or `bg-[#...]` class. No `transition-all`. No animation of width, height, top or left.
9. A state with no logic today is not built. It goes to the owner list.
10. The app never sends or submits anything for the owner. No "Apply now", "Send" or "Submit application" control anywhere.

---

## 1. Hallmark Picks

**Hallmark · v2.0.0**

- **Redesign** · full · app scope · the shell plus 8 page files (`/`, `/jobs`, `/jobs/:id`, `/tracker`, `/companies`, `/analytics`, `/coach`, `/resume`, `/settings`, `/runs`, `/runs/:id`, not found)
- **Before** · not recorded yet. Planning had no Node. Agent 0 runs `sloplint --before --scope app` before any edit. Read from the code: white cards with a border and a shadow on a slate page; stock slate and indigo classes in about 100 places; pastel pill badges; every control 44px; up to four filled buttons on one page; one 56rem column for every page; no type scale. What works and stays: plain words, India time on every date, the safe-link guard, the phone menu logic, the inline confirm and inline edit on Companies.
- **Keeps** · every route, link, form, field, label text, handler, role, aria label, `key`, test hook and `data-testid="status-badge"`; every word except the lines listed in section 25; the name JobHunter.
- **Files** · edit: `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/main.tsx` (import order only), `frontend/src/App.tsx` (not-found markup only), `frontend/src/components/ui.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/components/navItems.ts`, `frontend/src/components/FactsView.tsx`, `frontend/src/components/EditText.tsx`, `frontend/src/pages/PlaceholderPage.tsx`, `JobsPage.tsx`, `JobDetailPage.tsx`, `CompaniesPage.tsx`, `RunsPage.tsx`, `RunDetailPage.tsx`, `ResumePage.tsx`, `SettingsPage.tsx` · create: `frontend/src/tokens.css`, `frontend/src/base.css`, `frontend/src/components/icons.tsx`, `frontend/DESIGN.md`, one stylesheet per screen in `frontend/src/pages/` (`JobsPage.css`, `JobDetailPage.css`, `CompaniesPage.css`, `RunsPage.css`, `ResumePage.css`, `SettingsPage.css`), font files only after the owner says yes · delete: none · tests edited: none
- **Theme** · Cobalt, dealt. Cool near-white paper, blue-grey ink, 1px hairlines, Familjen Grotesk heads over IBM Plex Sans, one cobalt signal. It lends palette, faces, radius and surfaces only. Not used: the ASCII field, graphite bands, cut corners, keycaps (only the one primary keeps a 2px bottom edge), any hero or marketing part. It replaces the framework default (slate and indigo), which is not a brand.
- **Chrome** · nav: the left rail stays, 232px, because there are 9 destinations (more than 7). Three groups and Settings at the foot. Under 60rem: a 56px top bar and a left menu panel. Footer: none.
- **Signature** · the job line, led by its tier mark (Jobs now; Today and Tracker reuse it later). Each screen also has its own object: the fact strip (job detail), the check line (companies), the run line (runs), the fact line (resume), the quota line (settings).
- **Screens**
  - `/jobs` · job ledger (a list drawn as a table) under a toolbar, add-a-job disclosure · loading, refetch, empty, error, full
  - `/jobs/:id` · job header with the Apply link, fact strip, description beside a record rail · loading, error, full
  - `/companies` · watchlist table under a toolbar, add disclosure, inline edit and confirm rows · loading, refetch, empty, error, full
  - `/runs` · run ledger table under a start-run header · loading, empty, error, full
  - `/runs/:id` · run header, totals strip, by-source and errors lists, company log table · loading, error, running, full
  - `/resume` · facts ledger under a review head · loading, empty, error, full
  - `/settings` · status sheet with one quota line per AI provider · loading, error, full
  - `/`, `/tracker`, `/analytics`, `/coach`, not found · placeholder · static
- **Sweep** · not run (planning step)

The CSS stamp says `shape: app screen`. The log entry carries `mode: redesign`, `depth: full`, `scope: app`.

---

## 2. Shell decision

- **Sidebar, not a top bar.** Hallmark's app rule: a new shell is a top bar; a sidebar is earned by more than about seven destinations. JobHunter has nine (Today, Jobs, Tracker, Companies, Runs, Resume, Analytics, Coach, Settings), and the Question Inbox makes ten later. The rail is the project's own shell, so it stays.
- **Under 60rem (960px)** the rail is replaced by a 56px sticky top bar and the existing conditional menu dialog.
- Full spec: `shell.md` § 5, with the changes in section 12 below.

---

## 3. Tokens (`frontend/src/tokens.css`)

Written first by the Hallmark scaffold, then completed by hand. One `:root` block (Tailwind 3), then the dark block. Nothing downstream uses a name this file does not declare.

### 3.1 Colour, light

| Token | Value | Job |
| --- | --- | --- |
| `--color-paper` | `oklch(98.6% 0.005 250)` | canvas, fields, panels |
| `--color-paper-2` | `oklch(96.2% 0.008 252)` | rail, wells, row hover |
| `--color-paper-3` | `oklch(93% 0.011 252)` | tags, pressed state, skeleton bars, meter track, segmented tray |
| `--color-ink` | `oklch(21% 0.028 262)` | headings, names, values |
| `--color-ink-2` | `oklch(36% 0.022 260)` | second lines, rail links, labels |
| `--color-muted` | `oklch(50% 0.018 258)` | meta, table heads, field borders, placeholders |
| `--color-rule` | `oklch(90% 0.009 252)` | row hairlines, rail edge |
| `--color-rule-2` | `oklch(83% 0.012 252)` | head line, region seams, secondary button edge, link underline |
| `--color-accent` | `oklch(52% 0.19 258)` | the one primary, meter fill |
| `--color-accent-deep` | `oklch(43% 0.2 262)` | primary hover, current rail row text, running word |
| `--color-accent-edge` | `oklch(39% 0.16 260)` | the primary's bottom edge |
| `--color-accent-wash` | `oklch(95% 0.028 256)` | current rail row, set filter, edited row, running row |
| `--color-accent-ink` | `oklch(98.6% 0.005 250)` | text on the primary |
| `--color-focus` | `oklch(52% 0.19 258)` | focus ring |
| `--color-success` (new) | `oklch(50% 0.13 150)` | success icons |
| `--color-warn` (new) | `oklch(52% 0.12 75)` | warning icons |
| `--color-error` (new) | `oklch(50% 0.18 27)` | error icons, error words, error borders |
| `--color-scrim` (new) | `oklch(21% 0.028 262 / 0.45)` | menu backdrop (alpha is allowed on overlays) |

Cobalt's graphite, glyph and key-face tokens are not declared. Nothing uses them.

### 3.2 Colour, dark (derived, not inverted)

The app follows the system setting today. That stays. No toggle.

```css
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { /* the values below */ } }
:root[data-theme="dark"] { /* the same values */ }
```

| Token | Dark value |
| --- | --- |
| paper, paper-2, paper-3 | `oklch(16% 0.012 258)`, `oklch(19% 0.014 258)`, `oklch(22.5% 0.016 258)` |
| ink, ink-2, muted | `oklch(94% 0.008 250)`, `oklch(80% 0.014 255)`, `oklch(66% 0.018 256)` |
| rule, rule-2 | `oklch(28% 0.014 256)`, `oklch(36% 0.016 256)` |
| accent, accent-deep | `oklch(62% 0.16 258)`, `oklch(68% 0.15 258)` (hover goes lighter in dark) |
| accent-edge, accent-wash, accent-ink | `oklch(48% 0.14 260)`, `oklch(26% 0.05 258)`, `oklch(16% 0.012 258)` |
| focus | `oklch(66% 0.17 258)` |
| success, warn, error | `oklch(76% 0.13 150)`, `oklch(78% 0.12 80)`, `oklch(72% 0.15 27)` |
| scrim | `oklch(8% 0.01 258 / 0.6)` |

These are first values. Agent Z checks every text pair at 4.5:1 and every icon, edge and ring at 3:1 in both modes.

### 3.3 Type, space, shape, motion, layers

```css
:root {
  --font-display: "Familjen Grotesk", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-body: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-outlier: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;

  /* fixed app scale, ratio 1.2 (this is the scaffold's --scope app scale; keep the scaffold's numbers if they differ) */
  --text-xs: 0.75rem; --text-sm: 0.875rem; --text-md: 1rem; --text-lg: 1.2rem; --text-xl: 1.44rem; --text-2xl: 1.728rem;
  /* roles that are larger on a phone and step down at 60rem */
  --text-ui: var(--text-md);      /* controls, table cells, rail links, second lines */
  --text-label: var(--text-sm);   /* labels, table heads, tags, meta, helper lines */
  --text-title: var(--text-xl);   /* h1 */
  --tracking-head: -0.015em;

  --space-3xs: 2px; --space-2xs: 4px; --space-xs: 8px; --space-sm: 12px; --space-md: 16px;
  --space-lg: 24px; --space-xl: 40px; --space-2xl: 64px; --space-3xl: 96px; --space-4xl: 144px;

  --radius-card: 8px; --radius-input: 6px; --radius-tag: 4px; --rule-hair: 1px;
  --shadow-key: 0 2px 0 0 var(--color-accent-edge);

  --control-h: 44px; --control-h-sm: 44px;
  --rail-w: 232px; --topbar-h: 56px; --shell-top: var(--topbar-h);
  --container: 70rem; --gutter: var(--space-md);

  --ease-out: cubic-bezier(0.2, 0.7, 0.2, 1); --ease-in: cubic-bezier(0.5, 0, 0.8, 0.3); --ease-in-out: cubic-bezier(0.6, 0, 0.3, 1);
  --dur-micro: 120ms; --dur-short: 220ms; --dur-long: 420ms;

  --z-base: 1; --z-raised: 10; --z-dropdown: 100; --z-sticky: 200; --z-sticky-nav: 300; --z-modal: 400; --z-toast: 500; --z-tooltip: 600;
}
@media (min-width: 60rem) {
  :root { --text-ui: var(--text-sm); --text-label: var(--text-xs); --text-title: var(--text-2xl);
          --control-h: 40px; --control-h-sm: 32px; --shell-top: 0px; --gutter: 32px; }
}
@media (pointer: coarse) { :root { --control-h: 44px; --control-h-sm: 44px; } }
```

If the font files are approved, their `@font-face` rules go at the top of `tokens.css`, above `:root` (section 7).

---

## 4. Tailwind mapping (`frontend/tailwind.config.js`)

Tailwind 3.4. Colours, faces, sizes, radii, shadows and screens are **replaced**, not extended, so no stock palette class can compile. Spacing stays Tailwind's default; use only the steps that match the scale (`0.5 1 2 3 4 6 10 16 24 36`).

```js
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "media", // kept; dark comes from the token block, no dark: classes are written
  theme: {
    screens: { sm: "640px", md: "768px", desk: "960px", lg: "1024px", xl: "1280px", "2xl": "1536px" },
    colors: {
      transparent: "transparent", current: "currentColor", inherit: "inherit",
      paper: { DEFAULT: "var(--color-paper)", 2: "var(--color-paper-2)", 3: "var(--color-paper-3)" },
      ink: { DEFAULT: "var(--color-ink)", 2: "var(--color-ink-2)" },
      muted: "var(--color-muted)",
      rule: { DEFAULT: "var(--color-rule)", 2: "var(--color-rule-2)" },
      accent: { DEFAULT: "var(--color-accent)", deep: "var(--color-accent-deep)", edge: "var(--color-accent-edge)",
                wash: "var(--color-accent-wash)", ink: "var(--color-accent-ink)" },
      focus: "var(--color-focus)", success: "var(--color-success)", warn: "var(--color-warn)",
      error: "var(--color-error)", scrim: "var(--color-scrim)",
    },
    fontFamily: { sans: ["var(--font-body)"], display: ["var(--font-display)"], mono: ["var(--font-outlier)"] },
    fontSize: {
      xs: ["var(--text-xs)", "1.35"], sm: ["var(--text-sm)", "1.45"], base: ["var(--text-md)", "1.55"],
      lg: ["var(--text-lg)", "1.25"], xl: ["var(--text-xl)", "1.2"], "2xl": ["var(--text-2xl)", "1.15"],
      ui: ["var(--text-ui)", "1.45"], label: ["var(--text-label)", "1.35"], title: ["var(--text-title)", "1.15"],
    },
    borderRadius: { none: "0", tag: "var(--radius-tag)", input: "var(--radius-input)", card: "var(--radius-card)" },
    boxShadow: { none: "none", key: "var(--shadow-key)" },
    extend: {
      zIndex: { raised: "10", dropdown: "100", sticky: "200", nav: "300", modal: "400" },
      transitionDuration: { micro: "120ms", short: "220ms" },
      transitionTimingFunction: { out: "var(--ease-out)", in: "var(--ease-in)", "in-out": "var(--ease-in-out)" },
      maxWidth: { container: "var(--container)" },
      width: { rail: "var(--rail-w)" },
    },
  },
  plugins: [],
};
```

- Opacity suffixes (`bg-ink/50`) do not work with `var()` colours. Use the `scrim` token.
- No container-query plugin. Container queries are plain CSS in the screen stylesheets.
- `desk:` is the one layout switch. The old `lg:` stays declared so nothing breaks mid-build; no new code uses it.

---

## 5. Stylesheets and their order

### 5.1 `frontend/src/index.css`

```css
/* Hallmark · shape: app screen · genre: modern-minimal · theme: Cobalt ... (the scaffold's 3-line stamp, every field filled) */
/* critique: ... (gates.md § 3) */
/* waive / answered lines (section 24) */
@import "./tokens.css";
@import "tailwindcss/base";
@import "./base.css";
@import "tailwindcss/components";
@import "tailwindcss/utilities";

@layer components { /* every shared recipe in sections 10 to 17 */ }
```

Why not the scaffold's `@import "./base.css" layer(base)` line: under Tailwind 3 that makes a native cascade layer, and a native layer sits under every unlayered rule, Preflight included. Preflight's resets (`h1 { font-size: inherit }`, `a { color: inherit }`) would then beat `base.css`. Importing the three Tailwind parts by name (the Tailwind 3 pattern for `postcss-import`, which Vite runs) puts `base.css` after Preflight and before the utilities, as plain source order.

Checks for Agent 0:
- Run the scaffold **before** rewriting `index.css`. The scaffold detects Tailwind 3 by the `@tailwind` lines; once the file says `@import "tailwindcss/..."` it would take it for Tailwind 4 and write an `@theme` block.
- After the change, run `npm run build` once and read the CSS in `dist/`: Preflight first, then the `base.css` rules, then components, then utilities. If the order is wrong, move the `base.css` rules into `@layer base { }` inside `index.css` and say so in the handoff.
- `base.css` sets `h1 { max-width: 20ch }`. The page header overrides it to `40ch`.

### 5.2 `frontend/src/main.tsx`

Move `import "./index.css"` above `import App from "./App"`. No other change. The shared stylesheet then loads before every screen stylesheet.

### 5.3 One stylesheet per screen

- Each screen agent creates `frontend/src/pages/<Page>.css` and imports it at the top of its page file (`import "./JobsPage.css";`). Vitest runs with `css: false`, so the tests ignore it.
- Plain CSS only. No `@tailwind`, no `@layer`, no `@apply` (Tailwind 3 throws on `@layer` in a file with no matching directive).
- Every selector starts with the page's root class (`.pg-jobs`, `.pg-job`, `.pg-companies`, `.pg-runs`, `.pg-run`, `.pg-resume`, `.pg-settings`), so it beats the shared recipes and the utilities without `!important`.
- Only `var(--...)` values from `tokens.css` and lengths from the space scale. Container queries live here.
- First line: `/* Hallmark · page styles for <route> · system and stamp in index.css */`.
- A rule two or more screens need belongs in `index.css`. A screen agent that needs one asks Agent Z (section 23) and does not write it into `index.css` itself.

---

## 6. Type

| Role | Face | Desktop (60rem and up) | Phone | Weight |
| --- | --- | --- | --- | --- |
| Wordmark "JobHunter" | display | 19.2px (`lg`) | 19.2px | 600 |
| Page title `h1` | display | 27.6px (`title`), line 1.15, `--tracking-head` | 23px | 600 |
| Section `h2` | display | 19.2px (`lg`), line 1.25 | 19.2px | 600 |
| Stat figure (run totals) | display | 23px (`xl`), tabular | 23px | 600 |
| Prose (job description) | body | 16px (`base`), line 1.6, max 72ch | 16px | 400 |
| Row titles (job title, company name) | body | 16px (`base`) | 16px | 500 |
| Cells, controls, rail links, second lines | body | 14px (`ui`) | 16px | 400, 500 on buttons |
| Labels, table heads, tags, meta, helpers | body | 12px (`label`) | 14px | 500 for labels and heads, 400 for meta |
| Machine values (ids, slugs, error kinds, file name, board token) | mono outlier | 12px to 13px | 13px | 400 |

- The display face is only on the wordmark, `h1`, `h2` and the run totals figures. Never on labels, buttons, links or data. Job titles in the list are body 500, not display.
- Three weights in the app: 400, 500, 600.
- Labels are sentence case (lower case where the data is lower case), never capitals, never tracked, never mono.
- Every figure that compares uses `tabular-nums`.
- A true ellipsis (`…`) in every "Loading", "Adding", "Reading" string. No `--`, no em dash in UI copy.
- Heads take `text-wrap: balance`, `overflow-wrap: break-word`, `min-width: 0`.

---

## 7. Fonts

Cobalt needs three families. Each must be **bundled as local files** in the project. No font CDN at run time: the frontend README promises "no CDNs, fonts or analytics" (`frontend/README.md:5`), so the Cobalt build hint's Google Fonts link is not used.

| Family | Weights | Role | Files |
| --- | --- | --- | --- |
| Familjen Grotesk | 600 (one variable file 400 to 700 is fine) | display: wordmark, `h1`, `h2`, stat figures | woff2, latin and latin-ext |
| IBM Plex Sans | 400, 500 | body: everything else | woff2, latin and latin-ext |
| JetBrains Mono | 400 | outlier: machine values only | woff2, latin |

- Latin-ext is needed for the rupee sign (U+20B9), which the AI cost figures will show later.
- All three are under the SIL Open Font License 1.1. Each family's `OFL.txt` sits beside its files.
- Place: `frontend/src/assets/fonts/<family>/`. The `@font-face` rules go at the top of `tokens.css` with `font-display: swap`. `html` gets `font-synthesis: none`.
- Getting the files needs one download (from the families' own releases or the Fontsource packages). That is a network step and a new asset, so it needs the owner's yes. A Fontsource npm package would be a new dependency and also needs his yes; plain files are the lighter choice.
- **Before approval** the tokens still name the faces first, and the fallback stacks in section 3.3 render (`system-ui` for display and body, `ui-monospace` for mono). The app scope allows a system face. Every layout holds. The stamp records `fonts: pending owner, system fallback`.
- If the owner declines JetBrains Mono only, the mono token keeps its system stack. Nothing else changes.

---

## 8. Icons

- **The hand-drawn inline SVG paths stay. No icon package.** The app needs about 30 small glyphs. A package is a new dependency that needs the owner's yes, and the README promises no outside assets. Inline SVG also keeps every icon `aria-hidden` with no `<title>`, which the tests need (a `<title>verified</title>` would be a second text match).
- One new file, `frontend/src/components/icons.tsx`, owned by Agent 0:
  - `Icon({ name?, path?, size = 16, className? })`: a 24 by 24 `viewBox`, `fill="none"`, `stroke="currentColor"`, stroke width 1.75, round caps and joins, `aria-hidden="true"`, `focusable="false"`, `flex-shrink: 0`.
  - `path` keeps working for the nav items (`navItems.ts` keeps its `icon` field).
  - Sizes: 16px inline (buttons, tags, alerts, cells), 18px in the rail and menu.
- The set, all drawn on the same grid:
  - nav (redraw the nine existing paths on the grid if they look uneven): today, jobs, tracker, companies, analytics, coach, resume, runs, settings
  - controls: menu, close, plus, search, chevron-down, chevron-left, external, play, clock
  - state: check-circle, alert-triangle, cross-circle, minus-circle, dashed-circle, slash-circle, info-circle, ring, spinner, eye, eye-off, pause
- The answer to the open question on Heroicons: not needed.

---

## 9. Space, radius, surfaces, motion

- **Space:** only the scale (2, 4, 8, 12, 16, 24, 40, 64). At most three optical nudges off it, each named in the stamp.
- **Radius, one per level:** 8px surfaces (well, alert, panel, segmented tray), 6px controls (buttons, fields, segmented keys sit 2px inside an 8px tray), 4px tags (chip, tier tag, skeleton bars, meter track). No pills anywhere. No cut corners.
- **Surface ladder:** whitespace, then a hairline, then a well (`paper-2`, no border), then a panel (`.card`: 1px `rule` border, no shadow). Lists of records are tables or ledgers, never cards. No card inside a card, no bordered box inside a well. Today no screen needs a `.card`; the class stays defined because pages reference it until they are rebuilt.
- **Depth:** no shadows. The one exception is the primary key's 2px `accent-edge` bottom edge (`--shadow-key`).
- **Container:** one recipe for every page, in `Layout.tsx`: `max-width: var(--container)` (70rem, 1120px), centred in the space right of the rail, `padding-inline: var(--gutter)` (16px, 32px at 60rem and up), 24px top, 64px bottom. At 1280 the content is 984px. At 1920 the gutters grow; the content does not. Content inside is left-aligned. Prose and forms cap themselves (`72ch`, single fields `28rem`, the Settings sheet `56rem`); tables use the full width.
- **Motion is state only:** colour steps at `--dur-micro`, the menu at `--dur-short`, `transform` and `opacity` only. Loops only for spinners. `base.css` turns everything off under `prefers-reduced-motion: reduce`; a spinner becomes a still ring.
- **Layers:** sticky table heads, the sticky Resume head and the phone dock at `--z-sticky` (200); the top bar at `--z-sticky-nav` (300); the menu at `--z-modal` (400).
- **Sticky and fixed need a clean chain:** no `overflow: hidden`, `overflow: auto`, `transform`, `filter` or `contain` on any ancestor of `<main>`. `html` and `body` take `overflow-x: clip` (Floor 4).

---

## 10. Controls (shared, in `index.css`)

Class names that pages use today stay: `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-danger`, `.input`, `.card`, `.chip`, `.fact-id`.

### 10.1 Buttons

Two sizes, 8px apart: **40px** (`--control-h`) and **32px** (`--control-h-sm`, class `.btn-sm`). Both have a 44px hit target through a `::before` inset. Under 60rem and on coarse pointers every control is 44px.

| Class | Look | Use |
| --- | --- | --- |
| `.btn-primary` | `accent` fill, `accent-ink` text, 2px `accent-edge` bottom edge | the one filled key of a page (section 18) |
| `.btn-secondary` | `paper` fill, 1px `rule-2` border, `ink` text | every other action, disclosure openers, pager |
| `.btn-danger` | as secondary, `error` text and `error` border | the confirming button of a destructive step only |
| `.btn-ghost` (new) | no border, no fill, `ink-2` text | quiet row actions (Edit, Pause, Remove) |
| `.btn-icon` (new) | square at the control height, needs an `aria-label` | menu, close |
| `.btn-sm` (new) | 32px modifier | row actions, Resume source strip, Remove |

Each variant carries the base styles (pages write `className="btn-primary"` alone today). Base: `inline-flex`, 8px gap, 12px side padding (16px on the primary), `--radius-input`, `text-ui` weight 500, no wrap, one icon slot before the label.

Eight states on every button:
- Hover (inside `@media (hover: hover)`): one colour step. Primary to `accent-deep`; others to `paper-2`.
- Focus: 2px `focus` outline at 2px offset, at once, never animated.
- Active: primary moves down 2px and drops its edge; others go `paper-3`.
- Disabled: `opacity: 0.55`, `cursor: not-allowed` and the native `disabled`, together.
- Loading: `aria-busy="true"` swaps the icon slot for a spinner. The label stays. The width does not jump (pages reserve the longer label's width with `min-width`).
- Pressed: `[aria-pressed="true"]` and `details[open] > summary.btn-secondary` get `paper-3` fill, 1px `ink-2` border, `ink` text. A choice is never shown with the primary fill.
- Error and success: shown by the result line or alert beside the button, never by recolouring it.

A `<summary>` drawn as a button: `list-style: none`, the marker hidden (`summary::-webkit-details-marker { display: none }`). It never gets `role="button"`.

### 10.2 Segmented control (`.segmented`, new)

A `paper-3` tray, 8px radius, 2px padding, holding two `type="button"` keys with `aria-pressed`. Pressed key: `paper` fill, 1px `rule-2` border, `ink`, weight 500. Other key: no fill, `ink-2`. No accent. Used by the Jobs add mode ("How to add").

### 10.3 Fields

- `.input` for `input`, `textarea` and `select`: `--control-h` tall, full width, `--radius-input`, 1px `muted` border that never changes width, `paper` fill, 12px side padding, `text-ui` (16px on a phone, so iOS does not zoom).
  - Hover: `paper-2` fill. Focus: inset 2px `focus` outline (`outline-offset: -3px`, transparent at rest). Error: `error` border plus `aria-invalid` plus the message. Disabled: the three channels. Placeholder in `muted`.
- `.input-sm`: 32px, for the Resume edit rows.
- Textarea: `resize: vertical`, `min-height: 6rem` (Resume bullets: 4.5rem, recorded in the stamp).
- Select: native, `appearance: none`, inside `.select-wrap` with an `Icon name="chevron-down"` laid over the right edge (`pointer-events: none`). No background-image (it would be a literal colour).
- Search field: `.input-search` wrapper with `Icon name="search"` at the left; the input gets 36px left padding. `type="search"` stays.
- Checkbox: native, `accent-color: var(--color-accent)`, 16px box, its label row at the control height.
- `.label`: `text-label`, weight 500, `ink-2`, 4px above the field. The `<label>` holds the exact label text and nothing else (no "required", no hint, no icon text).
- `.field-msg`: `text-label`, `muted`, `min-height: 1lh`, 4px under the field, only where a field can show one. The error replaces the helper in that line.
- `.input[data-active="true"]` and `.select-wrap[data-active="true"] .input`: `accent` border colour, `accent-wash` fill. A filter that is off its default. Same border width.

---

## 11. Tags

Three parts. No pill, no fill on state, no dot.

### 11.1 Status: `Badge` (kept, redrawn)

`Badge({ tone, icon?, children })`. `tone` keeps its five values, so `RUN_TONE` and every caller still work. New optional `icon` names any state icon and overrides the tone's default.

Markup: `<span class="status status-<tone>"><Icon .../>{children}</span>`. The word stays a **direct text node** of that span, so `getByText("active")` still finds one element.

| Tone | Default icon | Icon colour | Word colour |
| --- | --- | --- | --- |
| `green` | check-circle | `success` | `ink-2` |
| `amber` | alert-triangle | `warn` | `ink`, weight 500 |
| `red` | cross-circle | `error` | `error`, weight 500 |
| `blue` | ring (a page may pass `spinner` while running) | `accent` | `accent-deep` |
| `slate` | none (a page may pass minus-circle, dashed-circle, slash-circle) | `muted` | `muted` |

Badge is for state only. Tier and workplace stop using it.

### 11.2 Tier: `TierTag` (new, in `ui.tsx`)

`TierTag({ tier, compact? })`. Draws nothing when `tier` is null. Never the accent. Rank by weight:

| Tier | Look |
| --- | --- |
| 1 | `ink` fill, `paper` text |
| 2 | `paper` fill, 1px `ink-2` border, `ink` text |
| 3 | `paper` fill, 1px `rule-2` border, `muted` text |

- `compact` (lists): a 24px square, the numeral only, tabular, weight 600 body face: `<span class="tier" data-tier="1" title="Tier 1"><span class="sr-only">Tier </span>1</span>`.
- full (detail pages): `<span class="tier tier-full" data-tier="1">Tier 1</span>`, 22px tall.
- 4px radius. Tier 1 is Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore; tier 2 Hyderabad and remote in India; tier 3 the rest of India. The tier comes from the server; the page never types these cities. A legend waits until the server sends the lists.

### 11.3 Property: `.chip` (kept, redrawn) and `.chip-num` (new)

- `.chip`: 22px tall, `paper-3` fill, no border, 4px radius, `text-label` weight 500, `ink-2`, body face, lower case as the data comes. For source kinds and hiring systems shown as a property, trigger and "dry run" on Run detail, the "dry run" mark on the Runs list, resume terms, skills later.
- `.chip-num`: mono, tabular, `paper` fill, 1px `rule-2` edge. Resume number tags only.
- In a column whose head already names it (Jobs "Source", Run detail "Source", Runs "Trigger"), the value is plain text, not a chip.
- Source kinds are names, so they are body face, not mono.

---

## 12. Shell (`Layout.tsx`, `navItems.ts`, `PlaceholderPage.tsx`, `App.tsx` not-found)

Build `shell.md` § 5 with these settled points.

- **Rail (60rem and up):** the same `<aside>`, `--rail-w` (232px), sticky, `100dvh`, `paper-2`, one `rule` hairline on the right, no shadow. Wordmark row 64px: "JobHunter", display 600, 19.2px, not a heading, not a link.
- **Nav:** one `<nav aria-label="Main">` in the rail, holding all nine links. Groups split by 12px and a hairline, no group titles: (1) Today, Jobs, Tracker; (2) Companies, Runs; (3) Resume, Analytics, Coach; Settings pinned to the foot with `margin-top: auto`, still inside the nav. `NAV_ITEMS` is reordered into this order and gets an optional `group` field. Every `to`, `label` and `icon` stays.
- **Row:** `--control-h` tall, 4px gap, 12px side padding, 6px radius, 18px icon, `text-ui` weight 500, one weight in every state. Rest `ink-2`. Hover `paper-3`. Current page (`aria-current="page"` from `NavLink`): `accent-wash` fill, `accent-deep` text and icon, the only cobalt on the rail. Focus ring inset.
- **Pages not built yet** (Today, Tracker, Analytics, Coach): the label in `muted`. The "Phase N" marker in the right-edge slot is **not built** until the owner says yes (section 25). The slot is kept for counts later.
- **Main:** `<main>` with `<Outlet />`, the container recipe in section 9.
- **Under 60rem:** a 56px sticky top bar (`paper`, hairline below, `--z-sticky-nav`): the "Open menu" `.btn-icon` (keeps `aria-label`, `aria-expanded`, the handler) and the wordmark. The menu stays the same conditional block with `role="dialog" aria-modal="true" aria-label="Menu"`: backdrop button "Close menu" in `scrim`; panel 280px (max 85%), `paper-2`, hairline right, no shadow; head row with the wordmark and the 44px "Close menu" `.btn-icon`; the same groups at 44px rows and 16px text; enters with a 220ms fade and an 8px slide; unmounts on close.
- **Escape and focus:** Escape closes the menu; focus goes to the close button on open and back to "Open menu" on close. The overlay rules require it. It is small new logic in `Layout.tsx`, flagged for the owner, who may veto it.
- **Placeholder pages:** no card. `PageHeader` with the name; "Coming in Phase N" as one element with a clock icon in the `tags` slot, `text-label`, `muted`, not a pill; the summary under the hairline at 19.2px, `ink-2`, max 52ch. Nothing else: no ghost layout, no invented numbers.
- **Not found:** `PageHeader` "Page not found", then "Use the menu to pick a page." No card.

---

## 13. Page header (`PageHeader`, new, in `ui.tsx`)

```tsx
PageHeader({ title, back?, tags?, meta?, actions?, disclosure?, rule = true, className?, actionsClassName? })
```

- `title: string`, the `<h1>`'s only content. Display 600, `text-title`, `max-width: 40ch`, balanced wrap, long words break.
- `back`: a node the page passes (a `<Link>`). `ui.tsx` never imports `react-router-dom`; `ResumePage` and `SettingsPage` render with no router in `ApiDown.test.tsx`.
- `tags`: beside the title, outside the `<h1>` (status, tier, "Coming in Phase N", the Resume `status-badge`).
- `meta`: one line under the title (the company on Job detail, the "Started ..." sentence on Run detail).
- `actions`: right side, bottom-aligned with the title on desktop; under the title, left-aligned, under 60rem. `actionsClassName` lets a page turn it into the phone dock.
- `disclosure`: a `<details>` whose `<summary>` sits at the right end of the title row and whose body opens full width below. CSS: the header is a two-column grid; the `<details>` spans the full width from row 1; its summary is `width: fit-content; margin-left: auto`; the `<h1>` sits in row 1, column 1, above it with `position: relative; z-index: var(--z-raised)`. The summary stays on the right at every width. Fallback if it fights the layout: the `<details>` as its own row under the title, summary left. The tests pass either way.
- `rule`: a `rule` hairline closes the block, 16px above and 24px below. Job detail turns it off (its fact strip brings its own hairlines).
- `className`: for the sticky Resume head and its edit-mode wash.

---

## 14. Tables and ledgers

### 14.1 `.table` (a real `<table>`)

Companies, Runs list, Run detail company log.

- Full width, `border-collapse: collapse`, no outer border, no card, no head band.
- Head: `text-label`, weight 500, `muted`, sentence case, `white-space: nowrap`, left aligned, 1px `rule-2` line under it.
- Cells: `text-ui`, 12px block padding, 8px inline padding; no left padding on the first cell, no right padding on the last, so text lines up with the page edge. 1px `rule` line under each row.
- A row holding a control is at least 44px. Two-line rows grow by content.
- `.table-compact`: 8px block padding, for read-only rows (Run detail company log).
- Number columns: `.num`, right aligned, `tabular-nums`. A zero may be `muted`; the "0" text stays.
- `.table-hover`: rows take `paper-2` on hover, inside `@media (hover: hover)`. Only where the row or its cells act.
- `.is-current` on a row: `accent-wash` (the running run, the company being edited).
- `.table-sticky`: `thead th { position: sticky; top: var(--shell-top); background: var(--color-paper); z-index: var(--z-sticky) }`. No `overflow` wrapper around a sticky table.
- `.table-wrap`: `container-type: inline-size`, no overflow. Each screen writes its own restack inside its stylesheet with `@container`.
- **Restack rule (craft F25):** under the screen's own container width each row becomes a labelled block. The column that names the row and the column that acts on it stay in view. Labels come from `data-label` and `td::before { content: attr(data-label) }`, never from DOM text. When a screen changes `display` on table parts, the markup carries explicit roles (`role="table"`, `rowgroup`, `row`, `columnheader`, `cell`) so the table meaning and `getByRole("cell", ...)` survive. The head is visually hidden, not removed.

### 14.2 `.ledger` (a `<ul>` drawn as a table)

Jobs now; Today and Tracker later. The Jobs test needs exactly one `list` on the page, so it is not a `<table>`.

- `.ledger-head`: a `<div aria-hidden="true">` above the `<ul>`, on the same grid, same look as a table head.
- Each `<li>`: a grid on `var(--cols)`, set by the screen stylesheet. 16px column gap, 12px block padding, `rule` hairlines above the first row, between rows and under the last.
- Hover and `:focus-within`: `paper-2`. Active: `paper-3`.
- `.row-link`: the title link gets `::after { content: ""; position: absolute; inset: 0 }` so the whole row opens it (the `li` is `position: relative`). Its accessible name stays the title alone. A later control in a row sits above it with `position: relative; z-index: var(--z-raised)`.
- `aria-busy="true"` on the `<ul>` during a refetch: the rows drop to 0.6 opacity after a 200ms delay. Rows stay in place.

### 14.3 `.strip` (a `<dl>` in a row)

Job detail facts, Run detail totals.

- A flex row of `<div>`s, each a `<dt>` (`text-label`, 500, `muted`) and a `<dd>`. 24px inline padding, a 1px `rule` vertical hairline between cells. No leading padding on the first cell, no trailing padding on the last.
- The phone layout is the screen's own (ruled rows on Job detail, 4 by 2 on Run detail). Reset the hairline pattern where the column count changes.

---

## 15. Toolbar (filter bar)

Jobs and Companies (Runs later).

- `<form role="search">` stays. **No box**: it sits on paper.
- `.toolbar`: `flex-wrap`, `align-items: flex-end`, 12px row gap, 16px column gap.
- The search field (`.input-search`, keeps its `aria-label`, no visible label) and its **secondary** "Search" button share the control height.
- Each select is a `.field`: its `.label` **above** it, then the `.select-wrap`. One rule on every screen.
- Jobs: two rows on desktop (search, then the five selects in five equal columns). Companies: one row (search, Search, Watch, Check status).
- Under 60rem: the search field and its button on one row; the selects in a two-column grid. When the count is odd, the last select spans both columns. Every select stays visible (the City test needs it reachable; no closed drawer, no sideways strip).
- A set filter shows `data-active` (section 10.3). The page computes it from values it already holds.
- Filter state is **not** in the URL today. It stays as it is. Putting it in the URL is on the owner list.

---

## 16. States kit (`ui.tsx`)

- `Loading({ what })`: keeps `<p role="status">Loading {what}…</p>`, now with a true ellipsis (the only word change in shared code; every test matches the words before it). `text-label`, `muted`. No icon: a spinner belongs only in a button.
- `Skeleton({ className?, children })` (new): `<div aria-hidden="true" class="skeleton">`. No text, no role. It fades in after 200ms so a fast load shows nothing. Still: no shimmer, no pulse. Under reduced motion it shows at once. Screens compose bars with `<span class="skel">` (paper-3, 4px radius, width by inline style) in the shape of what is coming. Shown only on a first load with no data.
- `Empty({ children, hint?, action? })`: a `.well`, left-aligned, 16px padding. `children` stay the text of one `<p>` (tests match `/No (jobs|companies|runs)/` and need one match). `hint` is a second `<p>` in `ink-2` that never starts with "No". `action` holds a control the page already has.
- `ErrorBox({ text })`: `<div role="alert" class="alert">` with a cross-circle icon in `error` and the text as a direct child in `ink`. `paper` fill, 1px `error` border, 8px radius, 12px padding, `text-ui`. One alert per page. A retry button sits beside it, outside the alert element.
- `.alert` is also the class for the local error boxes in `ResumePage.tsx` and `SettingsPage.tsx` (Settings may switch to the shared `ErrorBox` and `Loading`; the output is the same roles and words).
- `.well`: `paper-2`, no border, 8px radius, 12px to 16px padding. Empty states, add panels, inline confirm rows, Resume parse warnings.
- `.confirm-row` (new): a `.well` row, the sentence left, the buttons right (safe choice `.btn-secondary`, confirming choice `.btn-danger`), wraps on a phone. Companies remove, Resume re-read. Keeps each screen's `role="alertdialog"` and `aria-label`.
- No toast anywhere. Success is the result shown in place.

---

## 17. Links and layout helpers

- `.link` (new): `ink` text, 1px underline in `rule-2` at `0.2em` offset, underline turns `accent` on hover. No arrow glyph. For back links, the Runs "Started" link, the "Open it" link, the Jobs title (which adds its own `:visited` colour in its stylesheet).
- `ExternalLink({ url, children, variant?, className?, describedBy?, icon? })`: `href`, `target="_blank"`, `rel="noopener noreferrer"` and the `safeHttpUrl` guard stay; an unsafe URL still renders the plain `<span>`. New optional props only, none renamed.
  - `variant="text"` (default): the `.link` look plus an external icon after the text (`icon` defaults to true, `aria-hidden`, 8px gap).
  - `variant="primary"`: the `.btn-primary` look. `variant="secondary"`: the `.btn-secondary` look.
  - `describedBy` sets `aria-describedby`. The accessible name stays the children alone.
- `formatIstParts(iso)` (new, beside `formatIst`): returns `{ date: "2 Dec 2026", time: "9:30 am IST" }` from the same India time zone. `formatIst`, `formatDuration`, `safeHttpUrl` and `errorText` do not change.
- `.phone-dock` (new): under 60rem, `position: fixed`, bottom 0, full width, `paper` fill, a `rule` hairline on top, 8px padding plus `env(safe-area-inset-bottom)`, `--z-sticky` (under the menu). Applied to the same DOM node as on desktop, never a copy. The page adds matching bottom padding (`.has-phone-dock`). Job detail (the Apply link) and Resume (the review actions).

---

## 18. The accent and the one primary, screen by screen

The accent marks only: the one primary, the current selection, state, and the focus ring. Links are ink; their underline turns cobalt on hover. The tier is never cobalt.

| Screen | The one filled primary | Other accent |
| --- | --- | --- |
| Shell | none | current rail row |
| Placeholders, not found | none | none |
| Jobs | "Add job", only while the add panel is open. "Add a job" (the summary) is secondary, pressed when open | set filters, hovered title underline |
| Job detail | "Apply link" (an `<a>`). On a closed job it drops to secondary | none |
| Companies | "Add company" (submit, panel open) or "Save" (edit row). The opener is secondary | the edited row's wash |
| Runs | "Run now" | the running row's wash, running status |
| Run detail | none | running status, the running notice's wash |
| Resume | "Confirm, this is correct" while parsed; "Save changes" while editing; "Read my resume" when empty. "Yes, replace" is `.btn-danger` | edit-mode head wash, the "needs your check" icon, the busy line |
| Settings | none | meter fill |

Today the pages have too many filled buttons (Jobs 4, Resume 4, Companies 3). Every other button is secondary, ghost or danger.

---

## 19. Component inventory

| Part | File | New or kept | Used by |
| --- | --- | --- | --- |
| Tokens and dark block | `tokens.css` | new | everything |
| Floor rules (focus, clip, reduced motion, selection) | `base.css` | new (scaffold) | everything |
| `Icon` and the glyph set | `components/icons.tsx` | new | shell, every screen |
| Rail, top bar, menu | `Layout.tsx`, `navItems.ts` | kept, redrawn | shell |
| `PageHeader` (+ disclosure recipe) | `ui.tsx`, `index.css` | new | every page; disclosure on Jobs and Companies |
| `.btn-primary/-secondary/-danger` | `index.css` | kept, redrawn | every screen with actions |
| `.btn-ghost`, `.btn-sm` | `index.css` | new | Companies row actions, Resume source strip and Remove |
| `.btn-icon` | `index.css` | new | shell menu and close |
| `.segmented` | `index.css` | new | Jobs add mode |
| `.input`, `.input-sm`, `.label`, `.field`, `.field-msg`, `.select-wrap`, `.input-search`, `data-active` | `index.css` | kept and new | Jobs, Companies, Resume; Runs checkbox |
| `.toolbar` | `index.css` | new | Jobs, Companies |
| `Badge` (status) | `ui.tsx` | kept, redrawn | Jobs (closed), Job detail, Companies, Runs, Run detail, Resume, Settings |
| `TierTag` | `ui.tsx` | new | Jobs (compact), Job detail (full); later Today, Tracker, Companies, Settings |
| `.chip`, `.chip-num` | `index.css` | kept, new | Job detail, Companies, Runs, Run detail, Resume |
| `.fact-id` (mono machine value) | `index.css` | kept, redrawn | Resume; Run detail slugs and errors use the `font-mono` utility |
| `.table` (+ compact, hover, sticky, wrap, `.num`, `.is-current`) | `index.css` | new | Companies, Runs, Run detail |
| `.ledger`, `.ledger-head`, `.row-link` | `index.css` | new | Jobs; later Today, Tracker |
| `.strip` | `index.css` | new | Job detail, Run detail |
| `Loading` | `ui.tsx` | kept | every data screen |
| `Skeleton`, `.skel` | `ui.tsx`, `index.css` | new | every data screen |
| `Empty`, `.well` | `ui.tsx`, `index.css` | kept, redrawn | Jobs, Companies, Runs; wells also on add panels and confirm rows |
| `ErrorBox`, `.alert` | `ui.tsx`, `index.css` | kept, redrawn | every data screen; Resume local copy |
| `.confirm-row` | `index.css` | new | Companies, Resume |
| `.link`, `ExternalLink` variants | `index.css`, `ui.tsx` | new, kept | Jobs, Job detail, Companies, Runs, Run detail |
| `formatIstParts` | `ui.tsx` | new | Jobs |
| `.phone-dock` | `index.css` | new | Job detail, Resume |
| Screen-only parts (job grid, fact-strip phone rows, main-plus-rail, watchlist restack, run restack, totals 4 by 2, resume ledger columns, sticky review head, settings sheet, meter) | each `pages/<Page>.css` | new | that screen only |

---

## 20. Screens: what each agent builds

Each agent builds its own plan and applies the overrides below. Overrides come from sections 6 to 18 and section 21.

### 20.1 Jobs (`jobs.md`)
- Leads with the job ledger. Signature: the job line led by `TierTag compact`.
- Header: `PageHeader` with `disclosure`. "Add a job" summary is `.btn-secondary` with a plus icon, pressed when open. "Add job" in the panel is the primary. The panel is a `.well`, not a bordered panel. Mode switch is `.segmented`.
- Toolbar per section 15 (two rows on desktop; two-column grid on a phone with Role family spanning both).
- Ledger columns `2.5rem minmax(0,1fr) 10rem 7rem 6.5rem`: Tier, Job (title body 500 16px, company `ink-2`, "closed" as `Badge tone="slate" icon="minus-circle"`), Place (cities over workplace in `muted`, plain text), Source (plain text), Found (`formatIstParts`). Restack by container query at 46rem.
- Results bar: the count and the loading line. Pager: "Page N of M" left, Previous and Next right, secondary.
- Controls 40px, not 36px. Skeleton: 8 rows on the ledger grid.

### 20.2 Job detail (`job-detail.md`)
- `PageHeader` with `back` ("Back to jobs" `.link` with chevron-left), `meta` = company, `rule={false}`, `actions` = `ExternalLink variant="primary"` "Apply link" (40px) plus the helper line tied by `describedBy`; "No apply link" as plain muted text when unsafe; `variant="secondary"` when the job is closed.
- Fact strip (`.strip`): Status (`Badge`: open green check-circle, closed slate minus-circle), Cities with `TierTag` full (shared ladder: tier 1 is the ink fill), Workplace (plain text, only when known), Posted.
- Main-plus-rail grid `minmax(0,1fr) 19rem`, 40px gap, rail sticky at desk. Description 16px, 72ch, one element with the inline `white-space: pre-wrap`.
- Sources: a ruled `<ul>`; the kind as `.chip`; "Open posting" as `ExternalLink` text; "last seen ..." muted.
- Phone: the Apply link node gets `.phone-dock`.

### 20.3 Companies (`companies.md`)
- `PageHeader` with `disclosure`: "Add company" summary secondary, pressed when open; the panel a `.well` with the filled submit.
- Toolbar on one row with labels above the selects. "Search" secondary.
- Results line holds only the loading status today. The counts line ("4 failed, 9 need a manual check") waits for the owner.
- `.table .table-sticky .table-hover` in a `.table-wrap`, one `<tbody>` per company, columns Company, Watch, Check status, Jobs, Actions (head visually hidden). Three layouts by container width (60rem, 40rem) in `CompaniesPage.css`, explicit roles.
- Watch and check line through `Badge` with `icon` overrides (eye, pause, eye-off; check-circle, alert-triangle, cross-circle, dashed-circle). The error kind in mono.
- Row actions `.btn-sm`: "Check now" secondary; Edit, Pause or Resume, Remove as `.btn-ghost`; Restore secondary. Remove is never red at rest.
- Remove confirm is a `.confirm-row` ("Yes, remove" `.btn-danger`, "Keep it" secondary). Edit row on `accent-wash` (`.is-current`), "Save" primary, "Cancel" secondary.
- Empty: `Empty` with `hint` "Change the search or the filters, or add a company."

### 20.4 Runs and Run detail (`runs.md`)
- Runs: `PageHeader` actions = checkbox row then "Run now" (primary, 40px, play icon that becomes a spinner with `aria-busy`). Start error `ErrorBox` under the header. `.table .table-hover`: Status (`Badge`, plus `.chip` "dry run"), Started (the only link, `.link`), Took, Trigger (plain text), Result (the flat sentence). Running row `.is-current`. Restack under 60rem in `RunsPage.css`.
- Run detail: `PageHeader` with `back` "Back to runs", title "Run 11", `tags` = status `Badge` and `.chip` tags for trigger and dry run, `meta` = the flat "Started ..." sentence. The running notice (`role="status"`, on `accent-wash`) at the right of the title row on desktop.
- Totals: `.strip` as a `<dl>` with display-face figures (23px) over labels, in three groups; "failed" in `error` only above 0. Phone: 4 by 2.
- By source and Errors side by side with a hairline between; kinds as `.chip`; error lines mono with a cross-circle icon, no bullets.
- Company log: `.table .table-compact .table-sticky`; slug mono, source plain text (not mono), result through `Badge` text, counts `.num`.
- Every tested sentence stays flat in one element.

### 20.5 Resume (`resume.md`; also owns `FactsView.tsx`, `EditText.tsx`)
- `PageHeader` with `tags` = the status element (keeps `data-testid="status-badge"`, drawn with the `Badge` look), `className` for sticky at desk under `--shell-top` and the edit-mode wash, `actionsClassName="phone-dock"`.
- "Yes, replace" is `.btn-danger` (it throws away edits), not a second primary. The re-read ask is a `.confirm-row`.
- Source strip: `.btn-sm` secondary buttons; file name mono.
- Ledger columns 7.5rem / 7.5rem / 1fr / auto by container query; ids `.fact-id`; numbers `.chip-num`, terms `.chip`.
- Remove: `.btn-ghost .btn-sm`, hover `paper-2` (one hover signal; no red on hover).
- Skeleton is still, no pulse. The empty state is the two sentences plus "Read my resume" (primary) and "Upload a different PDF" (secondary); the five ghost rows are dropped.
- Busy line: a 2px `accent` line on the head, a loader loop, still under reduced motion.

### 20.6 Settings (`settings.md`)
- `PageHeader` "Settings"; the loading line in the `actions` slot on desktop.
- The sheet capped at 56rem: regions with an 11rem label column; quota lines with the key sentence through `Badge` (green check-circle when added, amber alert-triangle when not), the hint, the usage sentence over a 6px meter (`paper-3` track, `accent` fill, `error` at or over the limit, clamped 0 to 100%, `aria-hidden`).
- Resume line through `Badge` (green, amber, slate slash-circle). About line flat.
- Switch the private error and loading copies to the shared `ErrorBox` and `Loading`.

---

## 21. Disagreements and how they were settled

1. **Container width.** Shell 1120px; Jobs and Runs about 72rem; Companies 62 to 72rem; Settings its own 56rem; today 56rem. Settled: one container, 70rem (1120px), for every page. Settings caps its sheet at 56rem inside it. Job detail caps the description at 72ch; Resume caps bullets at 68ch.
2. **Breakpoint.** The shell switches at Tailwind `lg` (64rem) today; every plan asks for 60rem. Settled: one `desk` screen at 960px, the full screens list declared in px and in order.
3. **Control height.** 36px (shell, Jobs, Runs, Settings) against 40px (Job detail, Companies, Resume), plus 32px small ones. 36 and 32 are only 4px apart, and craft wants two sizes at least 6px apart. Settled: 40px and 32px, 44px under 60rem and on coarse pointers, a 44px hit target always.
4. **Type steps.** 12/14 (shell) against 13 (Jobs, Job detail, Runs). Settled: the scaffold's app scale (12, 14, 16, 19.2, 23, 27.6) with role tokens `text-ui` and `text-label` that step up on a phone.
5. **Display face on job titles** (Jobs). Settled: no. Display only on the wordmark, `h1`, `h2` and run totals figures. Titles are body 500.
6. **Add panel opener.** Jobs drew the summary as the filled primary; Companies as outlined. Settled: every disclosure opener is secondary and pressed when open; the commit inside the panel is the primary.
7. **Destructive confirm.** Resume made "Yes, replace" a primary; Companies made "Yes, remove" danger. Settled: the confirming button of a destructive step is `.btn-danger`, the safe choice secondary.
8. **Tier tag.** Jobs: a numeral with a fill ladder and cut corners. Job detail: the word with a border ladder. Shell: the word with ink fill. Settled: one `TierTag`, compact numeral and full word; tier 1 ink fill, tier 2 `ink-2` outline, tier 3 `rule-2` outline with muted text; 4px radius, no cut corners, never the accent.
9. **Source tag.** Plain text (Jobs), a tinted 6px tag (Job detail), a small tag (Companies), mono (Runs). Settled: `.chip` (paper-3, 4px, body face) where the kind is a property; plain text in a column whose head names it. Never mono.
10. **State colour names.** `--color-ok` (Runs, Settings, Resume) against `--color-success` and `--color-warning` (Companies). Settled: `--color-success`, `--color-warn`, `--color-error`, the names in Hallmark's token set. No state washes; colour sits on icons and error words only.
11. **Filter bar surface.** Shell put it in a paper-2 well; Jobs and Companies on bare paper. Settled: bare paper.
12. **Filter labels.** Above (Jobs) against left (Companies). Settled: above, everywhere.
13. **Filters on a phone.** A sideways strip (Jobs) against a two-column grid (Companies, shell). Settled: the grid; an odd last select spans both columns. Every select stays visible.
14. **Table head.** A paper-2 band (shell) against hairline only (Jobs, Companies, Runs). Settled: no band, a `rule-2` line under the head.
15. **Row heights.** 48, 56, 44, 36 and 32px across plans. Settled: content-driven, 12px block padding (8px on `.table-compact`), at least 44px for a row that holds a control.
16. **Status icons.** One icon per tone (shell) against one shape per state (Companies, Runs). Settled: a default icon per tone plus an optional `icon` override on `Badge`.
17. **Job status colour.** Job detail wanted no green on "open". Settled: open uses the green check like every other "fine" state (verified, ok, key added), so the app has one meaning for that icon.
18. **Skeleton motion.** Resume wanted a pulse. Settled: still everywhere, appearing after 200ms.
19. **Empty state surface.** Plain text (shell), a well (Jobs, Runs), paper under a hairline (Companies). Settled: a `.well` with an optional hint line.
20. **Alert look.** Paper with an error border (shell), a paper-2 well with an error edge (Resume). Settled: paper fill, 1px error border, error icon, ink text, 8px radius.
21. **Loading line icon.** Jobs asked for a still ring. Settled: no icon; a spinner belongs only in a button.
22. **Rail width.** 232px (shell) against 240px (others). Settled: 232px.
23. **Rail "Phase N" markers.** New text in the shell plan. Settled: not built until the owner says yes. The rows of unbuilt pages are muted.
24. **Companies results counts.** New figures and words. Settled: not built until the owner says yes. The line holds the loading status only.
25. **Resume empty-state ghost rows.** Settled: dropped (decorative, adds words, and the shell plan bans ghost layouts).
26. **Ghost button hover.** Error text (Resume) against a colour step. Settled: `paper-2` for every ghost button.
27. **Workplace.** Shell sent it to `.chip`; Jobs and Job detail draw plain text. Settled: plain text.
28. **Filters in the URL.** The shell plan says they are in the URL today; Jobs shows they are not. Settled: they are not; it goes to the owner list. Nothing changes now.
29. **Dark mode.** Drop it or derive it. Settled: derive it in the token block and keep following the system setting; the owner may drop it.
30. **Mono face.** System mono (shell) against JetBrains Mono (Cobalt, Companies). Settled: the token names JetBrains Mono first with the system stack as fallback; the file is bundled only on the owner's yes.
31. **Where page CSS lives.** Each plan assumed shared `index.css`. Settled: one stylesheet per screen, owned by that screen's agent, so no two agents share a file.
32. **Page header hairline.** Settled: on by default, off on Job detail.
33. **Nav order.** Today the array is Today, Jobs, Tracker, Companies, Analytics, Coach, Resume, Runs, Settings. Settled: the shell's three groups (Runs moves next to Companies). The nav test reads each label, not the order.

---

## 22. Test invariants that cross screens

- The shell renders in `App.test.tsx` together with each page. The shell adds no `role="status"`, no `role="alert"`, no `h1`, no text matching `/No (jobs|companies|runs)/`, no "Coming in Phase N", and no copy of any page text.
- Exactly one `nav` named "Main" while the menu is closed; all nine labels inside it.
- Exactly one "Open menu" button; the menu dialog unmounts on close; `a[href="/tracker"]` inside it.
- `PageHeader`, `Badge`, `TierTag`, `Empty`, `ErrorBox`, `Loading`, `Skeleton`, `ExternalLink`, `Icon` import nothing from `react-router-dom`.
- `Badge`, `ErrorBox` and `Loading` keep their text as a direct child of one element.
- No `<output>` element anywhere (it has the status role).
- Each screen's own list of kept queries is in its plan file (§ 8 in Jobs, Job detail, Runs, Settings; § 6 in Companies; § 7 in Resume; § 9 in the shell plan).

---

## 23. Build order

Start from a clean git tree (the owner commits Phase 1 first; `.hallmark/` aside). Every agent runs only the frontend's own checks. Nobody touches `backend/`, `docs/` or `CLAUDE.md`.

**Agent 0, alone first: system and shell.**
1. Pre-flight and the before record, before any edit: write `.hallmark/preflight.json`; start `npm run dev` in `frontend/`; run `node ~/.claude/skills/hallmark/scripts/sloplint.mjs frontend/src --genre modern-minimal --scope app --before` (add `--render --url http://localhost:5173/<route>` per route only if the render tool is approved, section 25). Stop the dev server.
2. In `frontend/`: `node ~/.claude/skills/hallmark/scripts/theme.mjs scaffold cobalt --redesign full --scope app --dir src` while `index.css` still has its `@tailwind` lines. Complete `tokens.css` per section 3.
3. Rewrite `index.css` (section 5.1), `tailwind.config.js` (section 4), move the import in `main.tsx`.
4. `icons.tsx`, then `ui.tsx` (sections 11, 13, 16, 17), then the shared recipes in `index.css` (sections 10 to 17).
5. The shell: `Layout.tsx`, `navItems.ts`, `PlaceholderPage.tsx`, the not-found markup in `App.tsx`.
6. Write `frontend/DESIGN.md` from `tokens.css` (`design-md.md` format, with a Tailwind 3 note in Exports).
7. Checks: `npm run typecheck`, `npm test` (all green, pages still on old markup), `npm run build`, and the CSS order check in section 5.1.
- Owns: `frontend/src/tokens.css`, `frontend/src/base.css`, `frontend/src/index.css`, `frontend/tailwind.config.js`, `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/components/icons.tsx`, `frontend/src/components/ui.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/components/navItems.ts`, `frontend/src/pages/PlaceholderPage.tsx`, `frontend/DESIGN.md`, `.hallmark/preflight.json`, `.hallmark/before*`.

**Wave 2, six agents in parallel, once Agent 0 is done.** Each owns only the files listed. Each runs `npx tsc --noEmit` and `npx vitest run <its own test files>`; neither writes files. No test file is edited. A need for a shared change goes into the agent's final report as a request for Agent Z, with the exact rule or prop.
- **Agent J (Jobs):** `frontend/src/pages/JobsPage.tsx`, `frontend/src/pages/JobsPage.css` (new). Tests read: `JobsPage.test.tsx`, `App.test.tsx`.
- **Agent D (Job detail):** `frontend/src/pages/JobDetailPage.tsx`, `frontend/src/pages/JobDetailPage.css` (new). Tests read: `JobDetailPage.test.tsx`.
- **Agent C (Companies):** `frontend/src/pages/CompaniesPage.tsx`, `frontend/src/pages/CompaniesPage.css` (new). Tests read: `CompaniesPage.test.tsx`, `App.test.tsx`.
- **Agent R (Runs and Run detail):** `frontend/src/pages/RunsPage.tsx`, `frontend/src/pages/RunDetailPage.tsx`, `frontend/src/pages/RunsPage.css` (new, imported by both). Tests read: `RunsPage.test.tsx`, `RunDetailPage.test.tsx`, `App.test.tsx`.
- **Agent M (Resume):** `frontend/src/pages/ResumePage.tsx`, `frontend/src/components/FactsView.tsx`, `frontend/src/components/EditText.tsx`, `frontend/src/pages/ResumePage.css` (new). Tests read: `ResumePage.test.tsx`, `ApiDown.test.tsx`, `App.test.tsx`.
- **Agent S (Settings):** `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/SettingsPage.css` (new). Tests read: `SettingsPage.test.tsx`, `ApiDown.test.tsx`, `App.test.tsx`.

**Agent Z, alone last: merge, checks, sweep.**
1. Apply the wave-2 requests to the shared files, one by one, and say which.
2. `npm run typecheck`, `npm test`, `npm run build` in `frontend/`. Fix any failure in the page or shared file, never in a test.
3. Grep the whole `frontend/src` for `slate-`, `indigo-`, `red-`, `green-`, `amber-`, `blue-`, `bg-white`, `dark:`, `transition-all`, `font-family` and literal `oklch(`/`#` outside `tokens.css`.
4. The Hallmark sweep with the dev server running: `sloplint ... --scope app --kept` (with `--render` if approved). Fix every FAIL; fix or waive every REFLEX; walk `gates.md` § 5; the finish review in fresh context with the before screenshots. Check contrast in both modes. Check the phone menu, the phone dock, sticky heads and the 390px layouts by eye.
5. Stamp the waive and answered lines (section 24); log with `theme.mjs log` (`mode: redesign`, `depth: full`, `scope: app`); give the owner `.hallmark/compare.html` and the handoff block, with every changed line before and after.
- Owns: any file under `frontend/src/` except test files, plus `.hallmark/log.json` and `.hallmark/compare.html`.

---

## 24. Recorded choices for the stamp

- `answered`: Resume bullet textarea `min-height: 4.5rem` (below the 6rem recipe; a bullet is one or two lines).
- `answered`: Companies keeps confirm over undo for Remove (`CompaniesPage.test.tsx:96-105` needs the confirm step).
- `answered`: two filled buttons can show on Companies when the add panel and an edit row are open together (rare).
- `answered`: spinners are the only loops (Run now, running status, Resume busy line), all still under reduced motion.
- `answered`: fonts pending the owner, system fallback in use.
- `waive` only if the sweep names it, with the reason.

---

## 25. What needs the owner

1. **Fonts.** Yes or no to bundling Familjen Grotesk 600, IBM Plex Sans 400 and 500, and JetBrains Mono 400 as local woff2 files (latin and latin-ext) in `frontend/src/assets/fonts/`, with their OFL licence files. Getting them is one download. Until then the system fonts stand in.
2. **Render checks.** Hallmark's `sloplint --render` needs `puppeteer-core` (Chrome is already at `/usr/bin/google-chrome`). Yes or no to a project-local dev dependency, or a path to an existing install in `HALLMARK_PUPPETEER`. Without it the sweep reads the source only and the visual checks are by eye.
3. **Icons.** Confirm: no icon package; the inline SVG set in `icons.tsx`. (This also answers the open Heroicons question.)
4. **Clean tree.** Commit Phase 1 before the build, so the redesign is one diff. Say whether `.hallmark/` goes into git or the ignore list.
5. **New or changed words**, to accept or drop:
   - Job detail: the helper line "Opens the posting in a new tab. You apply there yourself."; new labels "Status" and "Workplace"; the removed label "Apply"; the Apply link drops to the outlined style on a closed job.
   - Companies: the empty hint "Change the search or the filters, or add a company."; column heads Company, Watch, Check status, Jobs, Actions; the error kind shown in mono without brackets.
   - Resume: visible field labels shortened ("Contact name" to "Name", and the rest; the `aria-label`s do not change); "Tools" line becomes a "Tool" label per row.
   - Everywhere: "..." becomes "…" in Loading, "Adding", "Reading".
6. **Additions waiting for a yes:** the "Phase N" markers in the rail; the Companies results line ("150 companies. 4 failed, 9 need a manual check.").
7. **Menu logic:** Escape closes the phone menu and focus returns. Small new code in `Layout.tsx`. Keep or veto.
8. **Dark mode:** keep the derived dark tokens (following the system setting) or drop dark mode.
9. **Wording in code he owns:** `client.ts:69` tells the owner to run `./jh.ps1`; he works on Linux with `make`.
10. **Small wiring he may allow:** `tabIndex={-1}` on the hidden Resume file input (two tab stops share one name today).
11. **Where `DESIGN.md` lives:** `frontend/DESIGN.md` (the web app's root) or the repo root.
12. **Logic gaps that may look like design faults** (not built, listed for later): filters and page in the URL; "Try again" on Jobs, Job detail, Companies, Runs, Run detail and Settings; "Clear filters" in empty states; scroll to top after Next; the "1 jobs" wording; a message when filter options fail; the Runs list does not refresh while a run is going; a Run detail refresh error stays after a later success; a per-row busy flag on Companies; the Companies edit form clears an unknown hiring system on Save; the Resume status date uses the browser locale, not India time; a route error boundary.

---

## 26. Later: where each part goes

Draw only what has logic today. These have a place kept.

| Later part | Its place | Shared part it uses |
| --- | --- | --- |
| AI job details (skills, years, seniority) | Jobs: line 3 of the Job cell. Job detail: a block above the description, a `dl` plus `.chip` skills | `.chip`, `.strip` rows |
| Match score and "why it matched" | Jobs: a Match column after Tier, a muted "why" line under the company. Job detail: a first fact-strip cell, a "Why it matched" group atop the rail | figure in `tabular-nums`, a `<details>` disclosure |
| More filters (tier, seniority, years, minimum match, posted within) | Jobs toolbar: a "More filters" disclosure after row 2. Never labelled "Company", "Status", "Source", "City" or "Workplace" (label clashes break tests) | `.toolbar`, `TierTag` legend |
| Sort | right end of the Jobs results bar; Companies column heads | `.select-wrap` |
| Today (best 15 new jobs) | the Today route reuses the Jobs ledger and job line as is, with Match shown | `.ledger`, `TierTag` |
| Tracker (statuses and dates) | its own route on the ledger; Jobs gets a Tracking column and a row control above the stretched link; Job detail gets a status select in the action block and a dated record list | `Badge` with more states, `.ledger` |
| Drafts (tailored resume, cover note, message) | Job detail action block, secondary buttons named "Draft ...". Never "Send", never "Apply now" | `.btn-secondary` |
| Question Inbox | a tenth rail row after Tracker with a count in the right-edge slot; Runs error lines link to their question; Resume gets a sixth section | rail slot, `.ledger` |
| Rail counts and last run | right-edge slot of each row; the rail foot | rail |
| Search settings (tier cities, role families, score cut-off) | new Settings regions between Resume and About, one Save primary | settings sheet, `TierTag` |
| AI cost (`cost_inr`, `llm_calls`) | Run detail totals strip, a last Runs column, a Settings budget line | `.strip`, meter |

---

## 27. Risks

1. **Tests cannot see CSS** (`css: false`). A broken import or token passes every test. The build needs the CSS order check, a browser look and the sweep.
2. **The Tailwind 3 import pattern** in section 5.1 must be checked once in a real build.
3. **Replacing Tailwind's colours** strips the old pages until each is rebuilt. Between Agent 0 and wave 2 the app looks unfinished. Nobody ships in between.
4. **Duplicate text or controls** break `getByText` and `getByRole`. One DOM node each; phone layouts by CSS only.
5. **Restacked tables** can lose table meaning; the explicit roles are required.
6. **Sticky and fixed parts** break under an `overflow`, `transform`, `filter` or `contain` ancestor.
7. **Dark values are a first pass.** Contrast must be measured, not assumed.
8. **The before record does not exist yet.** Agent 0 takes it before any edit, or `--kept` has nothing to compare.
9. **The disclosure-in-header grid** may fight the shared header on some widths. The fallback in section 13 passes the tests.
10. **Per-screen stylesheets** may be read by sloplint as separate sources without a stamp. Agent Z checks how the linter treats them and adds the one-line pointer stamp if it needs one.
11. **No outside site was opened** for this plan. The job-platform structure (scan list, filters, detail, tracker) comes from the brief and the screen plans.


## Lead additions for the Today swipe view (2026-12-21)

The swipe view (plans: today-swipe.md and today-swipe-backend.md, including "Lead decisions on the re-check") joins this build. Changes to the rules above:

- **Agent 0** also builds: UndoStrip, the kbd style (1px border, tokens only), the date helper formatIstParts, and shows the Today rail row as a normal page (not muted). Test id for the undo strip: as named in today-swipe.md.
- **Order:** QC done and Phase 1 committed, then Agent B (backend, own track), then Agent 0, then T1 (contract and decision parts) alone, then wave 2 (J, D, C, R, M, S and T2 in parallel), then Z.
- **Rule 3 exception:** `frontend/src/App.test.tsx` and `frontend/src/test/fixtures.ts` may be edited for the swipe view only. T2 edits App.tsx and App.test.tsx together as its last step.
- **Agent J** adds the Decision select (Saved, Skipped, Not decided) and DecisionTag from `components/decisions.tsx`; new test file JobsPage.decision.test.tsx. With six selects, Role family no longer spans both phone-grid columns.
- **Agent D** places DecisionControl ("Move back to Today" or "Keep") from `components/decisions.tsx`; new test file JobDetailPage.decision.test.tsx.
