import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { apiError, makeCounts, makeRun } from "../test/fixtures";
import RunsPage from "./RunsPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/runs"]}>
      <Routes>
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/runs/:id" element={<p>Run detail page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.listRuns.mockResolvedValue([makeRun()]);
});

describe("RunsPage", () => {
  it("shows loading first", () => {
    api.listRuns.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading runs");
  });

  it("lists runs with start time in India time, duration and totals", async () => {
    renderPage();
    const link = await screen.findByRole("link", { name: /15 Dec 2026, 9:30 .*IST/i });
    expect(link).toHaveAttribute("href", "/runs/11");
    expect(screen.getByText("1 min 5 s")).toBeInTheDocument();
    expect(screen.getByText(/6 new, 1 updated, 2 closed, 2 companies/)).toBeInTheDocument();
  });

  it("shows how many companies need a manual check and how many failed", async () => {
    const totals = makeCounts({ companies: 9, companies_ok: 5, companies_needs_check: 3, companies_failed: 1 });
    api.listRuns.mockResolvedValue([makeRun({ status: "partial", totals })]);
    renderPage();
    expect(await screen.findByText(/9 companies \(3 need a manual check, 1 failed\)/)).toBeInTheDocument();
    expect(screen.getByText("Partly done")).toBeInTheDocument();
  });

  it("shows an ok run with manual checks as ok", async () => {
    const totals = makeCounts({ companies: 4, companies_ok: 2, companies_needs_check: 2 });
    api.listRuns.mockResolvedValue([makeRun({ status: "ok", totals })]);
    renderPage();
    expect(await screen.findByText(/2 need a manual check, 0 failed/)).toBeInTheDocument();
  });

  it("counts 0 manual checks for an older run without the count", async () => {
    const totals = makeCounts();
    delete totals.companies_needs_check;
    api.listRuns.mockResolvedValue([makeRun({ totals })]);
    renderPage();
    expect(await screen.findByText(/0 need a manual check, 0 failed/)).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    api.listRuns.mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/No runs yet/)).toBeInTheDocument();
  });

  it("shows an error", async () => {
    api.listRuns.mockRejectedValue(new Error("Cannot reach the backend."));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
  });

  it("Run now starts a normal run and opens it", async () => {
    api.startRun.mockResolvedValue(makeRun({ status: "running" }));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Run now" }));
    expect(api.startRun).toHaveBeenCalledWith({ dry_run: false });
    expect(await screen.findByText("Run detail page")).toBeInTheDocument();
  });

  it("Run now with the dry run box checked sends dry_run true", async () => {
    api.startRun.mockResolvedValue(makeRun({ dry_run: true }));
    renderPage();
    await userEvent.click(await screen.findByRole("checkbox", { name: /Dry run/ }));
    await userEvent.click(screen.getByRole("button", { name: "Run now" }));
    expect(api.startRun).toHaveBeenCalledWith({ dry_run: true });
  });

  it("shows the 409 message", async () => {
    api.startRun.mockRejectedValue(apiError("A run is already in progress.", 409));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Run now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A run is already in progress.");
  });
});
