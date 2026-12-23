import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getRun } from "../api/client";
import type { RunCompanyLine, RunDetailOut } from "../api/types";
import { Icon, type IconName } from "../components/icons";
import { Badge, ErrorBox, ExternalLink, Loading, PageHeader, Skeleton, errorText, formatDuration, formatIst, safeHttpUrl } from "../components/ui";
import { RUN_ICON, RUN_TONE } from "./RunsPage";
import "./RunsPage.css";

export const POLL_MS = 3000;

const SYSTEM_NAMES: Record<string, string> = {
  workday: "Workday",
  smartrecruiters: "SmartRecruiters",
  keka: "Keka",
  darwinbox: "Darwinbox",
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
};

/** Why a person must look at the company, in plain words. */
const NEEDS_CHECK: Record<string, string> = {
  not_read_system: "jobs are on {system}, which JobHunter does not read.",
  needs_browser: "the page shows its jobs only with JavaScript, which JobHunter does not run.",
  no_jobs_found: "no jobs were found on the careers page.",
  login_required: "the site refused our robot or needs a login.",
  robots_disallowed: "the site's robots.txt does not allow JobHunter to read it.",
  crawl_delay_too_long: "the site asks robots to wait too long between requests.",
  board_not_found: "the job board was not found. Check the board name.",
  bad_url: "the careers link is not a valid web address.",
  not_public_host: "the careers link points to a private address.",
  denied_domain: "this site does not allow robots, so JobHunter never reads it.",
  too_large: "the page or job board is too big to read.",
};

/** What went wrong, in plain words. */
const FAILED: Record<string, string> = {
  timeout: "the site did not answer in time.",
  network: "the site could not be reached.",
  http_5xx: "the site had a server error.",
  http_404: "the page was not found.",
  rate_limited: "the site asked JobHunter to slow down.",
  host_circuit_open: "the site failed too many times in this run.",
  robots_unreachable: "the site's robots.txt could not be read.",
  internal: "a JobHunter bug. See the log.",
};

const SKIPPED: Record<string, string> = {
  no_source: "no careers link or job board is set.",
  run_page_cap: "the run reached its page limit.",
  run_time_limit: "the run reached its time limit.",
};

const PREFIX: Record<RunCompanyLine["status"], string> = {
  ok: "OK",
  needs_check: "Needs manual check",
  failed: "Failed",
  skipped: "Skipped",
};

const WORDS: Record<RunCompanyLine["status"], Record<string, string>> = {
  ok: {},
  needs_check: NEEDS_CHECK,
  failed: FAILED,
  skipped: SKIPPED,
};

function systemName(code: string): string {
  return SYSTEM_NAMES[code] ?? code;
}

/** The result of one company in plain words, for example
 * "Needs manual check: jobs are on Workday, which JobHunter does not read." */
export function resultText(line: RunCompanyLine): string {
  const prefix = PREFIX[line.status];
  if (!line.error_kind) return prefix;
  const words = WORDS[line.status][line.error_kind];
  if (!words) return `${prefix} (${line.error_kind})`;
  const system = line.detected ? systemName(line.detected) : "a hiring system";
  const text = `${prefix}: ${words.replace("{system}", system)}`;
  const named = line.detected && !words.includes("{system}");
  return named ? `${text} Hiring system found: ${system}.` : text;
}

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

function Result({ line }: { line: RunCompanyLine }) {
  const link = line.status === "ok" ? null : safeHttpUrl(line.link);
  return (
    <>
      <Badge tone={LINE_TONE[line.status]} icon={LINE_ICON[line.status]}>
        {resultText(line)}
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

function CompanyLog({ companies }: { companies: RunCompanyLine[] }) {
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
            <td role="cell" className="source">{c.kind ?? "-"}</td>
            <td role="cell" className="result">
              <Result line={c} />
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
                  {run.status}
                </Badge>
                {run.dry_run && <span className="chip">dry run</span>}
                <span className="chip">{run.trigger}</span>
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
                      <span className="chip run-kind">{kind}</span> {c.fetched} read, {c.new} new, {c.closed} closed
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
                        {e.slug ?? "run"}: {e.kind}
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
            ) : (
              <CompanyLog companies={run.companies} />
            )}
          </section>
        </>
      )}
    </div>
  );
}
