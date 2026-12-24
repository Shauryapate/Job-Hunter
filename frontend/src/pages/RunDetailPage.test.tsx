import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { RunCompanyLine } from "../api/types";
import { resultText } from "../components/reasons";
import { makeAtsKinds, makeCounts, makeMeta, makeRunDetail } from "../test/fixtures";
import RunDetailPage from "./RunDetailPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage(pollMs = 20, path = "/runs/11") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/runs/:id" element={<RunDetailPage pollMs={pollMs} />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.getMeta.mockResolvedValue(makeMeta());
});

describe("RunDetailPage", () => {
  it("shows loading first", () => {
    api.getRun.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading the run");
  });

  it("shows counts, sources, companies and errors", async () => {
    api.getRun.mockResolvedValue(makeRunDetail());
    renderPage();
    expect(await screen.findByRole("heading", { level: 1, name: "Run 11" })).toBeInTheDocument();
    expect(api.getRun).toHaveBeenCalledWith(11);
    expect(screen.getByText(/20 read, 4 new, 2 closed/)).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "acme-analytics" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Greenhouse" })).toBeInTheDocument();
    expect(screen.getByText("Greenhouse", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Failed: the page was not found." })).toBeInTheDocument();
    expect(screen.getByText("beta-labs: The page was not found.")).toBeInTheDocument();
    expect(screen.queryByText(/http_404/)).not.toBeInTheDocument();
    expect(screen.getByText(/Started 15 Dec 2026, 9:30 .*IST/i)).toBeInTheDocument();
  });

  it("shows each run error in words, never the raw code", async () => {
    api.getRun.mockResolvedValue(
      makeRunDetail({
        errors: [
          { slug: "kestrel-labs", kind: "robots_unreachable" },
          { slug: null, kind: "run_time_limit" },
        ],
      }),
    );
    renderPage();
    expect(await screen.findByText("kestrel-labs: The site's robots.txt could not be read.")).toBeInTheDocument();
    expect(screen.getByText("run: The run reached its time limit.")).toBeInTheDocument();
    expect(screen.queryByText(/robots_unreachable|run_time_limit/)).not.toBeInTheDocument();
  });

  it("shows empty parts of a new run", async () => {
    api.getRun.mockResolvedValue(makeRunDetail({ by_source: {}, companies: [], errors: [] }));
    renderPage();
    expect(await screen.findByText("No companies checked yet.")).toBeInTheDocument();
    expect(screen.getByText("No errors.")).toBeInTheDocument();
  });

  it("shows an error", async () => {
    api.getRun.mockRejectedValue(new Error("Not found"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Not found");
  });

  it("polls while the run is running and stops after it finishes", async () => {
    api.getRun
      .mockResolvedValueOnce(makeRunDetail({ status: "running", finished_at: null, duration_ms: null }))
      .mockResolvedValueOnce(makeRunDetail({ status: "running", finished_at: null, duration_ms: null }))
      .mockResolvedValue(makeRunDetail({ status: "ok" }));
    renderPage(20);
    await screen.findByText(/still going/);
    await waitFor(() => expect(screen.queryByText(/still going/)).not.toBeInTheDocument());
    const callsWhenDone = api.getRun.mock.calls.length;
    expect(callsWhenDone).toBeGreaterThanOrEqual(3);
    await new Promise((r) => setTimeout(r, 120));
    expect(api.getRun.mock.calls.length).toBe(callsWhenDone);
  });

  it("does not poll a finished run", async () => {
    api.getRun.mockResolvedValue(makeRunDetail());
    renderPage(20);
    await screen.findByRole("heading", { level: 1, name: "Run 11" });
    await new Promise((r) => setTimeout(r, 100));
    expect(api.getRun).toHaveBeenCalledTimes(1);
  });

  it("shows a company that needs a manual check, with the reason and its link", async () => {
    const workday: RunCompanyLine = {
      slug: "visa-like",
      kind: "careers_page",
      status: "needs_check",
      fetched: 0,
      kept: 0,
      new: 0,
      closed: 0,
      error_kind: "not_read_system",
      detected: "workday",
      link: "https://acme.wd5.myworkdayjobs.com/External",
    };
    api.getRun.mockResolvedValue(
      makeRunDetail({
        companies: [workday],
        errors: [],
        totals: makeCounts({ companies: 1, companies_ok: 0, companies_needs_check: 1 }),
      }),
    );
    renderPage();
    const cell = await screen.findByRole("cell", { name: /Needs manual check/ });
    expect(cell).toHaveTextContent(
      "Needs manual check: jobs are on Workday, which JobHunter does not read. Open link",
    );
    const link = screen.getByRole("link", { name: "Open link" });
    expect(link).toHaveAttribute("href", "https://acme.wd5.myworkdayjobs.com/External");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("need a manual check").previousSibling).toHaveTextContent("1");
    expect(screen.getByText("No errors.")).toBeInTheDocument();
  });

  it("never makes a link of anything but http or https", async () => {
    api.getRun.mockResolvedValue(
      makeRunDetail({
        companies: [{ ...line("needs_check", "not_read_system"), detected: "keka", link: "javascript:alert(1)" }],
      }),
    );
    renderPage();
    expect(await screen.findByText(/jobs are on Keka/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open link" })).not.toBeInTheDocument();
  });

  it("shows 0 manual checks for an older run without the count", async () => {
    const totals = makeCounts();
    delete totals.companies_needs_check;
    api.getRun.mockResolvedValue(makeRunDetail({ totals }));
    renderPage();
    await screen.findByRole("heading", { level: 1, name: "Run 11" });
    expect(screen.getByText("need a manual check").previousSibling).toHaveTextContent("0");
  });
});

function line(status: RunCompanyLine["status"], error_kind: string | null): RunCompanyLine {
  return { slug: "kestrel-labs", kind: "careers_page", status, fetched: 0, kept: 0, new: 0, closed: 0, error_kind };
}

describe("RunDetailPage reasons", () => {
  it("names a JavaScript-only system with the same words as the reasons helper", async () => {
    const phenom = { ...line("needs_check", "needs_browser"), detected: "phenom" };
    api.getRun.mockResolvedValue(makeRunDetail({ companies: [phenom], errors: [] }));
    renderPage();
    const words = "Needs manual check: jobs are on Phenom, whose job list needs JavaScript, which JobHunter does not run.";
    expect(await screen.findByRole("cell", { name: words })).toBeInTheDocument();
    expect(resultText(phenom, makeAtsKinds())).toBe(words);
  });

  it("shows an empty feed read as Lists no jobs, not as an error", async () => {
    const empty = { ...line("needs_check", "no_jobs_found"), kind: "pinpoint" };
    api.getRun.mockResolvedValue(makeRunDetail({ companies: [empty], errors: [] }));
    renderPage();
    const cell = await screen.findByRole("cell", { name: "Lists no jobs: the job board lists no jobs right now; needs a check." });
    expect(cell.querySelector(".status-red")).toBeNull();
    expect(screen.queryByText(/no jobs were found on the careers page/)).not.toBeInTheDocument();
  });

  it("takes feed system names from meta", async () => {
    const teamtailor = { ...line("needs_check", "not_read_system"), detected: "teamtailor" };
    api.getMeta.mockResolvedValue({ ...makeMeta(), ats_kinds: [{ key: "teamtailor", label: "Team Tailor (meta)", may_close: false }] });
    api.getRun.mockResolvedValue(makeRunDetail({ companies: [teamtailor], errors: [] }));
    renderPage();
    expect(await screen.findByText(/jobs are on Team Tailor \(meta\)/)).toBeInTheDocument();
  });

  it("still shows the log when meta cannot be read", async () => {
    api.getMeta.mockRejectedValue(new Error("Cannot reach the backend."));
    api.getRun.mockResolvedValue(makeRunDetail());
    renderPage();
    expect(await screen.findByRole("cell", { name: "Failed: the page was not found." })).toBeInTheDocument();
  });
});
