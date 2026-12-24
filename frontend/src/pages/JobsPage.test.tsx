import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { apiError, makeJob, makeJobDetail, makeJobPage, makeMeta } from "../test/fixtures";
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

beforeEach(() => {
  vi.resetAllMocks();
  api.getMeta.mockResolvedValue(makeMeta());
  api.listJobs.mockResolvedValue(makeJobPage([makeJob()]));
});

function lastQuery() {
  return api.listJobs.mock.calls.at(-1)?.[0];
}

describe("JobsPage", () => {
  it("shows loading first", () => {
    api.listJobs.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading jobs");
  });

  it("shows jobs with a link to the detail page", async () => {
    renderPage();
    const link = await screen.findByRole("link", { name: "Data Scientist" });
    expect(link).toHaveAttribute("href", "/jobs/7");
    expect(screen.getByText("Acme Analytics")).toBeInTheDocument();
    expect(screen.getByRole("list")).toHaveTextContent("Greenhouse");
  });

  it("shows an empty state", async () => {
    api.listJobs.mockResolvedValue(makeJobPage([]));
    renderPage();
    expect(await screen.findByText(/No jobs match/)).toBeInTheDocument();
  });

  it("shows an error", async () => {
    api.listJobs.mockRejectedValue(new Error("Cannot reach the backend."));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
  });

  it("starts with open jobs and builds the query from the filters", async () => {
    renderPage();
    await screen.findByRole("link", { name: "Data Scientist" });
    expect(lastQuery()).toEqual({ status: "open", page: 1, page_size: 25 });

    await userEvent.type(screen.getByLabelText("Search jobs"), " ml ");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ q: "ml" }));

    await userEvent.selectOptions(screen.getByLabelText("Status"), "all");
    await userEvent.selectOptions(screen.getByLabelText("Workplace"), "remote");
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "City" }), "Pune");
    await userEvent.selectOptions(screen.getByLabelText("Source"), "lever");
    await userEvent.selectOptions(screen.getByLabelText("Role family"), "data_scientist");
    await waitFor(() =>
      expect(lastQuery()).toEqual({
        q: "ml",
        status: "all",
        workplace: "remote",
        city: "Pune",
        source: "lever",
        family: "data_scientist",
        page: 1,
        page_size: 25,
      }),
    );
  });

  it("pages forward and goes back to page 1 when a filter changes", async () => {
    api.listJobs.mockResolvedValue({ items: [makeJob()], total: 60, page: 1, page_size: 25 });
    renderPage();
    await screen.findByText("Page 1 of 3");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ page: 2 }));
    await userEvent.selectOptions(screen.getByLabelText("Status"), "closed");
    await waitFor(() => expect(lastQuery()).toMatchObject({ status: "closed", page: 1 }));
  });

  describe("add a job", () => {
    it("sends a link", async () => {
      api.addManualJob.mockResolvedValue({ ...makeJobDetail({ id: 9 }), merged: false });
      renderPage();
      await userEvent.click(screen.getByText("Add a job"));
      await userEvent.type(screen.getByLabelText("Link to the job"), "https://jobs.example.com/x");
      await userEvent.click(screen.getByRole("button", { name: "Add job" }));
      await waitFor(() => expect(api.addManualJob).toHaveBeenCalledWith({ url: "https://jobs.example.com/x" }));
      expect(await screen.findByRole("link", { name: "Open it" })).toHaveAttribute("href", "/jobs/9");
    });

    it("sends pasted text and leaves empty optional fields out", async () => {
      api.addManualJob.mockResolvedValue({ ...makeJobDetail({ id: 9 }), merged: true });
      renderPage();
      await userEvent.click(screen.getByText("Add a job"));
      await userEvent.click(screen.getByRole("button", { name: "Paste the text" }));
      await userEvent.type(screen.getByLabelText("Job title"), "ML Engineer");
      await userEvent.type(screen.getByLabelText("Company"), "Acme Analytics");
      await userEvent.type(screen.getByLabelText("Job text"), "Build models.");
      await userEvent.click(screen.getByRole("button", { name: "Add job" }));
      await waitFor(() =>
        expect(api.addManualJob).toHaveBeenCalledWith({ title: "ML Engineer", company: "Acme Analytics", text: "Build models." }),
      );
      expect(await screen.findByText(/already known/)).toBeInTheDocument();
    });

    it("sends the optional location and link in text mode", async () => {
      api.addManualJob.mockResolvedValue({ ...makeJobDetail(), merged: false });
      renderPage();
      await userEvent.click(screen.getByText("Add a job"));
      await userEvent.click(screen.getByRole("button", { name: "Paste the text" }));
      await userEvent.type(screen.getByLabelText("Job title"), "T");
      await userEvent.type(screen.getByLabelText("Company"), "C");
      await userEvent.type(screen.getByLabelText("Location (optional)"), "Pune");
      await userEvent.type(screen.getByLabelText("Job text"), "Body");
      await userEvent.type(screen.getByLabelText("Link to the job (optional)"), "https://jobs.example.com/y");
      await userEvent.click(screen.getByRole("button", { name: "Add job" }));
      await waitFor(() =>
        expect(api.addManualJob).toHaveBeenCalledWith({
          title: "T",
          company: "C",
          text: "Body",
          location: "Pune",
          url: "https://jobs.example.com/y",
        }),
      );
    });

    it("shows the 422 message", async () => {
      api.addManualJob.mockRejectedValue(
        apiError("This site cannot be read by the app. Paste the job text instead.", 422),
      );
      renderPage();
      await userEvent.click(screen.getByText("Add a job"));
      await userEvent.type(screen.getByLabelText("Link to the job"), "https://www.example.com/j");
      await userEvent.click(screen.getByRole("button", { name: "Add job" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("Paste the job text instead.");
    });
  });
});
