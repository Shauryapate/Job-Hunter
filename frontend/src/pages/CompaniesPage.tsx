import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { addCompany, listCompanies, patchCompany, startRun } from "../api/client";
import type { CheckStatus, CompanyOut, CompanyPatch, Watch } from "../api/types";
import { Icon, type IconName } from "../components/icons";
import { Badge, Empty, ErrorBox, ExternalLink, Loading, PageHeader, Skeleton, errorText, formatIst } from "../components/ui";
import "./CompaniesPage.css";

type Tone = "slate" | "green" | "amber" | "red";

const CHECK_LABEL: Record<CheckStatus, string> = {
  unverified: "not checked yet",
  verified: "verified",
  needs_manual_check: "needs manual check",
  failed: "failed",
};
const CHECK_TONE: Record<CheckStatus, Tone> = {
  unverified: "slate",
  verified: "green",
  needs_manual_check: "amber",
  failed: "red",
};
const CHECK_ICON: Record<CheckStatus, IconName> = {
  unverified: "dashed-circle",
  verified: "check-circle",
  needs_manual_check: "alert-triangle",
  failed: "cross-circle",
};
const WATCH_ICON: Record<Watch, IconName> = { active: "eye", paused: "pause", removed: "eye-off" };

function SelectField({ id, label, value, onChange, active, children }: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  active?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="field">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <div className="select-wrap" data-active={active ? "true" : undefined}>
        <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
          {children}
        </select>
        <Icon name="chevron-down" />
      </div>
    </div>
  );
}

function EditForm({ company, onSave, onCancel, busy }: { company: CompanyOut; onSave: (p: CompanyPatch) => void; onCancel: () => void; busy: boolean }) {
  const [careers, setCareers] = useState(company.careers_url ?? "");
  const [ats, setAts] = useState(company.ats ?? "");
  const [token, setToken] = useState(company.ats_token ?? "");
  const id = (part: string) => `co-${company.id}-${part}`;
  return (
    <form
      className="co-edit"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ careers_url: careers.trim(), ats: ats.trim(), ats_token: token.trim() });
      }}
    >
      <div className="field co-edit-careers">
        <label className="label" htmlFor={id("careers")}>
          Careers link
        </label>
        <input id={id("careers")} className="input" type="url" value={careers} onChange={(e) => setCareers(e.target.value)} />
      </div>
      <SelectField id={id("ats")} label="Hiring system" value={ats} onChange={setAts}>
        <option value="">None</option>
        <option value="greenhouse">Greenhouse</option>
        <option value="lever">Lever</option>
        <option value="ashby">Ashby</option>
      </SelectField>
      <div className="field">
        <label className="label" htmlFor={id("token")}>
          Board token
        </label>
        <input id={id("token")} className="input co-mono" value={token} onChange={(e) => setToken(e.target.value)} />
      </div>
      <div className="co-edit-actions">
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

function CompanyActions({ c, busy, nameId, onPatch, onCheck, onEdit, onRemove }: {
  c: CompanyOut;
  busy: boolean;
  nameId: string;
  onPatch: RowProps["onPatch"];
  onCheck: RowProps["onCheck"];
  onEdit: () => void;
  onRemove: () => void;
}) {
  if (c.watch === "removed") {
    return (
      <button type="button" className="btn-secondary btn-sm" aria-describedby={nameId} disabled={busy} onClick={() => onPatch(c, { watch: "active" })}>
        Restore
      </button>
    );
  }
  const toggle: Watch = c.watch === "active" ? "paused" : "active";
  return (
    <>
      <button type="button" className="btn-secondary btn-sm" aria-describedby={nameId} disabled={busy} onClick={() => onCheck(c)}>
        Check now
      </button>
      <button type="button" className="btn-ghost btn-sm" aria-describedby={nameId} onClick={onEdit}>
        Edit
      </button>
      <button type="button" className="btn-ghost btn-sm" aria-describedby={nameId} disabled={busy} onClick={() => onPatch(c, { watch: toggle })}>
        {c.watch === "active" ? "Pause" : "Resume"}
      </button>
      <button type="button" className="btn-ghost btn-sm" aria-describedby={nameId} onClick={onRemove}>
        Remove
      </button>
    </>
  );
}

function CompanyRow({ company: c, busy, onPatch, onCheck }: RowProps) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const nameId = `co-name-${c.id}`;
  const open = editing || confirming;
  return (
    <tbody role="rowgroup" className={`co-body${editing ? " is-editing" : ""}${open ? " has-extra" : ""}`}>
      <tr role="row" className={`co-main${editing ? " is-current" : ""}`}>
        <td role="cell" className="co-name-cell">
          <div className="co-name" id={nameId}>
            {c.name}
          </div>
          <div className="co-sub">
            {c.careers_url ? <ExternalLink url={c.careers_url}>Careers page</ExternalLink> : <span className="co-none">No careers link</span>}
            {c.ats && <span className="chip">{c.ats}</span>}
          </div>
        </td>
        <td role="cell" data-label="Watch" className="co-watch" data-watch={c.watch}>
          <div>
            <Badge tone="slate" icon={WATCH_ICON[c.watch]}>
              {c.watch}
            </Badge>
          </div>
        </td>
        <td role="cell" data-label="Check status" className="co-check">
          <div>
            <Badge tone={CHECK_TONE[c.check_status]} icon={CHECK_ICON[c.check_status]}>
              {CHECK_LABEL[c.check_status]}
            </Badge>
            <div className="co-when">
              <span>{c.last_checked_at ? `Checked ${formatIst(c.last_checked_at)}` : "Never checked"}</span>
              {c.last_error_kind && <span className="co-kind">{c.last_error_kind}</span>}
            </div>
          </div>
        </td>
        <td role="cell" className="num co-jobs" data-empty={c.open_jobs === 0 ? "true" : undefined}>
          {`${c.open_jobs} open`}
        </td>
        <td role="cell" className="co-acts">
          {!open && (
            <div className="co-actions">
              <CompanyActions
                c={c}
                busy={busy}
                nameId={nameId}
                onPatch={onPatch}
                onCheck={onCheck}
                onEdit={() => setEditing(true)}
                onRemove={() => setConfirming(true)}
              />
            </div>
          )}
        </td>
      </tr>
      {confirming && (
        <tr role="row" className="co-extra">
          <td role="cell" colSpan={5}>
            <div role="alertdialog" aria-label={`Remove ${c.name}`} className="confirm-row">
              <p>Remove {c.name} from the watchlist? You can restore it later.</p>
              <div>
                <button
                  type="button"
                  className="btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => {
                    setConfirming(false);
                    onPatch(c, { watch: "removed" });
                  }}
                >
                  Yes, remove
                </button>
                <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirming(false)}>
                  Keep it
                </button>
              </div>
            </div>
          </td>
        </tr>
      )}
      {editing && (
        <tr role="row" className="co-extra is-current">
          <td role="cell" colSpan={5}>
            <EditForm
              company={c}
              busy={busy}
              onCancel={() => setEditing(false)}
              onSave={(p) => {
                setEditing(false);
                onPatch(c, p);
              }}
            />
          </td>
        </tr>
      )}
    </tbody>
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
    <details className="co-add">
      <summary className="btn-secondary">
        <Icon name="plus" />
        Add company
      </summary>
      <form onSubmit={submit} className="well co-add-form">
        <div className="co-add-grid">
          <div className="field">
            <label className="label" htmlFor="co-add-name">
              Company name
            </label>
            <input id="co-add-name" className="input" required value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="field">
            <label className="label" htmlFor="co-add-careers">
              Careers link (optional)
            </label>
            <input id="co-add-careers" className="input" type="url" value={careers} onChange={(e) => setCareers(e.target.value)} />
          </div>
          <button type="submit" className="btn-primary co-add-submit" disabled={busy} aria-busy={busy || undefined}>
            {busy && <Icon name="spinner" />}
            Add company
          </button>
        </div>
        <div className="field-msg">{error && <ErrorBox text={error} />}</div>
      </form>
    </details>
  );
}

const SKELETON_WIDTHS = [62, 48, 70, 54, 66, 44, 58, 50];

function CompaniesSkeleton() {
  return (
    <Skeleton className="co-skeleton">
      {SKELETON_WIDTHS.map((w, i) => (
        <div key={i} className="co-skel-row">
          <span className="skel" style={{ width: `${w}%` }} />
          <span className="skel" style={{ width: "45%" }} />
          <span className="skel co-skel-short" />
        </div>
      ))}
    </Skeleton>
  );
}

function resultsLine(items: CompanyOut[]): string {
  const failed = items.filter((c) => c.check_status === "failed").length;
  const manual = items.filter((c) => c.check_status === "needs_manual_check").length;
  const parts = [
    failed > 0 ? `${failed} failed` : "",
    manual > 0 ? `${manual} ${manual === 1 ? "needs" : "need"} a manual check` : "",
  ].filter(Boolean);
  const count = `${items.length} ${items.length === 1 ? "company" : "companies"}.`;
  return parts.length > 0 ? `${count} ${parts.join(", ")}.` : count;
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
    <div className="co-page">
      <PageHeader title="Companies" rule={false} disclosure={<AddCompany onAdded={reload} />} />
      <form
        className="toolbar co-toolbar"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(q.trim());
        }}
      >
        <div className="co-search">
          <div className="input-search">
            <Icon name="search" />
            <input
              className="input"
              type="search"
              aria-label="Search companies"
              placeholder="Search by name"
              data-active={query ? "true" : undefined}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <button type="submit" className="btn-secondary">
            Search
          </button>
        </div>
        <SelectField id="co-watch" label="Watch" value={watch} active={watch !== ""} onChange={(v) => setWatch(v as Watch | "")}>
          <option value="">All except removed</option>
          <option value="active">Active</option>
          <option value="paused">Paused</option>
          <option value="removed">Removed</option>
        </SelectField>
        <SelectField id="co-check" label="Check status" value={check} active={check !== ""} onChange={(v) => setCheck(v as CheckStatus | "")}>
          <option value="">Any</option>
          <option value="unverified">Not checked yet</option>
          <option value="verified">Verified</option>
          <option value="needs_manual_check">Needs manual check</option>
          <option value="failed">Failed</option>
        </SelectField>
      </form>

      <div className="co-results">
        {loading ? <Loading what="companies" /> : !error && items && <p>{resultsLine(items)}</p>}
      </div>
      {loading && !items && <CompaniesSkeleton />}
      {error && <ErrorBox text={error} />}
      {actionError && <ErrorBox text={actionError} />}
      {!loading && !error && items && items.length === 0 && (
        <Empty hint="Change the search or the filters, or add a company.">No companies match.</Empty>
      )}
      {!error && items && items.length > 0 && (
        <div className="table-wrap">
          <table className="table table-sticky co-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th role="columnheader" scope="col">Company</th>
                <th role="columnheader" scope="col">Watch</th>
                <th role="columnheader" scope="col">Check status</th>
                <th role="columnheader" scope="col" className="num">Jobs</th>
                <th role="columnheader" scope="col" className="co-acts-head"><span>Actions</span></th>
              </tr>
            </thead>
            {items.map((c) => (
              <CompanyRow key={c.id} company={c} busy={busy} onPatch={onPatch} onCheck={onCheck} />
            ))}
          </table>
        </div>
      )}
    </div>
  );
}
