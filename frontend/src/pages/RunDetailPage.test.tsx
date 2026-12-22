import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { RunCompanyLine } from "../api/types";
import { makeCounts, makeRunDetail } from "../test/fixtures";
import RunDetailPage, { resultText } from "./RunDetailPage";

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
    expect(screen.getByRole("cell", { name: "Failed: the page was not found." })).toBeInTheDocument();
    expect(screen.getByText("beta-labs: http_404")).toBeInTheDocument();
    expect(screen.getByText(/Started 15 Dec 2026, 9:30 .*IST/i)).toBeInTheDocument();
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
  return { slug: "acme", kind: "careers_page", status, fetched: 0, kept: 0, new: 0, closed: 0, error_kind };
}

describe("resultText", () => {
  it.each([
    [line("ok", null), "OK"],
    [{ ...line("ok", null), detected: "greenhouse" }, "OK"],
    [line("needs_check", "not_read_system"), "Needs manual check: jobs are on a hiring system, which JobHunter does not read."],
    [{ ...line("needs_check", "not_read_system"), detected: "smartrecruiters" }, "Needs manual check: jobs are on SmartRecruiters, which JobHunter does not read."],
    [{ ...line("needs_check", "not_read_system"), detected: "teamtailor" }, "Needs manual check: jobs are on teamtailor, which JobHunter does not read."],
    [{ ...line("needs_check", "needs_browser"), detected: "phenom" }, "Needs manual check: the page shows its jobs only with JavaScript, which JobHunter does not run. Hiring system found: phenom."],
    [line("needs_check", "no_jobs_found"), "Needs manual check: no jobs were found on the careers page."],
    [line("needs_check", "login_required"), "Needs manual check: the site refused our robot or needs a login."],
    [line("needs_check", "too_large"), "Needs manual check: the page or job board is too big to read."],
    [line("needs_check", "board_not_found"), "Needs manual check: the job board was not found. Check the board name."],
    [line("needs_check", "something_new"), "Needs manual check (something_new)"],
    [line("failed", "timeout"), "Failed: the site did not answer in time."],
    [line("failed", "internal"), "Failed: a JobHunter bug. See the log."],
    [line("failed", "bad_json"), "Failed (bad_json)"],
    [line("skipped", "run_page_cap"), "Skipped: the run reached its page limit."],
    [line("skipped", "no_source"), "Skipped: no careers link or job board is set."],
  ])("%o", (input, expected) => {
    expect(resultText(input)).toBe(expected);
  });
});
