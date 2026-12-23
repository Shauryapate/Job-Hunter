import { useCallback, useEffect, useRef, useState } from "react";
import { confirmResume, getResume, parseResume, saveResumeFacts } from "../api/client";
import type { FactsBank, ResumeOut } from "../api/types";
import FactsView from "../components/FactsView";
import { Icon } from "../components/icons";
import { ErrorBox, Loading, PageHeader, Skeleton } from "../components/ui";
import "./ResumePage.css";

function message(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong.";
}

function formatDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

function StatusBadge({ resume }: { resume: ResumeOut }) {
  const confirmed = resume.status === "confirmed";
  return (
    <span className={`status ${confirmed ? "status-green" : "status-blue"}`} data-testid="status-badge">
      <Icon name={confirmed ? "check-circle" : "info-circle"} />
      {confirmed ? `Confirmed on ${formatDate(resume.confirmed_at)}` : "Parsed, needs your check"}
    </span>
  );
}

function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div role="note" aria-label="Parse warnings" className="well resume-warn">
      <Icon name="alert-triangle" className="resume-warn-icon" />
      <div>
        <div className="resume-warn-title">Some things need a look</div>
        <ul className="resume-warn-list">
          {items.map((w, i) => (
            <li key={`${i}-${w}`}>{w}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function PdfPicker(props: { onPick: (f: File) => void; disabled: boolean; label: string; small?: boolean }) {
  const { onPick, disabled, label, small } = props;
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={ref}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        tabIndex={-1}
        aria-label={label}
        disabled={disabled}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onPick(f);
          e.target.value = "";
        }}
      />
      <button
        type="button"
        className={small ? "btn-secondary btn-sm" : "btn-secondary"}
        disabled={disabled}
        onClick={() => ref.current?.click()}
      >
        {label}
      </button>
    </>
  );
}

function SkeletonLedger() {
  return (
    <Skeleton className="resume-skel">
      <span className="skel resume-skel-strip" />
      {[0, 1, 2].map((n) => (
        <div key={n} className="resume-skel-block">
          <span className="skel resume-skel-head" />
          {[0, 1, 2, 3].map((m) => (
            <div key={m} className="resume-skel-row">
              <span className="skel resume-skel-id" />
              <span className="skel resume-skel-val" />
            </div>
          ))}
        </div>
      ))}
    </Skeleton>
  );
}

function EmptyState({ busy, onParse }: { busy: boolean; onParse: (f?: File) => void }) {
  return (
    <section className="resume-empty">
      <p className="resume-empty-lead">No resume has been read yet.</p>
      <p className="resume-empty-more">
        Reading it fills your facts bank, which is the only source for everything JobHunter writes about you.
      </p>
      <div className="resume-empty-actions">
        <button type="button" className="btn-primary resume-read" disabled={busy} onClick={() => onParse()}>
          {busy && <Icon name="spinner" />}
          {busy ? "Reading…" : "Read my resume"}
        </button>
        <PdfPicker label="Upload a different PDF" disabled={busy} onPick={(f) => onParse(f)} />
      </div>
    </section>
  );
}

type Pending = { file?: File } | null;

export default function ResumePage() {
  const [resume, setResume] = useState<ResumeOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<FactsBank | null>(null);
  const [pending, setPending] = useState<Pending>(null);

  const load = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    getResume()
      .then(setResume)
      .catch((e: unknown) => setLoadError(message(e)))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  async function run(action: () => Promise<ResumeOut>, after?: () => void) {
    setBusy(true);
    setActionError(null);
    try {
      setResume(await action());
      after?.();
    } catch (e) {
      if ((e as { status?: number }).status === 409) {
        // The resume changed somewhere else: show the saved version.
        setDraft(null);
        load();
        setActionError("The resume was changed somewhere else. The latest version is shown. Your edit was not saved.");
      } else {
        setActionError(message(e));
      }
    } finally {
      setBusy(false);
    }
  }

  const editing = draft !== null;
  const startEdit = () => resume && setDraft(JSON.parse(JSON.stringify(resume.facts)) as FactsBank);
  const cancelEdit = () => setDraft(null);
  const edit = (mutate: (d: FactsBank) => void) =>
    setDraft((cur) => {
      if (!cur) return cur;
      const copy = JSON.parse(JSON.stringify(cur)) as FactsBank;
      mutate(copy);
      return copy;
    });
  const save = () => resume && draft && run(() => saveResumeFacts(draft, resume.updated_at), () => setDraft(null));
  const confirm = () => resume && run(() => confirmResume(resume.updated_at));
  const doParse = (file?: File) => {
    setPending(null);
    return run(() => parseResume(file), () => setDraft(null));
  };
  const askReparse = (file?: File) => setPending({ file });

  const actions = resume ? (
    editing ? (
      <>
        <button type="button" className="btn-secondary" disabled={busy} onClick={cancelEdit}>
          Cancel
        </button>
        <button type="button" className="btn-primary" disabled={busy} onClick={save}>
          Save changes
        </button>
      </>
    ) : (
      <>
        <button type="button" className="btn-secondary" disabled={busy} onClick={startEdit}>
          Edit
        </button>
        {resume.status === "parsed" && (
          <button type="button" className="btn-primary" disabled={busy} onClick={confirm}>
            Confirm, this is correct
          </button>
        )}
      </>
    )
  ) : undefined;
  const headClass = `resume-head${editing ? " is-editing" : ""}${busy ? " is-busy" : ""}`;

  return (
    <div className={`resume-page${resume ? " has-phone-dock" : ""}`}>
      <PageHeader
        title="Resume"
        tags={resume && <StatusBadge resume={resume} />}
        actions={actions}
        actionsClassName="phone-dock"
        className={headClass}
      />

      {loading && <Loading what="your resume" />}
      {loading && !resume && <SkeletonLedger />}
      {loadError && (
        <div className="resume-load-error">
          <ErrorBox text={loadError} />
          <button type="button" className="btn-secondary" onClick={load}>
            Try again
          </button>
        </div>
      )}
      {actionError && (
        <div className="resume-alert">
          <ErrorBox text={actionError} />
        </div>
      )}

      {!loading && !loadError && !resume && <EmptyState busy={busy} onParse={doParse} />}

      {resume && (
        <>
          <div className="source-strip">
            <p className="source-name">
              Source file: <span className="source-file">{resume.source_filename}</span>
            </p>
            {!editing && (
              <div className="source-actions">
                <button type="button" className="btn-secondary btn-sm" disabled={busy} onClick={() => askReparse()}>
                  Read resume again
                </button>
                <PdfPicker small label="Upload a different PDF" disabled={busy} onPick={askReparse} />
              </div>
            )}
          </div>

          {pending && (
            <div role="alertdialog" aria-label="Confirm re-read" className="confirm-row resume-confirm">
              <p>This replaces your edits. Read the resume again?</p>
              <div>
                <button type="button" className="btn-secondary" onClick={() => setPending(null)}>
                  Keep my edits
                </button>
                <button type="button" className="btn-danger" disabled={busy} onClick={() => doParse(pending.file)}>
                  Yes, replace
                </button>
              </div>
            </div>
          )}

          <Warnings items={resume.parse_warnings} />
          <FactsView facts={draft ?? resume.facts} editing={editing} onEdit={edit} />
        </>
      )}
    </div>
  );
}
