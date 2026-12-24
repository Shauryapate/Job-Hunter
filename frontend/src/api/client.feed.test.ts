import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, makeConfirmFeed, makeProbe } from "../test/fixtures";
import { confirmFeed, findFeed } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
});

function stub(res: Response) {
  const fn = vi.fn(async () => res.clone());
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("feed check calls", () => {
  it("findFeed POSTs the skip list with the app header", async () => {
    const fn = stub(jsonResponse({ probes: [makeProbe()] }));
    const out = await findFeed(5, { skip: [{ system: "lever", token: "kestrellabs" }] });
    const [path, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/companies/5/find-feed");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-JobHunter")).toBe("1");
    expect(JSON.parse(init.body as string)).toEqual({ skip: [{ system: "lever", token: "kestrellabs" }] });
    expect(out.probes[0].status).toBe("found");
  });

  it("confirmFeed POSTs exactly the system and token", async () => {
    const fn = stub(jsonResponse(makeConfirmFeed({ old_open_jobs: 2 })));
    const out = await confirmFeed(5, { system: "greenhouse", token: "kestrellabs" });
    const [path, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/companies/5/confirm-feed");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-JobHunter")).toBe("1");
    expect(JSON.parse(init.body as string)).toEqual({ system: "greenhouse", token: "kestrellabs" });
    expect(out.old_open_jobs).toBe(2);
  });

  it("gives the 409 detail as the error text, with the status", async () => {
    stub(jsonResponse({ detail: "This board lists no jobs, so it cannot be confirmed." }, 409));
    await expect(confirmFeed(5, { system: "pinpoint", token: "kestrel" })).rejects.toMatchObject({
      message: "This board lists no jobs, so it cannot be confirmed.",
      status: 409,
    });
  });
});
