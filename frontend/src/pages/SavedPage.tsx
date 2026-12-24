import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { decideJob, listTracker, undoDecision } from "../api/client";
import type { JobOut, JobPage } from "../api/types";
import { failText, oneAtATime } from "../components/decisions";
import { JOB_STATUS_LABEL, labelOf } from "../components/labels";
import {
  Badge,
  Empty,
  ErrorBox,
  Loading,
  PageHeader,
  TierTag,
  UndoStrip,
  errorText,
  formatIstParts,
} from "../components/ui";
import "./TodayPage.css";

const PAGE_SIZE = 25;
const COLUMNS = ["Tier", "Job", "Place", "Saved", ""];

interface Alert {
  text: string;
  retry: () => void;
}

function placeOf(job: JobOut): string {
  return job.cities.length > 0 ? job.cities.join(", ") : job.location_raw;
}

export default function SavedPage() {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<JobPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [strip, setStrip] = useState<{ text: string; job: JobOut } | null>(null);
  const [alert, setAlert] = useState<Alert | null>(null);
  const run = useRef(oneAtATime()).current;
  const pageRef = useRef(page);
  pageRef.current = page;

  const load = useCallback(async (p: number) => {
    setLoading(true);
    setError(null);
    try {
      const res = await listTracker({ tracker_status: "saved", page: p, page_size: PAGE_SIZE });
      setData(res);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(page);
  }, [page, load]);

  useEffect(() => {
    if (data && data.items.length === 0 && data.total > 0 && page > 1) setPage(page - 1);
  }, [data, page]);

  function dropRow(job: JobOut) {
    setData((d) =>
      d ? { ...d, items: d.items.filter((j) => j.id !== job.id), total: Math.max(0, d.total - 1) } : d,
    );
  }

  function restoreRow(job: JobOut, index: number) {
    setData((d) => {
      if (!d || d.items.some((j) => j.id === job.id)) return d;
      const items = [...d.items];
      items.splice(Math.min(index, items.length), 0, job);
      return { ...d, items, total: d.total + 1 };
    });
  }

  function remove(job: JobOut) {
    const index = data?.items.findIndex((j) => j.id === job.id) ?? 0;
    dropRow(job);
    setAlert(null);
    setStrip({ text: `Removed ${job.title}.`, job });
    run(job.id, () => undoDecision(job.id)).catch((e: unknown) => {
      restoreRow(job, index);
      setStrip(null);
      setAlert({
        text: failText("Could not remove it.", e),
        retry: () => {
          setAlert(null);
          remove(job);
        },
      });
    });
  }

  function putBack(job: JobOut) {
    setStrip(null);
    setAlert(null);
    run(job.id, () => decideJob(job.id, "keep"))
      .then(() => load(pageRef.current))
      .catch((e: unknown) =>
        setAlert({
          text: failText("Could not undo.", e),
          retry: () => putBack(job),
        }),
      );
  }

  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const items = data?.items ?? [];

  function content() {
    if (error) {
      return (
        <div className="saved-block">
          <ErrorBox text={error} />
          <button type="button" className="btn-secondary" onClick={() => void load(page)}>
            Try again
          </button>
        </div>
      );
    }
    if (!data) return loading ? <Loading what="saved jobs" /> : null;
    if (items.length === 0 && total === 0) {
      return (
        <Empty
          hint="Keep a job on the Today page to save it here."
          action={
            <Link to="/" className="btn-secondary">
              Go to Today
            </Link>
          }
        >
          No saved jobs yet.
        </Empty>
      );
    }
    return (
      <div>
        <div className="ledger-head saved-ledger-head" aria-hidden="true">
          {COLUMNS.map((c, i) => (
            <span key={i}>{c}</span>
          ))}
        </div>
        <ul className="ledger saved-ledger" aria-busy={loading ? "true" : undefined}>
          {items.map((job) => (
            <li key={job.id}>
              <span>
                <TierTag tier={job.location_tier} compact />
              </span>
              <div className="saved-job">
                <Link to={`/jobs/${job.id}`} className="row-link saved-title">
                  {job.title}
                </Link>
                <div className="saved-job-line">
                  <span className="saved-company">{job.company_name}</span>
                  {job.status === "closed" && (
                    <Badge tone="slate" icon="minus-circle">
                      {labelOf(JOB_STATUS_LABEL, job.status)}
                    </Badge>
                  )}
                </div>
              </div>
              <span className="saved-cell">{placeOf(job)}</span>
              <span className="saved-cell num">{formatIstParts(job.decided_at).date}</span>
              <button type="button" className="btn-ghost btn-sm saved-remove" onClick={() => remove(job)}>
                Remove
                <span className="sr-only"> {job.title} from saved</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="saved-pager">
          <span>
            Page {page} of {pages}
          </span>
          <div>
            <button
              type="button"
              className="btn-secondary btn-sm"
              disabled={page <= 1 || loading}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn-secondary btn-sm"
              disabled={page >= pages || loading}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="pg-saved">
      <PageHeader
        back={
          <Link to="/" className="link">
            Back to Today
          </Link>
        }
        title="Saved jobs"
        meta={data && !error ? `${total} saved` : undefined}
      />
      <div className="saved-body">
        {content()}
        <UndoStrip
          text={strip?.text ?? null}
          onUndo={strip ? () => putBack(strip.job) : undefined}
          alert={alert?.text ?? null}
          onRetry={alert?.retry}
        />
      </div>
    </div>
  );
}
