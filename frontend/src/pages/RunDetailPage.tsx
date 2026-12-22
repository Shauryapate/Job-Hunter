import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getRun } from "../api/client";
import type { RunCompanyLine, RunDetailOut } from "../api/types";
import { Badge, ErrorBox, ExternalLink, Loading, errorText, formatDuration, formatIst, safeHttpUrl } from "../components/ui";
import { RUN_TONE } from "./RunsPage";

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

function Result({ line }: { line: RunCompanyLine }) {
  const link = line.status === "ok" ? null : safeHttpUrl(line.link);
  return (
    <>
      {resultText(line)}
      {link && (
        <>
          {" "}
          <ExternalLink url={link}>Open link</ExternalLink>
        </>
      )}
    </>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg bg-slate-100 p-3 dark:bg-slate-800">
      <div className="text-xl font-semibold">{value}</div>
      <div className="text-xs text-slate-600 dark:text-slate-400">{label}</div>
    </div>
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

  const t = run?.totals;
  return (
    <div className="space-y-4">
      <Link to="/runs" className="text-sm text-indigo-700 underline dark:text-indigo-300">
        Back to runs
      </Link>
      {loading && <Loading what="the run" />}
      {error && <ErrorBox text={error} />}
      {run && t && (
        <>
          <section className="card space-y-2">
            <h1 className="text-2xl font-semibold">Run {run.id}</h1>
            <div className="flex flex-wrap gap-2">
              <Badge tone={RUN_TONE[run.status]}>{run.status}</Badge>
              {run.dry_run && <Badge tone="slate">dry run</Badge>}
              <Badge tone="slate">{run.trigger}</Badge>
            </div>
            {run.status === "running" && <p role="status" className="text-sm">This run is still going. The page updates by itself.</p>}
            <p className="text-sm text-slate-600 dark:text-slate-400">
              Started {formatIst(run.started_at)}
              {run.finished_at ? `, finished ${formatIst(run.finished_at)}` : ""}
              {run.duration_ms !== null ? ` (${formatDuration(run.duration_ms)})` : ""}
            </p>
            {run.only && run.only.length > 0 && <p className="text-sm">Only: {run.only.join(", ")}</p>}
          </section>

          <section className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Totals">
            <Stat label="companies" value={t.companies} />
            <Stat label="read" value={t.fetched} />
            <Stat label="kept" value={t.kept} />
            <Stat label="new" value={t.new} />
            <Stat label="updated" value={t.updated} />
            <Stat label="closed" value={t.closed} />
            <Stat label="merged" value={t.merged} />
            <Stat label="need a manual check" value={t.companies_needs_check ?? 0} />
            <Stat label="failed" value={t.companies_failed} />
          </section>

          <section className="card">
            <h2 className="font-semibold">By source</h2>
            {Object.keys(run.by_source).length === 0 ? (
              <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">Nothing yet.</p>
            ) : (
              <ul className="mt-2 space-y-1 text-sm">
                {Object.entries(run.by_source).map(([kind, c]) => (
                  <li key={kind}>
                    <span className="chip">{kind}</span> {c.fetched} read, {c.new} new, {c.closed} closed
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card">
            <h2 className="font-semibold">Companies</h2>
            {run.companies.length === 0 ? (
              <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">No companies checked yet.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-slate-500 dark:text-slate-400">
                    <tr>
                      <th className="py-1 pr-2">Company</th>
                      <th className="pr-2">Source</th>
                      <th className="pr-2">Result</th>
                      <th className="pr-2">Read</th>
                      <th className="pr-2">Kept</th>
                      <th className="pr-2">New</th>
                      <th>Closed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {run.companies.map((c) => (
                      <tr key={c.slug} className="border-t border-slate-200 dark:border-slate-800">
                        <td className="py-1 pr-2">{c.slug}</td>
                        <td className="pr-2">{c.kind ?? "-"}</td>
                        <td className="pr-2">
                          <Result line={c} />
                        </td>
                        <td className="pr-2">{c.fetched}</td>
                        <td className="pr-2">{c.kept}</td>
                        <td className="pr-2">{c.new}</td>
                        <td>{c.closed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <h2 className="font-semibold">Errors</h2>
            {run.errors.length === 0 ? (
              <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">No errors.</p>
            ) : (
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                {run.errors.map((e, i) => (
                  <li key={`${i}-${e.kind}`}>
                    {e.slug ?? "run"}: {e.kind}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
