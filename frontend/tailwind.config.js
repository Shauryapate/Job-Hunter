/** @type {import('tailwindcss').Config} */
// Colours, faces, sizes, radii, shadows and screens are replaced (not extended) by the
// Hallmark Cobalt tokens in src/tokens.css, so no stock palette class can compile.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "media", // kept; dark comes from the token block, no dark: classes are written
  // The shared recipes in index.css (@layer components) always ship, even before a page names
  // them literally or when a page builds the name in a template string.
  safelist: [
    { pattern: /^btn(-(primary|secondary|danger|ghost|icon|sm))?$/ },
    { pattern: /^status(-(green|amber|red|blue|slate))?$/ },
    { pattern: /^(tier|tier-full|chip|chip-num|fact-id)$/ },
    { pattern: /^(input|input-sm|input-search|select-wrap|label|field|field-msg|is-error|segmented|toolbar)$/ },
    { pattern: /^(card|well|alert|confirm-row|empty|empty-text|empty-hint|empty-action|loading|skeleton|skel)$/ },
    { pattern: /^(link|link-external|link-icon|row-link|ledger|ledger-head|strip|is-current)$/ },
    { pattern: /^table(-(compact|hover|sticky|wrap))?$/ },
    { pattern: /^(phone-dock|has-phone-dock|undo-strip|undo-text|icon|icon-spin|spin-arc)$/ },
    { pattern: /^page-(header|header-rule|back|head-row|head-main|title-line|title|tags|meta|actions|disclosure)$/ },
    "has-disclosure",
  ],
  theme: {
    screens: { sm: "640px", md: "768px", desk: "960px", lg: "1024px", xl: "1280px", "2xl": "1536px" },
    colors: {
      transparent: "transparent",
      current: "currentColor",
      inherit: "inherit",
      paper: { DEFAULT: "var(--color-paper)", 2: "var(--color-paper-2)", 3: "var(--color-paper-3)" },
      ink: { DEFAULT: "var(--color-ink)", 2: "var(--color-ink-2)" },
      muted: "var(--color-muted)",
      rule: { DEFAULT: "var(--color-rule)", 2: "var(--color-rule-2)" },
      accent: {
        DEFAULT: "var(--color-accent)",
        deep: "var(--color-accent-deep)",
        edge: "var(--color-accent-edge)",
        wash: "var(--color-accent-wash)",
        ink: "var(--color-accent-ink)",
      },
      focus: "var(--color-focus)",
      success: "var(--color-success)",
      warn: "var(--color-warn)",
      error: "var(--color-error)",
      scrim: "var(--color-scrim)",
    },
    fontFamily: { sans: ["var(--font-body)"], display: ["var(--font-display)"], mono: ["var(--font-outlier)"] },
    fontSize: {
      xs: ["var(--text-xs)", "1.35"],
      sm: ["var(--text-sm)", "1.45"],
      base: ["var(--text-md)", "1.55"],
      lg: ["var(--text-lg)", "1.25"],
      xl: ["var(--text-xl)", "1.2"],
      "2xl": ["var(--text-2xl)", "1.15"],
      ui: ["var(--text-ui)", "1.45"],
      label: ["var(--text-label)", "1.35"],
      title: ["var(--text-title)", "1.15"],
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
