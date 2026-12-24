// The only file in the app that calls fetch.
import type {
  CompanyIn,
  CompanyOut,
  CompanyPatch,
  CompanyQuery,
  ConfirmFeedIn,
  ConfirmFeedOut,
  Decision,
  DecisionOut,
  FactsBank,
  FindFeedIn,
  FindFeedOut,
  HealthOut,
  JobDetailOut,
  JobPage,
  JobQuery,
  ManualJobIn,
  ManualJobOut,
  MetaOut,
  ResumeOut,
  RunDetailOut,
  RunOut,
  RunStartIn,
  StatusOut,
  TodayQueueOut,
  TrackerQuery,
} from "./types";

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function detailToText(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : ""))
      .filter((s) => s.length > 0);
    return parts.length > 0 ? parts.join("; ") : null;
  }
  return null;
}

async function errorFrom(res: Response): Promise<ApiError> {
  let message = "";
  try {
    const body: unknown = await res.json();
    if (body && typeof body === "object" && "detail" in body) {
      message = detailToText((body as { detail: unknown }).detail) ?? "";
    }
  } catch {
    // Body was not JSON; fall back to a generic message below.
  }
  if (!message) {
    message =
      res.status >= 500
        ? "The server had a problem. Check that the backend is running."
        : `The request failed (error ${res.status}).`;
  }
  return new ApiError(message, res.status);
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    const headers = new Headers(init?.headers);
    headers.set("X-JobHunter", "1");
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError("Cannot reach the backend. Start it with make dev. On Windows use ./jh.ps1 dev.", 0);
  }
  return res;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await request(path, init);
  if (!res.ok) throw await errorFrom(res);
  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthOut> {
  return json<HealthOut>("/api/health");
}

export function getStatus(): Promise<StatusOut> {
  return json<StatusOut>("/api/status");
}

/** Returns null when no resume has been parsed yet (404). */
export async function getResume(): Promise<ResumeOut | null> {
  const res = await request("/api/resume");
  if (res.status === 404) return null;
  if (!res.ok) throw await errorFrom(res);
  return (await res.json()) as ResumeOut;
}

/** Parses the PDF on disk, or the uploaded file when one is given. */
export function parseResume(file?: File): Promise<ResumeOut> {
  if (!file) return json<ResumeOut>("/api/resume/parse", { method: "POST" });
  const body = new FormData();
  body.append("file", file);
  return json<ResumeOut>("/api/resume/parse", { method: "POST", body });
}

function sendJson(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function saveResumeFacts(facts: FactsBank, expectedUpdatedAt: string): Promise<ResumeOut> {
  return json<ResumeOut>(
    "/api/resume/facts",
    sendJson("PUT", { facts, expected_updated_at: expectedUpdatedAt }),
  );
}

export function confirmResume(expectedUpdatedAt: string): Promise<ResumeOut> {
  return json<ResumeOut>(
    "/api/resume/confirm",
    sendJson("POST", { expected_updated_at: expectedUpdatedAt }),
  );
}

/** Builds "?a=1&b=2" from the filled-in values only. */
export function buildQuery(params: object): string {
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    out.set(key, String(value));
  }
  const text = out.toString();
  return text ? `?${text}` : "";
}

export function listJobs(query: JobQuery = {}): Promise<JobPage> {
  return json<JobPage>(`/api/jobs${buildQuery(query)}`);
}

export function getJob(id: number): Promise<JobDetailOut> {
  return json<JobDetailOut>(`/api/jobs/${id}`);
}

export function addManualJob(body: ManualJobIn): Promise<ManualJobOut> {
  return json<ManualJobOut>("/api/jobs/manual", sendJson("POST", body));
}

export function listCompanies(query: CompanyQuery = {}): Promise<CompanyOut[]> {
  return json<CompanyOut[]>(`/api/companies${buildQuery(query)}`);
}

export function addCompany(body: CompanyIn): Promise<CompanyOut> {
  return json<CompanyOut>("/api/companies", sendJson("POST", body));
}

export function patchCompany(id: number, body: CompanyPatch): Promise<CompanyOut> {
  return json<CompanyOut>(`/api/companies/${id}`, sendJson("PATCH", body));
}

/** Tries the company's name on the official job feeds. Saves nothing. Can take about a minute. */
export function findFeed(id: number, body: FindFeedIn = {}): Promise<FindFeedOut> {
  return json<FindFeedOut>(`/api/companies/${id}/find-feed`, sendJson("POST", body));
}

/** Saves the board the owner chose, after the server checks it again. */
export function confirmFeed(id: number, body: ConfirmFeedIn): Promise<ConfirmFeedOut> {
  return json<ConfirmFeedOut>(`/api/companies/${id}/confirm-feed`, sendJson("POST", body));
}

export function listRuns(): Promise<RunOut[]> {
  return json<RunOut[]>("/api/runs");
}

export function getRun(id: number): Promise<RunDetailOut> {
  return json<RunDetailOut>(`/api/runs/${id}`);
}

export function startRun(body: RunStartIn = {}): Promise<RunOut> {
  return json<RunOut>("/api/runs", sendJson("POST", body));
}

export function getMeta(): Promise<MetaOut> {
  return json<MetaOut>("/api/meta");
}

export function getTodayQueue(limit?: number): Promise<TodayQueueOut> {
  return json<TodayQueueOut>(`/api/today/queue${buildQuery({ limit })}`);
}

export function decideJob(id: number, decision: Decision): Promise<DecisionOut> {
  return json<DecisionOut>(`/api/jobs/${id}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision }),
  });
}

export function undoDecision(id: number): Promise<DecisionOut> {
  return json<DecisionOut>(`/api/jobs/${id}/decision`, { method: "DELETE" });
}

export function listTracker(query: TrackerQuery = {}): Promise<JobPage> {
  return json<JobPage>(`/api/tracker${buildQuery(query)}`);
}
