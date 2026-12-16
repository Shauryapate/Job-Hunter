import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "./api/client";
import App from "./App";
import { makeStatus } from "./test/fixtures";

vi.mock("./api/client");
const api = vi.mocked(client);

beforeEach(() => {
  vi.resetAllMocks();
  api.getResume.mockResolvedValue(null);
  api.getStatus.mockResolvedValue(makeStatus());
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("navigation", () => {
  const placeholders: [string, string, string][] = [
    ["/", "Today", "Phase 2"],
    ["/jobs", "Jobs", "Phase 1"],
    ["/jobs/42", "Job detail", "Phase 2"],
    ["/tracker", "Tracker", "Phase 4"],
    ["/companies", "Companies", "Phase 1"],
    ["/analytics", "Analytics", "Phase 5"],
    ["/coach", "Coach", "Phase 6"],
    ["/runs", "Runs", "Phase 1"],
  ];

  it.each(placeholders)("%s shows the %s placeholder", (path, name, phase) => {
    renderAt(path);
    expect(screen.getByRole("heading", { level: 1, name })).toBeInTheDocument();
    expect(screen.getByText(`Coming in ${phase}`)).toBeInTheDocument();
  });

  it("/resume renders the Resume page", async () => {
    renderAt("/resume");
    expect(await screen.findByRole("heading", { level: 1, name: "Resume" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Read my resume" })).toBeInTheDocument();
  });

  it("/settings renders provider status in plain words", async () => {
    renderAt("/settings");
    expect(await screen.findByText("Groq key: not added yet")).toBeInTheDocument();
    expect(screen.getByText("See docs/OWNER_TODO.md")).toBeInTheDocument();
    expect(screen.getByText("Gemini key: added")).toBeInTheDocument();
    expect(screen.getByText(/Backend version: 0.1.0/)).toBeInTheDocument();
  });

  it("the sidebar links to every page", () => {
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const label of ["Today", "Jobs", "Tracker", "Companies", "Analytics", "Coach", "Resume", "Runs", "Settings"]) {
      expect(nav).toHaveTextContent(label);
    }
  });

  it("the phone menu opens and navigates", async () => {
    renderAt("/");
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));
    const dialog = screen.getByRole("dialog", { name: "Menu" });
    await userEvent.click(dialog.querySelector('a[href="/tracker"]') as HTMLElement);
    expect(screen.getByRole("heading", { level: 1, name: "Tracker" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
