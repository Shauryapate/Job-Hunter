import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { jsonResponse } from "../test/fixtures";
import ResumePage from "./ResumePage";
import SettingsPage from "./SettingsPage";

// These tests use the real API client and replace only fetch, so they cover the whole chain.

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("when the API is down", () => {
  it("the Resume page shows an error, not a blank page, and can try again", async () => {
    render(<ResumePage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "none" }, 404)));
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Read my resume" })).toBeInTheDocument();
  });

  it("the Resume page shows the backend message for a server error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "Database is down." }, 500)));
    render(<ResumePage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Database is down.");
  });

  it("the Settings page shows an error", async () => {
    render(<SettingsPage />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
