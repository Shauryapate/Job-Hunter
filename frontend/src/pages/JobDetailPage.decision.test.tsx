import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeDecision, makeJobDetail } from "../test/fixtures";
import JobDetailPage from "./JobDetailPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/jobs/7"]}>
      <Routes>
        <Route path="/jobs/:id" element={<JobDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
});

describe("JobDetailPage decision", () => {
  it("offers Keep for a job with no decision and keeps it", async () => {
    api.getJob.mockResolvedValue(makeJobDetail());
    api.decideJob.mockResolvedValue(makeDecision({ job_id: 7, decision: "keep" }));
    renderPage();
    const button = await screen.findByRole("button", { name: "Keep" });
    expect(screen.getByText("Not decided yet.")).toBeInTheDocument();
    await userEvent.click(button);
    await waitFor(() => expect(api.decideJob).toHaveBeenCalledWith(7, "keep"));
    expect(await screen.findByText(/Saved on/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Keep" })).toBeNull();
  });

  it("offers Move back to Today for a skipped job and undoes the skip", async () => {
    api.getJob.mockResolvedValue(
      makeJobDetail({ decision: "skip", decided_at: "2026-12-16T04:00:00Z" }),
    );
    api.undoDecision.mockResolvedValue(makeDecision({ job_id: 7, decision: null, decided_at: null }));
    renderPage();
    const button = await screen.findByRole("button", { name: "Move back to Today" });
    expect(screen.getByText(/Skipped on/)).toBeInTheDocument();
    await userEvent.click(button);
    await waitFor(() => expect(api.undoDecision).toHaveBeenCalledWith(7));
    expect(await screen.findByText("Not decided yet.")).toBeInTheDocument();
  });

  it("shows no button for a saved job and never labels anything Apply", async () => {
    api.getJob.mockResolvedValue(
      makeJobDetail({ decision: "keep", decided_at: "2026-12-16T04:00:00Z" }),
    );
    renderPage();
    expect(await screen.findByText(/Saved on/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Keep" })).toBeNull();
    expect(screen.queryByRole("button", { name: /apply/i })).toBeNull();
  });

  it("shows an error and keeps the button when the decision fails", async () => {
    api.getJob.mockResolvedValue(makeJobDetail());
    api.decideJob.mockRejectedValue(new Error("boom"));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Keep" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save your choice.");
    expect(screen.getByRole("button", { name: "Keep" })).toBeInTheDocument();
  });
});
