import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listRuns, startRun } from "../api/client";
import type { RunOut, RunStatus } from "../api/types";
import { Badge, Empty, ErrorBox, Loading, errorText, formatDuration, formatIst } from "../components/ui";

export const RUN_TONE: Record<RunStatus, "green" | "amber" | "red" | "blue" | "slate"> = {
  running: "blue",
  ok: "green",
  partial: "amber",
  failed: "red",
  abandoned: "slate",
};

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

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Runs</h1>
      <section className="card flex flex-col gap-3 sm:flex-row sm:items-center">
        <button type="button" className="btn-primary" disabled={busy} onClick={runNow}>
          Run now
        </button>
        <label className="flex min-h-[44px] items-center gap-2 text-sm">
          <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
          Dry run (look, but save nothing)
        </label>
      </section>
      {startError && <ErrorBox text={startError} />}

      {loading && <Loading what="runs" />}
      {error && <ErrorBox text={error} />}
      {!loading && !error && runs && runs.length === 0 && <Empty>No runs yet. Press Run now to look for jobs.</Empty>}
      {runs && runs.length > 0 && (
        <ul className="space-y-3">
          {runs.map((r) => (
            <li key={r.id} className="card flex flex-col gap-1 sm:grid sm:grid-cols-[6rem_minmax(0,1.5fr)_5rem_minmax(0,2fr)] sm:items-center sm:gap-4">
              <div className="flex flex-wrap gap-1">
                <Badge tone={RUN_TONE[r.status]}>{r.status}</Badge>
                {r.dry_run && <Badge tone="slate">dry run</Badge>}
              </div>
              <Link to={`/runs/${r.id}`} className="text-indigo-700 underline dark:text-indigo-300">
                {formatIst(r.started_at)}
              </Link>
              <div className="text-sm">{formatDuration(r.duration_ms)}</div>
              <div className="text-sm text-slate-600 dark:text-slate-400">
                {r.trigger}: {r.totals.new} new, {r.totals.updated} updated, {r.totals.closed} closed, {r.totals.companies} companies
                {" "}({r.totals.companies_needs_check ?? 0} need a manual check, {r.totals.companies_failed} failed)
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
