import type { ReactNode } from "react";
import { Icon, type IconName } from "./icons";

// Shared kit. Nothing here imports react-router-dom: some pages render with no router in tests.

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

const IST_PARTS = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
});

/** Splits an ISO time into India-time date and time lines: { date: "2 Dec 2026", time: "9:30 am IST" }. */
export function formatIstParts(iso: string | null | undefined): { date: string; time: string } {
  if (!iso) return { date: "", time: "" };
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return { date: iso, time: "" };
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    IST_PARTS.formatToParts(d).find((p) => p.type === type)?.value ?? "";
  return {
    date: `${part("day")} ${part("month")} ${part("year")}`,
    time: `${part("hour")}:${part("minute")} ${part("dayPeriod").toLowerCase()} IST`,
  };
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

function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

interface ExternalLinkProps {
  url: string | null | undefined;
  children: ReactNode;
  variant?: "text" | "primary" | "secondary";
  className?: string;
  describedBy?: string;
  icon?: boolean;
}

/** A link for http and https only, opened in a new tab. Anything else is shown as plain text. */
export function ExternalLink({ url, children, variant = "text", className, describedBy, icon = true }: ExternalLinkProps) {
  const safe = safeHttpUrl(url);
  if (!safe) return <span>{children}</span>;
  const look = variant === "primary" ? "btn-primary" : variant === "secondary" ? "btn-secondary" : "link";
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer"
      aria-describedby={describedBy}
      className={cx(look, variant === "text" && "link-external", className)}
    >
      {children}
      {icon && <Icon name="external" className="link-icon" />}
    </a>
  );
}

export function ErrorBox({ text }: { text: string }) {
  return (
    <div role="alert" className="alert">
      <Icon name="cross-circle" className="alert-icon" />
      {text}
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return <p role="status" className="loading">Loading {what}…</p>;
}

/** A still placeholder in the shape of what is coming. Hidden from assistive tech; fades in after 200ms. */
export function Skeleton({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <div aria-hidden="true" className={cx("skeleton", className)}>
      {children}
    </div>
  );
}

export function Empty({ children, hint, action }: { children: ReactNode; hint?: ReactNode; action?: ReactNode }) {
  return (
    <div className="well empty">
      <p className="empty-text">{children}</p>
      {hint && <p className="empty-hint">{hint}</p>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  );
}

type Tone = "green" | "amber" | "red" | "slate" | "blue";

const TONE_ICON: Record<Tone, IconName | null> = {
  green: "check-circle",
  amber: "alert-triangle",
  red: "cross-circle",
  blue: "ring",
  slate: null,
};

/** A state: an icon and a word. No fill, no pill. The word stays a direct text node. */
export function Badge({ tone, icon, children }: { tone: Tone; icon?: IconName; children: ReactNode }) {
  const name = icon ?? TONE_ICON[tone];
  return (
    <span className={`status status-${tone}`}>
      {name && <Icon name={name} />}
      {children}
    </span>
  );
}

/** Location tier, ranked by weight, never the accent. Draws nothing without a tier. */
export function TierTag({ tier, compact = false }: { tier: number | null | undefined; compact?: boolean }) {
  if (tier === null || tier === undefined) return null;
  if (compact) {
    return (
      <span className="tier" data-tier={tier} title={`Tier ${tier}`}>
        <span className="sr-only">Tier </span>
        {tier}
      </span>
    );
  }
  return (
    <span className="tier tier-full" data-tier={tier}>
      Tier {tier}
    </span>
  );
}

interface PageHeaderProps {
  title: string;
  back?: ReactNode;
  tags?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  disclosure?: ReactNode;
  rule?: boolean;
  className?: string;
  actionsClassName?: string;
}

/** Every page opens with this block. The h1 holds the title and nothing else. */
export function PageHeader({ title, back, tags, meta, actions, disclosure, rule = true, className, actionsClassName }: PageHeaderProps) {
  return (
    <div className={cx("page-header", rule && "page-header-rule", disclosure != null && "has-disclosure", className)}>
      {back && <div className="page-back">{back}</div>}
      <div className="page-head-row">
        <div className="page-head-main">
          <div className="page-title-line">
            <h1 className="page-title">{title}</h1>
            {tags && <div className="page-tags">{tags}</div>}
          </div>
          {meta && <div className="page-meta">{meta}</div>}
        </div>
        {actions && <div className={cx("page-actions", actionsClassName)}>{actions}</div>}
        {disclosure && <div className="page-disclosure">{disclosure}</div>}
      </div>
    </div>
  );
}

interface UndoStripProps {
  text: string | null;
  onUndo?: () => void;
  alert?: string | null;
  onRetry?: () => void;
}

/** The slot under a decision. Text and Undo, or an alert and Try again, or empty. No timer. */
export function UndoStrip({ text, onUndo, alert, onRetry }: UndoStripProps) {
  return (
    <div className="undo-strip" data-testid="undo-strip">
      {alert ? (
        <>
          <ErrorBox text={alert} />
          {onRetry && (
            <button className="btn-secondary" type="button" onClick={onRetry}>
              Try again
            </button>
          )}
        </>
      ) : (
        text && (
          <>
            <p className="undo-text">{text}</p>
            {onUndo && (
              <button className="btn-secondary" type="button" onClick={onUndo}>
                <Icon name="undo" />
                Undo
              </button>
            )}
          </>
        )
      )}
    </div>
  );
}
