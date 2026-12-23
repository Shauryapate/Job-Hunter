import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { QueueItemOut } from "../api/types";
import { makeDecision, makeQueueItem, makeTodayQueue } from "../test/fixtures";
import TodayPage from "./TodayPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function apiError(message: string, status: number): Error {
  return Object.assign(new Error(message), { status });
}

function item(id: number, title: string, overrides: Partial<QueueItemOut> = {}): QueueItemOut {
  return makeQueueItem({ id, title, company_name: `Company ${id}`, ...overrides });
}

const THREE = () => [item(7, "Data Scientist"), item(8, "ML Engineer"), item(9, "Data Analyst")];

function renderToday() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<TodayPage />} />
        <Route path="/jobs/:id" element={<p>job detail page</p>} />
        <Route path="/saved" element={<p>saved page</p>} />
        <Route path="/runs" element={<p>runs page</p>} />
        <Route path="/jobs" element={<p>jobs page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function ready(items = THREE(), overrides = {}) {
  api.getTodayQueue.mockResolvedValue(makeTodayQueue(items, overrides));
  renderToday();
  await screen.findByRole("article");
}

beforeEach(() => {
  vi.resetAllMocks();
  api.decideJob.mockResolvedValue(makeDecision());
  api.undoDecision.mockResolvedValue(makeDecision({ decision: null }));
});

describe("Today counters under racing calls", () => {
  it("stays quiet when a choice already undone then fails to save", async () => {
    const held = deferred<ReturnType<typeof makeDecision>>();
    api.decideJob.mockReturnValueOnce(held.promise);
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.getByRole("link", { name: "Saved jobs 1" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    held.reject(apiError("Cannot reach the backend.", 0));
    await waitFor(() => expect(api.undoDecision).toHaveBeenCalledWith(7));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("3 left")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Saved jobs 0" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
    await userEvent.keyboard("k");
    expect(screen.getByText("2 left")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Saved jobs 1" })).toBeInTheDocument();
  });

  it("keeps its own count when a choice is saved while a refill read is on its way", async () => {
    const six = [1, 2, 3, 4, 5, 6].map((n) => item(n, `Job ${n}`));
    await ready(six, { left: 30, open_jobs: 30 });
    const read = deferred<ReturnType<typeof makeTodayQueue>>();
    api.getTodayQueue.mockReturnValueOnce(read.promise);
    await userEvent.keyboard("k");
    await userEvent.keyboard("k");
    await waitFor(() => expect(api.getTodayQueue).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(api.decideJob).toHaveBeenCalledTimes(2));
    expect(screen.getByText("28 left")).toBeInTheDocument();
    // The server read the queue before it stored the second choice: its count is one too high.
    read.resolve(makeTodayQueue([item(20, "Job 20")], { left: 29, open_jobs: 30 }));
    for (let i = 0; i < 4; i += 1) await userEvent.keyboard("s");
    expect(await screen.findByRole("heading", { level: 2, name: "Job 20" })).toBeInTheDocument();
    expect(screen.getByText("24 left")).toBeInTheDocument();
  });
});
