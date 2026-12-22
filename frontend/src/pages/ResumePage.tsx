import { useCallback, useEffect, useRef, useState } from "react";
import { confirmResume, getResume, parseResume, saveResumeFacts } from "../api/client";
import type { FactsBank, ResumeOut } from "../api/types";
import FactsView from "../components/FactsView";

function message(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong.";
}

function formatDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

function ErrorBox({ text }: { text: string }) {
  return (
    <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200">
      {text}
    </div>
  );
}

function StatusBadge({ resume }: { resume: ResumeOut }) {
  const confirmed = resume.status === "confirmed";
  const cls = confirmed
    ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-200"
    : "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200";
  return (
    <span className={`inline-block rounded-full px-3 py-1 text-sm font-medium ${cls}`} data-testid="status-badge">
      {confirmed ? `Confirmed on ${formatDate(resume.confirmed_at)}` : "Parsed, needs your check"}
    </span>
  );
}

function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div role="note" aria-label="Parse warnings" className="rounded-lg border border-yellow-300 bg-yellow-50 p-3 text-sm text-yellow-900 dark:border-yellow-700 dark:bg-yellow-950 dark:text-yellow-100">
      <div className="font-medium">Some things need a look</div>
      <ul className="mt-1 list-disc space-y-1 pl-5">
        {items.map((w, i) => (
          <li key={`${i}-${w}`}>{w}</li>
        ))}
      </ul>
    </div>
  );
}

function PdfPicker({ onPick, disabled, label }: { onPick: (f: File) => void; disabled: boolean; label: string }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={ref}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        aria-label={label}
        disabled={disabled}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onPick(f);
          e.target.value = "";
        }}
      />
      <button type="button" className="btn-secondary" disabled={disabled} onClick={() => ref.current?.click()}>
        {label}
      </button>
    </>
  );
}

function EmptyState({ busy, onParse }: { busy: boolean; onParse: (f?: File) => void }) {
  return (
    <section className="card space-y-4">
      <p>
        No resume has been read yet. Reading it fills your facts bank, which is the only source for
        everything JobHunter writes about you.
      </p>
      <div className="flex flex-col gap-3 sm:flex-row">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => onParse()}>
          {busy ? "Reading..." : "Read my resume"}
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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Resume</h1>
        {resume && <StatusBadge resume={resume} />}
      </div>

      {loading && <p role="status">Loading your resume...</p>}
      {loadError && (
        <div className="space-y-3">
          <ErrorBox text={loadError} />
          <button type="button" className="btn-secondary" onClick={load}>
            Try again
          </button>
        </div>
      )}
      {actionError && <ErrorBox text={actionError} />}

      {!loading && !loadError && !resume && <EmptyState busy={busy} onParse={doParse} />}

      {resume && (
        <>
          <Warnings items={resume.parse_warnings} />

          <div className="card flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
            {!editing && (
              <>
                <button type="button" className="btn-secondary" disabled={busy} onClick={startEdit}>
                  Edit
                </button>
                {resume.status === "parsed" && (
                  <button type="button" className="btn-primary" disabled={busy} onClick={confirm}>
                    Confirm, this is correct
                  </button>
                )}
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => askReparse()}>
                  Read resume again
                </button>
                <PdfPicker label="Upload a different PDF" disabled={busy} onPick={askReparse} />
              </>
            )}
            {editing && (
              <>
                <button type="button" className="btn-primary" disabled={busy} onClick={save}>
                  Save changes
                </button>
                <button type="button" className="btn-secondary" disabled={busy} onClick={cancelEdit}>
                  Cancel
                </button>
              </>
            )}
          </div>

          {pending && (
            <div role="alertdialog" aria-label="Confirm re-read" className="card space-y-3 border-amber-300 dark:border-amber-700">
              <p>This replaces your edits. Read the resume again?</p>
              <div className="flex flex-col gap-3 sm:flex-row">
                <button type="button" className="btn-primary" disabled={busy} onClick={() => doParse(pending.file)}>
                  Yes, replace
                </button>
                <button type="button" className="btn-secondary" onClick={() => setPending(null)}>
                  Keep my edits
                </button>
              </div>
            </div>
          )}

          <p className="text-sm text-slate-500 dark:text-slate-400">Source file: {resume.source_filename}</p>
          <FactsView facts={draft ?? resume.facts} editing={editing} onEdit={edit} />
        </>
      )}
    </div>
  );
}
