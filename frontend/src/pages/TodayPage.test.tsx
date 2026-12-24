import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { QueueItemOut } from "../api/types";
import { makeDecision, makeQueueItem, makeTodayQueue } from "../test/fixtures";
import TodayPage from "./TodayPage";
import { swipeOutcome } from "./swipe";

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

describe("Today", () => {
  it("shows the loading line and a skeleton first", async () => {
    api.getTodayQueue.mockReturnValue(new Promise(() => undefined));
    renderToday();
    expect(screen.getByRole("status")).toHaveTextContent("Loading the queue");
    expect(screen.getByTestId("today-skeleton")).toBeInTheDocument();
  });

  it("shows the full card", async () => {
    await ready();
    expect(screen.getByRole("region", { name: "Queue" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Today" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
    const card = within(screen.getByRole("article"));
    expect(card.getByText("Company 7")).toBeInTheDocument();
    expect(card.getByText("Tier 1")).toBeInTheDocument();
    expect(card.getByText("Pune")).toBeInTheDocument();
    expect(card.getByText("Hybrid")).toBeInTheDocument();
    expect(card.getByText("Greenhouse")).toBeInTheDocument();
    expect(card.getByText("Posted")).toBeInTheDocument();
    expect(card.getByText("1 Dec 2026")).toBeInTheDocument();
    expect(card.getByText(/forecasting models/)).toBeInTheDocument();
    expect(card.getByRole("link", { name: "Data Scientist" })).toHaveAttribute("href", "/jobs/7");
    expect(card.getByRole("link", { name: "Read the full job" })).toHaveAttribute("href", "/jobs/7");
    const ext = card.getByRole("link", { name: "Original posting" });
    expect(ext).toHaveAttribute("href", "https://jobs.example.com/acme/7");
    expect(ext).toHaveAttribute("target", "_blank");
    expect(screen.getByText("3 left")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Saved jobs/ })).toHaveAttribute("href", "/saved");
  });

  it("adapts the card to missing facts", async () => {
    await ready([
      item(7, "Data Scientist", { posted_at: null, workplace: "unknown", location_tier: null }),
    ]);
    const card = within(screen.getByRole("article"));
    expect(card.getByText("Found")).toBeInTheDocument();
    expect(card.queryByText("Posted")).toBeNull();
    expect(card.queryByText("Workplace")).toBeNull();
    expect(card.queryByText(/Tier/)).toBeNull();
    expect(card.queryByText("Match")).toBeNull();
  });

  it("uses the raw location when there are no cities", async () => {
    await ready([item(7, "Data Scientist", { cities: [], location_raw: "Somewhere remote" })]);
    expect(within(screen.getByRole("article")).getByText("Somewhere remote")).toBeInTheDocument();
  });

  it("keeps by button: next card, focus, counters, live region and strip", async () => {
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(api.decideJob).toHaveBeenCalledWith(7, "keep");
    expect(await screen.findByRole("heading", { level: 2, name: "ML Engineer" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ML Engineer" })).toHaveFocus();
    expect(screen.getByTestId("today-live")).toHaveTextContent("Saved Data Scientist. 2 left.");
    expect(screen.getByTestId("undo-strip")).toHaveTextContent("Saved Data Scientist.");
    expect(screen.getByText("2 left")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Saved jobs 1" })).toBeInTheDocument();
  });

  it("skips by button", async () => {
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(api.decideJob).toHaveBeenCalledWith(7, "skip");
    expect(screen.getByTestId("undo-strip")).toHaveTextContent("Skipped Data Scientist.");
    expect(screen.getByRole("link", { name: "Saved jobs 0" })).toBeInTheDocument();
  });

  it("decides with the keys, in either case, and with the arrows", async () => {
    await ready([...THREE(), item(10, "Fourth")]);
    await userEvent.keyboard("s");
    expect(api.decideJob).toHaveBeenLastCalledWith(7, "skip");
    await userEvent.keyboard("k");
    expect(api.decideJob).toHaveBeenLastCalledWith(8, "keep");
    await userEvent.keyboard("K");
    expect(api.decideJob).toHaveBeenLastCalledWith(9, "keep");
    await userEvent.keyboard("{ArrowLeft}");
    expect(api.decideJob).toHaveBeenLastCalledWith(10, "skip");
  });

  it("undoes by button and by key", async () => {
    await ready();
    await userEvent.keyboard("k");
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(api.undoDecision).toHaveBeenCalledWith(7);
    expect(await screen.findByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
    expect(screen.getByText("3 left")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Data Scientist" })).toHaveFocus();
    expect(screen.getByTestId("today-live")).toHaveTextContent("Moved back: Data Scientist. 3 left.");
    expect(screen.getByTestId("undo-strip")).not.toHaveTextContent(/Saved|Undo/);

    await userEvent.keyboard("s");
    await userEvent.keyboard("u");
    expect(api.undoDecision).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
  });

  it("does nothing on u when there is nothing to undo", async () => {
    await ready();
    await userEvent.keyboard("u");
    expect(api.undoDecision).not.toHaveBeenCalled();
  });

  it.each([["resolved"], ["rejected"]])("undo waits for the decision to settle (%s)", async (how) => {
    const pending = deferred<ReturnType<typeof makeDecision>>();
    api.decideJob.mockReturnValue(pending.promise);
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(api.undoDecision).not.toHaveBeenCalled();
    if (how === "resolved") pending.resolve(makeDecision());
    else pending.reject(apiError("nope", 500));
    await waitFor(() => expect(api.undoDecision).toHaveBeenCalledTimes(1));
    expect(api.decideJob.mock.invocationCallOrder[0]).toBeLessThan(
      api.undoDecision.mock.invocationCallOrder[0],
    );
  });

  it("ignores shortcuts with Ctrl or Shift held", async () => {
    await ready();
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.keyboard("{Shift>}s{/Shift}");
    expect(api.decideJob).not.toHaveBeenCalled();
  });

  it("ignores shortcuts while typing in a field", async () => {
    api.getTodayQueue.mockResolvedValue(makeTodayQueue(THREE()));
    render(
      <MemoryRouter>
        <input aria-label="note" />
        <TodayPage />
      </MemoryRouter>,
    );
    await screen.findByRole("article");
    await userEvent.click(screen.getByLabelText("note"));
    await userEvent.keyboard("k");
    expect(api.decideJob).not.toHaveBeenCalled();
  });

  it("ignores shortcuts when focus is outside the queue", async () => {
    await ready();
    screen.getByRole("link", { name: /Saved jobs/ }).focus();
    await userEvent.keyboard("k");
    expect(api.decideJob).not.toHaveBeenCalled();
  });

  it("ignores shortcuts while a dialog is open", async () => {
    await ready();
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.appendChild(dialog);
    await userEvent.keyboard("k");
    dialog.remove();
    expect(api.decideJob).not.toHaveBeenCalled();
  });

  it("opens the full job with o", async () => {
    await ready();
    await userEvent.keyboard("o");
    expect(await screen.findByText("job detail page")).toBeInTheDocument();
  });

  it("brings the card back when saving fails and the backend is down", async () => {
    api.decideJob.mockRejectedValue(apiError("Cannot reach the backend.", 0));
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not save your choice. The backend did not answer.");
    expect(screen.getByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
    expect(screen.getByText("3 left")).toBeInTheDocument();
    api.decideJob.mockResolvedValue(makeDecision());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(api.decideJob).toHaveBeenCalledTimes(2);
    expect(api.decideJob).toHaveBeenLastCalledWith(7, "keep");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the server's words when saving fails with an answer", async () => {
    api.decideJob.mockRejectedValue(apiError("Please try again.", 409));
    await ready();
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not save your choice. Please try again.");
    expect(alert).not.toHaveTextContent("did not answer");
  });

  it("shows an alert when undo fails and retries it", async () => {
    api.undoDecision.mockRejectedValueOnce(apiError("Cannot reach the backend.", 0));
    await ready();
    await userEvent.keyboard("k");
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not undo. The backend did not answer.",
    );
    expect(screen.getByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.undoDecision).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says there are no open jobs", async () => {
    api.getTodayQueue.mockResolvedValue(makeTodayQueue([], { open_jobs: 0 }));
    renderToday();
    expect(await screen.findByText("No open jobs yet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Runs" })).toHaveAttribute("href", "/runs");
  });

  it("says all caught up when everything is sorted", async () => {
    api.getTodayQueue.mockResolvedValue(makeTodayQueue([], { open_jobs: 5, saved: 2 }));
    renderToday();
    expect(await screen.findByText("All caught up.")).toBeInTheDocument();
    expect(screen.getByText("You have sorted every open job.")).toBeInTheDocument();
    const links = screen.getAllByRole("link");
    expect(links.some((l) => l.getAttribute("href") === "/saved")).toBe(true);
    expect(links.some((l) => l.getAttribute("href") === "/jobs")).toBe(true);
  });

  it("shows the end of the queue with real counts and keeps Undo", async () => {
    await ready([item(7, "Data Scientist")]);
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    const done = await screen.findByText("All caught up.");
    expect(done).toHaveFocus();
    expect(screen.getByText("You kept 1 and skipped 0 this visit.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Data Scientist" })).toBeInTheDocument();
  });

  it("shows the load error, also when offline, and retries", async () => {
    api.getTodayQueue.mockRejectedValueOnce(
      apiError("Cannot reach the backend. Start it with make dev or make up.", 0),
    );
    renderToday();
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
    api.getTodayQueue.mockResolvedValue(makeTodayQueue(THREE()));
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(api.getTodayQueue).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole("article")).toBeInTheDocument();
  });

  it("refills in the background and never shows a job twice", async () => {
    const six = [1, 2, 3, 4, 5, 6].map((n) => item(n, `Job ${n}`));
    await ready(six, { left: 30, open_jobs: 30 });
    api.getTodayQueue.mockResolvedValue(
      makeTodayQueue([item(2, "Job 2"), item(1, "Job 1"), item(20, "Job 20")], {
        left: 28,
        open_jobs: 30,
      }),
    );
    await userEvent.keyboard("k");
    expect(api.getTodayQueue).toHaveBeenCalledTimes(1);
    await userEvent.keyboard("k");
    await waitFor(() => expect(api.getTodayQueue).toHaveBeenCalledTimes(2));
    // Job 1 was decided and Job 2 is held: neither shows again. Job 20 is new.
    await userEvent.keyboard("s");
    await userEvent.keyboard("s");
    await userEvent.keyboard("s");
    await userEvent.keyboard("s");
    expect(await screen.findByRole("heading", { level: 2, name: "Job 20" })).toBeInTheDocument();
    const decided = api.decideJob.mock.calls.map((c) => c[0]);
    expect(decided).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it("lists the next jobs without links", async () => {
    await ready();
    const aside = screen.getByRole("complementary", { name: "Up next" });
    expect(within(aside).getByText("ML Engineer")).toBeInTheDocument();
    expect(within(aside).queryAllByRole("link")).toHaveLength(0);
  });

  it("never calls a control apply, submit or send", async () => {
    await ready();
    const names = [...screen.getAllByRole("button"), ...screen.getAllByRole("link")].map(
      (el) => el.textContent ?? "",
    );
    for (const name of names) expect(name).not.toMatch(/apply|submit|send/i);
  });
});

describe("swipeOutcome", () => {
  const base = { dy: 0, ms: 400, width: 600 };

  it("ignores a short move", () => {
    expect(swipeOutcome({ ...base, dx: 60 })).toBe("none");
  });

  it("keeps past the threshold to the right and skips to the left", () => {
    expect(swipeOutcome({ ...base, dx: 130 })).toBe("keep");
    expect(swipeOutcome({ ...base, dx: -130 })).toBe("skip");
  });

  it("uses a smaller threshold on a narrow card", () => {
    expect(swipeOutcome({ dx: 80, dy: 0, ms: 600, width: 200 })).toBe("keep");
  });

  it("commits a fast short flick past 48px but not under it", () => {
    expect(swipeOutcome({ dx: 60, dy: 0, ms: 80, width: 600 })).toBe("keep");
    expect(swipeOutcome({ dx: -60, dy: 0, ms: 80, width: 600 })).toBe("skip");
    expect(swipeOutcome({ dx: 40, dy: 0, ms: 20, width: 600 })).toBe("none");
  });

  it("ignores a mostly vertical move", () => {
    expect(swipeOutcome({ dx: 200, dy: 250, ms: 300, width: 600 })).toBe("none");
  });
});
