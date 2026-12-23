export interface NavItem {
  to: string;
  label: string;
  /** SVG path data for a 24x24 outline icon. */
  icon: string;
  /** Rail group: 1 the daily loop, 2 where jobs come from, 3 the owner, "foot" pinned to the bottom. */
  group?: 1 | 2 | 3 | "foot";
  /** The phase that builds this page, shown muted in the rail until it exists. */
  phase?: number;
}

export const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Today", group: 1, icon: "M12 3v2m0 14v2M3 12h2m14 0h2M7 7l1.5 1.5M15.5 15.5 17 17M17 7l-1.5 1.5M8.5 15.5 7 17M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z" },
  { to: "/jobs", label: "Jobs", group: 1, icon: "M4 8h16v11H4zM9 8V5h6v3M4 13h16" },
  { to: "/tracker", label: "Tracker", group: 1, phase: 4, icon: "M5 5h14v14H5zM9 5v14M5 10h14" },
  { to: "/companies", label: "Companies", group: 2, icon: "M4 20V6l8-2v16M12 20h8V10h-8M7 9h2M7 13h2M15 13h2M3 20h18" },
  { to: "/runs", label: "Runs", group: 2, icon: "M7 5l12 7-12 7z" },
  { to: "/resume", label: "Resume", group: 3, icon: "M7 3h8l4 4v14H7zM14 3v5h5M10 13h6M10 17h6" },
  { to: "/analytics", label: "Analytics", group: 3, phase: 5, icon: "M5 20V10M12 20V4M19 20v-7" },
  { to: "/coach", label: "Coach", group: 3, phase: 6, icon: "M4 5h16v11H9l-5 4z" },
  { to: "/settings", label: "Settings", group: "foot", icon: "M4 7h10M18 7h2M4 17h2M10 17h10M16 4v6M8 14v6" },
];
