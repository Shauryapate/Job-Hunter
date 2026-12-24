import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getRun } from "../api/client";
import type { AtsKindOut, RunCompanyLine, RunDetailOut } from "../api/types";
import { useAtsKinds } from "../components/atsKinds";
import { Icon, type IconName } from "../components/icons";
import { RUN_STATUS_LABEL, TRIGGER_LABEL, labelOf, sourceLabel } from "../components/labels";
import { errorWords, resultText } from "../components/reasons";
import { Badge, ErrorBox, ExternalLink, Loading, PageHeader, Skeleton, errorText, formatDuration, formatIst, safeHttpUrl } from "../components/ui";
import { RUN_ICON, RUN_TONE } from "./RunsPage";
import "./RunsPage.css";

export const POLL_MS = 3000;

const LINE_TONE: Record<RunCompanyLine["status"], "green" | "amber" | "red" | "slate"> = {
  ok: "green",
  needs_check: "amber",
  failed: "red",
  skipped: "slate",
};

const LINE_ICON: Record<RunCompanyLine["status"], IconName> = {
  ok: "check-circle",
  needs_check: "alert-triangle",
  failed: "cross-circle",
  skipped: "slash-circle",
};

function Result({ line, kinds }: { line: RunCompanyLine; kinds: readonly AtsKindOut[] }) {
  const link = line.status === "ok" ? null : safeHttpUrl(line.link);
  return (
    <>
      <Badge tone={LINE_TONE[line.status]} icon={LINE_ICON[line.status]}>
        {resultText(line, kinds)}
      </Badge>
      {link && (
        <>
          {" "}
          <ExternalLink url={link}>Open link</ExternalLink>
        </>
      )}
    </>
  );
}

function Stat({ label, value, alert = false }: { label: string; value: number; alert?: boolean }) {
  return (
    <div className="run-stat">
      <span className={`run-fig${alert && value > 0 ? " is-error" : ""}`}>{value}</span>
      <span className="run-stat-label">{label}</span>
    </div>
  );
}

function Count({ value, label }: { value: number; label: string }) {
  return (
    <td role="cell" className={`num${value === 0 ? " is-zero" : ""}`} data-label={label}>
      {value}
    </td>
  );
}

function DetailSkeleton() {
  return (
    <Skeleton className="runs-skeleton">
      <span className="skel skel-title" />
      <span className="skel" />
      <span className="skel" />
      <span className="skel" />
      <span className="skel" />
      <span className="skel" />
    </Skeleton>
  );
}

function CompanyLog({ companies, kinds }: { companies: RunCompanyLine[]; kinds: readonly AtsKindOut[] }) {
  return (
    <table className="table table-compact table-sticky run-log" role="table">
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" className="col-company">Company</th>
          <th role="columnheader" className="col-source">Source</th>
          <th role="columnheader" className="col-result">Result</th>
          <th role="columnheader" className="num col-num">Read</th>
          <th role="columnheader" className="num col-num">Kept</th>
          <th role="columnheader" className="num col-num">New</th>
          <th role="columnheader" className="num col-num">Closed</th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {companies.map((c) => (
          <tr role="row" key={c.slug}>
            <td role="cell" className="company">{c.slug}</td>
            <td role="cell" className="source">{c.kind ? sourceLabel(c.kind, kinds) : "-"}</td>
            <td role="cell" className="result">
              <Result line={c} kinds={kinds} />
            </td>
            <Count value={c.fetched} label="read" />
            <Count value={c.kept} label="kept" />
            <Count value={c.new} label="new" />
            <Count value={c.closed} label="closed" />
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function RunDetailPage({ pollMs = POLL_MS }: { pollMs?: number }) {
  const { id } = useParams();
  const [run, setRun] = useState<RunDetailOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const status = run?.status;
  // System names and feed kinds for the reasons; the log waits for them (or their failure).
  const kinds = useAtsKinds();

  // First load, and a new load when the id changes.
  useEffect(() => {
    let live = true;
    const num = Number(id);
    setLoading(true);
    setError(null);
    if (!Number.isInteger(num)) {
      setError("This run link is not valid.");
      setLoading(false);
      return;
    }
    getRun(num)
      .then((r) => live && setRun(r))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [id]);

  // Ask again while the run is running. Stops when the status changes.
  useEffect(() => {
    if (status !== "running") return;
    const num = Number(id);
    const timer = setInterval(() => {
      getRun(num)
        .then(setRun)
        .catch((e: unknown) => setError(errorText(e)));
    }, pollMs);
    return () => clearInterval(timer);
  }, [status, id, pollMs]);

  const back = (
    <Link to="/runs" className="link">
      Back to runs
    </Link>
  );
  const t = run?.totals;
  return (
    <div>
      {!run && <PageHeader title="Run" back={back} rule={false} />}
      {loading && (
        <>
          <Loading what="the run" />
          <DetailSkeleton />
        </>
      )}
      {error && <ErrorBox text={error} />}
      {run && t && (
        <>
          <PageHeader
            title={`Run ${run.id}`}
            back={back}
            tags={
              <>
                <Badge tone={RUN_TONE[run.status]} icon={RUN_ICON[run.status]}>
                  {labelOf(RUN_STATUS_LABEL, run.status)}
                </Badge>
                {run.dry_run && <span className="chip">dry run</span>}
                <span className="chip">{labelOf(TRIGGER_LABEL, run.trigger)}</span>
              </>
            }
            meta={
              <>
                <div>
                  {`Started ${formatIst(run.started_at)}${run.finished_at ? `, finished ${formatIst(run.finished_at)}` : ""}${run.duration_ms !== null ? ` (${formatDuration(run.duration_ms)})` : ""}`}
                </div>
                {run.only && run.only.length > 0 && <p className="run-only">Only: {run.only.join(", ")}</p>}
              </>
            }
            actions={
              run.status === "running" ? (
                <div className="run-notice">
                  <Icon name="spinner" />
                  <p role="status" style={{ margin: 0 }}>This run is still going. The page updates by itself.</p>
                </div>
              ) : undefined
            }
          />

          <section className="run-totals" aria-label="Totals">
            <Stat label="companies" value={t.companies} />
            <Stat label="failed" value={t.companies_failed} alert />
            <Stat label="need a manual check" value={t.companies_needs_check ?? 0} />
            <Stat label="read" value={t.fetched} />
            <Stat label="kept" value={t.kept} />
            <Stat label="new" value={t.new} />
            <Stat label="updated" value={t.updated} />
            <Stat label="closed" value={t.closed} />
            <Stat label="merged" value={t.merged} />
          </section>

          <div className="run-lists">
            <section>
              <h2 className="run-h2">By source</h2>
              {Object.keys(run.by_source).length === 0 ? (
                <p className="run-muted">Nothing yet.</p>
              ) : (
                <ul className="run-lines">
                  {Object.entries(run.by_source).map(([kind, c]) => (
                    <li key={kind}>
                      <span className="chip run-kind">{sourceLabel(kind, kinds ?? [])}</span>{` ${c.fetched} read, ${c.new} new, ${c.closed} closed`}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h2 className="run-h2">Errors</h2>
              {run.errors.length === 0 ? (
                <p className="run-muted">No errors.</p>
              ) : (
                <ul className="run-lines">
                  {run.errors.map((e, i) => (
                    <li key={`${i}-${e.kind}`} className="run-error">
                      <Icon name="cross-circle" />
                      <span>
                        {`${e.slug ?? "run"}: ${errorWords(e.kind, kinds ?? [])}`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <section>
            <h2 className="run-h2">Companies</h2>
            {run.companies.length === 0 ? (
              <p className="run-muted">No companies checked yet.</p>
            ) : kinds === undefined ? (
              <p className="run-muted">Loading the companies…</p>
            ) : (
              <CompanyLog companies={run.companies} kinds={kinds ?? []} />
            )}
          </section>
        </>
      )}
    </div>
  );
}
