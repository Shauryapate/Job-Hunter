import { useEffect, useRef, useState } from "react";
import { decideJob, undoDecision } from "../api/client";
import type { Decision, DecisionFilter, DecisionOut, JobOut, TrackerStatus } from "../api/types";
import { TRACKER_LABEL, labelOf } from "./labels";
import { Badge, ErrorBox, errorText, formatIstParts } from "./ui";

export const DECISION_FILTER_OPTIONS: { value: "" | DecisionFilter; label: string }[] = [
  { value: "", label: "Any decision" },
  { value: "keep", label: "Saved" },
  { value: "skip", label: "Skipped" },
  { value: "none", label: "Not decided" },
];

/**
 * Runs the tasks for one job id in order. A task starts after the last task for that id has
 * settled (done or failed). Tasks for other ids do not wait. Returns the task's own result.
 */
export function oneAtATime(): <T>(jobId: number, task: () => Promise<T>) => Promise<T> {
  const tails = new Map<number, Promise<unknown>>();
  return <T,>(jobId: number, task: () => Promise<T>): Promise<T> => {
    const before = tails.get(jobId) ?? Promise.resolve();
    const result = before.then(task, task);
    const tail = result.catch(() => undefined);
    tails.set(jobId, tail);
    void tail.then(() => {
      if (tails.get(jobId) === tail) tails.delete(jobId);
    });
    return result;
  };
}

/** The status is read from the error itself: the client is a mock in tests, so no instanceof. */
export function failText(prefix: string, e: unknown): string {
  const status = (e as { status?: unknown } | null)?.status;
  const reason = status === 0 ? "The backend did not answer." : errorText(e);
  return `${prefix} ${reason}`;
}

export function DecisionTag({ decision }: { decision: Decision | null }) {
  if (decision === "keep") return <Badge tone="slate" icon="check-circle">Saved</Badge>;
  if (decision === "skip") return <Badge tone="slate" icon="slash-circle">Skipped</Badge>;
  return null;
}

interface Stored {
  decision: Decision | null;
  tracker_status: TrackerStatus | null;
  decided_at: string | null;
}

function fromJob(job: JobOut): Stored {
  return { decision: job.decision, tracker_status: job.tracker_status, decided_at: job.decided_at };
}

function fromAnswer(a: DecisionOut): Stored {
  return { decision: a.decision, tracker_status: a.tracker_status, decided_at: a.decided_at };
}

function lineFor(s: Stored): string {
  const date = formatIstParts(s.decided_at).date;
  if (s.decision === null) return "Not decided yet.";
  if (s.decision === "skip") return `Skipped on ${date}.`;
  if (s.tracker_status && s.tracker_status !== "saved") {
    return `In your tracker: ${labelOf(TRACKER_LABEL, s.tracker_status)}.`;
  }
  return `Saved on ${date}.`;
}

function buttonFor(s: Stored): { label: string; act: "keep" | "undo" } | null {
  if (s.decision === null) return { label: "Keep", act: "keep" };
  if (s.decision === "skip") return { label: "Move back to Today", act: "undo" };
  return null;
}

/** The owner's choice on the job detail page: keep it, or bring a skipped job back. */
export function DecisionControl({ job }: { job: JobOut }) {
  const [stored, setStored] = useState<Stored>(() => fromJob(job));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useRef(oneAtATime()).current;

  useEffect(() => {
    setStored(fromJob(job));
    setError(null);
    setBusy(false);
    // Only a different job resets the control, not a re-render with the same job.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.id]);

  const button = buttonFor(stored);

  function click() {
    if (!button || busy) return;
    const act = button.act;
    setBusy(true);
    setError(null);
    run(job.id, () => (act === "keep" ? decideJob(job.id, "keep") : undoDecision(job.id)))
      .then((answer) => setStored(fromAnswer(answer)))
      .catch((e: unknown) => setError(failText("Could not save your choice.", e)))
      .finally(() => setBusy(false));
  }

  return (
    <section className="decision-control" aria-labelledby="decision-control-title">
      <h2 id="decision-control-title" className="label">
        Your choice
      </h2>
      <p aria-live="polite">{lineFor(stored)}</p>
      {button && (
        <button
          type="button"
          className="btn-secondary"
          aria-busy={busy ? "true" : undefined}
          onClick={click}
        >
          {button.label}
        </button>
      )}
      {error && <ErrorBox text={error} />}
    </section>
  );
}
