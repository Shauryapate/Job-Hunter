// The only file in the app that calls fetch.
import type { FactsBank, HealthOut, ResumeOut, StatusOut } from "./types";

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
    res = await fetch(path, init);
  } catch {
    throw new ApiError("Cannot reach the backend. Start it with ./jh.ps1 dev or ./jh.ps1 up.", 0);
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

export function saveResumeFacts(facts: FactsBank): Promise<ResumeOut> {
  return json<ResumeOut>("/api/resume/facts", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ facts }),
  });
}

export function confirmResume(): Promise<ResumeOut> {
  return json<ResumeOut>("/api/resume/confirm", { method: "POST" });
}
