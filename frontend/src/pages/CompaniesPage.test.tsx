import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { apiError, makeCompany, makeMeta, makeRun } from "../test/fixtures";
import CompaniesPage from "./CompaniesPage";

vi.mock("../api/client");
const api = vi.mocked(client);

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/companies"]}>
      <Routes>
        <Route path="/companies" element={<CompaniesPage />} />
        <Route path="/runs/:id" element={<p>Run page {11}</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.listCompanies.mockResolvedValue([makeCompany()]);
  api.patchCompany.mockResolvedValue(makeCompany());
  api.getMeta.mockResolvedValue(makeMeta());
});

describe("CompaniesPage", () => {
  it("shows loading first", () => {
    api.listCompanies.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading companies");
  });

  it("shows a company with badges, open jobs and last checked in India time", async () => {
    renderPage();
    expect(await screen.findByText("Acme Analytics")).toBeInTheDocument();
    expect(screen.getByText("Active", { selector: ".status" })).toBeInTheDocument();
    expect(screen.getByText("Verified", { selector: ".status" })).toBeInTheDocument();
    expect(screen.getByText("4 open")).toBeInTheDocument();
    expect(screen.getByText(/Checked 15 Dec 2026, 9:30 .*IST/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Careers page" })).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("explains needs manual check", async () => {
    api.listCompanies.mockResolvedValue([makeCompany({ check_status: "needs_manual_check" })]);
    renderPage();
    expect(await screen.findByText("Needs a manual check", { selector: ".status" })).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    api.listCompanies.mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText("No companies match.")).toBeInTheDocument();
  });

  it("shows an error", async () => {
    api.listCompanies.mockRejectedValue(new Error("Cannot reach the backend."));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
  });

  it("does not make a javascript: careers link clickable", async () => {
    api.listCompanies.mockResolvedValue([makeCompany({ careers_url: "javascript:alert(1)" })]);
    renderPage();
    await screen.findByText("Acme Analytics");
    expect(screen.queryByRole("link", { name: "Careers page" })).not.toBeInTheDocument();
  });

  it("filters by watch, check status and search", async () => {
    renderPage();
    await screen.findByText("Acme Analytics");
    await userEvent.selectOptions(screen.getByLabelText("Watch"), "removed");
    await userEvent.selectOptions(screen.getByLabelText("Check status"), "failed");
    await userEvent.type(screen.getByLabelText("Search companies"), "acme");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() =>
      expect(api.listCompanies).toHaveBeenLastCalledWith({ q: "acme", watch: "removed", check_status: "failed" }),
    );
  });

  it("pauses", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(api.patchCompany).toHaveBeenCalledWith(3, { watch: "paused" });
  });

  it("resumes a paused company", async () => {
    api.listCompanies.mockResolvedValue([makeCompany({ watch: "paused" })]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Resume" }));
    expect(api.patchCompany).toHaveBeenCalledWith(3, { watch: "active" });
  });

  it("removes only after a confirm step, and can back out", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Remove" }));
    expect(api.patchCompany).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(api.patchCompany).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(api.patchCompany).toHaveBeenCalledWith(3, { watch: "removed" });
  });

  it("restores a removed company", async () => {
    api.listCompanies.mockResolvedValue([makeCompany({ watch: "removed" })]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Restore" }));
    expect(api.patchCompany).toHaveBeenCalledWith(3, { watch: "active" });
  });

  it("edits the careers link, hiring system and token", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const careers = screen.getByLabelText("Careers link");
    await userEvent.clear(careers);
    await userEvent.type(careers, "https://careers.example.com/new");
    await userEvent.selectOptions(screen.getByLabelText("Hiring system"), "lever");
    const token = screen.getByLabelText("Board token");
    await userEvent.clear(token);
    await userEvent.type(token, "acme2");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.patchCompany).toHaveBeenCalledWith(3, {
      careers_url: "https://careers.example.com/new",
      ats: "lever",
      ats_token: "acme2",
    });
  });

  it("the hiring system select lists the systems from meta", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const options = Array.from((screen.getByLabelText("Hiring system") as HTMLSelectElement).options).map((o) => o.text);
    expect(options).toEqual(["None", "Greenhouse", "Lever", "Ashby", "Pinpoint", "Teamtailor", "Workable"]);
  });

  it("Check now starts a run for this company and opens it", async () => {
    api.startRun.mockResolvedValue(makeRun({ id: 11, status: "running" }));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Check now" }));
    expect(api.startRun).toHaveBeenCalledWith({ only: ["acme-analytics"] });
    expect(await screen.findByText("Run page 11")).toBeInTheDocument();
  });

  it("shows the message when a run is already going", async () => {
    api.startRun.mockRejectedValue(apiError("A run is already in progress.", 409));
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Check now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A run is already in progress.");
  });

  it("adds a company and shows a 422 message", async () => {
    api.addCompany.mockRejectedValueOnce(apiError("That link cannot be used.", 422));
    renderPage();
    await userEvent.click(await screen.findByText("Add company", { selector: "summary" }));
    await userEvent.type(screen.getByLabelText("Company name"), "Beta Labs");
    await userEvent.type(screen.getByLabelText("Careers link (optional)"), "https://careers.example.com/beta");
    await userEvent.click(screen.getByRole("button", { name: "Add company" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That link cannot be used.");
    expect(api.addCompany).toHaveBeenCalledWith({ name: "Beta Labs", careers_url: "https://careers.example.com/beta" });

    api.addCompany.mockResolvedValueOnce(makeCompany({ id: 4 }));
    await userEvent.click(screen.getByRole("button", { name: "Add company" }));
    await waitFor(() => expect(api.listCompanies.mock.calls.length).toBeGreaterThan(1));
  });
});
