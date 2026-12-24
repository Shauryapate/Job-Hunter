// Mirrors docs/ARCHITECTURE.md section 7.1 exactly.

export interface Fact {
  id: string;
  kind: string;
  text: string;
}

export interface Bullet extends Fact {
  numbers: string[];
  terms: string[];
}

export interface Contact {
  name: string;
  email: string;
  phone: string;
  location: string;
  links: Fact[];
  languages: Fact[];
}

export interface Education {
  id: string;
  institution: string;
  degree: string;
  field: string;
  start: string;
  end: string;
  cgpa: string;
  location: string;
}

export interface Experience {
  id: string;
  company: string;
  title: string;
  start: string;
  end: string;
  bullets: Bullet[];
}

export interface Project {
  id: string;
  name: string;
  subtitle: string;
  date: string;
  tools: Fact[];
  bullets: Bullet[];
}

export interface SkillGroup {
  id: string;
  name: string;
  items: Fact[];
}

export interface FactsBank {
  version: number;
  contact: Contact;
  education: Education[];
  experience: Experience[];
  projects: Project[];
  skills: SkillGroup[];
}

export type ResumeStatus = "parsed" | "confirmed";

export interface ResumeOut {
  id: number;
  source_filename: string;
  status: ResumeStatus;
  is_master: boolean;
  confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  facts: FactsBank;
  parse_warnings: string[];
}

export interface HealthOut {
  status: string;
  db: string;
  version: string;
}

export interface ProviderStatus {
  configured: boolean;
  calls_today: number;
  daily_call_limit: number;
}

export interface StatusOut {
  providers: { groq: ProviderStatus; gemini: ProviderStatus };
  resume: { exists: boolean; confirmed: boolean };
  version: string;
}

// Phase 1 shapes: docs/ARCHITECTURE.md section 12.5.

export type JobStatus = "open" | "closed";
export type Workplace = "remote" | "hybrid" | "onsite" | "unknown";
export type Country = "IN" | "other" | "unknown";

export interface SourceOut {
  kind: string;
  source_key: string;
  url: string;
  first_seen_at: string;
  last_seen_at: string;
  closed_at: string | null;
}

export type Decision = "keep" | "skip";
export type DecisionFilter = Decision | "none";
export type TrackerStatus =
  | "saved"
  | "tailored"
  | "drafted"
  | "applied"
  | "follow_up_due"
  | "replied"
  | "interview"
  | "offer"
  | "rejected"
  | "closed";

export interface JobOut {
  id: number;
  title: string;
  company_name: string;
  company_id: number | null;
  role_family: string | null;
  location_raw: string;
  cities: string[];
  country: Country;
  workplace: Workplace;
  location_tier: 1 | 2 | 3 | null;
  url: string;
  apply_url: string | null;
  posted_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  status: JobStatus;
  closed_at: string | null;
  source_kinds: string[];
  decision: Decision | null;
  tracker_status: TrackerStatus | null;
  decided_at: string | null;
}

export interface JobDetailOut extends JobOut {
  description_text: string;
  sources: SourceOut[];
}

export interface JobPage {
  items: JobOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface ManualJobLink {
  url: string;
}

export interface ManualJobText {
  title: string;
  company: string;
  text: string;
  location?: string;
  url?: string;
}

export type ManualJobIn = ManualJobLink | ManualJobText;

export interface ManualJobOut extends JobDetailOut {
  merged: boolean;
}

export interface JobQuery {
  q?: string;
  status?: JobStatus | "all";
  source?: string;
  city?: string;
  workplace?: Workplace;
  family?: string;
  company_id?: number;
  decision?: DecisionFilter;
  page?: number;
  page_size?: number;
}

export interface MatchOut {
  score: number;
  reasons: string[];
}

export interface QueueItemOut extends JobOut {
  snippet: string;
  match?: MatchOut | null;
}

export interface TodayQueueOut {
  items: QueueItemOut[];
  left: number;
  saved: number;
  open_jobs: number;
}

export interface DecisionOut {
  job_id: number;
  decision: Decision | null;
  tracker_status: TrackerStatus | null;
  decided_at: string | null;
  left: number;
}

export interface TrackerQuery {
  tracker_status?: TrackerStatus;
  page?: number;
  page_size?: number;
}

export type Watch = "active" | "paused" | "removed";
export type CheckStatus = "unverified" | "verified" | "needs_manual_check" | "failed";

export interface CompanyOut {
  id: number;
  name: string;
  slug: string;
  careers_url: string | null;
  ats: string | null;
  ats_token: string | null;
  ats_region: string;
  category: string | null;
  cities: string[];
  origin: "seed" | "owner";
  watch: Watch;
  check_status: CheckStatus;
  last_checked_at: string | null;
  last_error_kind: string | null;
  detected_system: string | null;
  open_jobs: number;
}

export interface CompanyIn {
  name: string;
  careers_url?: string;
  ats?: string;
  ats_token?: string;
  ats_region?: string;
  category?: string;
  cities?: string[];
}

export type CompanyPatch = Partial<CompanyIn> & { watch?: Watch };

export interface CompanyQuery {
  watch?: Watch;
  check_status?: CheckStatus;
  q?: string;
}

export interface RunCounts {
  companies: number;
  companies_ok: number;
  /** A person must look at these (jobs on Workday, page needs JavaScript, ...). Optional: the
   * API always sends it, older test data may not have it. */
  companies_needs_check?: number;
  companies_failed: number;
  fetched: number;
  kept: number;
  skipped_role: number;
  skipped_location: number;
  skipped_invalid: number;
  skipped_expired: number;
  new: number;
  updated: number;
  unchanged: number;
  merged: number;
  reopened: number;
  closed: number;
}

export type RunStatus = "running" | "ok" | "partial" | "failed" | "abandoned";

export interface RunOut {
  id: number;
  trigger: "schedule" | "manual" | "cli";
  dry_run: boolean;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  only: string[] | null;
  totals: RunCounts;
  llm_calls: number;
  cost_inr: number;
}

export interface RunCompanyLine {
  slug: string;
  kind: string | null;
  status: "ok" | "needs_check" | "failed" | "skipped";
  fetched: number;
  kept: number;
  new: number;
  closed: number;
  error_kind: string | null;
  /** The hiring system found on the way (workday, greenhouse, ...). */
  detected?: string | null;
  /** Where it was found, for the owner to open. */
  link?: string | null;
}

export interface RunError {
  slug: string | null;
  kind: string;
}

export interface RunDetailOut extends RunOut {
  by_source: Record<string, RunCounts>;
  companies: RunCompanyLine[];
  errors: RunError[];
}

export interface RunStartIn {
  dry_run?: boolean;
  only?: string[];
}

/** A hiring system with an official job feed. `may_close`: may its reads close jobs at all. */
export interface AtsKindOut {
  key: string;
  label: string;
  may_close: boolean;
}

export interface MetaOut {
  families: { key: string; label: string }[];
  cities: string[];
  source_kinds: string[];
  categories: string[];
  ats_kinds: AtsKindOut[];
}

// Feed check: POST /api/companies/{id}/find-feed and /confirm-feed.

export interface FeedPair {
  system: string;
  token: string;
}

export interface FindFeedIn {
  skip?: FeedPair[];
}

export type ProbeStatus = "found" | "empty" | "not_found" | "unsure";

export interface FeedProbeOut {
  system: string;
  token: string;
  region: "global" | "eu";
  status: ProbeStatus;
  job_count: number | null;
  /** true: job_count is only a lower bound ("50+"). */
  more: boolean;
  board_name: string | null;
  sample_titles: string[];
  board_url: string | null;
  error_kind: string | null;
  /** "moved to {host}", "request limit" or "time limit". */
  note: string | null;
}

export interface FindFeedOut {
  probes: FeedProbeOut[];
}

export interface ConfirmFeedIn {
  system: string;
  token: string;
  region?: "global";
}

export interface ConfirmFeedOut extends CompanyOut {
  /** Open jobs of this company from other sources that a run may close later. */
  old_open_jobs: number;
  may_close: boolean;
}
