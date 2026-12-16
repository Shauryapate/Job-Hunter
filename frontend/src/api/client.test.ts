import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, makeFacts, makeResume, makeStatus } from "../test/fixtures";
import {
  ApiError,
  confirmResume,
  getHealth,
  getResume,
  getStatus,
  parseResume,
  saveResumeFacts,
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
    await expect(saveResumeFacts(makeFacts())).rejects.toThrow("field required; bad type");
  });

  it("uses a friendly message for a 500 with no JSON body", async () => {
    mockFetch(new Response("boom", { status: 500 }));
    const err = await confirmResume().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toMatch(/backend is running/);
  });

  it("reports an unreachable backend", async () => {
    mockFetch(new TypeError("Failed to fetch"));
    await expect(getStatus()).rejects.toThrow("Cannot reach the backend. Start it with ./jh.ps1 dev or ./jh.ps1 up.");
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

  it("saveResumeFacts PUTs { facts }", async () => {
    const fn = mockFetch(jsonResponse(makeResume()));
    await saveResumeFacts(makeFacts());
    const call = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(call[0]).toBe("/api/resume/facts");
    expect(call[1].method).toBe("PUT");
    expect(Object.keys(JSON.parse(call[1].body as string))).toEqual(["facts"]);
  });
});
