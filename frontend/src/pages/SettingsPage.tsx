import { useEffect, useState } from "react";
import { getStatus } from "../api/client";
import type { ProviderStatus, StatusOut } from "../api/types";

function ProviderRow({ label, p }: { label: string; p: ProviderStatus }) {
  return (
    <li className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <div className="font-medium">
          {label} key: {p.configured ? "added" : "not added yet"}
        </div>
        {!p.configured && (
          <div className="text-sm text-slate-600 dark:text-slate-400">See docs/OWNER_TODO.md</div>
        )}
      </div>
      <div className="text-sm text-slate-600 dark:text-slate-400">
        {p.calls_today} of {p.daily_call_limit} calls used today
      </div>
    </li>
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
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Settings</h1>
      {loading && <p role="status">Loading status...</p>}
      {error && (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200">
          {error}
        </div>
      )}
      {status && (
        <>
          <section className="card">
            <h2 className="text-lg font-semibold">AI providers</h2>
            <ul className="mt-2 divide-y divide-slate-200 dark:divide-slate-800">
              <ProviderRow label="Groq" p={status.providers.groq} />
              <ProviderRow label="Gemini" p={status.providers.gemini} />
            </ul>
          </section>
          <section className="card">
            <h2 className="text-lg font-semibold">Resume</h2>
            <p className="mt-2 text-sm">
              {!status.resume.exists
                ? "No resume has been read yet."
                : status.resume.confirmed
                  ? "Your resume is read and confirmed."
                  : "Your resume is read but not confirmed yet."}
            </p>
          </section>
          <section className="card">
            <h2 className="text-lg font-semibold">About</h2>
            <p className="mt-2 text-sm">Backend version: {status.version}</p>
          </section>
        </>
      )}
    </div>
  );
}
