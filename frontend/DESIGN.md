# Design: JobHunter

The locked system. Every Hallmark run reads this first and pages share it. Change it on purpose; the file is the rule.

## System
- Genre: modern-minimal
- Shape of the first page: app screen (left rail, 9 destinations; a top bar and menu under 60rem)
- Theme: Cobalt (palette, faces, radius and surfaces only; no ASCII field, no cut corners, no graphite bands)
- Axes: light/grotesk-sans/cool · posture: restrained
- Accent marks only the one primary per page, the current selection, state and the focus ring. Links are ink.

## Tokens
`src/tokens.css` is the source of truth (light, and a derived dark block that follows the system setting). The roles:
```css
:root {
  --color-paper: oklch(98.6% 0.005 250);  --color-paper-2: oklch(96.2% 0.008 252);  --color-paper-3: oklch(93% 0.011 252);
  --color-ink: oklch(21% 0.028 262);  --color-ink-2: oklch(36% 0.022 260);  --color-muted: oklch(50% 0.018 258);
  --color-rule: oklch(90% 0.009 252);  --color-rule-2: oklch(83% 0.012 252);
  --color-accent: oklch(52% 0.19 258);  --color-accent-deep: oklch(43% 0.2 262);  --color-accent-wash: oklch(95% 0.028 256);
  --color-accent-ink: oklch(98.6% 0.005 250);  --color-focus: oklch(52% 0.19 258);
  --color-success: oklch(50% 0.13 150);  --color-warn: oklch(52% 0.12 75);  --color-error: oklch(50% 0.18 27);
  --font-display: "Familjen Grotesk", system-ui, sans-serif;   /* wordmark, h1, h2, stat figures only */
  --font-body: "IBM Plex Sans", system-ui, sans-serif;         /* everything else, 400 and 500 */
  --font-outlier: "JetBrains Mono", ui-monospace, monospace;   /* machine values only */
  --radius-card: 8px;  --radius-input: 6px;  --radius-tag: 4px;  --rule-hair: 1px;  --shadow-key: 0 2px 0 0 var(--color-accent-edge);
}
```
Fonts are bundled in `src/assets/fonts/` (SIL OFL 1.1); nothing loads from the web. Type is a fixed app scale (ratio 1.2: 12, 14, 16, 19.2, 23, 27.6px) with role tokens `--text-ui`, `--text-label` and `--text-title` that are a step larger on a phone. Space: 2, 4, 8, 12, 16, 24, 40, 64. Container 70rem, gutter 16px (32px at 60rem).

## Controls
- Primary (`.btn-primary`): accent fill, accent-ink text, 2px accent-edge bottom edge · 6px radius · 40px (44px on a phone or coarse pointer). One per page.
- Secondary (`.btn-secondary`): paper fill, 1px rule-2 edge · same radius and height. Also `.btn-ghost`, `.btn-danger` (the confirming step only), `.btn-icon`, `.btn-sm` (32px). Every button has a 44px hit target.
- Fields (`.input`): 1px muted edge, inset 2px focus ring. Tags: `Badge` (icon plus word, no fill), `TierTag` (rank by weight, never the accent), `.chip`.
- Surfaces: whitespace, then a hairline, then a well (`paper-2`), then a panel (`.card`, 1px rule, no shadow). Lists are tables or ledgers, never card stacks.

## Motion
- Character: brisk and still. Colour steps at 120ms, the menu at 220ms, transform and opacity only, spinners the only loops. Under reduced motion everything ends at once and a spinner is a still ring.

## Exports
`src/tokens.css` in this project, mapped into Tailwind 3 in `tailwind.config.js`: colours, faces, font sizes, radii, shadows and screens are **replaced**, not extended, so no stock palette class compiles (`bg-paper`, `text-ink-2`, `border-rule`, `text-ui`, `rounded-card`, `shadow-key`, `desk:` at 960px). Opacity suffixes do not work on `var()` colours; use `--color-scrim`. Shared recipes live in `src/index.css` under `@layer components` and are safelisted so they always ship. Each screen has its own plain stylesheet in `src/pages/<Page>.css`, every selector under the page's root class.
