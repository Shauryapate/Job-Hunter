import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { StatusOut } from "../api/types";
import { makeStatus } from "../test/fixtures";
import SettingsPage from "./SettingsPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function statusWith(change: (s: StatusOut) => void): StatusOut {
  const status = makeStatus();
  change(status);
  return status;
}

beforeEach(() => {
  vi.resetAllMocks();
});

describe("SettingsPage", () => {
  it("shows a loading message first", () => {
    api.getStatus.mockReturnValue(new Promise(() => {}));
    render(<SettingsPage />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading status");
  });

  it("shows each provider key state and its calls used today", async () => {
    api.getStatus.mockResolvedValue(makeStatus());
    render(<SettingsPage />);
    expect(await screen.findByText("Groq key: not added yet")).toBeInTheDocument();
    expect(screen.getByText("Gemini key: added")).toBeInTheDocument();
    expect(screen.getByText("0 of 500 calls used today")).toBeInTheDocument();
    expect(screen.getByText("3 of 100 calls used today")).toBeInTheDocument();
  });

  it("shows both keys as added and no hint when both are configured", async () => {
    api.getStatus.mockResolvedValue(
      statusWith((s) => {
        s.providers.groq.configured = true;
      }),
    );
    render(<SettingsPage />);
    expect(await screen.findByText("Groq key: added")).toBeInTheDocument();
    expect(screen.queryByText("See docs/OWNER_TODO.md")).not.toBeInTheDocument();
  });

  it.each([
    [false, false, "No resume has been read yet."],
    [true, false, "Your resume is read but not confirmed yet."],
    [true, true, "Your resume is read and confirmed."],
  ])("describes the resume state (exists=%s, confirmed=%s)", async (exists, confirmed, text) => {
    api.getStatus.mockResolvedValue(
      statusWith((s) => {
        s.resume = { exists, confirmed };
      }),
    );
    render(<SettingsPage />);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("shows an error alert and no provider list when the API is down", async () => {
    api.getStatus.mockRejectedValue(new Error("Cannot reach the backend."));
    render(<SettingsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
    expect(screen.queryByText(/key:/)).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
