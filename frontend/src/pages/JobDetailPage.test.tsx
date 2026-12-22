import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeJobDetail } from "../test/fixtures";
import JobDetailPage from "./JobDetailPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage(path = "/jobs/7") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/jobs/:id" element={<JobDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
});

describe("JobDetailPage", () => {
  it("shows loading first", () => {
    api.getJob.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading the job");
  });

  it("shows the job, links, placeholders and the description as plain text", async () => {
    api.getJob.mockResolvedValue(makeJobDetail());
    renderPage();
    expect(await screen.findByRole("heading", { level: 1, name: "Data Scientist" })).toBeInTheDocument();
    expect(api.getJob).toHaveBeenCalledWith(7);
    const open = screen.getByRole("link", { name: "Open posting" });
    expect(open).toHaveAttribute("href", "https://jobs.example.com/acme/7");
    expect(open).toHaveAttribute("target", "_blank");
    expect(open).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: "Apply link" })).toHaveAttribute("href", "https://jobs.example.com/acme/7/apply");
    expect(screen.getByText("Score (Phase 2)")).toBeInTheDocument();
    expect(screen.getByText("Tailored resume (Phase 3)")).toBeInTheDocument();
    const desc = screen.getByText(/Line one/);
    expect(desc).toHaveStyle({ whiteSpace: "pre-wrap" });
    expect(desc.textContent).toContain("<b>not bold</b>");
    expect(desc.querySelector("b")).toBeNull();
  });

  it("does not render a javascript: URL as a link", async () => {
    api.getJob.mockResolvedValue(
      makeJobDetail({
        apply_url: "javascript:alert(1)",
        url: "javascript:alert(2)",
        sources: [
          { kind: "manual", source_key: "m", url: "javascript:alert(3)", first_seen_at: "2026-12-02T04:00:00Z", last_seen_at: "2026-12-02T04:00:00Z", closed_at: null },
        ],
      }),
    );
    const { container } = renderPage();
    await screen.findByRole("heading", { level: 1, name: "Data Scientist" });
    expect(screen.queryByRole("link", { name: "Open posting" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Apply link" })).not.toBeInTheDocument();
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect(screen.getByText("No apply link")).toBeInTheDocument();
  });

  it("shows an error", async () => {
    api.getJob.mockRejectedValue(new Error("Not found"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Not found");
  });

  it("rejects a bad id without calling the API", async () => {
    renderPage("/jobs/abc");
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid");
    expect(api.getJob).not.toHaveBeenCalled();
  });
});
