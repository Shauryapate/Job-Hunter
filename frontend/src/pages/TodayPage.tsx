import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { decideJob, getTodayQueue, undoDecision } from "../api/client";
import type { Decision, QueueItemOut } from "../api/types";
import { failText, oneAtATime } from "../components/decisions";
import { WORKPLACE_LABEL, labelOf, sourceLabels } from "../components/labels";
import {
  Empty,
  ErrorBox,
  ExternalLink,
  Loading,
  PageHeader,
  Skeleton,
  TierTag,
  UndoStrip,
  errorText,
  formatIstParts,
} from "../components/ui";
import "./TodayPage.css";
import { swipeOutcome } from "./swipe";

const EXIT_MS = 180;
const REFILL_BELOW = 5;
const UP_NEXT = 3;

interface Data {
  items: QueueItemOut[];
  left: number;
  saved: number;
  openJobs: number;
  kept: number;
  skipped: number;
}

interface Last {
  item: QueueItemOut;
  decision: Decision;
}

interface Ghost {
  item: QueueItemOut;
  dir: Decision;
  from: number;
}

interface Alert {
  text: string;
  retry: () => void;
}

interface Drag {
  x: number;
  y: number;
  t: number;
  mode: "wait" | "drag" | "no";
}

const EMPTY_DATA: Data = { items: [], left: 0, saved: 0, openJobs: 0, kept: 0, skipped: 0 };

/** Zero when the owner asked for less motion, or when the browser cannot say (jsdom). */
function exitMs(): number {
  const query = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  return query && !query.matches ? EXIT_MS : 0;
}

function verb(d: Decision): string {
  return d === "keep" ? "Saved" : "Skipped";
}

function isTyping(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  return el.closest("input, textarea, select, [contenteditable]:not([contenteditable='false'])") !== null;
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Facts({ job }: { job: QueueItemOut }) {
  const place = job.cities.length > 0 ? job.cities.join(", ") : job.location_raw;
  const when = job.posted_at ?? job.first_seen_at;
  return (
    <dl className="today-facts">
      <Fact label="Place">{place || "Not stated"}</Fact>
      {job.workplace !== "unknown" && (
        <Fact label="Workplace">
          <span className="today-workplace">{labelOf(WORKPLACE_LABEL, job.workplace)}</span>
        </Fact>
      )}
      <Fact label="Source">{sourceLabels(job.source_kinds) || "Not stated"}</Fact>
      <Fact label={job.posted_at ? "Posted" : "Found"}>
        <time dateTime={when} className="num">
          {formatIstParts(when).date}
        </time>
      </Fact>
    </dl>
  );
}

function CardSkeleton() {
  return (
    <div data-testid="today-skeleton">
      <Skeleton className="today-skel">
        <span className="skel skel-tag" />
        <span className="skel skel-title" />
        <span className="skel skel-title skel-short" />
        <span className="skel skel-company" />
        <span className="skel-facts">
          <span className="skel" />
          <span className="skel" />
          <span className="skel" />
          <span className="skel" />
        </span>
        <span className="skel" />
        <span className="skel" />
        <span className="skel skel-short" />
        <span className="skel-keys">
          <span className="skel" />
          <span className="skel" />
        </span>
      </Skeleton>
    </div>
  );
}

export default function TodayPage() {
  const navigate = useNavigate();
  const [data, setData] = useState<Data>(EMPTY_DATA);
  const dataRef = useRef<Data>(EMPTY_DATA);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refillError, setRefillError] = useState<string | null>(null);
  const [last, setLast] = useState<Last | null>(null);
  const lastRef = useRef<Last | null>(null);
  const [alert, setAlert] = useState<Alert | null>(null);
  const [live, setLive] = useState("");
  const [ghost, setGhost] = useState<Ghost | null>(null);
  const [enter, setEnter] = useState<Decision | null>(null);
  const [dx, setDx] = useState(0);

  const run = useRef(oneAtATime()).current;
  const decided = useRef(new Set<number>());
  // Decide and undo calls: how many run now, and how many ever started (to spot overlap with a queue read).
  const inFlight = useRef(0);
  const started = useRef(0);
  // The latest decide attempt per job. Undo or a newer decide makes an older failure moot.
  const attempts = useRef(new Map<number, number>());
  const loading = useRef(false);
  const stalled = useRef(false);
  const ghostTimer = useRef<number | undefined>(undefined);
  const focusWant = useRef<"card" | "end" | null>(null);
  const drag = useRef<Drag | null>(null);
  const sectionRef = useRef<HTMLElement>(null);
  const titleRef = useRef<HTMLAnchorElement>(null);
  const endRef = useRef<HTMLSpanElement>(null);
  const cardRef = useRef<HTMLElement>(null);

  const update = useCallback((fn: (d: Data) => Data) => {
    dataRef.current = fn(dataRef.current);
    setData(dataRef.current);
  }, []);

  const remember = useCallback((value: Last | null) => {
    lastRef.current = value;
    setLast(value);
  }, []);

  const loadQueue = useCallback(
    async (initial: boolean) => {
      if (loading.current) return;
      loading.current = true;
      const busyAtStart = inFlight.current > 0;
      const startedAtStart = started.current;
      try {
        const res = await getTodayQueue();
        const before = dataRef.current;
        // A choice saved while the read was on its way may or may not be in res.left: keep our own count then.
        const trustServer = !busyAtStart && started.current === startedAtStart;
        const held = new Set(before.items.map((i) => i.id));
        const fresh = res.items.filter((i) => !held.has(i.id) && !decided.current.has(i.id));
        const left = trustServer ? res.left : before.left;
        stalled.current = fresh.length === 0;
        update((d) => ({
          ...d,
          items: [...d.items, ...fresh],
          left,
          saved: initial ? res.saved : d.saved,
          openJobs: res.open_jobs,
        }));
        const stuck = fresh.length === 0 && before.items.length === 0 && left > 0;
        setRefillError(stuck ? "The queue gave no new jobs. Please try again." : null);
        if (initial) setStatus("ready");
      } catch (e) {
        if (initial) {
          setLoadError(errorText(e));
          setStatus("error");
        } else {
          setRefillError(errorText(e));
        }
      } finally {
        loading.current = false;
      }
    },
    [update],
  );

  useEffect(() => {
    void loadQueue(true);
    return () => window.clearTimeout(ghostTimer.current);
  }, [loadQueue]);

  // Cards ran out but the server still has more: fetch them.
  useEffect(() => {
    const idle = data.items.length === 0 && data.left > 0 && !refillError && !stalled.current;
    if (status === "ready" && idle && !loading.current) void loadQueue(false);
  }, [status, data, refillError, loadQueue]);

  // Focus follows a decision or an undo, once any exit animation is over.
  useEffect(() => {
    if (!focusWant.current || ghost) return;
    const target = focusWant.current === "card" ? titleRef.current : endRef.current;
    if (target) {
      target.focus();
      focusWant.current = null;
    }
  });

  function maybeRefill() {
    const d = dataRef.current;
    if (d.items.length < REFILL_BELOW && d.left > d.items.length) void loadQueue(false);
  }

  function showGhost(item: QueueItemOut, dir: Decision, from: number) {
    window.clearTimeout(ghostTimer.current);
    const ms = exitMs();
    if (ms === 0) {
      setGhost(null);
      return;
    }
    setGhost({ item, dir, from });
    ghostTimer.current = window.setTimeout(() => setGhost(null), ms);
  }

  function track<T>(jobId: number, task: () => Promise<T>): Promise<T> {
    started.current += 1;
    inFlight.current += 1;
    return run(jobId, task).finally(() => {
      inFlight.current -= 1;
    });
  }

  function failDecision(item: QueueItemOut, d: Decision, e: unknown, attempt: number) {
    if (attempts.current.get(item.id) !== attempt) return;
    attempts.current.delete(item.id);
    decided.current.delete(item.id);
    update((x) => ({
      ...x,
      items: [item, ...x.items.filter((i) => i.id !== item.id)],
      left: x.left + 1,
      saved: d === "keep" ? Math.max(0, x.saved - 1) : x.saved,
      kept: d === "keep" ? Math.max(0, x.kept - 1) : x.kept,
      skipped: d === "skip" ? Math.max(0, x.skipped - 1) : x.skipped,
    }));
    if (lastRef.current?.item.id === item.id) remember(null);
    window.clearTimeout(ghostTimer.current);
    setGhost(null);
    setEnter(null);
    focusWant.current = "card";
    setAlert({
      text: failText("Could not save your choice.", e),
      retry: () => decideItem(item, d, 0),
    });
  }

  function decideItem(item: QueueItemOut, d: Decision, from: number) {
    if (!dataRef.current.items.some((i) => i.id === item.id)) return;
    decided.current.add(item.id);
    stalled.current = false;
    update((x) => ({
      ...x,
      items: x.items.filter((i) => i.id !== item.id),
      left: Math.max(0, x.left - 1),
      saved: d === "keep" ? x.saved + 1 : x.saved,
      kept: d === "keep" ? x.kept + 1 : x.kept,
      skipped: d === "skip" ? x.skipped + 1 : x.skipped,
    }));
    const now = dataRef.current;
    remember({ item, decision: d });
    setAlert(null);
    setEnter(null);
    setDx(0);
    showGhost(item, d, from);
    focusWant.current = now.items.length > 0 ? "card" : "end";
    setLive(
      `${verb(d)} ${item.title}. ${now.left} left.${now.items.length === 0 && now.left === 0 ? " All caught up." : ""}`,
    );
    const attempt = started.current + 1;
    attempts.current.set(item.id, attempt);
    track(item.id, () => decideJob(item.id, d))
      .then(() => {
        if (attempts.current.get(item.id) === attempt) attempts.current.delete(item.id);
      })
      .catch((e: unknown) => failDecision(item, d, e, attempt));
    maybeRefill();
  }

  function requestUndo(item: QueueItemOut) {
    track(item.id, () => undoDecision(item.id)).catch((e: unknown) =>
        setAlert({
          text: failText("Could not undo.", e),
          retry: () => {
            setAlert(null);
            requestUndo(item);
          },
        }),
    );
  }

  function undo() {
    const l = lastRef.current;
    if (!l) return;
    decided.current.delete(l.item.id);
    attempts.current.delete(l.item.id);
    stalled.current = false;
    update((x) => ({
      ...x,
      items: [l.item, ...x.items.filter((i) => i.id !== l.item.id)],
      left: x.left + 1,
      saved: l.decision === "keep" ? Math.max(0, x.saved - 1) : x.saved,
      kept: l.decision === "keep" ? Math.max(0, x.kept - 1) : x.kept,
      skipped: l.decision === "skip" ? Math.max(0, x.skipped - 1) : x.skipped,
    }));
    remember(null);
    setAlert(null);
    window.clearTimeout(ghostTimer.current);
    setGhost(null);
    setDx(0);
    setEnter(l.decision);
    focusWant.current = "card";
    setLive(`Moved back: ${l.item.title}. ${dataRef.current.left} left.`);
    requestUndo(l.item);
  }

  function decideFirst(d: Decision) {
    const first = dataRef.current.items[0];
    if (status === "ready" && first) decideItem(first, d, 0);
  }

  const keyHandler = useRef<(e: KeyboardEvent) => void>(() => undefined);
  keyHandler.current = (e: KeyboardEvent) => {
    if (e.repeat || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
    if (isTyping(e.target) || document.querySelector('[role="dialog"]')) return;
    const active = document.activeElement;
    if (active && active !== document.body && !sectionRef.current?.contains(active)) return;
    const first = dataRef.current.items[0];
    switch (e.key.toLowerCase()) {
      case "k":
      case "arrowright":
        decideFirst("keep");
        break;
      case "s":
      case "arrowleft":
        decideFirst("skip");
        break;
      case "u":
        if (lastRef.current && !alert) undo();
        break;
      case "o":
        if (first) navigate(`/jobs/${first.id}`);
        break;
    }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keyHandler.current(e);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function onPointerDown(e: ReactPointerEvent<HTMLElement>) {
    if (e.pointerType === "mouse" || ghost) return;
    drag.current = { x: e.clientX, y: e.clientY, t: e.timeStamp, mode: "wait" };
  }

  function onPointerMove(e: ReactPointerEvent<HTMLElement>) {
    const d = drag.current;
    if (!d || d.mode === "no") return;
    const mx = e.clientX - d.x;
    const my = e.clientY - d.y;
    if (d.mode === "wait") {
      if (Math.hypot(mx, my) < 10) return;
      if (Math.abs(mx) <= Math.abs(my)) {
        d.mode = "no";
        return;
      }
      d.mode = "drag";
      e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    setDx(mx);
  }

  function onPointerUp(e: ReactPointerEvent<HTMLElement>) {
    const d = drag.current;
    drag.current = null;
    if (!d || d.mode !== "drag") return;
    const mx = e.clientX - d.x;
    const outcome = swipeOutcome({
      dx: mx,
      dy: e.clientY - d.y,
      ms: e.timeStamp - d.t,
      width: cardRef.current?.offsetWidth ?? 0,
    });
    const first = dataRef.current.items[0];
    if (outcome === "none" || !first) {
      setDx(0);
      return;
    }
    decideItem(first, outcome, mx);
  }

  function onPointerCancel() {
    drag.current = null;
    setDx(0);
  }

  function retryLoad() {
    setRefillError(null);
    stalled.current = false;
    if (status === "error") setStatus("loading");
    void loadQueue(status === "error");
  }

  const { items, left, saved, openJobs, kept, skipped } = data;
  const shown = ghost ? ghost.item : items[0];
  const ready = status === "ready";
  const runningOut = ready && items.length === 0 && left > 0;
  const blocking = status === "error" ? loadError : runningOut ? refillError : null;
  const stripText = last ? `${verb(last.decision)} ${last.item.title}.` : null;
  const upNext = (ghost ? items : items.slice(1)).slice(0, UP_NEXT);
  const width = cardRef.current?.offsetWidth || 1;
  const dragging = dx !== 0 && !ghost;

  const header = (
    <PageHeader
      title="Today"
      meta={ready ? `${left} left` : undefined}
      actions={
        <Link to="/saved" className="btn-secondary">
          Saved jobs
          {ready && <span className="today-saved-count num"> {saved}</span>}
        </Link>
      }
    />
  );

  function body() {
    if (blocking) {
      return (
        <div className="today-block">
          <ErrorBox text={blocking} />
          <button type="button" className="btn-secondary" onClick={retryLoad}>
            Try again
          </button>
        </div>
      );
    }
    if (status === "loading" || runningOut) {
      return (
        <div className="today-block">
          <Loading what="the queue" />
          <CardSkeleton />
        </div>
      );
    }
    if (!shown) return endState();
    return card(shown);
  }

  function endState() {
    if (kept + skipped > 0) {
      return (
        <Empty
          hint={`You kept ${kept} and skipped ${skipped} this visit.`}
          action={<CaughtUpLinks />}
        >
          <span ref={endRef} tabIndex={-1} className="today-end">
            All caught up.
          </span>
        </Empty>
      );
    }
    if (openJobs === 0) {
      return (
        <Empty
          hint="Start a run on the Runs page to find some."
          action={
            <Link to="/runs" className="btn-secondary">
              Go to Runs
            </Link>
          }
        >
          No open jobs yet.
        </Empty>
      );
    }
    return (
      <Empty hint="You have sorted every open job." action={<CaughtUpLinks />}>
        <span ref={endRef} tabIndex={-1} className="today-end">
          All caught up.
        </span>
      </Empty>
    );
  }

  function card(item: QueueItemOut) {
    const leaving = ghost?.dir;
    const style =
      leaving !== undefined
        ? ({ "--from": `${ghost?.from ?? 0}px` } as CSSProperties)
        : dragging
          ? {
              transform: `translateX(${dx}px)`,
              opacity: 1 - (Math.abs(dx) / width) * 0.4,
              transition: "none",
            }
          : undefined;
    return (
      <div className="today-stage">
        <article
          key={item.id}
          ref={cardRef}
          className="card today-card"
          aria-labelledby="today-title"
          data-leaving={leaving}
          data-enter={leaving ? undefined : (enter ?? undefined)}
          data-drag={dragging ? (dx > 0 ? "keep" : "skip") : undefined}
          style={style}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerCancel}
        >
          <span className="today-edge today-edge-skip" aria-hidden="true">
            Skip
          </span>
          <span className="today-edge today-edge-keep" aria-hidden="true">
            Keep
          </span>
          <div className="today-head">
            <TierTag tier={item.location_tier} />
            {item.match && (
              <div className="today-match">
                <span className="today-match-num num">{item.match.score}</span>
                <span>Match</span>
              </div>
            )}
          </div>
          <h2 id="today-title" className="today-title">
            <Link to={`/jobs/${item.id}`} ref={titleRef} className="today-title-link">
              {item.title}
            </Link>
          </h2>
          <p className="today-company">{item.company_name}</p>
          <Facts job={item} />
          <p className="today-snippet">{item.snippet}</p>
          <div className="today-links">
            <Link to={`/jobs/${item.id}`} className="link">
              Read the full job
            </Link>
            <ExternalLink url={item.url}>Original posting</ExternalLink>
          </div>
        </article>
        <div className="today-keys phone-dock">
          <button
            type="button"
            className="btn-secondary today-key"
            aria-keyshortcuts="S"
            onClick={() => decideFirst("skip")}
          >
            Skip
            <kbd aria-hidden="true">S</kbd>
          </button>
          <button
            type="button"
            className="btn-primary today-key"
            aria-keyshortcuts="K"
            onClick={() => decideFirst("keep")}
          >
            Keep
            <kbd aria-hidden="true">K</kbd>
          </button>
        </div>
        <p className="today-hint today-hint-keys">
          Keys: <kbd>K</kbd> keep <kbd>S</kbd> skip <kbd>U</kbd> undo <kbd>O</kbd> open
        </p>
        <p className="today-hint today-hint-touch">Swipe right to keep, left to skip.</p>
      </div>
    );
  }

  const showCard = ready && !blocking && !runningOut && shown !== undefined;

  return (
    <div className={`pg-today${showCard ? " has-phone-dock" : ""}`}>
      {header}
      <div aria-live="polite" aria-atomic="true" className="sr-only" data-testid="today-live">
        {live}
      </div>
      <div className="today-layout">
        <section aria-label="Queue" ref={sectionRef} className="today-queue">
          {body()}
          {ready && (
            <UndoStrip
              text={stripText}
              onUndo={undo}
              alert={alert?.text ?? null}
              onRetry={alert?.retry}
            />
          )}
        </section>
        {showCard && upNext.length > 0 && (
          <aside aria-label="Up next" className="today-next">
            <p className="label">Up next</p>
            <ol>
              {upNext.map((j) => (
                <li key={j.id}>
                  {j.location_tier !== null && (
                    <span className="tier today-next-tier" data-tier={j.location_tier} aria-hidden="true" title={`Tier ${j.location_tier}`}>
                      {j.location_tier}
                    </span>
                  )}
                  <span className="today-next-text">
                    <span className="today-next-title">{j.title}</span>
                    <span className="today-next-company">{j.company_name}</span>
                  </span>
                </li>
              ))}
            </ol>
          </aside>
        )}
      </div>
    </div>
  );
}

function CaughtUpLinks() {
  return (
    <>
      <Link to="/saved" className="btn-secondary">
        Saved jobs
      </Link>
      <Link to="/jobs" className="btn-secondary">
        All jobs
      </Link>
    </>
  );
}
