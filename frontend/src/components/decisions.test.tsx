import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api/client";
import { makeDecision, makeJob } from "../test/fixtures";
import { DecisionControl, DecisionTag, failText, oneAtATime } from "./decisions";

vi.mock("../api/client");

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.resetAllMocks();
});

describe("oneAtATime", () => {
  it("runs tasks for one id in order, also after a failure", async () => {
    const run = oneAtATime();
    const order: string[] = [];
    const first = deferred<void>();
    const a = run(1, async () => {
      order.push("a start");
      await first.promise;
    });
    const b = run(1, async () => {
      order.push("b start");
    });
    await Promise.resolve();
    expect(order).toEqual(["a start"]);
    first.reject(new Error("boom"));
    await expect(a).rejects.toThrow("boom");
    await b;
    expect(order).toEqual(["a start", "b start"]);
  });

  it("does not make other ids wait", async () => {
    const run = oneAtATime();
    const slow = deferred<void>();
    void run(1, () => slow.promise);
    let ran = false;
    await run(2, async () => {
      ran = true;
    });
    expect(ran).toBe(true);
    slow.resolve();
  });
});

describe("failText", () => {
  it("names the backend only for status 0", () => {
    expect(failText("Could not save.", { status: 0, message: "x" })).toBe(
      "Could not save. The backend did not answer.",
    );
  });
  it("uses the server message otherwise", () => {
    const err = Object.assign(new Error("Please try again."), { status: 409 });
    expect(failText("Could not save.", err)).toBe("Could not save. Please try again.");
    expect(failText("Could not save.", new Error("Odd."))).toBe("Could not save. Odd.");
  });
});

describe("DecisionTag", () => {
  it("draws the word for a decision and nothing for none", () => {
    const { container, rerender } = render(<DecisionTag decision={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DecisionTag decision="keep" />);
    expect(screen.getByText("Saved")).toBeInTheDocument();
    rerender(<DecisionTag decision="skip" />);
    expect(screen.getByText("Skipped")).toBeInTheDocument();
  });
});

const DECIDED = { decided_at: "2026-12-20T04:00:00Z" };

describe("DecisionControl", () => {
  it("keeps an undecided job", async () => {
    vi.mocked(api.decideJob).mockResolvedValue(makeDecision());
    render(<DecisionControl job={makeJob()} />);
    expect(screen.getByText("Not decided yet.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(await screen.findByText("Saved on 20 Dec 2026.")).toBeInTheDocument();
    expect(api.decideJob).toHaveBeenCalledWith(7, "keep");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("moves a skipped job back", async () => {
    vi.mocked(api.undoDecision).mockResolvedValue(
      makeDecision({ decision: null, tracker_status: null, decided_at: null }),
    );
    render(<DecisionControl job={makeJob({ decision: "skip", tracker_status: null, ...DECIDED })} />);
    expect(screen.getByText("Skipped on 20 Dec 2026.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Move back to Today" }));
    expect(await screen.findByText("Not decided yet.")).toBeInTheDocument();
    expect(api.undoDecision).toHaveBeenCalledWith(7);
    expect(screen.getByRole("button", { name: "Keep" })).toBeInTheDocument();
  });

  it("shows one alert on failure and keeps the button", async () => {
    vi.mocked(api.decideJob).mockRejectedValue(Object.assign(new Error("x"), { status: 0 }));
    render(<DecisionControl job={makeJob()} />);
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Could not save your choice. The backend did not answer.");
    await waitFor(() => expect(screen.getByRole("button", { name: "Keep" })).not.toHaveAttribute("aria-busy"));
  });

  it("shows the tracker status with no button once past saved", () => {
    render(
      <DecisionControl job={makeJob({ decision: "keep", tracker_status: "applied", ...DECIDED })} />,
    );
    expect(screen.getByText("In your tracker: applied.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("has no control named apply, submit or send", () => {
    render(<DecisionControl job={makeJob()} />);
    for (const b of screen.getAllByRole("button")) expect(b.textContent).not.toMatch(/apply|submit|send/i);
  });
});
