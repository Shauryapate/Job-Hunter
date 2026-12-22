import type { ReactNode } from "react";

export function errorText(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong.";
}

const IST = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  dateStyle: "medium",
  timeStyle: "short",
});

/** Shows an ISO time in India time. Empty when there is no time. */
export function formatIst(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : `${IST.format(d)} IST`;
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return "";
  if (ms < 1000) return `${ms} ms`;
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

/** Returns the URL only when it is http or https, else null. */
export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

/** A link for http and https only. Anything else is shown as plain text. */
export function ExternalLink({ url, children }: { url: string | null | undefined; children: ReactNode }) {
  const safe = safeHttpUrl(url);
  if (!safe) return <span>{children}</span>;
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer"
      className="text-indigo-700 underline dark:text-indigo-300"
    >
      {children}
    </a>
  );
}

export function ErrorBox({ text }: { text: string }) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
    >
      {text}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <p role="status">Loading {what}...</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="card text-sm text-slate-600 dark:text-slate-400">{children}</p>;
}

export function Badge({ tone, children }: { tone: "green" | "amber" | "red" | "slate" | "blue"; children: ReactNode }) {
  const tones = {
    green: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-200",
    amber: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
    red: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
    blue: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
    slate: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  };
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>;
}
