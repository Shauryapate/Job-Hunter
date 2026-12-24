/**
 * The rendered-text scan: no page ever shows the owner a raw code.
 *
 * What it protects (owner's rule): the API answers short codes ("careers_page", "abandoned"), and
 * a page must turn each one into words. This failed twice, each time in a place no single test
 * looked at. So this file opens every page of the app with made-up answers that hold every code of
 * src/test/codes.ts (backend/tests/api/test_frontend_reason_words.py keeps those lists equal to the
 * backend), and reads all the text on the page. It fails on:
 *   - a word with an underscore;
 *   - a code standing alone: a whole text, or a part between commas, brackets or colons;
 *   - the last-resort words ("The reason code is …", "Not known", "Another source", "another
 *     hiring system"): they are for a future code only, never for one the backend has today.
 * It reads text, form values, options, aria-labels, titles and placeholders.
 *
 * What it does not see: text made by CSS, a code used inside a longer sentence ("the run was
 * abandoned" is plain English), an answer whose code is in neither list, and the server's own
 * error messages, which the backend tests check.
 */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import * as client from "../api/client";
import type { CompanyOut, FeedProbeOut, RunCompanyLine, RunError } from "../api/types";
import { SOURCE_LABEL } from "../components/labels";
import {
  CATEGORIES,
  CHECK_STATUSES,
  COUNTRIES,
  EVERY_CODE,
  EVERY_KIND,
  FAILED_KINDS,
  JOB_STATUSES,
  NEEDS_CHECK_KINDS,
  ORIGINS,
  PROBE_NOTES,
  RESUME_STATUSES,
  RUN_LEVEL_KINDS,
  RUN_STATUSES,
  SKIPPED_KINDS,
  SOURCE_KINDS,
  SYSTEM_CODES,
  TRACKER_STATUSES,
  TRIGGERS,
  WATCHES,
  WORKPLACES,
} from "../test/codes";
import {
  apiError,
  makeCompany,
  makeConfirmFeed,
  makeCounts,
  makeJob,
  makeJobDetail,
  makeJobPage,
  makeMeta,
  makeProbe,
  makeQueueItem,
  makeResume,
  makeRun,
  makeRunDetail,
  makeStatus,
  makeTodayQueue,
} from "../test/fixtures";

vi.mock("../api/client");
const api = vi.mocked(client);

// ---------------------------------------------------------------- the scan

const ATTRIBUTES = ["aria-label", "title", "placeholder", "alt"];
const SNAKE = /[A-Za-z0-9]+_[A-Za-z0-9_]+/;
const LAST_RESORT = /reason code|not known|another source|another hiring system/i;
/** The Settings page points at this file by its name. */
const OUR_FILE = "docs/OWNER_TODO.md";
/** A sentence of ours that ends in one word, which can be the same word as the code ("applied"). */
const OWN_START = /^In your tracker: /;

function textsOf(root: Element): string[] {
  const out: string[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) out.push(walker.currentNode.textContent ?? "");
  for (const el of root.querySelectorAll("*")) {
    for (const name of ATTRIBUTES) out.push(el.getAttribute(name) ?? "");
    if ((el instanceof HTMLInputElement && el.type !== "checkbox") || el instanceof HTMLTextAreaElement) out.push(el.value);
  }
  return out.map((t) => t.trim()).filter(Boolean);
}

function isRaw(text: string): boolean {
  if (SNAKE.test(text.replace(OUR_FILE, "")) || LAST_RESORT.test(text)) return true;
  if (OWN_START.test(text)) return false;
  const parts = text.split(/[,():]/);
  return parts.some((p) => EVERY_CODE.has(p.trim().replace(/\.$/, "")));
}

/** Two blocks of fixed words, cut into pieces by the page's markup: the words under the big numbers
 * of a run ("3 failed"; only the numbers come from the API) and Today's keys ("K keep S skip"). */
const FIXED_WORDS = ".run-totals .run-stat-label, .today-hint-keys";

/** Every text on the page that is, or holds, a raw code. */
function rawCodes(root: Element = document.body): string[] {
  const copy = root.cloneNode(true) as Element;
  // A clone keeps what was typed only in the property, so the values are copied by hand.
  const typed = root.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea");
  copy.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea").forEach((el, i) => {
    if (el.type !== "file") el.value = typed[i].value;
  });
  copy.querySelectorAll(FIXED_WORDS).forEach((el) => el.remove());
  return textsOf(copy).filter(isRaw);
}

describe("the scan itself", () => {
  const scan = (html: string) => {
    const box = document.createElement("div");
    box.innerHTML = html;
    return rawCodes(box);
  };

  it.each([
    "<td>careers_page</td>",
    "<td>greenhouse</td>",
    "<span>partial</span>",
    "<p>greenhouse, lever</p>",
    "<p>Skipped (stopped)</p>",
    "<li>run: abandoned</li>",
    "<li>run: The reason code is abandoned.</li>",
    "<option>remote</option>",
    '<button aria-label="Use needs_check">Use</button>',
    '<input value="own_site">',
    "<span>Not known</span>",
  ])("finds %s", (html) => {
    expect(scan(html)).toHaveLength(1);
  });

  it.each(["<td>Careers page</td>", "<p>This run was stopped before it finished.</p>", "<p>In your tracker: applied.</p>", "<p>2 closed, 1 failed</p>"])(
    "passes %s",
    (html) => {
      expect(scan(html)).toEqual([]);
    },
  );
});

// ---------------------------------------------------------------- the pages

function open(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.getMeta.mockResolvedValue({ ...makeMeta(), source_kinds: [...SOURCE_KINDS], categories: [...CATEGORIES] });
});

const everySource = SOURCE_KINDS.map((kind) => ({
  kind,
  source_key: `key-${kind}`,
  url: "https://jobs.example.com/acme/7",
  first_seen_at: "2026-12-02T04:00:00Z",
  last_seen_at: "2026-12-15T04:00:00Z",
  closed_at: null,
}));
const allSources = Object.values(SOURCE_LABEL).join(", ");

describe("job pages show no raw code", () => {
  it.each(WORKPLACES)("Today, a %s job", async (workplace) => {
    const card = makeQueueItem({ id: 1, title: "ML Engineer", workplace, source_kinds: [...SOURCE_KINDS] });
    const next = ([1, 2, 3, null] as const).map((location_tier, i) => makeQueueItem({ id: 2 + i, title: `Data Analyst ${i}`, location_tier }));
    api.getTodayQueue.mockResolvedValue(makeTodayQueue([card, ...next]));
    open("/");
    expect(await screen.findByText(allSources)).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it("Saved", async () => {
    const jobs = TRACKER_STATUSES.map((tracker_status, i) =>
      makeJob({ id: i + 1, title: `Data Scientist ${i}`, status: JOB_STATUSES[i % 2], source_kinds: [...SOURCE_KINDS], decision: "keep", tracker_status, decided_at: "2026-12-20T04:00:00Z" }),
    );
    api.listTracker.mockResolvedValue(makeJobPage(jobs));
    open("/saved");
    expect((await screen.findAllByText("Closed")).length).toBeGreaterThan(0);
    expect(rawCodes()).toEqual([]);
  });

  it("Jobs, with its filters", async () => {
    const jobs = JOB_STATUSES.flatMap((status, s) =>
      WORKPLACES.map((workplace, w) =>
        makeJob({
          id: s * 10 + w + 1,
          status,
          workplace,
          country: COUNTRIES[w % COUNTRIES.length],
          source_kinds: [...SOURCE_KINDS],
          decision: ([null, "keep", "skip"] as const)[w % 3],
        }),
      ),
    );
    api.listJobs.mockResolvedValue(makeJobPage(jobs));
    open("/jobs");
    expect(await screen.findAllByText(allSources)).toHaveLength(jobs.length);
    expect(await screen.findByRole("option", { name: "Careers page" })).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it.each(TRACKER_STATUSES)("Job detail, %s in the tracker", async (tracker_status) => {
    api.getJob.mockResolvedValue(makeJobDetail({ sources: everySource, decision: "keep", tracker_status, decided_at: "2026-12-20T04:00:00Z" }));
    open("/jobs/7");
    expect(await screen.findByText("Careers page")).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it.each(WORKPLACES)("Job detail, a closed %s job that was skipped", async (workplace) => {
    api.getJob.mockResolvedValue(makeJobDetail({ status: "closed", closed_at: "2026-12-16T04:00:00Z", workplace, sources: everySource, decision: "skip", decided_at: "2026-12-20T04:00:00Z" }));
    open("/jobs/7");
    expect(await screen.findByText("Pasted by you")).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });
});

function runLine(slug: string, over: Partial<RunCompanyLine>): RunCompanyLine {
  return { slug, kind: "careers_page", status: "ok", fetched: 1, kept: 1, new: 1, closed: 0, error_kind: null, ...over };
}

const LINES: RunCompanyLine[] = [
  ...SOURCE_KINDS.map((kind, i) => runLine(`source-${i}`, { kind })),
  ...NEEDS_CHECK_KINDS.map((error_kind, i) => runLine(`check-${i}`, { status: "needs_check", error_kind })),
  ...SYSTEM_CODES.map((detected, i) => runLine(`system-${i}`, { status: "needs_check", error_kind: "not_read_system", detected })),
  ...FAILED_KINDS.map((error_kind, i) => runLine(`failed-${i}`, { status: "failed", error_kind })),
  ...SKIPPED_KINDS.map((error_kind, i) => runLine(`skipped-${i}`, { kind: null, status: "skipped", error_kind })),
];
const ERRORS: RunError[] = [
  ...FAILED_KINDS.map((kind, i) => ({ slug: `failed-${i}`, kind })),
  ...RUN_LEVEL_KINDS.map((kind) => ({ slug: null, kind })),
];
const BY_SOURCE = Object.fromEntries(SOURCE_KINDS.map((kind) => [kind, makeCounts()]));

describe("run pages show no raw code", () => {
  it("Runs", async () => {
    const runs = RUN_STATUSES.flatMap((status, s) => TRIGGERS.map((trigger, t) => makeRun({ id: s * 10 + t + 1, status, trigger, dry_run: t === 0 })));
    api.listRuns.mockResolvedValue(runs);
    open("/runs");
    expect(await screen.findAllByText("Partly done")).toHaveLength(TRIGGERS.length);
    expect(rawCodes()).toEqual([]);
  });

  it.each(RUN_STATUSES.map((status, i) => [status, TRIGGERS[i % TRIGGERS.length]] as const))("Run detail, %s, trigger %s", async (status, trigger) => {
    api.getRun.mockResolvedValue(makeRunDetail({ status, trigger, dry_run: true, by_source: BY_SOURCE, companies: LINES, errors: ERRORS }));
    open("/runs/11");
    expect(await screen.findByRole("cell", { name: "Pasted by you" })).toBeInTheDocument();
    expect(screen.getByText("Careers page", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getAllByText(/^run: /)).toHaveLength(RUN_LEVEL_KINDS.length);
    expect(rawCodes()).toEqual([]);
  });

  it("Run detail, when the names from meta cannot be read", async () => {
    api.getMeta.mockRejectedValue(new Error("Cannot reach the backend."));
    api.getRun.mockResolvedValue(makeRunDetail({ by_source: BY_SOURCE, companies: LINES, errors: ERRORS }));
    open("/runs/11");
    expect(await screen.findByRole("cell", { name: "Greenhouse" })).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it("only a kind the app has never heard of shows the last-resort words", async () => {
    api.getRun.mockResolvedValue(makeRunDetail({ by_source: { newfeed: makeCounts() }, companies: [], errors: [{ slug: null, kind: "brand_new" }] }));
    open("/runs/11");
    await screen.findByText("Another source");
    expect(rawCodes()).toEqual(["Another source", "run: The reason code is brand_new."]);
  });
});

const probe = (token: string, over: Partial<FeedProbeOut>) => makeProbe({ token, job_count: null, board_name: null, sample_titles: [], board_url: null, ...over });
const PROBES: FeedProbeOut[] = [
  probe("kestrel-empty", { status: "empty", job_count: 0 }),
  probe("kestrel-none", { status: "not_found", error_kind: "board_not_found" }),
  ...EVERY_KIND.map((error_kind, i) => probe(`kestrel-${i}`, { system: "lever", status: "unsure", error_kind })),
  ...PROBE_NOTES.map((note, i) => probe(`kestrel-note-${i}`, { system: "ashby", status: "unsure", note })),
  probe("kestrel-moved", { system: "workable", status: "unsure", error_kind: "board_not_found", note: "moved to careers.example.com" }),
  makeProbe({ system: "teamtailor" }),
];
const kestrel = makeCompany({ id: 900, name: "Kestrel Labs", slug: "kestrel-labs", ats: null, ats_token: null, open_jobs: 3 });

function companyRows(): CompanyOut[] {
  const row = (over: Partial<CompanyOut>) => over;
  return [
    ...CHECK_STATUSES.flatMap((check_status) => WATCHES.map((watch) => row({ check_status, watch }))),
    ...EVERY_KIND.map((last_error_kind) => row({ check_status: "failed", last_error_kind })),
    ...SYSTEM_CODES.map((code) => row({ ats: code, ats_token: null, check_status: "needs_manual_check", last_error_kind: "not_read_system", detected_system: code })),
    ...SOURCE_KINDS.slice(0, 6).map((ats) => row({ ats, detected_system: ats })),
    ...CATEGORIES.map((category, i) => row({ category, origin: ORIGINS[i % 2] })),
  ].map((over, i) => makeCompany({ id: i + 1, name: `Company ${i + 1}`, slug: `company-${i + 1}`, ...over }));
}

describe("the Companies page shows no raw code", () => {
  it("rows and filters", async () => {
    const rows = companyRows();
    api.listCompanies.mockResolvedValue(rows);
    open("/companies");
    expect(await screen.findByText(`Company ${rows.length}`)).toBeInTheDocument();
    expect(await screen.findByText("Own careers site")).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it.each(SYSTEM_CODES)("the edit form of a company on %s", async (ats) => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, ats }]);
    open("/companies");
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Hiring system")).toBeInTheDocument();
    await waitFor(() => expect(rawCodes()).toEqual([]));
  });

  it("the feed check in each state: looking, results, confirm, saved", async () => {
    let answer: (out: { probes: FeedProbeOut[] }) => void = () => {};
    api.listCompanies.mockResolvedValue([kestrel]);
    api.findFeed.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    api.confirmFeed.mockResolvedValue({ ...makeConfirmFeed({ old_open_jobs: 3 }), ...kestrel, ats: "teamtailor", ats_token: "kestrellabs", check_status: "unverified" });
    open("/companies");
    await userEvent.click(await screen.findByRole("button", { name: "Find feed for Kestrel Labs" }));
    expect(await screen.findByText(/^Looking on/)).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);

    await act(async () => answer({ probes: PROBES }));
    const list = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    expect(list.querySelectorAll(".co-probe")).toHaveLength(PROBES.length);
    expect(rawCodes()).toEqual([]);

    await userEvent.click(within(list).getByRole("button", { name: /^Use the Teamtailor board/ }));
    expect(rawCodes()).toEqual([]);

    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    expect(await screen.findByRole("status", { name: "Board saved for Kestrel Labs" })).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
  });

  it("a refused feed check and the remove step", async () => {
    api.listCompanies.mockResolvedValue([kestrel]);
    api.findFeed.mockRejectedValue(apiError("A run is already in progress.", 409));
    open("/companies");
    await userEvent.click(await screen.findByRole("button", { name: "Find feed for Kestrel Labs" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(rawCodes()).toEqual([]);
  });
});

describe("the other pages show no raw code", () => {
  // Made-up resume and settings only.
  it.each(RESUME_STATUSES)("Resume, %s, read and in edit mode", async (status) => {
    api.getResume.mockResolvedValue(makeResume({ status, source_filename: "asha-resume.pdf", confirmed_at: status === "confirmed" ? "2026-01-02T10:00:00Z" : null, parse_warnings: ["line 4: page number or footer skipped"] }));
    open("/resume");
    expect(await screen.findByText("Acme Analytics")).toBeInTheDocument();
    expect(rawCodes()).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: /^Edit/ }));
    expect(screen.getByLabelText("Contact name")).toHaveValue("Asha Mehta");
    expect(rawCodes()).toEqual([]);
  });

  it("Settings", async () => {
    api.getStatus.mockResolvedValue(makeStatus());
    open("/settings");
    expect((await screen.findAllByText(/calls used today/)).length).toBe(2);
    expect(rawCodes()).toEqual([]);
  });

  it.each(["/tracker", "/analytics", "/coach", "/no-such-page"])("%s", async (path) => {
    open(path);
    expect((await screen.findAllByRole("heading", { level: 1 })).length).toBeGreaterThan(0);
    expect(rawCodes()).toEqual([]);
  });
});
