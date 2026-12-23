import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, makeDecision, makeJobPage, makeQueueItem, makeTodayQueue } from "../test/fixtures";
import { decideJob, getTodayQueue, listJobs, listTracker, undoDecision } from "./client";

function mockFetch(res: Response) {
  const fn = vi.fn(async (_path: string, _init?: RequestInit) => res.clone());
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("today and decision calls", () => {
  it("getTodayQueue asks for the default or a limited batch", async () => {
    const fn = mockFetch(jsonResponse(makeTodayQueue([makeQueueItem()])));
    const out = await getTodayQueue();
    expect(fn.mock.calls[0][0]).toBe("/api/today/queue");
    expect(out.items[0].snippet).toContain("data scientist");
    await getTodayQueue(20);
    expect(fn.mock.calls[1][0]).toBe("/api/today/queue?limit=20");
  });

  it("decideJob posts the decision with the safety header", async () => {
    const fn = mockFetch(jsonResponse(makeDecision()));
    const out = await decideJob(7, "keep");
    const [path, init] = fn.mock.calls[0];
    expect(path).toBe("/api/jobs/7/decision");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe('{"decision":"keep"}');
    const headers = new Headers(init?.headers);
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("X-JobHunter")).toBe("1");
    expect(out.tracker_status).toBe("saved");
  });

  it("undoDecision deletes with the safety header", async () => {
    const fn = mockFetch(jsonResponse(makeDecision({ decision: null, tracker_status: null, decided_at: null })));
    const out = await undoDecision(7);
    const [path, init] = fn.mock.calls[0];
    expect(path).toBe("/api/jobs/7/decision");
    expect(init?.method).toBe("DELETE");
    expect(new Headers(init?.headers).get("X-JobHunter")).toBe("1");
    expect(out.decision).toBeNull();
  });

  it("listTracker and listJobs pass their filters", async () => {
    const fn = mockFetch(jsonResponse(makeJobPage([])));
    await listTracker({ tracker_status: "saved", page: 2 });
    expect(fn.mock.calls[0][0]).toBe("/api/tracker?tracker_status=saved&page=2");
    await listJobs({ decision: "none" });
    expect(fn.mock.calls[1][0]).toBe("/api/jobs?decision=none");
  });

  it("a 409 keeps the server message and the status", async () => {
    mockFetch(jsonResponse({ detail: "Please try again." }, 409));
    await expect(decideJob(7, "skip")).rejects.toMatchObject({
      message: "Please try again.",
      status: 409,
    });
  });
});
