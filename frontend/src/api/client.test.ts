import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, makeFacts, makeResume, makeStatus } from "../test/fixtures";
import {
  ApiError,
  addCompany,
  addManualJob,
  buildQuery,
  confirmResume,
  getHealth,
  getJob,
  getMeta,
  getResume,
  getRun,
  getStatus,
  listCompanies,
  listJobs,
  listRuns,
  parseResume,
  patchCompany,
  saveResumeFacts,
  startRun,
} from "./client";

function mockFetch(res: Response | Error) {
  const fn = vi.fn(async () => {
    if (res instanceof Error) throw res;
    return res.clone();
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("getHealth and getStatus return parsed JSON", async () => {
    mockFetch(jsonResponse({ status: "ok", db: "ok", version: "1" }));
    expect((await getHealth()).status).toBe("ok");
    mockFetch(jsonResponse(makeStatus()));
    expect((await getStatus()).providers.gemini.configured).toBe(true);
  });

  it("getResume returns null on 404", async () => {
    mockFetch(jsonResponse({ detail: "No resume" }, 404));
    expect(await getResume()).toBeNull();
  });

  it("getResume returns the resume on 200", async () => {
    mockFetch(jsonResponse(makeResume()));
    expect((await getResume())?.id).toBe(1);
  });

  it("maps a detail string to ApiError", async () => {
    mockFetch(jsonResponse({ detail: "PDF file not found" }, 400));
    await expect(parseResume()).rejects.toMatchObject({
      name: "ApiError",
      message: "PDF file not found",
      status: 400,
    });
  });

  it("maps validation error lists to a readable message", async () => {
    mockFetch(jsonResponse({ detail: [{ msg: "field required" }, { msg: "bad type" }] }, 422));
    await expect(saveResumeFacts(makeFacts(), "t1")).rejects.toThrow("field required; bad type");
  });

  it("uses a friendly message for a 500 with no JSON body", async () => {
    mockFetch(new Response("boom", { status: 500 }));
    const err = await confirmResume("t1").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toMatch(/backend is running/);
  });

  it("reports an unreachable backend", async () => {
    mockFetch(new TypeError("Failed to fetch"));
    await expect(getStatus()).rejects.toThrow("Cannot reach the backend. Start it with make dev. On Windows use ./jh.ps1 dev.");
  });

  it("parseResume sends multipart when a file is given and nothing otherwise", async () => {
    const fn = mockFetch(jsonResponse(makeResume()));
    await parseResume();
    const first = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(first[0]).toBe("/api/resume/parse");
    expect(first[1].method).toBe("POST");
    expect(first[1].body).toBeUndefined();

    fn.mockClear();
    await parseResume(new File(["x"], "cv.pdf", { type: "application/pdf" }));
    const second = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(second[1].body).toBeInstanceOf(FormData);
    expect((second[1].body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("saveResumeFacts PUTs facts and expected_updated_at", async () => {
    const fn = mockFetch(jsonResponse(makeResume()));
    await saveResumeFacts(makeFacts(), "t1");
    const call = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/resume/facts");
    expect(call[1].method).toBe("PUT");
    expect(Object.keys(JSON.parse(call[1].body as string))).toEqual(["facts", "expected_updated_at"]);
    expect(JSON.parse(call[1].body as string).expected_updated_at).toBe("t1");
  });

  it("confirmResume POSTs expected_updated_at", async () => {
    const fn = mockFetch(jsonResponse(makeResume()));
    await confirmResume("2026-01-01T10:00:00Z");
    const call = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/resume/confirm");
    expect(JSON.parse(call[1].body as string)).toEqual({ expected_updated_at: "2026-01-01T10:00:00Z" });
  });

  it("sends X-JobHunter: 1 on every call", async () => {
    const fn = mockFetch(jsonResponse({}));
    const calls: (() => Promise<unknown>)[] = [
      () => getHealth(),
      () => getStatus(),
      () => getResume(),
      () => parseResume(),
      () => parseResume(new File(["x"], "cv.pdf")),
      () => saveResumeFacts(makeFacts(), "t"),
      () => confirmResume("t"),
      () => listJobs(),
      () => getJob(1),
      () => addManualJob({ url: "https://example.com/j" }),
      () => listCompanies(),
      () => addCompany({ name: "Acme" }),
      () => patchCompany(1, { watch: "paused" }),
      () => listRuns(),
      () => getRun(1),
      () => startRun(),
      () => getMeta(),
    ];
    for (const call of calls) await call();
    expect(fn).toHaveBeenCalledTimes(calls.length);
    for (const c of fn.mock.calls as unknown as [string, RequestInit][]) {
      expect(new Headers(c[1].headers).get("X-JobHunter")).toBe("1");
    }
  });

  it("keeps the JSON content type next to the app header", async () => {
    const fn = mockFetch(jsonResponse({}));
    await startRun({ dry_run: true });
    const call = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(new Headers(call[1].headers).get("Content-Type")).toBe("application/json");
  });

  it("buildQuery keeps only filled values", () => {
    expect(buildQuery({ q: "data", status: "all", city: "", page: 2, source: undefined })).toBe("?q=data&status=all&page=2");
    expect(buildQuery({})).toBe("");
  });

  it("listJobs puts the filters in the query string", async () => {
    const fn = mockFetch(jsonResponse({ items: [], total: 0, page: 1, page_size: 25 }));
    await listJobs({ q: "ml", workplace: "remote", company_id: 3 });
    expect((fn.mock.calls[0] as unknown as [string])[0]).toBe("/api/jobs?q=ml&workplace=remote&company_id=3");
  });

  it("startRun POSTs the body and getRun reads one run", async () => {
    const fn = mockFetch(jsonResponse({}));
    await startRun({ only: ["acme"] });
    await getRun(5);
    const first = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(first[0]).toBe("/api/runs");
    expect(first[1].method).toBe("POST");
    expect(JSON.parse(first[1].body as string)).toEqual({ only: ["acme"] });
    expect((fn.mock.calls[1] as unknown as [string])[0]).toBe("/api/runs/5");
  });

  it("patchCompany PATCHes the company", async () => {
    const fn = mockFetch(jsonResponse({}));
    await patchCompany(4, { watch: "removed" });
    const call = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/companies/4");
    expect(call[1].method).toBe("PATCH");
  });
});
