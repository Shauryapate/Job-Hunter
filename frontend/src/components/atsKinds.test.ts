import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeAtsKinds, makeMeta } from "../test/fixtures";
import { loadAtsKinds } from "./atsKinds";

vi.mock("../api/client");
const api = vi.mocked(client);

beforeEach(() => {
  vi.resetAllMocks();
});

describe("loadAtsKinds", () => {
  it("returns the feed systems from meta", async () => {
    api.getMeta.mockResolvedValue(makeMeta());
    expect(await loadAtsKinds()).toEqual(makeAtsKinds());
  });

  it("returns null when meta fails or has no systems", async () => {
    api.getMeta.mockRejectedValue(new Error("Cannot reach the backend."));
    expect(await loadAtsKinds()).toBeNull();
    const { ats_kinds: _gone, ...old } = makeMeta();
    api.getMeta.mockResolvedValue(old as ReturnType<typeof makeMeta>);
    expect(await loadAtsKinds()).toBeNull();
  });
});
