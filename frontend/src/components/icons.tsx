// Hand-drawn inline icons on one 24 x 24 grid, stroke 1.75. No icon package (README section 8).
// Every icon is aria-hidden with no <title>, so it never adds a name or a text match.

const RING = "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z";

const PATHS = {
  // nav
  today: "M12 3v2m0 14v2M3 12h2m14 0h2M7 7l1.5 1.5M15.5 15.5 17 17M17 7l-1.5 1.5M8.5 15.5 7 17M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  jobs: "M4 8h16v11H4zM9 8V5h6v3M4 13h16",
  tracker: "M5 5h14v14H5zM9 5v14M5 10h14",
  companies: "M4 20V6l8-2v16M12 20h8V10h-8M7 9h2M7 13h2M15 13h2M3 20h18",
  analytics: "M5 20V10M12 20V4M19 20v-7",
  coach: "M4 5h16v11H9l-5 4z",
  resume: "M7 3h8l4 4v14H7zM14 3v5h5M10 13h6M10 17h6",
  runs: "M7 5l12 7-12 7z",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 4v6M8 14v6",
  // controls
  menu: "M4 7h16M4 12h16M4 17h16",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  search: "M11 4a7 7 0 1 1 0 14 7 7 0 0 1 0-14zM20 20l-4-4",
  "chevron-down": "M6 9l6 6 6-6",
  "chevron-left": "M15 6l-6 6 6 6",
  external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  play: "M8 5l11 7-11 7z",
  clock: `${RING}M12 7v5l3 2`,
  undo: "M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
  bookmark: "M6 4h12v16l-6-4-6 4z",
  // state
  "check-circle": `${RING}M8 12.5l2.5 2.5L16 9.5`,
  "alert-triangle": "M12 3.5 21.5 20h-19zM12 10v4M12 17.25v.01",
  "cross-circle": `${RING}M9 9l6 6M15 9l-6 6`,
  "minus-circle": `${RING}M8 12h8`,
  "dashed-circle": RING,
  "slash-circle": `${RING}M5.6 5.6l12.8 12.8`,
  "info-circle": `${RING}M12 11v5M12 8v.01`,
  ring: RING,
  spinner: RING,
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6z",
  "eye-off": "M3 3l18 18M10.6 5.6c.5-.1.9-.1 1.4-.1 6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.6 3.4M6.5 6.9C3.9 8.6 2.5 12 2.5 12S6 18.5 12 18.5c1.6 0 3-.4 4.2-1M9.9 9.9a3 3 0 0 0 4.2 4.2",
  pause: "M9 6v12M15 6v12",
} as const;

export type IconName = keyof typeof PATHS;

interface IconProps {
  name?: IconName;
  /** Raw path data on the same 24 x 24 grid (the nav items pass theirs). */
  path?: string;
  size?: number;
  className?: string;
}

export function Icon({ name, path, size = 16, className }: IconProps) {
  const d = path ?? (name ? PATHS[name] : "");
  const spin = name === "spinner";
  const classes = ["icon", spin ? "icon-spin" : "", className ?? ""].filter(Boolean).join(" ");
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      className={classes}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path
        d={d}
        className={spin ? "spin-arc" : undefined}
        strokeDasharray={spin ? "40 17" : name === "dashed-circle" ? "3.5 3.5" : undefined}
      />
    </svg>
  );
}
