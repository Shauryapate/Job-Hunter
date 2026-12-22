import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getJob } from "../api/client";
import type { JobDetailOut } from "../api/types";
import { Badge, ErrorBox, ExternalLink, Loading, errorText, formatIst, safeHttpUrl } from "../components/ui";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 py-2 sm:flex-row sm:gap-4">
      <dt className="w-40 shrink-0 text-sm text-slate-500 dark:text-slate-400">{label}</dt>
      <dd className="min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

export default function JobDetailPage() {
  const { id } = useParams();
  const [job, setJob] = useState<JobDetailOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    const num = Number(id);
    setLoading(true);
    setError(null);
    if (!Number.isInteger(num)) {
      setError("This job link is not valid.");
      setLoading(false);
      return;
    }
    getJob(num)
      .then((j) => live && setJob(j))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [id]);

  return (
    <div className="space-y-4">
      <Link to="/jobs" className="text-sm text-indigo-700 underline dark:text-indigo-300">
        Back to jobs
      </Link>
      {loading && <Loading what="the job" />}
      {error && <ErrorBox text={error} />}
      {job && (
        <>
          <section className="card space-y-2">
            <h1 className="break-words text-2xl font-semibold">{job.title}</h1>
            <p className="text-slate-600 dark:text-slate-400">{job.company_name}</p>
            <div className="flex flex-wrap gap-2">
              <Badge tone={job.status === "open" ? "green" : "slate"}>{job.status}</Badge>
              {job.workplace !== "unknown" && <Badge tone="blue">{job.workplace}</Badge>}
              {job.location_tier !== null && <Badge tone="amber">Tier {job.location_tier}</Badge>}
            </div>
            <dl className="divide-y divide-slate-200 dark:divide-slate-800">
              <Row label="Cities">{job.cities.length > 0 ? job.cities.join(", ") : job.location_raw || "Not stated"}</Row>
              <Row label="Posted">{job.posted_at ? formatIst(job.posted_at) : "Not stated"}</Row>
              <Row label="First seen">{formatIst(job.first_seen_at)}</Row>
              <Row label="Last seen">{formatIst(job.last_seen_at)}</Row>
              {job.closed_at && <Row label="Closed">{formatIst(job.closed_at)}</Row>}
              <Row label="Apply">
                {safeHttpUrl(job.apply_url ?? job.url) ? (
                  <ExternalLink url={job.apply_url ?? job.url}>Apply link</ExternalLink>
                ) : (
                  "No apply link"
                )}
              </Row>
            </dl>
          </section>

          <section className="card">
            <h2 className="font-semibold">Sources</h2>
            <ul className="mt-2 space-y-2 text-sm">
              {job.sources.map((s) => (
                <li key={`${s.kind}-${s.source_key}`} className="flex flex-wrap items-center gap-2">
                  <span className="chip">{s.kind}</span>
                  {safeHttpUrl(s.url) ? <ExternalLink url={s.url}>Open posting</ExternalLink> : <span>No link</span>}
                  <span className="text-xs text-slate-500 dark:text-slate-400">last seen {formatIst(s.last_seen_at)}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="card grid gap-2 sm:grid-cols-2">
            <p className="rounded-lg bg-slate-100 p-3 text-sm dark:bg-slate-800">Score (Phase 2)</p>
            <p className="rounded-lg bg-slate-100 p-3 text-sm dark:bg-slate-800">Tailored resume (Phase 3)</p>
          </section>

          <section className="card">
            <h2 className="font-semibold">Description</h2>
            <div className="mt-2 break-words text-sm" style={{ whiteSpace: "pre-wrap" }}>
              {job.description_text}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
