import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { addCompany, confirmFeed, findFeed, listCompanies, patchCompany, startRun } from "../api/client";
import type { AtsKindOut, CheckStatus, CompanyOut, CompanyPatch, ConfirmFeedOut, FeedProbeOut, ProbeStatus, Watch } from "../api/types";
import { useAtsKinds } from "../components/atsKinds";
import { Icon, type IconName } from "../components/icons";
import { CHECK_LABEL, WATCH_LABEL, labelOf, labelOptions } from "../components/labels";
import { companyReason, probeNotTried, probeParts, systemName, systemWords } from "../components/reasons";
import { Badge, Empty, ErrorBox, ExternalLink, Loading, PageHeader, Skeleton, errorText, formatIstParts } from "../components/ui";
import "./CompaniesPage.css";

type Tone = "slate" | "green" | "amber" | "red";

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

function EditForm({ company, kinds, onSave, onCancel, busy }: {
  company: CompanyOut;
  kinds: readonly AtsKindOut[];
  onSave: (p: CompanyPatch) => void;
  onCancel: () => void;
  busy: boolean;
}) {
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
        {kinds.map((k) => (
          <option key={k.key} value={k.key}>
            {k.label}
          </option>
        ))}
        {company.ats && !kinds.some((k) => k.key === company.ats) && <option value={company.ats}>{systemWords(company.ats, kinds)}</option>}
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

// ---------------------------------------------------------------- feed check (design 4.8)

const IN_PROGRESS = "A run is already in progress.";
/** 422 answers whose words the owner can act on; any other 422 is a field list. */
const PLAIN_422 = ["This company was removed. Add it back first.", "This board name is not valid for this hiring system."];
/** A broken config file: the server names it; the owner fixes it by hand. */
const BROKEN_CONFIG = /^config\/[\w.-]+\.yaml is missing or invalid\.$/;
/** find-feed takes at most this many skips: Look further stops once this many boards were tried. */
const MAX_SKIP = 50;

/** A refusal of the feed check in plain words. The status is read from the error itself. */
function feedErrorText(e: unknown): string {
  const status = (e as { status?: unknown } | null)?.status;
  const text = errorText(e);
  if (status === 409 && text === IN_PROGRESS) return `${text} Try again when the run has finished.`;
  if (status === 403) return "JobHunter could not tell that this press came from the app. Reload the page and try again.";
  if (status === 422 && !PLAIN_422.includes(text)) return "JobHunter could not use this request. Reload the page and try again.";
  if (status === 500 && BROKEN_CONFIG.test(text)) return `${text} Fix the file, then try again.`;
  return text;
}

/** "Checked 23 Dec 2026, 2:30 pm IST", the time kept on one line. */
function checkedText(iso: string | null): string {
  if (!iso) return "Never checked";
  const { date, time } = formatIstParts(iso);
  return time ? `Checked ${date}, ${time.replace(/ /g, "\u00a0")}` : `Checked ${date}`;
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "Greenhouse, Lever and Ashby" */
function listNames(names: string[]): string {
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

function lookingText(kinds: readonly AtsKindOut[]): string {
  return `Looking on ${listNames(kinds.map((k) => k.label))}. This usually takes less than a minute.`;
}

/** The warning before a confirm, from the row's open jobs and the system's rule in meta. */
function confirmWarning(openJobs: number, mayClose: boolean): string | null {
  if (openJobs <= 0) return null;
  const has = `This company has ${plural(openJobs, "open job", "open jobs")}.`;
  return mayClose
    ? `${has} Jobs that the new board does not list may close after 2 full reads of it.`
    : `${has} This system does not close jobs yet.`;
}

/** What the owner reads after a confirm, from the saved answer. */
function savedText(out: Pick<ConfirmFeedOut, "old_open_jobs" | "may_close">): string {
  const n = out.old_open_jobs;
  if (n <= 0) return "Saved. The next run reads this board.";
  const jobs = plural(n, "job", "jobs");
  return out.may_close
    ? `${jobs} from the careers page will close after 2 full reads of the new board, unless the new board also lists them.`
    : `${jobs} from the careers page ${n === 1 ? "stays" : "stay"} open. This system does not close jobs yet.`;
}

/** True when the row already has an official feed: a known feed system and a board name. */
function hasFeed(c: CompanyOut, kinds: readonly AtsKindOut[]): boolean {
  return !!c.ats_token && kinds.some((k) => k.key === c.ats);
}

const PROBE_TONE: Record<ProbeStatus, "green" | "amber" | "slate"> = {
  found: "green",
  empty: "slate",
  not_found: "slate",
  unsure: "amber",
};
const PROBE_ICON: Record<ProbeStatus, IconName> = {
  found: "check-circle",
  empty: "minus-circle",
  not_found: "dashed-circle",
  unsure: "alert-triangle",
};

/** One board: its system and its name without letter case (the backend compares them so too). */
function probeKey(p: { system: string; token: string }): string {
  return `${p.system}\u0000${p.token.toLowerCase()}`;
}

/**
 * The lines after a press: a line that was not tried is replaced in its place by the new answer
 * for the same board; new boards go below; a board is never shown twice.
 */
function mergeProbes(shown: readonly FeedProbeOut[], answer: readonly FeedProbeOut[]): FeedProbeOut[] {
  const lines = [...shown];
  for (const probe of answer) {
    const at = lines.findIndex((p) => probeKey(p) === probeKey(probe));
    if (at === -1) lines.push(probe);
    else if (probeNotTried(lines[at])) lines[at] = probe;
  }
  return lines;
}

/** The boards Look further skips: only those really tried, never one that hit a limit first. */
function triedBoards(probes: readonly FeedProbeOut[]): { system: FeedProbeOut["system"]; token: string }[] {
  return probes.filter((p) => !probeNotTried(p)).map((p) => ({ system: p.system, token: p.token }));
}

/** The id of a found line's "Use this board" button. */
function useButtonId(c: CompanyOut, p: FeedProbeOut): string {
  return `co-${c.id}-use-${probeKey(p)}`;
}

interface FeedState {
  open: boolean;
  looking: "find" | "further" | null;
  probes: FeedProbeOut[];
  /** The last press stopped at a found board, so boards after it may be left to try. */
  found: boolean;
  /** Counts the answers that added or replaced lines; focus moves to the list on each. */
  answers: number;
  error: string | null;
  choosing: string | null;
  confirming: boolean;
}

const CLOSED: FeedState = { open: false, looking: null, probes: [], found: false, answers: 0, error: null, choosing: null, confirming: false };

/** What a row's company looks like to the feed check. A change resets it and drops late answers. */
function rowSignature(c: CompanyOut): string {
  return [c.id, c.ats, c.ats_token, c.watch, c.careers_url].join("\u0000");
}

/**
 * The feed check of one row. One press at a time (a ref, not only the disabled button); every
 * answer is dropped when the row changed or went away while it was on its way.
 */
function useFeedCheck(c: CompanyOut, onConfirmed: (out: ConfirmFeedOut) => void, onSaved: () => void) {
  const [state, setState] = useState<FeedState>(CLOSED);
  const gen = useRef(0);
  const inFlight = useRef(false);
  const signature = rowSignature(c);

  useEffect(() => {
    setState(CLOSED);
    return () => {
      gen.current += 1;
      inFlight.current = false;
    };
  }, [signature]);

  /** Runs one call; its answer is used only while the row is still the same. */
  async function guarded<T>(task: () => Promise<T>, onDone: (value: T) => void, onError: (e: unknown) => void) {
    inFlight.current = true;
    const mine = gen.current;
    try {
      const value = await task();
      if (mine === gen.current) onDone(value);
    } catch (e) {
      if (mine === gen.current) onError(e);
    } finally {
      if (mine === gen.current) inFlight.current = false;
    }
  }

  function look(further: boolean) {
    if (inFlight.current) return;
    const before = further ? state.probes : [];
    const skip = triedBoards(before);
    setState((s) => ({ ...s, open: true, looking: further ? "further" : "find", error: null, choosing: null, probes: before }));
    void guarded(
      () => findFeed(c.id, { skip }),
      (out) => {
        const probes = mergeProbes(before, out.probes);
        const changed = probes.length !== before.length || probes.some((p, i) => p !== before[i]);
        setState((s) => ({
          ...s,
          looking: null,
          probes,
          found: out.probes.some((p) => p.status === "found"),
          answers: changed ? s.answers + 1 : s.answers,
        }));
      },
      (e) => setState((s) => ({ ...s, looking: null, error: feedErrorText(e) })),
    );
  }

  function confirm(p: FeedProbeOut) {
    if (inFlight.current) return;
    setState((s) => ({ ...s, confirming: true, error: null }));
    const save = async () => {
      const out = await confirmFeed(c.id, { system: p.system, token: p.token });
      onSaved(); // the server saved it: the list is read again even when this answer comes late
      return out;
    };
    void guarded(
      save,
      (out) => {
        setState(CLOSED);
        onConfirmed(out);
      },
      (e) => {
        setState((s) => ({ ...s, confirming: false, choosing: null, error: feedErrorText(e) }));
        // The confirm step goes away: focus goes back to the button the owner pressed first.
        requestAnimationFrame(() => document.getElementById(useButtonId(c, p))?.focus());
      },
    );
  }

  return {
    state,
    find: () => look(false),
    further: () => look(true),
    choose: (p: FeedProbeOut | null) => setState((s) => ({ ...s, choosing: p ? probeKey(p) : null })),
    confirm,
    close: () => setState(CLOSED),
  };
}

type FeedCheck = ReturnType<typeof useFeedCheck>;

/** False on the first frame, then true: a live region is put in empty and filled after, so it is read out. */
function useNextFrame(): boolean {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(frame);
  }, []);
  return ready;
}

/** Moves focus to the element once, when it first appears. */
function useFocusOnMount<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return ref;
}

function ConfirmStep({ c, probe, kinds, feed, useId }: {
  c: CompanyOut;
  probe: FeedProbeOut;
  kinds: readonly AtsKindOut[];
  feed: FeedCheck;
  useId: string;
}) {
  const yes = useFocusOnMount<HTMLButtonElement>();
  const system = systemName(probe.system, kinds);
  const board = system ? `the ${system} board` : "the board";
  // An unknown system is warned about as if it may close jobs: the safer words.
  const mayClose = kinds.find((k) => k.key === probe.system)?.may_close ?? true;
  const warning = confirmWarning(c.open_jobs, mayClose);
  const busy = feed.state.confirming;
  const back = () => {
    feed.choose(null);
    requestAnimationFrame(() => document.getElementById(useId)?.focus());
  };
  return (
    <div role="alertdialog" aria-label={`Use this board for ${c.name}`} className="confirm-row co-feed-confirm">
      <div className="co-feed-confirm-text">
        <p>
          Use {board} <span className="co-mono">{probe.token}</span> for {c.name}?
        </p>
        {warning && <p>{warning}</p>}
      </div>
      <div>
        <button
          ref={yes}
          type="button"
          className="btn-primary btn-sm"
          aria-disabled={busy || undefined}
          aria-busy={busy || undefined}
          onClick={() => !busy && feed.confirm(probe)}
        >
          {busy && <Icon name="spinner" />}
          {busy ? "Saving…" : "Yes, use this board"}
        </button>
        <button type="button" className="btn-secondary btn-sm" disabled={busy} onClick={back}>
          Not now
        </button>
      </div>
    </div>
  );
}

function ProbeLine({ c, probe, kinds, feed }: { c: CompanyOut; probe: FeedProbeOut; kinds: readonly AtsKindOut[]; feed: FeedCheck }) {
  const key = probeKey(probe);
  const system = systemName(probe.system, kinds) ?? "Another hiring system";
  const { label, reason } = probeParts(probe, kinds);
  const found = probe.status === "found";
  const useId = useButtonId(c, probe);
  const count = probe.job_count ?? 0;
  const busy = feed.state.looking !== null || feed.state.confirming;
  return (
    <li className="co-probe" data-status={probe.status}>
      <div className="co-probe-head">
        <span className="co-probe-system">{system}</span>
        <span className="co-probe-token co-mono" title={probe.token}>
          {probe.token}
        </span>
        <Badge tone={PROBE_TONE[probe.status]} icon={PROBE_ICON[probe.status]}>
          <span className="co-probe-said">
            <span className="co-probe-label">{label}</span>
            {reason && ` ${reason}`}
          </span>
        </Badge>
      </div>
      {found && (
        <div className="co-probe-found">
          <p className="co-probe-facts">
            {probe.board_name && (
              <span className="co-probe-board" title={probe.board_name}>
                {probe.board_name}
              </span>
            )}
            <span className="co-probe-count">{`${count}${probe.more ? "+" : ""} jobs`}</span>
          </p>
          {probe.sample_titles.length > 0 && (
            <ul className="co-probe-titles" aria-label={`Some jobs on the ${system} board`}>
              {probe.sample_titles.slice(0, 3).map((t, i) => (
                <li key={`${i}-${t}`} title={t}>
                  {t}
                </li>
              ))}
            </ul>
          )}
          <div className="co-probe-actions">
            <ExternalLink url={probe.board_url}>Open board</ExternalLink>
            {feed.state.choosing !== key && (
              <button
                id={useId}
                type="button"
                className="btn-secondary btn-sm"
                aria-label={`Use the ${system} board ${probe.token} for ${c.name}`}
                disabled={busy}
                onClick={() => feed.choose(probe)}
              >
                Use this board
              </button>
            )}
          </div>
        </div>
      )}
      {feed.state.choosing === key && <ConfirmStep c={c} probe={probe} kinds={kinds} feed={feed} useId={useId} />}
    </li>
  );
}

function FeedPanel({ c, kinds, feed, findId }: { c: CompanyOut; kinds: readonly AtsKindOut[]; feed: FeedCheck; findId: string }) {
  const { state } = feed;
  const list = useRef<HTMLUListElement>(null);
  const shown = state.probes.length;
  // Focus the result when an answer adds or replaces lines. A refused press leaves focus on its button.
  const seen = useRef(0);
  useEffect(() => {
    if (state.answers > seen.current) list.current?.focus();
    seen.current = state.answers;
  }, [state.answers]);
  const left = state.found || state.probes.some(probeNotTried);
  const canLookFurther = shown > 0 && left && triedBoards(state.probes).length < MAX_SKIP;
  const ready = useNextFrame();
  const looking = ready && state.looking !== null;
  const status = !ready
    ? ""
    : looking
      ? lookingText(kinds)
      : shown > 0
        ? `${plural(shown, "board", "boards")} checked. Nothing is saved until you choose "Use this board".`
        : "";
  const close = () => {
    feed.close();
    requestAnimationFrame(() => document.getElementById(findId)?.focus());
  };
  return (
    <tr role="row" className="co-extra">
      <td role="cell" colSpan={5}>
        <section className="co-feed" aria-label={`Feed check for ${c.name}`}>
          <p role="status" className="co-feed-status" data-empty={status ? undefined : "true"}>
            {looking && <Icon name="spinner" />}
            <span>{status}</span>
          </p>
          {shown > 0 && (
            <ul ref={list} tabIndex={-1} className="co-probes" aria-label={`Feed check results for ${c.name}`}>
              {state.probes.map((p) => (
                <ProbeLine key={probeKey(p)} c={c} probe={p} kinds={kinds} feed={feed} />
              ))}
            </ul>
          )}
          {state.error && <ErrorBox text={state.error} />}
          <div className="co-feed-actions">
            {canLookFurther && (
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label={`Look further for ${c.name}`}
                aria-disabled={state.looking !== null || state.confirming || undefined}
                aria-busy={state.looking === "further" || undefined}
                onClick={feed.further}
              >
                {state.looking === "further" && <Icon name="spinner" />}
                {state.looking === "further" ? "Looking…" : "Look further"}
              </button>
            )}
            <button type="button" className="btn-ghost btn-sm" aria-label={`Close the feed check for ${c.name}`} disabled={state.looking !== null} onClick={close}>
              Close
            </button>
          </div>
        </section>
      </td>
    </tr>
  );
}

function SavedNote({ c, text, busy, onCheck, onDismiss }: { c: CompanyOut; text: string; busy: boolean; onCheck: () => void; onDismiss: () => void }) {
  const ref = useFocusOnMount<HTMLDivElement>();
  return (
    <tr role="row" className="co-extra">
      <td role="cell" colSpan={5}>
        <div ref={ref} tabIndex={-1} role="status" className="confirm-row co-feed-saved" aria-label={`Board saved for ${c.name}`}>
          <p>
            <Icon name="check-circle" className="co-feed-saved-icon" />
            {text}
          </p>
          <div>
            <button type="button" className="btn-secondary btn-sm" aria-label={`Check ${c.name} now`} disabled={busy} onClick={onCheck}>
              Check now
            </button>
            <button type="button" className="btn-ghost btn-sm" aria-label={`Close the note for ${c.name}`} onClick={onDismiss}>
              Close
            </button>
          </div>
        </div>
      </td>
    </tr>
  );
}

// ---------------------------------------------------------------- rows

interface RowProps {
  company: CompanyOut;
  busy: boolean;
  kinds: readonly AtsKindOut[] | null;
  note: string | null;
  /** A board was confirmed on this page: an unverified status means the new board waits for a check. */
  confirmed: boolean;
  onPatch: (c: CompanyOut, p: CompanyPatch) => void;
  onCheck: (c: CompanyOut) => void;
  onConfirmed: (out: ConfirmFeedOut) => void;
  onSaved: () => void;
  onDismissNote: (id: number) => void;
}

function FindFeedButton({ c, feed, id }: { c: CompanyOut; feed: FeedCheck; id: string }) {
  const looking = feed.state.looking === "find";
  const blocked = feed.state.looking !== null || feed.state.confirming;
  return (
    <button
      id={id}
      type="button"
      className="btn-ghost btn-sm co-find"
      aria-label={looking ? `Looking for a feed for ${c.name}` : `Find feed for ${c.name}`}
      aria-disabled={blocked || undefined}
      aria-busy={looking || undefined}
      onClick={feed.find}
    >
      <FindFeedLabel looking={looking} />
    </button>
  );
}

/** Both labels in one grid cell, the one not in use hidden: one width idle and busy. The spinner
 * turns only while busy (CSS). */
function FindFeedLabel({ looking }: { looking: boolean }) {
  return (
    <span className="co-find-text" data-busy={looking || undefined}>
      <span className="co-find-idle">Find feed</span>
      <span className="co-find-busy">
        <Icon name="spinner" />
        Looking…
      </span>
    </span>
  );
}

/** Keeps the place of Find feed on a row without it, so the buttons line up across rows. */
function FindFeedSlot() {
  return (
    <span className="btn-ghost btn-sm co-find co-slot" aria-hidden="true">
      <FindFeedLabel looking={false} />
    </span>
  );
}

/** Pause or Resume, one width for both words, so the buttons after it do not move. */
function WatchToggle({ c, nameId, busy, onPatch }: { c: CompanyOut; nameId: string; busy: boolean; onPatch: RowProps["onPatch"] }) {
  const pause = c.watch === "active";
  return (
    <button type="button" className="btn-ghost btn-sm" aria-label={pause ? "Pause" : "Resume"} aria-describedby={nameId} disabled={busy} onClick={() => onPatch(c, { watch: pause ? "paused" : "active" })}>
      <span className="co-two-words" data-second={pause ? undefined : "true"} aria-hidden="true">
        <span>Pause</span>
        <span>Resume</span>
      </span>
    </button>
  );
}

function CompanyActions({ c, busy, nameId, findButton, onPatch, onCheck, onEdit, onRemove }: {
  c: CompanyOut;
  busy: boolean;
  nameId: string;
  findButton: ReactNode;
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
  return (
    <>
      <button type="button" className="btn-secondary btn-sm" aria-describedby={nameId} disabled={busy} onClick={() => onCheck(c)}>
        Check now
      </button>
      {findButton ?? <FindFeedSlot />}
      <button type="button" className="btn-ghost btn-sm" aria-describedby={nameId} onClick={onEdit}>
        Edit
      </button>
      <WatchToggle c={c} nameId={nameId} busy={busy} onPatch={onPatch} />
      <button type="button" className="btn-ghost btn-sm" aria-describedby={nameId} onClick={onRemove}>
        Remove
      </button>
    </>
  );
}

function CompanyRow({ company: c, busy, kinds, note, confirmed, onPatch, onCheck, onConfirmed, onSaved, onDismissNote }: RowProps) {
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const feed = useFeedCheck(c, onConfirmed, onSaved);
  const nameId = `co-name-${c.id}`;
  const findId = `co-find-${c.id}`;
  const open = editing || confirming;
  const canFind = kinds !== null && kinds.length > 0 && c.watch !== "removed" && !hasFeed(c, kinds);
  const reason = companyReason(c, kinds ?? []);
  const chip = c.ats && c.ats !== "unknown" ? systemName(c.ats, kinds ?? []) : null;
  const newBoard = confirmed && c.check_status === "unverified";
  return (
    <tbody role="rowgroup" className={`co-body${editing ? " is-editing" : ""}${open || feed.state.open || note ? " has-extra" : ""}`}>
      <tr role="row" className={`co-main${editing ? " is-current" : ""}`}>
        <td role="cell" className="co-name-cell">
          <div className="co-name" id={nameId}>
            {c.name}
          </div>
          <div className="co-sub">
            {c.careers_url ? <ExternalLink url={c.careers_url}>Careers page</ExternalLink> : <span className="co-none">No careers link</span>}
            {chip && <span className="chip">{chip}</span>}
          </div>
        </td>
        <td role="cell" data-label="Watch" className="co-watch" data-watch={c.watch}>
          <div>
            <Badge tone="slate" icon={WATCH_ICON[c.watch]}>
              {labelOf(WATCH_LABEL, c.watch)}
            </Badge>
          </div>
        </td>
        <td role="cell" data-label="Check status" className="co-check">
          <div>
            <Badge tone={CHECK_TONE[c.check_status]} icon={CHECK_ICON[c.check_status]}>
              {newBoard ? "New board not checked yet" : labelOf(CHECK_LABEL, c.check_status)}
            </Badge>
            {!newBoard && (
              <div className="co-when">
                <span>{checkedText(c.last_checked_at)}</span>
              </div>
            )}
            {reason && <p className="co-reason">{reason}</p>}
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
                findButton={canFind ? <FindFeedButton c={c} feed={feed} id={findId} /> : null}
                onPatch={onPatch}
                onCheck={onCheck}
                onEdit={() => setEditing(true)}
                onRemove={() => setConfirming(true)}
              />
            </div>
          )}
        </td>
      </tr>
      {note && <SavedNote c={c} text={note} busy={busy} onCheck={() => onCheck(c)} onDismiss={() => onDismissNote(c.id)} />}
      {feed.state.open && kinds && <FeedPanel c={c} kinds={kinds} feed={feed} findId={findId} />}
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
              kinds={kinds ?? []}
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
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [confirmed, setConfirmed] = useState<ReadonlySet<number>>(new Set());
  const kinds = useAtsKinds();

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
  const onConfirmed = (out: ConfirmFeedOut) => {
    const { old_open_jobs: _old, may_close: _may, ...saved } = out;
    setItems((list) => list?.map((c) => (c.id === saved.id ? saved : c)) ?? list);
    setNotes((n) => ({ ...n, [saved.id]: savedText(out) }));
    setConfirmed((ids) => new Set(ids).add(saved.id));
  };
  const dismissNote = (id: number) =>
    setNotes((n) => {
      const { [id]: _gone, ...rest } = n;
      return rest;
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
          {labelOptions(WATCH_LABEL).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </SelectField>
        <SelectField id="co-check" label="Check status" value={check} active={check !== ""} onChange={(v) => setCheck(v as CheckStatus | "")}>
          <option value="">Any</option>
          {labelOptions(CHECK_LABEL).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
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
              <CompanyRow
                key={c.id}
                company={c}
                busy={busy}
                kinds={kinds ?? null}
                note={notes[c.id] ?? null}
                confirmed={confirmed.has(c.id)}
                onPatch={onPatch}
                onCheck={onCheck}
                onConfirmed={onConfirmed}
                onSaved={reload}
                onDismissNote={dismissNote}
              />
            ))}
          </table>
        </div>
      )}
    </div>
  );
}
