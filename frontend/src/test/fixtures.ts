import type {
  AtsKindOut,
  CompanyOut,
  ConfirmFeedOut,
  DecisionOut,
  FeedProbeOut,
  FactsBank,
  JobDetailOut,
  JobOut,
  JobPage,
  MetaOut,
  QueueItemOut,
  ResumeOut,
  RunCounts,
  RunDetailOut,
  RunOut,
  StatusOut,
  TodayQueueOut,
} from "../api/types";

export function makeFacts(): FactsBank {
  return {
    version: 1,
    contact: {
      name: "Asha Mehta",
      email: "asha.mehta@example.com",
      phone: "+91 90000 00000",
      location: "Pune, India",
      links: [{ id: "link.1", kind: "link", text: "https://example.com/asha" }],
      languages: [{ id: "lang.1", kind: "language", text: "English" }],
    },
    education: [
      {
        id: "edu1",
        institution: "Example Institute of Technology",
        degree: "B.Tech",
        field: "Computer Science",
        start: "2020",
        end: "2024",
        cgpa: "8.5",
        location: "Pune",
      },
    ],
    experience: [
      {
        id: "exp1",
        company: "Acme Analytics",
        title: "Data Intern",
        start: "Jan 2024",
        end: "Jun 2024",
        bullets: [
          {
            id: "exp1.b1",
            kind: "bullet",
            text: "Cut report time by 40% using Python",
            numbers: ["40%"],
            terms: ["Python"],
          },
          {
            id: "exp1.b2",
            kind: "bullet",
            text: "Built dashboards for the sales team",
            numbers: [],
            terms: [],
          },
        ],
      },
    ],
    projects: [
      {
        id: "proj1",
        name: "Invoice Reader",
        subtitle: "PDF to Excel",
        date: "2023",
        tools: [{ id: "proj1.t1", kind: "skill", text: "OpenCV" }],
        bullets: [
          {
            id: "proj1.b1",
            kind: "bullet",
            text: "Reached 92% accuracy on 300 invoices",
            numbers: ["92%", "300"],
            terms: ["OpenCV"],
          },
        ],
      },
    ],
    skills: [
      {
        id: "skill.lang",
        name: "Languages",
        items: [
          { id: "skill.lang.1", kind: "skill", text: "Python" },
          { id: "skill.lang.2", kind: "skill", text: "SQL" },
        ],
      },
    ],
  };
}

export function makeResume(overrides: Partial<ResumeOut> = {}): ResumeOut {
  return {
    id: 1,
    source_filename: "master_resume.pdf",
    status: "parsed",
    is_master: true,
    confirmed_at: null,
    created_at: "2026-01-01T10:00:00Z",
    updated_at: "2026-01-01T10:00:00Z",
    facts: makeFacts(),
    parse_warnings: [],
    ...overrides,
  };
}

export function makeStatus(): StatusOut {
  return {
    providers: {
      groq: { configured: false, calls_today: 0, daily_call_limit: 500 },
      gemini: { configured: true, calls_today: 3, daily_call_limit: 100 },
    },
    resume: { exists: true, confirmed: false },
    version: "0.1.0",
  };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function makeJob(overrides: Partial<JobOut> = {}): JobOut {
  return {
    id: 7,
    title: "Data Scientist",
    company_name: "Acme Analytics",
    company_id: 3,
    role_family: "data_scientist",
    location_raw: "Pune, India",
    cities: ["Pune"],
    country: "IN",
    workplace: "hybrid",
    location_tier: 1,
    url: "https://jobs.example.com/acme/7",
    apply_url: "https://jobs.example.com/acme/7/apply",
    posted_at: "2026-12-01T04:00:00Z",
    first_seen_at: "2026-12-02T04:00:00Z",
    last_seen_at: "2026-12-15T04:00:00Z",
    status: "open",
    closed_at: null,
    source_kinds: ["greenhouse"],
    decision: null,
    tracker_status: null,
    decided_at: null,
    ...overrides,
  };
}

export function makeQueueItem(overrides: Partial<QueueItemOut> = {}): QueueItemOut {
  return {
    ...makeJob(),
    snippet: "We are looking for a data scientist to build forecasting models…",
    match: null,
    ...overrides,
  };
}

export function makeTodayQueue(
  items: QueueItemOut[],
  overrides: Partial<TodayQueueOut> = {},
): TodayQueueOut {
  return { items, left: items.length, saved: 0, open_jobs: items.length, ...overrides };
}

export function makeDecision(overrides: Partial<DecisionOut> = {}): DecisionOut {
  return {
    job_id: 7,
    decision: "keep",
    tracker_status: "saved",
    decided_at: "2026-12-20T04:00:00Z",
    left: 0,
    ...overrides,
  };
}

export function makeJobDetail(overrides: Partial<JobDetailOut> = {}): JobDetailOut {
  return {
    ...makeJob(),
    description_text: "Line one\n<b>not bold</b>\nLine three",
    sources: [
      {
        kind: "greenhouse",
        source_key: "acme",
        url: "https://jobs.example.com/acme/7",
        first_seen_at: "2026-12-02T04:00:00Z",
        last_seen_at: "2026-12-15T04:00:00Z",
        closed_at: null,
      },
    ],
    ...overrides,
  };
}

export function makeJobPage(items: JobOut[], total = items.length): JobPage {
  return { items, total, page: 1, page_size: 25 };
}

export function makeMeta(): MetaOut {
  return {
    families: [{ key: "data_scientist", label: "Data scientist" }],
    cities: ["Pune", "Bangalore"],
    source_kinds: ["greenhouse", "lever"],
    categories: [],
    ats_kinds: makeAtsKinds(),
  };
}

/** The six feed systems as GET /api/meta lists them (registry order). */
export function makeAtsKinds(): AtsKindOut[] {
  return [
    { key: "greenhouse", label: "Greenhouse", may_close: true },
    { key: "lever", label: "Lever", may_close: true },
    { key: "ashby", label: "Ashby", may_close: true },
    { key: "pinpoint", label: "Pinpoint", may_close: false },
    { key: "teamtailor", label: "Teamtailor", may_close: false },
    { key: "workable", label: "Workable", may_close: false },
  ];
}

export function makeProbe(overrides: Partial<FeedProbeOut> = {}): FeedProbeOut {
  return {
    system: "greenhouse",
    token: "kestrellabs",
    region: "global",
    status: "found",
    job_count: 12,
    more: false,
    board_name: "Kestrel Labs",
    sample_titles: ["Data Scientist", "ML Engineer", "Data Analyst"],
    board_url: "https://boards.example.com/kestrellabs",
    error_kind: null,
    note: null,
    ...overrides,
  };
}

export function makeConfirmFeed(overrides: Partial<ConfirmFeedOut> = {}): ConfirmFeedOut {
  return {
    ...makeCompany({ id: 5, name: "Kestrel Labs", slug: "kestrel-labs", ats: "greenhouse", ats_token: "kestrellabs", check_status: "unverified" }),
    old_open_jobs: 0,
    may_close: true,
    ...overrides,
  };
}

export function makeCompany(overrides: Partial<CompanyOut> = {}): CompanyOut {
  return {
    id: 3,
    name: "Acme Analytics",
    slug: "acme-analytics",
    careers_url: "https://careers.example.com/acme",
    ats: "greenhouse",
    ats_token: "acme",
    ats_region: "global",
    category: null,
    cities: ["Pune"],
    origin: "seed",
    watch: "active",
    check_status: "verified",
    last_checked_at: "2026-12-15T04:00:00Z",
    last_error_kind: null,
    detected_system: null,
    open_jobs: 4,
    ...overrides,
  };
}

export function makeCounts(overrides: Partial<RunCounts> = {}): RunCounts {
  return {
    companies: 2,
    companies_ok: 2,
    companies_failed: 0,
    fetched: 30,
    kept: 10,
    skipped_role: 15,
    skipped_location: 5,
    skipped_invalid: 0,
    skipped_expired: 0,
    new: 6,
    updated: 1,
    unchanged: 3,
    merged: 0,
    reopened: 0,
    closed: 2,
    ...overrides,
  };
}

export function makeRun(overrides: Partial<RunOut> = {}): RunOut {
  return {
    id: 11,
    trigger: "manual",
    dry_run: false,
    status: "ok",
    started_at: "2026-12-15T04:00:00Z",
    finished_at: "2026-12-15T04:01:05Z",
    duration_ms: 65000,
    only: null,
    totals: makeCounts(),
    llm_calls: 0,
    cost_inr: 0,
    ...overrides,
  };
}

export function makeRunDetail(overrides: Partial<RunDetailOut> = {}): RunDetailOut {
  return {
    ...makeRun(),
    by_source: { greenhouse: makeCounts({ fetched: 20, new: 4 }) },
    companies: [
      { slug: "acme-analytics", kind: "greenhouse", status: "ok", fetched: 20, kept: 6, new: 4, closed: 1, error_kind: null },
      { slug: "beta-labs", kind: null, status: "failed", fetched: 0, kept: 0, new: 0, closed: 0, error_kind: "http_404" },
    ],
    errors: [{ slug: "beta-labs", kind: "http_404" }],
    ...overrides,
  };
}

/** An error with a status, like ApiError (which the automock of the client replaces). */
export function apiError(message: string, status: number): Error {
  return Object.assign(new Error(message), { status });
}
