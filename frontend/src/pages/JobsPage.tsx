import { useCallback, useEffect, useId, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { addManualJob, getMeta, listJobs } from "../api/client";
import type { AtsKindOut, DecisionFilter, JobOut, JobPage, JobQuery, ManualJobOut, MetaOut } from "../api/types";
import { DECISION_FILTER_OPTIONS, DecisionTag } from "../components/decisions";
import { Icon } from "../components/icons";
import { JOB_STATUS_LABEL, WORKPLACE_LABEL, labelOf, labelOptions, sourceLabel, sourceLabels } from "../components/labels";
import { Badge, Empty, ErrorBox, Loading, PageHeader, Skeleton, TierTag, errorText, formatIstParts } from "../components/ui";
import "./JobsPage.css";

const PAGE_SIZE = 25;
const WORKPLACE_OPTIONS = labelOptions(WORKPLACE_LABEL).filter((o) => o.value !== "unknown");

function JobRow({ job, kinds }: { job: JobOut; kinds: readonly AtsKindOut[] }) {
  const found = formatIstParts(job.first_seen_at);
  const closed = job.status === "closed";
  return (
    <li>
      <div className="cell-tier">
        <TierTag tier={job.location_tier} compact />
      </div>
      <div className="cell-job">
        <Link to={`/jobs/${job.id}`} className={closed ? "row-link job-title is-closed" : "row-link job-title"}>
          {job.title}
        </Link>
        <div className="job-line">
          <span className="job-company">{job.company_name}</span>
          {closed && (
            <Badge tone="slate" icon="minus-circle">
              {labelOf(JOB_STATUS_LABEL, job.status)}
            </Badge>
          )}
          <DecisionTag decision={job.decision} />
        </div>
      </div>
      <div className="cell-place">
        <span className="place-city">{job.cities.length > 0 ? job.cities.join(", ") : job.location_raw}</span>
        {job.workplace !== "unknown" && <span className="place-work">{labelOf(WORKPLACE_LABEL, job.workplace)}</span>}
      </div>
      <div className="cell-source">
        <span className="sr-only">Source </span>
        {sourceLabels(job.source_kinds, kinds)}
      </div>
      <div className="cell-found">
        <span className="found-word">Found </span>
        <time dateTime={job.first_seen_at}>{found.date}</time>
        <span className="found-time">{found.time}</span>
      </div>
    </li>
  );
}

function LedgerHead() {
  return (
    <div className="ledger-head" aria-hidden="true">
      <span>Tier</span>
      <span>Job</span>
      <span>Place</span>
      <span>Source</span>
      <span>Found</span>
    </div>
  );
}

function LedgerSkeleton() {
  return (
    <Skeleton className="jobs-skeleton">
      {Array.from({ length: 8 }, (_, i) => (
        <div key={i} className="skeleton-row">
          <span className="skel skel-tier" />
          <span className="skel-stack">
            <span className="skel" style={{ width: "62%" }} />
            <span className="skel" style={{ width: "34%" }} />
          </span>
          <span className="skel skel-cell" style={{ width: "70%" }} />
          <span className="skel skel-cell" style={{ width: "60%" }} />
          <span className="skel skel-cell" style={{ width: "75%" }} />
        </div>
      ))}
    </Skeleton>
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
  const uid = useId();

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
    <details className="add-panel">
      <summary className="btn-secondary">
        <Icon name="plus" />
        Add a job
      </summary>
      <form onSubmit={submit} className="well add-form">
        <div className="segmented" role="group" aria-label="How to add">
          <button type="button" aria-pressed={mode === "link"} onClick={() => setMode("link")}>
            From a link
          </button>
          <button type="button" aria-pressed={mode === "text"} onClick={() => setMode("text")}>
            Paste the text
          </button>
        </div>
        <div className="add-fields" data-mode={mode}>
          {mode === "text" && (
            <>
              <div className="field">
                <label className="label" htmlFor={`${uid}-title`}>
                  Job title
                </label>
                <input id={`${uid}-title`} className="input" required value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="field">
                <label className="label" htmlFor={`${uid}-company`}>
                  Company
                </label>
                <input id={`${uid}-company`} className="input" required value={company} onChange={(e) => setCompany(e.target.value)} />
              </div>
              <div className="field">
                <label className="label" htmlFor={`${uid}-location`}>
                  Location (optional)
                </label>
                <input id={`${uid}-location`} className="input" value={location} onChange={(e) => setLocation(e.target.value)} />
              </div>
            </>
          )}
          <div className="field">
            <label className="label" htmlFor={`${uid}-url`}>
              {mode === "link" ? "Link to the job" : "Link to the job (optional)"}
            </label>
            <input id={`${uid}-url`} className="input" type="url" required={mode === "link"} value={url} onChange={(e) => setUrl(e.target.value)} />
          </div>
          {mode === "text" && (
            <div className="field field-text">
              <label className="label" htmlFor={`${uid}-text`}>
                Job text
              </label>
              <textarea id={`${uid}-text`} className="input" required value={text} onChange={(e) => setText(e.target.value)} />
            </div>
          )}
        </div>
        <div className="add-actions">
          <button type="submit" className="btn-primary add-submit" disabled={busy} aria-busy={busy ? "true" : undefined}>
            {busy ? "Adding…" : "Add job"}
          </button>
          <div className="add-result">
            {error && <ErrorBox text={error} />}
            {added && (
              <p role="status" className="add-done">
                {added.merged ? "This job was already known. Details were merged. " : "Job added. "}
                <Link to={`/jobs/${added.id}`} className="link">
                  Open it
                </Link>
              </p>
            )}
          </div>
        </div>
      </form>
    </details>
  );
}

interface SelectProps {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  isSet: boolean;
}

function Select({ label, value, onChange, options, isSet }: SelectProps) {
  const id = useId();
  return (
    <div className="field">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <div className="select-wrap" data-active={isSet}>
        <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <Icon name="chevron-down" />
      </div>
    </div>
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
  const kinds = meta?.ats_kinds ?? [];
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const hasRows = !error && data !== null && data.items.length > 0;
  const status = filters.status ?? "open";

  return (
    <div className="jobs-page">
      <PageHeader title="Jobs" rule={false} disclosure={<AddJobPanel onAdded={() => setReloads((n) => n + 1)} />} />

      <form
        className="jobs-bar"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          change({ q: search.trim() });
        }}
      >
        <div className="search-row">
          <div className="input-search">
            <Icon name="search" />
            <input
              className="input"
              type="search"
              aria-label="Search jobs"
              placeholder="Search title or company"
              value={search}
              data-active={Boolean(filters.q)}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <button type="submit" className="btn-secondary">
            Search
          </button>
        </div>
        <div className="filter-grid">
          <Select
            label="Status"
            value={status}
            isSet={status !== "open"}
            onChange={(v) => change({ status: v as JobQuery["status"] })}
            options={[
              ...labelOptions(JOB_STATUS_LABEL),
              { value: "all", label: "All" },
            ]}
          />
          <Select
            label="Decision"
            value={filters.decision ?? ""}
            isSet={Boolean(filters.decision)}
            onChange={(v) => change({ decision: v as DecisionFilter })}
            options={DECISION_FILTER_OPTIONS}
          />
          <Select label="Source" value={filters.source ?? ""} isSet={Boolean(filters.source)} onChange={(v) => change({ source: v })} options={[{ value: "", label: "Any source" }, ...(meta?.source_kinds ?? []).map((k) => ({ value: k, label: sourceLabel(k, kinds) }))]} />
          <Select label="City" value={filters.city ?? ""} isSet={Boolean(filters.city)} onChange={(v) => change({ city: v })} options={[{ value: "", label: "Any city" }, ...(meta?.cities ?? []).map((c) => ({ value: c, label: c }))]} />
          <Select
            label="Workplace"
            value={filters.workplace ?? ""}
            isSet={Boolean(filters.workplace)}
            onChange={(v) => change({ workplace: v as JobQuery["workplace"] })}
            options={[{ value: "", label: "Any workplace" }, ...WORKPLACE_OPTIONS]}
          />
          <Select
            label="Role family"
            value={filters.family ?? ""}
            isSet={Boolean(filters.family)}
            onChange={(v) => change({ family: v })}
            options={[{ value: "", label: "Any role" }, ...(meta?.families ?? []).map((f) => ({ value: f.key, label: f.label }))]}
          />
        </div>
      </form>

      <div className="results-bar">
        {hasRows && <p className="results-count">{data.total} jobs</p>}
        {loading && <Loading what="jobs" />}
      </div>

      {loading && !data && !error && <LedgerSkeleton />}
      {error && <ErrorBox text={error} />}
      {!loading && !error && data && data.items.length === 0 && (
        <Empty>No jobs match. Change the filters, or start a run on the Runs page.</Empty>
      )}
      {hasRows && (
        <>
          <LedgerHead />
          <ul className="ledger jobs-ledger" aria-busy={loading ? "true" : undefined}>
            {data.items.map((j) => (
              <JobRow key={j.id} job={j} kinds={kinds} />
            ))}
          </ul>
          <nav aria-label="Pages" className="pager">
            <span className="pager-text">
              Page {page} of {pages}
            </span>
            <div className="pager-keys">
              <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <button type="button" className="btn-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                Next
              </button>
            </div>
          </nav>
        </>
      )}
    </div>
  );
}
