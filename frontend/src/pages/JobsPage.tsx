import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { addManualJob, getMeta, listJobs } from "../api/client";
import type { JobOut, JobPage, JobQuery, ManualJobOut, MetaOut } from "../api/types";
import { Badge, Empty, ErrorBox, Loading, errorText, formatIst } from "../components/ui";

const PAGE_SIZE = 25;
const WORKPLACES = ["remote", "hybrid", "onsite"] as const;

function JobRow({ job }: { job: JobOut }) {
  return (
    <li className="card flex flex-col gap-1 sm:grid sm:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_minmax(0,1.2fr)_8rem] sm:items-center sm:gap-4">
      <div className="min-w-0">
        <Link to={`/jobs/${job.id}`} className="break-words font-medium text-indigo-700 underline dark:text-indigo-300">
          {job.title}
        </Link>
        <div className="text-sm text-slate-600 dark:text-slate-400">{job.company_name}</div>
      </div>
      <div className="break-words text-sm">{job.cities.length > 0 ? job.cities.join(", ") : job.location_raw}</div>
      <div className="flex flex-wrap gap-1">
        {job.workplace !== "unknown" && <Badge tone="blue">{job.workplace}</Badge>}
        {job.status === "closed" && <Badge tone="slate">closed</Badge>}
        {job.source_kinds.map((k) => (
          <span key={k} className="chip">
            {k}
          </span>
        ))}
      </div>
      <div className="text-xs text-slate-500 dark:text-slate-400">Found {formatIst(job.first_seen_at)}</div>
    </li>
  );
}

function AddJobPanel({ onAdded }: { onAdded: () => void }) {
  const [mode, setMode] = useState<"link" | "text">("link");
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<ManualJobOut | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setAdded(null);
    try {
      const body =
        mode === "link"
          ? { url: url.trim() }
          : {
              title: title.trim(),
              company: company.trim(),
              text,
              ...(location.trim() ? { location: location.trim() } : {}),
              ...(url.trim() ? { url: url.trim() } : {}),
            };
      setAdded(await addManualJob(body));
      onAdded();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="card">
      <summary className="cursor-pointer font-medium">Add a job</summary>
      <form onSubmit={submit} className="mt-4 space-y-3">
        <div className="flex gap-2" role="group" aria-label="How to add">
          <button type="button" className={mode === "link" ? "btn-primary" : "btn-secondary"} aria-pressed={mode === "link"} onClick={() => setMode("link")}>
            From a link
          </button>
          <button type="button" className={mode === "text" ? "btn-primary" : "btn-secondary"} aria-pressed={mode === "text"} onClick={() => setMode("text")}>
            Paste the text
          </button>
        </div>
        {mode === "text" && (
          <>
            <label className="block text-sm">
              Job title
              <input className="input mt-1" required value={title} onChange={(e) => setTitle(e.target.value)} />
            </label>
            <label className="block text-sm">
              Company
              <input className="input mt-1" required value={company} onChange={(e) => setCompany(e.target.value)} />
            </label>
            <label className="block text-sm">
              Location (optional)
              <input className="input mt-1" value={location} onChange={(e) => setLocation(e.target.value)} />
            </label>
            <label className="block text-sm">
              Job text
              <textarea className="input mt-1 min-h-[160px]" required value={text} onChange={(e) => setText(e.target.value)} />
            </label>
          </>
        )}
        <label className="block text-sm">
          {mode === "link" ? "Link to the job" : "Link to the job (optional)"}
          <input className="input mt-1" type="url" required={mode === "link"} value={url} onChange={(e) => setUrl(e.target.value)} />
        </label>
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "Adding..." : "Add job"}
        </button>
        {error && <ErrorBox text={error} />}
        {added && (
          <p role="status" className="text-sm">
            {added.merged ? "This job was already known. Details were merged. " : "Job added. "}
            <Link to={`/jobs/${added.id}`} className="text-indigo-700 underline dark:text-indigo-300">
              Open it
            </Link>
          </p>
        )}
      </form>
    </details>
  );
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[] }) {
  return (
    <label className="block text-sm">
      {label}
      <select className="input mt-1" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function JobsPage() {
  const [filters, setFilters] = useState<JobQuery>({ status: "open" });
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [meta, setMeta] = useState<MetaOut | null>(null);
  const [data, setData] = useState<JobPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    getMeta().then(setMeta).catch(() => setMeta(null));
  }, []);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    listJobs({ ...filters, page, page_size: PAGE_SIZE })
      .then((d) => live && setData(d))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [filters, page, reloads]);

  const change = useCallback((patch: JobQuery) => {
    setFilters((f) => ({ ...f, ...patch }));
    setPage(1);
  }, []);
  const opts = (items: string[], all: string) => [{ value: "", label: all }, ...items.map((i) => ({ value: i, label: i }))];
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Jobs</h1>

      <AddJobPanel onAdded={() => setReloads((n) => n + 1)} />

      <form
        className="card space-y-3"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          change({ q: search.trim() });
        }}
      >
        <div className="flex gap-2">
          <input className="input" type="search" aria-label="Search jobs" placeholder="Search title or company" value={search} onChange={(e) => setSearch(e.target.value)} />
          <button type="submit" className="btn-primary">
            Search
          </button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Select
            label="Status"
            value={filters.status ?? "open"}
            onChange={(v) => change({ status: v as JobQuery["status"] })}
            options={[
              { value: "open", label: "Open" },
              { value: "closed", label: "Closed" },
              { value: "all", label: "All" },
            ]}
          />
          <Select label="Source" value={filters.source ?? ""} onChange={(v) => change({ source: v })} options={opts(meta?.source_kinds ?? [], "Any source")} />
          <Select label="City" value={filters.city ?? ""} onChange={(v) => change({ city: v })} options={opts(meta?.cities ?? [], "Any city")} />
          <Select
            label="Workplace"
            value={filters.workplace ?? ""}
            onChange={(v) => change({ workplace: v as JobQuery["workplace"] })}
            options={opts([...WORKPLACES], "Any workplace")}
          />
          <Select
            label="Role family"
            value={filters.family ?? ""}
            onChange={(v) => change({ family: v })}
            options={[{ value: "", label: "Any role" }, ...(meta?.families ?? []).map((f) => ({ value: f.key, label: f.label }))]}
          />
        </div>
      </form>

      {loading && <Loading what="jobs" />}
      {error && <ErrorBox text={error} />}
      {!loading && !error && data && data.items.length === 0 && (
        <Empty>No jobs match. Change the filters, or start a run on the Runs page.</Empty>
      )}
      {!error && data && data.items.length > 0 && (
        <>
          <p className="text-sm text-slate-600 dark:text-slate-400">{data.total} jobs</p>
          <ul className="space-y-3">
            {data.items.map((j) => (
              <JobRow key={j.id} job={j} />
            ))}
          </ul>
          <nav aria-label="Pages" className="flex items-center justify-between gap-3">
            <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span className="text-sm">
              Page {page} of {pages}
            </span>
            <button type="button" className="btn-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </nav>
        </>
      )}
    </div>
  );
}
