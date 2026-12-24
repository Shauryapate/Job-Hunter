import type { AtsKindOut, CompanyOut, FeedProbeOut, ProbeStatus, RunCompanyLine } from "../api/types";

// One place that turns an error kind (a short code from the backend) into the sentence the owner
// reads. Used by the Run page, the Companies rows and the feed check lines (design section 6).
// The six feed systems take their names from GET /api/meta `ats_kinds`, never from a list here.

/**
 * Names of every other system code the backend can give: the systems that sources/detect.py only
 * names, and the notes a seed row may carry in `ats` (config/companies.yaml, and the old spellings
 * config/seed_fixes.yaml replaces). backend/tests/api/test_frontend_reason_words.py checks the list.
 */
const SYSTEM_NAMES: Record<string, string> = {
  workday: "Workday",
  smartrecruiters: "SmartRecruiters",
  successfactors: "SAP SuccessFactors",
  taleo: "Oracle Taleo",
  icims: "iCIMS",
  keka: "Keka",
  darwinbox: "Darwinbox",
  zohorecruit: "Zoho Recruit",
  zoho: "Zoho Recruit",
  freshteam: "Freshteam",
  recruitee: "Recruitee",
  phenom: "Phenom",
  oraclecloud: "Oracle Cloud",
  oracle: "Oracle Cloud",
  eightfold: "Eightfold",
  turbohire: "TurboHire",
  own_site: "Own careers site",
};

/** A system with no name in a sentence: never the raw code. */
const OTHER_SYSTEM = "another hiring system";

/** Why a person must look at the company, in plain words. */
const NEEDS_CHECK: Record<string, string> = {
  not_read_system: "jobs are on {system}, which JobHunter does not read.",
  needs_browser: "the page shows its jobs only with JavaScript, which JobHunter does not run.",
  no_jobs_found: "no jobs were found on the careers page.",
  login_required: "the site refused our robot or needs a login.",
  robots_disallowed: "the site's robots.txt does not allow JobHunter to read it.",
  crawl_delay_too_long: "the site asks robots to wait too long between requests.",
  board_not_found: "the job board was not found. Check the board name.",
  bad_url: "the careers link is not a valid web address.",
  not_public_host: "the careers link points to a private address.",
  denied_domain: "this site does not allow robots, so JobHunter never reads it.",
  too_large: "the page or job board is too big to read.",
};

/** What went wrong, in plain words. */
const FAILED: Record<string, string> = {
  timeout: "the site did not answer in time.",
  network: "the site could not be reached.",
  http_5xx: "the site had a server error.",
  http_404: "the page was not found.",
  rate_limited: "the site asked JobHunter to slow down.",
  host_circuit_open: "the site failed too many times in this run.",
  robots_unreachable: "the site's robots.txt could not be read.",
  internal: "a JobHunter bug. See the log.",
  too_many_redirects: "the address kept pointing somewhere else, so JobHunter stopped following it.",
  http_4xx: "the site refused the request.",
  bad_content_type: "the site answered with the wrong kind of file.",
  bad_json: "the site's answer could not be read.",
  schema: "the job board answered, but not in the form JobHunter knows.",
};

const SKIPPED: Record<string, string> = {
  no_source: "no careers link or job board is set.",
  run_page_cap: "the run reached its page limit.",
  run_time_limit: "the run reached its time limit.",
};

/** An error of the whole run, with no company (backend: pipeline/codes.py RunErrorKind). */
const RUN_LEVEL: Record<string, string> = {
  abandoned: "this run ended without finishing. The computer may have slept, or the app was restarted.",
  stopped: "this run was stopped before it finished, because the app was closed.",
  worker_busy: "another run was still going, so this one did not start.",
  run_time_limit: SKIPPED.run_time_limit,
  run_page_cap: SKIPPED.run_page_cap,
  internal: FAILED.internal,
};

/** Any kind, whatever the status (a code in two lists has the same words in both). */
const ANY: Record<string, string> = { ...NEEDS_CHECK, ...FAILED, ...SKIPPED, ...RUN_LEVEL };

const NEEDS_BROWSER_NAMED = "jobs are on {system}, whose job list needs JavaScript, which JobHunter does not run.";

/** An empty read of an official feed: not an error, but a person should look. */
export const FEED_EMPTY_LABEL = "Lists no jobs";
const FEED_EMPTY = "the job board lists no jobs right now; needs a check.";

const PREFIX: Record<RunCompanyLine["status"], string> = {
  ok: "OK",
  needs_check: "Needs manual check",
  failed: "Failed",
  skipped: "Skipped",
};

const WORDS: Record<RunCompanyLine["status"], Record<string, string>> = {
  ok: {},
  needs_check: NEEDS_CHECK,
  failed: FAILED,
  skipped: SKIPPED,
};

/** table[key], only for the table's own keys (never "constructor" and the like). */
function own(table: Record<string, string>, key: string): string | undefined {
  return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : undefined;
}

/** The display name of a hiring system code: the meta label, then the names above, else null. */
export function systemName(code: string, kinds: readonly AtsKindOut[]): string | null {
  return kinds.find((k) => k.key === code)?.label ?? own(SYSTEM_NAMES, code) ?? null;
}

/** The name of a system for a sentence: its display name, else "another hiring system". */
export function systemWords(code: string, kinds: readonly AtsKindOut[]): string {
  return systemName(code, kinds) ?? OTHER_SYSTEM;
}

/** True when the code is one of the official feed systems in meta. */
export function isFeedKind(code: string | null | undefined, kinds: readonly AtsKindOut[]): boolean {
  return !!code && kinds.some((k) => k.key === code);
}

interface Context {
  /** The hiring system found on the way (the run line's `detected`, a company's `detected_system`). */
  detected?: string | null;
  /** Where the read came from: a run line's source kind or a company's `ats`. */
  source?: string | null;
}

function isFeedEmpty(kind: string, ctx: Context, kinds: readonly AtsKindOut[]): boolean {
  return kind === "no_jobs_found" && isFeedKind(ctx.source, kinds);
}

/** The words for a kind from one list, with {system} filled in and the system named when found. */
function sentence(table: Record<string, string>, kind: string, ctx: Context, kinds: readonly AtsKindOut[]): string | null {
  if (isFeedEmpty(kind, ctx, kinds)) return FEED_EMPTY;
  const name = ctx.detected ? systemName(ctx.detected, kinds) : null;
  const words = kind === "needs_browser" && ctx.detected ? NEEDS_BROWSER_NAMED : own(table, kind);
  if (!words) return null;
  const system = ctx.detected ? (name ?? OTHER_SYSTEM) : "a hiring system";
  const text = words.replace("{system}", system);
  // "Hiring system found" only with a real name: an unnamed code adds nothing the owner can use.
  const named = name !== null && !words.includes("{system}");
  return named ? `${text} Hiring system found: ${name}.` : text;
}

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The result of one company in a run, for example
 * "Needs manual check: jobs are on Workday, which JobHunter does not read." */
export function resultText(line: RunCompanyLine, kinds: readonly AtsKindOut[]): string {
  const prefix = PREFIX[line.status];
  if (!line.error_kind) return prefix;
  const ctx = { detected: line.detected, source: line.kind };
  const words = sentence(WORDS[line.status], line.error_kind, ctx, kinds);
  if (!words) return `${prefix} (${line.error_kind})`;
  const head = isFeedEmpty(line.error_kind, ctx, kinds) ? FEED_EMPTY_LABEL : prefix;
  return `${head}: ${words}`;
}

/** A run error (a short code) as one sentence, for example "The site's robots.txt could not be read." */
export function errorWords(kind: string, kinds: readonly AtsKindOut[]): string {
  return capital(sentence(ANY, kind, {}, kinds) ?? `the reason code is ${kind}.`);
}

/** Why a company's last check needs a look or failed, as one sentence. Null when all was well. */
export function companyReason(company: CompanyOut, kinds: readonly AtsKindOut[]): string | null {
  const kind = company.last_error_kind;
  if (!kind) return null;
  const ctx = { detected: company.detected_system, source: company.ats };
  return capital(sentence(ANY, kind, ctx, kinds) ?? `the reason code is ${kind}.`);
}

const PROBE_LABEL: Record<ProbeStatus, string> = {
  found: "Found",
  empty: FEED_EMPTY_LABEL,
  not_found: "Not there",
  unsure: "Could not check",
};

const NOTE_WORDS: Record<string, string> = {
  "request limit": "this check reached its request limit. Press Look further to go on.",
  "time limit": "this check reached its time limit. Press Look further to go on.",
};

const MOVED = "moved to ";

/** Why a feed probe could not be checked: the note first, then the kind, then (a future kind only) the code. */
function unsureReason(probe: FeedProbeOut, kinds: readonly AtsKindOut[]): string {
  const note = probe.note;
  if (note?.startsWith(MOVED)) return `the feed moved to ${note.slice(MOVED.length)}.`;
  const limit = note ? own(NOTE_WORDS, note) : undefined;
  if (limit) return limit;
  if (!probe.error_kind) return "no reason was given.";
  return sentence(ANY, probe.error_kind, { source: probe.system }, kinds) ?? `the reason code is ${probe.error_kind}.`;
}

/** The status of one feed probe as a label and (for an unsure probe only) the reason. */
export function probeParts(probe: FeedProbeOut, kinds: readonly AtsKindOut[]): { label: string; reason: string | null } {
  const label = PROBE_LABEL[probe.status];
  return probe.status === "unsure" ? { label: `${label}:`, reason: unsureReason(probe, kinds) } : { label, reason: null };
}

/** The status of one feed probe in plain words, for example "Could not check: the site did not answer in time." */
export function probeText(probe: FeedProbeOut, kinds: readonly AtsKindOut[]): string {
  const { label, reason } = probeParts(probe, kinds);
  return reason === null ? label : `${label} ${reason}`;
}

/**
 * True when the board was not tried: the press stopped at its request or time limit before (or
 * while) asking it. Look further must not skip such a board; its next answer replaces the line.
 */
export function probeNotTried(probe: FeedProbeOut): boolean {
  return probe.status === "unsure" && probe.note !== null && own(NOTE_WORDS, probe.note) !== undefined;
}
