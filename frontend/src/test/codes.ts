import type { CheckStatus, Country, Decision, JobStatus, ProbeStatus, ResumeStatus, RunCompanyLine, RunOut, RunStatus, TrackerStatus, Watch, Workplace } from "../api/types";
import type { SourceKind } from "../components/labels";

// Every code the API can answer, for tests only. backend/tests/api/test_frontend_reason_words.py
// checks each list against the backend (exactly the same codes), so a new backend code fails there
// first, and then has to pass the rendered-text scan (src/pages/rawCodes.test.tsx).
// The lists are written out here, not read from the label tables: a label removed from a table
// must show up in the scan.

export const SOURCE_KINDS = ["greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable", "careers_page", "manual"] as const satisfies readonly SourceKind[];
export const RUN_STATUSES = ["running", "ok", "partial", "failed", "abandoned"] as const satisfies readonly RunStatus[];
export const TRIGGERS = ["schedule", "manual", "cli"] as const satisfies readonly RunOut["trigger"][];
export const LINE_STATUSES = ["ok", "needs_check", "failed", "skipped"] as const satisfies readonly RunCompanyLine["status"][];
export const CHECK_STATUSES = ["unverified", "verified", "needs_manual_check", "failed"] as const satisfies readonly CheckStatus[];
export const WATCHES = ["active", "paused", "removed"] as const satisfies readonly Watch[];
export const JOB_STATUSES = ["open", "closed"] as const satisfies readonly JobStatus[];
export const WORKPLACES = ["remote", "hybrid", "onsite", "unknown"] as const satisfies readonly Workplace[];
export const COUNTRIES = ["IN", "other", "unknown"] as const satisfies readonly Country[];
export const DECISIONS = ["keep", "skip"] as const satisfies readonly Decision[];
export const TRACKER_STATUSES = ["saved", "tailored", "drafted", "applied", "follow_up_due", "replied", "interview", "offer", "rejected", "closed"] as const satisfies readonly TrackerStatus[];
export const PROBE_STATUSES = ["found", "empty", "not_found", "unsure"] as const satisfies readonly ProbeStatus[];
export const PROBE_NOTES = ["request limit", "time limit"] as const;
export const RESUME_STATUSES = ["parsed", "confirmed"] as const satisfies readonly ResumeStatus[];
export const REGIONS = ["global", "eu"] as const;
export const ORIGINS = ["seed", "owner"] as const;
export const CATEGORIES = ["product", "ai_startup", "analytics", "consulting", "gcc", "gift_city_fintech", "remote_first", "gujarat_tech"] as const;

/** Error kinds of a line that needs a check. */
export const NEEDS_CHECK_KINDS = [
  "bad_url",
  "not_public_host",
  "denied_domain",
  "robots_disallowed",
  "crawl_delay_too_long",
  "login_required",
  "board_not_found",
  "needs_browser",
  "no_jobs_found",
  "not_read_system",
  "too_large",
] as const;
/** Error kinds of a line that failed. */
export const FAILED_KINDS = [
  "robots_unreachable",
  "too_many_redirects",
  "timeout",
  "network",
  "rate_limited",
  "http_404",
  "http_4xx",
  "http_5xx",
  "host_circuit_open",
  "bad_content_type",
  "bad_json",
  "schema",
  "internal",
] as const;
/** Why a line was skipped. */
export const SKIPPED_KINDS = ["no_source", "run_time_limit", "run_page_cap"] as const;
/** Errors of a whole run (no company). */
export const RUN_LEVEL_KINDS = ["abandoned", "stopped", "worker_busy", "run_time_limit", "run_page_cap", "internal"] as const;
export const EVERY_KIND: readonly string[] = [...new Set<string>([...NEEDS_CHECK_KINDS, ...FAILED_KINDS, ...SKIPPED_KINDS, ...RUN_LEVEL_KINDS])];

/** Hiring systems the app only names (no feed), old seed spellings included. */
export const SYSTEM_CODES = [
  "workday",
  "smartrecruiters",
  "successfactors",
  "taleo",
  "icims",
  "keka",
  "darwinbox",
  "zohorecruit",
  "zoho",
  "freshteam",
  "recruitee",
  "phenom",
  "oraclecloud",
  "oracle",
  "eightfold",
  "turbohire",
  "own_site",
] as const;

/** Every raw value above, once. */
export const EVERY_CODE: ReadonlySet<string> = new Set<string>([
  ...SOURCE_KINDS,
  ...RUN_STATUSES,
  ...TRIGGERS,
  ...LINE_STATUSES,
  ...CHECK_STATUSES,
  ...WATCHES,
  ...JOB_STATUSES,
  ...WORKPLACES,
  ...COUNTRIES,
  ...DECISIONS,
  ...TRACKER_STATUSES,
  ...PROBE_STATUSES,
  ...PROBE_NOTES,
  ...RESUME_STATUSES,
  ...REGIONS,
  ...ORIGINS,
  ...CATEGORIES,
  ...EVERY_KIND,
  ...SYSTEM_CODES,
]);
