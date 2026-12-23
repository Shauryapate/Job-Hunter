import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeJob, makeJobPage, makeMeta } from "../test/fixtures";
import JobsPage from "./JobsPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage() {
  return render(
    <MemoryRouter>
      <JobsPage />
    </MemoryRouter>,
  );
}

function lastQuery() {
  return api.listJobs.mock.calls.at(-1)?.[0];
}

beforeEach(() => {
  vi.resetAllMocks();
  api.getMeta.mockResolvedValue(makeMeta());
  api.listJobs.mockResolvedValue(makeJobPage([makeJob()]));
});

describe("JobsPage decision filter and tag", () => {
  it("offers the four decision choices and sends none by default", async () => {
    renderPage();
    await screen.findByRole("link", { name: "Data Scientist" });
    const select = screen.getByLabelText("Decision");
    const labels = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(labels).toEqual(["Any decision", "Saved", "Skipped", "Not decided"]);
    expect(lastQuery()).toEqual({ status: "open", page: 1, page_size: 25 });
  });

  it.each([
    ["keep", "Saved"],
    ["skip", "Skipped"],
    ["none", "Not decided"],
  ])("sends decision=%s and goes back to page 1", async (value, _label) => {
    renderPage();
    await screen.findByRole("link", { name: "Data Scientist" });
    await userEvent.selectOptions(screen.getByLabelText("Decision"), value);
    await waitFor(() => expect(lastQuery()).toMatchObject({ decision: value, page: 1 }));
  });

  it("drops the decision from the query when set back to any", async () => {
    renderPage();
    await screen.findByRole("link", { name: "Data Scientist" });
    await userEvent.selectOptions(screen.getByLabelText("Decision"), "keep");
    await userEvent.selectOptions(screen.getByLabelText("Decision"), "");
    await waitFor(() => expect(lastQuery()?.decision ?? "").toBe(""));
  });

  it("shows a Saved tag on a kept job and a Skipped tag on a skipped one", async () => {
    api.listJobs.mockResolvedValue(
      makeJobPage([
        makeJob({ id: 1, title: "Kept Role", decision: "keep" }),
        makeJob({ id: 2, title: "Skipped Role", decision: "skip" }),
        makeJob({ id: 3, title: "Plain Role", decision: null }),
      ]),
    );
    renderPage();
    await screen.findByRole("link", { name: "Kept Role" });
    const rows = screen.getAllByRole("listitem");
    expect(within(rows[0]).getByText("Saved")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Skipped")).toBeInTheDocument();
    expect(within(rows[2]).queryByText("Saved")).toBeNull();
    expect(within(rows[2]).queryByText("Skipped")).toBeNull();
  });
});
