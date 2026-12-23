import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeDecision, makeJob, makeJobPage } from "../test/fixtures";
import SavedPage from "./SavedPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function apiError(message: string, status: number): Error {
  return Object.assign(new Error(message), { status });
}

function saved(overrides = {}) {
  return makeJob({
    decision: "keep",
    tracker_status: "saved",
    decided_at: "2026-12-20T04:00:00Z",
    ...overrides,
  });
}

function renderSaved() {
  return render(
    <MemoryRouter initialEntries={["/saved"]}>
      <Routes>
        <Route path="/saved" element={<SavedPage />} />
        <Route path="/" element={<p>today page</p>} />
        <Route path="/jobs/:id" element={<p>job detail page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.undoDecision.mockResolvedValue(makeDecision({ decision: null }));
  api.decideJob.mockResolvedValue(makeDecision());
});

describe("Saved jobs", () => {
  it("lists saved jobs from the tracker", async () => {
    api.listTracker.mockResolvedValue(makeJobPage([saved()]));
    renderSaved();
    expect(await screen.findByRole("link", { name: "Data Scientist" })).toHaveAttribute("href", "/jobs/7");
    expect(api.listTracker).toHaveBeenCalledWith({ tracker_status: "saved", page: 1, page_size: 25 });
    expect(screen.getByRole("heading", { level: 1, name: "Saved jobs" })).toBeInTheDocument();
    expect(screen.getByText("1 saved")).toBeInTheDocument();
    expect(screen.getByText("20 Dec 2026")).toBeInTheDocument();
    expect(within(screen.getByRole("list")).getByText("Acme Analytics")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Today" })).toHaveAttribute("href", "/");
  });

  it("removes a job and puts it back with Undo", async () => {
    api.listTracker.mockResolvedValue(makeJobPage([saved()]));
    renderSaved();
    await userEvent.click(await screen.findByRole("button", { name: "Remove Data Scientist from saved" }));
    expect(api.undoDecision).toHaveBeenCalledWith(7);
    expect(screen.queryByRole("link", { name: "Data Scientist" })).toBeNull();
    expect(screen.getByTestId("undo-strip")).toHaveTextContent("Removed Data Scientist.");
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.listTracker).toHaveBeenCalledTimes(2));
    expect(api.decideJob).toHaveBeenCalledWith(7, "keep");
    expect(api.decideJob.mock.invocationCallOrder[0]).toBeLessThan(
      api.listTracker.mock.invocationCallOrder[1],
    );
  });

  it("puts the row back when Remove fails", async () => {
    api.undoDecision.mockRejectedValue(apiError("Cannot reach the backend.", 0));
    api.listTracker.mockResolvedValue(makeJobPage([saved()]));
    renderSaved();
    await userEvent.click(await screen.findByRole("button", { name: "Remove Data Scientist from saved" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not remove it. The backend did not answer.",
    );
    expect(screen.getByRole("link", { name: "Data Scientist" })).toBeInTheDocument();
    expect(screen.getByText("1 saved")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    api.listTracker.mockResolvedValue(makeJobPage([]));
    renderSaved();
    expect(await screen.findByText("No saved jobs yet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Today" })).toHaveAttribute("href", "/");
  });

  it("shows an error and retries", async () => {
    api.listTracker.mockRejectedValueOnce(new Error("broken"));
    renderSaved();
    expect(await screen.findByRole("alert")).toHaveTextContent("broken");
    api.listTracker.mockResolvedValue(makeJobPage([saved()]));
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "Data Scientist" })).toBeInTheDocument();
  });

  it("marks a saved job that closed", async () => {
    api.listTracker.mockResolvedValue(makeJobPage([saved({ status: "closed" })]));
    renderSaved();
    expect(await screen.findByText("closed")).toBeInTheDocument();
  });

  it("pages through the list", async () => {
    api.listTracker.mockResolvedValue(makeJobPage([saved()], 60));
    renderSaved();
    await screen.findByText("Page 1 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(api.listTracker).toHaveBeenLastCalledWith({
        tracker_status: "saved",
        page: 2,
        page_size: 25,
      }),
    );
  });
});
