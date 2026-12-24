import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listRuns, startRun } from "../api/client";
import type { RunOut, RunStatus } from "../api/types";
import { Icon, type IconName } from "../components/icons";
import { RUN_STATUS_LABEL, TRIGGER_LABEL, labelOf } from "../components/labels";
import { Badge, Empty, ErrorBox, Loading, PageHeader, Skeleton, errorText, formatDuration, formatIst } from "../components/ui";
import "./RunsPage.css";

export const RUN_TONE: Record<RunStatus, "green" | "amber" | "red" | "blue" | "slate"> = {
  running: "blue",
  ok: "green",
  partial: "amber",
  failed: "red",
  abandoned: "slate",
};

/** One icon shape per status, so no state rests on colour alone. */
export const RUN_ICON: Record<RunStatus, IconName> = {
  running: "spinner",
  ok: "check-circle",
  partial: "alert-triangle",
  failed: "cross-circle",
  abandoned: "slash-circle",
};

function RunsSkeleton() {
  return (
    <Skeleton className="runs-skeleton">
      {Array.from({ length: 6 }, (_, i) => (
        <span key={i} className="skel" />
      ))}
    </Skeleton>
  );
}

function RunRow({ r }: { r: RunOut }) {
  const t = r.totals;
  return (
    <tr role="row" className={r.status === "running" ? "is-current" : undefined}>
      <td role="cell" className="col-status">
        <span className="runs-status">
          <Badge tone={RUN_TONE[r.status]} icon={RUN_ICON[r.status]}>
            {labelOf(RUN_STATUS_LABEL, r.status)}
          </Badge>
          {r.dry_run && <span className="chip">dry run</span>}
        </span>
      </td>
      <td role="cell" className="col-start">
        <Link to={`/runs/${r.id}`} className="runs-link">
          {formatIst(r.started_at)}
        </Link>
      </td>
      <td role="cell" className="col-took">{formatDuration(r.duration_ms)}</td>
      <td role="cell" className="col-trigger">{labelOf(TRIGGER_LABEL, r.trigger)}</td>
      <td role="cell" className="col-result">
        {`${t.new} new, ${t.updated} updated, ${t.closed} closed, ${t.companies} companies (${t.companies_needs_check ?? 0} need a manual check, ${t.companies_failed} failed)`}
      </td>
    </tr>
  );
}

export default function RunsPage() {
  const navigate = useNavigate();
  const [runs, setRuns] = useState<RunOut[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [startError, setStartError] = useState<string | null>(null);
  const [dryRun, setDryRun] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    listRuns()
      .then((d) => live && setRuns(d))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, []);

  async function runNow() {
    setBusy(true);
    setStartError(null);
    try {
      const run = await startRun({ dry_run: dryRun });
      navigate(`/runs/${run.id}`);
    } catch (e) {
      setStartError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const actions = (
    <div className="runs-start">
      <label className="runs-check">
        <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
        Dry run (look, but save nothing)
      </label>
      <button type="button" className="btn-primary" disabled={busy} aria-busy={busy} onClick={runNow}>
        <Icon name={busy ? "spinner" : "play"} />
        Run now
      </button>
    </div>
  );

  return (
    <div>
      <PageHeader title="Runs" actions={actions} rule={false} />
      {startError && (
        <div className="runs-start-error">
          <ErrorBox text={startError} />
        </div>
      )}
      {loading && (
        <>
          <Loading what="runs" />
          <RunsSkeleton />
        </>
      )}
      {error && <ErrorBox text={error} />}
      {!loading && !error && runs && runs.length === 0 && <Empty>No runs yet. Press Run now to look for jobs.</Empty>}
      {runs && runs.length > 0 && (
        <table className="table table-hover runs-table" role="table">
          <thead role="rowgroup">
            <tr role="row">
              <th role="columnheader" className="col-status">Status</th>
              <th role="columnheader" className="col-start">Started</th>
              <th role="columnheader" className="col-took">Took</th>
              <th role="columnheader" className="col-trigger">Trigger</th>
              <th role="columnheader">Result</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {runs.map((r) => (
              <RunRow key={r.id} r={r} />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
