import { useEffect, useState } from "react";
import { getStatus } from "../api/client";
import type { ProviderStatus, StatusOut } from "../api/types";
import { Icon } from "../components/icons";
import { ErrorBox, Loading, PageHeader, Skeleton } from "../components/ui";
import "./SettingsPage.css";

function usedPercent(p: ProviderStatus): number {
  if (p.daily_call_limit <= 0) return 0;
  return Math.min(100, Math.max(0, (p.calls_today / p.daily_call_limit) * 100));
}

function ProviderRow({ label, p }: { label: string; p: ProviderStatus }) {
  const full = p.daily_call_limit > 0 && p.calls_today >= p.daily_call_limit;
  return (
    <li className="quota-line">
      <div className="quota-key">
        <Icon name={p.configured ? "check-circle" : "alert-triangle"} className={p.configured ? "tone-ok" : "tone-warn"} />
        <div>
          <div className="quota-key-text">
            {label} key: {p.configured ? "added" : "not added yet"}
          </div>
          {!p.configured && <div className="quota-hint">See docs/OWNER_TODO.md</div>}
        </div>
      </div>
      <div className="quota-use">
        <div className={p.configured ? "quota-use-line" : "quota-use-line quota-use-muted"}>
          {full && <Icon name="cross-circle" className="tone-error" />}
          <div>
            {p.calls_today} of {p.daily_call_limit} calls used today
          </div>
        </div>
        <div className="meter" aria-hidden="true">
          <div className={full ? "meter-fill meter-full" : "meter-fill"} style={{ width: `${usedPercent(p)}%` }} />
        </div>
      </div>
    </li>
  );
}

function SheetSkeleton() {
  return (
    <Skeleton className="settings-skeleton">
      <div className="settings-region">
        <span className="skel skel-label" />
        <div>
          <div className="quota-line">
            <span className="skel skel-key" />
            <div className="quota-use">
              <span className="skel skel-use" />
              <span className="skel skel-track" />
            </div>
          </div>
          <div className="quota-line">
            <span className="skel skel-key" />
            <div className="quota-use">
              <span className="skel skel-use" />
              <span className="skel skel-track" />
            </div>
          </div>
        </div>
      </div>
      <div className="settings-region">
        <span className="skel skel-label" />
        <span className="skel skel-wide" />
      </div>
      <div className="settings-region">
        <span className="skel skel-label" />
        <span className="skel skel-mid" />
      </div>
    </Skeleton>
  );
}

function ResumeLine({ status }: { status: StatusOut }) {
  const { exists, confirmed } = status.resume;
  const icon = !exists ? "slash-circle" : confirmed ? "check-circle" : "alert-triangle";
  const tone = !exists ? "tone-muted" : confirmed ? "tone-ok" : "tone-warn";
  const text = !exists
    ? "No resume has been read yet."
    : confirmed
      ? "Your resume is read and confirmed."
      : "Your resume is read but not confirmed yet.";
  return (
    <p className="status-line">
      <Icon name={icon} className={tone} />
      <span>{text}</span>
    </p>
  );
}

export default function SettingsPage() {
  const [status, setStatus] = useState<StatusOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    getStatus()
      .then((s) => live && setStatus(s))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : "Unknown error"))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, []);

  return (
    <div className="settings-page">
      <PageHeader title="Settings" actions={loading ? <Loading what="status" /> : undefined} rule={false} />
      {loading && <SheetSkeleton />}
      {error && <ErrorBox text={error} />}
      {status && (
        <div className="settings-sheet">
          <section className="settings-region">
            <h2>AI providers</h2>
            <ul className="quota-list">
              <ProviderRow label="Groq" p={status.providers.groq} />
              <ProviderRow label="Gemini" p={status.providers.gemini} />
            </ul>
          </section>
          <section className="settings-region">
            <h2>Resume</h2>
            <ResumeLine status={status} />
          </section>
          <section className="settings-region">
            <h2>About</h2>
            <p className="status-line">Backend version: {status.version}</p>
          </section>
        </div>
      )}
    </div>
  );
}
