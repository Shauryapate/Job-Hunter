import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { addCompany, listCompanies, patchCompany, startRun } from "../api/client";
import type { CheckStatus, CompanyOut, CompanyPatch, Watch } from "../api/types";
import { Badge, Empty, ErrorBox, ExternalLink, Loading, errorText, formatIst } from "../components/ui";

const CHECK_LABEL: Record<CheckStatus, string> = {
  unverified: "not checked yet",
  verified: "verified",
  needs_manual_check: "needs manual check",
  failed: "failed",
};
const CHECK_TONE: Record<CheckStatus, "slate" | "green" | "amber" | "red"> = {
  unverified: "slate",
  verified: "green",
  needs_manual_check: "amber",
  failed: "red",
};
const WATCH_TONE: Record<Watch, "green" | "amber" | "slate"> = { active: "green", paused: "amber", removed: "slate" };

function EditForm({ company, onSave, onCancel, busy }: { company: CompanyOut; onSave: (p: CompanyPatch) => void; onCancel: () => void; busy: boolean }) {
  const [careers, setCareers] = useState(company.careers_url ?? "");
  const [ats, setAts] = useState(company.ats ?? "");
  const [token, setToken] = useState(company.ats_token ?? "");
  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ careers_url: careers.trim(), ats: ats.trim(), ats_token: token.trim() });
      }}
    >
      <label className="block text-sm">
        Careers link
        <input className="input mt-1" type="url" value={careers} onChange={(e) => setCareers(e.target.value)} />
      </label>
      <label className="block text-sm">
        Hiring system
        <select className="input mt-1" value={ats} onChange={(e) => setAts(e.target.value)}>
          <option value="">None</option>
          <option value="greenhouse">Greenhouse</option>
          <option value="lever">Lever</option>
          <option value="ashby">Ashby</option>
        </select>
      </label>
      <label className="block text-sm">
        Board token
        <input className="input mt-1" value={token} onChange={(e) => setToken(e.target.value)} />
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <button type="submit" className="btn-primary" disabled={busy}>
          Save
        </button>
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

interface RowProps {
  company: CompanyOut;
  busy: boolean;
  onPatch: (c: CompanyOut, p: CompanyPatch) => void;
  onCheck: (c: CompanyOut) => void;
}

function CompanyRow({ company: c, busy, onPatch, onCheck }: RowProps) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  return (
    <li className="card">
      <div className="flex flex-col gap-2 sm:grid sm:grid-cols-[minmax(0,2fr)_minmax(0,1.5fr)_5rem_minmax(0,1.5fr)] sm:items-center sm:gap-4">
        <div className="min-w-0">
          <div className="break-words font-medium">{c.name}</div>
          <div className="text-sm">
            {c.careers_url ? <ExternalLink url={c.careers_url}>Careers page</ExternalLink> : <span className="text-slate-500">No careers link</span>}
          </div>
        </div>
        <div className="flex flex-wrap gap-1">
          <Badge tone={WATCH_TONE[c.watch]}>{c.watch}</Badge>
          <Badge tone={CHECK_TONE[c.check_status]}>{CHECK_LABEL[c.check_status]}</Badge>
          {c.ats && <span className="chip">{c.ats}</span>}
        </div>
        <div className="text-sm">{c.open_jobs} open</div>
        <div className="text-xs text-slate-500 dark:text-slate-400">
          {c.last_checked_at ? `Checked ${formatIst(c.last_checked_at)}` : "Never checked"}
          {c.last_error_kind ? ` (${c.last_error_kind})` : ""}
        </div>
      </div>

      {!confirming && !editing && (
        <div className="mt-3 flex flex-wrap gap-2">
          {c.watch === "active" && (
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => onPatch(c, { watch: "paused" })}>
              Pause
            </button>
          )}
          {c.watch === "paused" && (
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => onPatch(c, { watch: "active" })}>
              Resume
            </button>
          )}
          {c.watch === "removed" && (
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => onPatch(c, { watch: "active" })}>
              Restore
            </button>
          )}
          {c.watch !== "removed" && (
            <>
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => onCheck(c)}>
                Check now
              </button>
              <button type="button" className="btn-secondary" onClick={() => setEditing(true)}>
                Edit
              </button>
              <button type="button" className="btn-danger" onClick={() => setConfirming(true)}>
                Remove
              </button>
            </>
          )}
        </div>
      )}
      {confirming && (
        <div role="alertdialog" aria-label={`Remove ${c.name}`} className="mt-3 space-y-2">
          <p className="text-sm">Remove {c.name} from the watchlist? You can restore it later.</p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <button
              type="button"
              className="btn-danger"
              disabled={busy}
              onClick={() => {
                setConfirming(false);
                onPatch(c, { watch: "removed" });
              }}
            >
              Yes, remove
            </button>
            <button type="button" className="btn-secondary" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </div>
        </div>
      )}
      {editing && (
        <EditForm
          company={c}
          busy={busy}
          onCancel={() => setEditing(false)}
          onSave={(p) => {
            setEditing(false);
            onPatch(c, p);
          }}
        />
      )}
    </li>
  );
}

function AddCompany({ onAdded }: { onAdded: () => void }) {
  const [name, setName] = useState("");
  const [careers, setCareers] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addCompany({ name: name.trim(), ...(careers.trim() ? { careers_url: careers.trim() } : {}) });
      setName("");
      setCareers("");
      onAdded();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="card">
      <summary className="cursor-pointer font-medium">Add company</summary>
      <form onSubmit={submit} className="mt-4 space-y-3">
        <label className="block text-sm">
          Company name
          <input className="input mt-1" required value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block text-sm">
          Careers link (optional)
          <input className="input mt-1" type="url" value={careers} onChange={(e) => setCareers(e.target.value)} />
        </label>
        <button type="submit" className="btn-primary" disabled={busy}>
          Add company
        </button>
        {error && <ErrorBox text={error} />}
      </form>
    </details>
  );
}

export default function CompaniesPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState<CompanyOut[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [watch, setWatch] = useState<Watch | "">("");
  const [check, setCheck] = useState<CheckStatus | "">("");
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    listCompanies({
      ...(query ? { q: query } : {}),
      ...(watch ? { watch } : {}),
      ...(check ? { check_status: check } : {}),
    })
      .then((d) => live && setItems(d))
      .catch((e: unknown) => live && setError(errorText(e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [query, watch, check, reloads]);

  const reload = () => setReloads((n) => n + 1);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
    } catch (e) {
      setActionError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const onPatch = (c: CompanyOut, p: CompanyPatch) =>
    act(async () => {
      await patchCompany(c.id, p);
      reload();
    });
  const onCheck = (c: CompanyOut) =>
    act(async () => {
      const run = await startRun({ only: [c.slug] });
      navigate(`/runs/${run.id}`);
    });

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Companies</h1>
      <AddCompany onAdded={reload} />
      <form
        className="card grid gap-3 sm:grid-cols-3"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
        }}
      >
        <div className="flex gap-2">
          <input className="input" type="search" aria-label="Search companies" placeholder="Search by name" value={q} onChange={(e) => setQ(e.target.value)} />
          <button type="submit" className="btn-primary">
            Search
          </button>
        </div>
        <label className="block text-sm">
          Watch
          <select className="input mt-1" value={watch} onChange={(e) => setWatch(e.target.value as Watch | "")}>
            <option value="">All except removed</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="removed">Removed</option>
          </select>
        </label>
        <label className="block text-sm">
          Check status
          <select className="input mt-1" value={check} onChange={(e) => setCheck(e.target.value as CheckStatus | "")}>
            <option value="">Any</option>
            <option value="unverified">Not checked yet</option>
            <option value="verified">Verified</option>
            <option value="needs_manual_check">Needs manual check</option>
            <option value="failed">Failed</option>
          </select>
        </label>
      </form>

      {loading && <Loading what="companies" />}
      {error && <ErrorBox text={error} />}
      {actionError && <ErrorBox text={actionError} />}
      {!loading && !error && items && items.length === 0 && <Empty>No companies match.</Empty>}
      {!error && items && items.length > 0 && (
        <ul className="space-y-3">
          {items.map((c) => (
            <CompanyRow key={c.id} company={c} busy={busy} onPatch={onPatch} onCheck={onCheck} />
          ))}
        </ul>
      )}
    </div>
  );
}
