import type { AtsKindOut, CheckStatus, JobStatus, RunOut, RunStatus, TrackerStatus, Watch, Workplace } from "../api/types";

// The words for every short code a page shows as a label (a badge, a chip, a cell or a filter).
// Reasons for errors are sentences: see reasons.ts. A page never prints a code itself.
// backend/tests/api/test_frontend_reason_words.py checks that each table has exactly the backend's
// codes, and src/pages/rawCodes.test.tsx checks that no page shows one.

export type SourceKind = "greenhouse" | "lever" | "ashby" | "pinpoint" | "teamtailor" | "workable" | "careers_page" | "manual";

/** Used where a page has no meta (or could not read it); with meta, its label wins. */
export const SOURCE_LABEL: Record<SourceKind, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  pinpoint: "Pinpoint",
  teamtailor: "Teamtailor",
  workable: "Workable",
  careers_page: "Careers page",
  manual: "Pasted by you",
};

export const RUN_STATUS_LABEL: Record<RunStatus, string> = {
  running: "Running",
  ok: "OK",
  partial: "Partly done",
  failed: "Failed",
  abandoned: "Not finished",
};

export const TRIGGER_LABEL: Record<RunOut["trigger"], string> = {
  schedule: "Daily schedule",
  manual: "Started by you",
  cli: "Command line",
};

export const CHECK_LABEL: Record<CheckStatus, string> = {
  unverified: "Not checked yet",
  verified: "Verified",
  needs_manual_check: "Needs a manual check",
  failed: "Failed",
};

export const WATCH_LABEL: Record<Watch, string> = {
  active: "Active",
  paused: "Paused",
  removed: "Removed",
};

export const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  open: "Open",
  closed: "Closed",
};

export const WORKPLACE_LABEL: Record<Workplace, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On site",
  unknown: "Not stated",
};

/** Lower case: they end the sentence "In your tracker: …". */
export const TRACKER_LABEL: Record<TrackerStatus, string> = {
  saved: "saved",
  tailored: "resume tailored",
  drafted: "email drafted",
  applied: "applied",
  follow_up_due: "follow-up due",
  replied: "replied",
  interview: "interview",
  offer: "offer",
  rejected: "rejected",
  closed: "closed",
};

/** Shown for a code a newer backend may give before this page knows it. Never the code. */
export const UNKNOWN_LABEL = "Not known";
export const UNKNOWN_SOURCE = "Another source";

/** The label of a code, or "Not known" (also for a name every object has, like "constructor"). */
export function labelOf<K extends string>(table: Record<K, string>, code: K): string {
  return Object.prototype.hasOwnProperty.call(table, code) ? table[code] : UNKNOWN_LABEL;
}

/** The name of a job source: the meta label of a hiring system, then the table above. */
export function sourceLabel(kind: string, kinds: readonly AtsKindOut[] = []): string {
  const label = kinds.find((k) => k.key === kind)?.label ?? labelOf<string>(SOURCE_LABEL, kind);
  return label === UNKNOWN_LABEL ? UNKNOWN_SOURCE : label;
}

/** The names of the sources of one job, for example "Greenhouse, Careers page". */
export function sourceLabels(sources: readonly string[], kinds: readonly AtsKindOut[] = []): string {
  return sources.map((s) => sourceLabel(s, kinds)).join(", ");
}

/** The entries of a table as options of a filter. */
export function labelOptions<K extends string>(table: Record<K, string>): { value: K; label: string }[] {
  return (Object.keys(table) as K[]).map((value) => ({ value, label: table[value] }));
}
