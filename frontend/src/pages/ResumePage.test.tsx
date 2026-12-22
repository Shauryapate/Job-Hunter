import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import { makeResume } from "../test/fixtures";
import ResumePage from "./ResumePage";

vi.mock("../api/client");
const api = vi.mocked(client);

beforeEach(() => {
  vi.resetAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ResumePage", () => {
  it("shows the empty state and parses the file on disk", async () => {
    api.getResume.mockResolvedValue(null);
    api.parseResume.mockResolvedValue(makeResume());
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Read my resume" }));
    expect(api.parseResume).toHaveBeenCalledWith(undefined);
    expect(await screen.findByText("Asha Mehta")).toBeInTheDocument();
  });

  it("shows a load error with a retry", async () => {
    api.getResume.mockRejectedValueOnce(new Error("Cannot reach the backend."));
    api.getResume.mockResolvedValueOnce(null);
    render(<ResumePage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Read my resume" })).toBeInTheDocument();
  });

  it("renders facts with ids, numbers and terms", async () => {
    api.getResume.mockResolvedValue(makeResume());
    render(<ResumePage />);
    expect(await screen.findByText("Cut report time by 40% using Python")).toBeInTheDocument();
    for (const id of ["exp1.b1", "exp1.b2", "proj1.b1", "proj1.t1", "skill.lang.1", "edu1"]) {
      expect(screen.getByText(id)).toBeInTheDocument();
    }
    expect(screen.getByText("40%")).toBeInTheDocument();
    expect(screen.getByText("92%")).toBeInTheDocument();
    expect(screen.getByTestId("status-badge")).toHaveTextContent("Parsed, needs your check");
    expect(screen.queryByRole("note", { name: "Parse warnings" })).not.toBeInTheDocument();
  });

  it("shows parse warnings", async () => {
    api.getResume.mockResolvedValue(makeResume({ parse_warnings: ["Dropped one line"] }));
    render(<ResumePage />);
    const box = await screen.findByRole("note", { name: "Parse warnings" });
    expect(box).toHaveTextContent("Dropped one line");
  });

  it("edits a bullet and saves the changed text", async () => {
    const saved = makeResume();
    api.getResume.mockResolvedValue(makeResume());
    api.saveResumeFacts.mockResolvedValue(saved);
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const box = screen.getByLabelText("Bullet exp1.b2");
    await userEvent.clear(box);
    await userEvent.type(box, "Built dashboards");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.saveResumeFacts).toHaveBeenCalledTimes(1));
    const sent = api.saveResumeFacts.mock.calls[0][0];
    expect(sent.experience[0].bullets[1].text).toBe("Built dashboards");
    expect(sent.experience[0].bullets[0].text).toBe("Cut report time by 40% using Python");
    expect(screen.queryByLabelText("Bullet exp1.b2")).not.toBeInTheDocument();
  });

  it("removes a skill item and a bullet", async () => {
    api.getResume.mockResolvedValue(makeResume());
    api.saveResumeFacts.mockResolvedValue(makeResume());
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove skill skill.lang.2" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove bullet exp1.b1" }));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.saveResumeFacts).toHaveBeenCalled());
    const sent = api.saveResumeFacts.mock.calls[0][0];
    expect(sent.skills[0].items.map((i) => i.id)).toEqual(["skill.lang.1"]);
    expect(sent.experience[0].bullets.map((b) => b.id)).toEqual(["exp1.b2"]);
  });

  it("cancel restores the original text", async () => {
    api.getResume.mockResolvedValue(makeResume());
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    await userEvent.type(screen.getByLabelText("Bullet exp1.b2"), " extra");
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Built dashboards for the sales team")).toBeInTheDocument();
    expect(api.saveResumeFacts).not.toHaveBeenCalled();
  });

  it("confirm calls the API and the badge shows the date", async () => {
    api.getResume.mockResolvedValue(makeResume());
    api.confirmResume.mockResolvedValue(
      makeResume({ status: "confirmed", confirmed_at: "2026-03-05T12:00:00Z" }),
    );
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Confirm, this is correct" }));
    await waitFor(() => expect(api.confirmResume).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Confirmed on/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm, this is correct" })).not.toBeInTheDocument();
  });

  it("sends the loaded updated_at when confirming", async () => {
    api.getResume.mockResolvedValue(makeResume({ updated_at: "2026-02-02T08:00:00Z" }));
    api.confirmResume.mockResolvedValue(makeResume({ status: "confirmed", confirmed_at: "2026-03-05T12:00:00Z" }));
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Confirm, this is correct" }));
    await waitFor(() => expect(api.confirmResume).toHaveBeenCalledWith("2026-02-02T08:00:00Z"));
  });

  it("on 409 reloads the resume and shows a plain message, for save too", async () => {
    const conflict = Object.assign(new Error("Resume changed."), { status: 409 });
    api.getResume.mockResolvedValue(makeResume({ updated_at: "2026-02-02T08:00:00Z" }));
    api.saveResumeFacts.mockRejectedValue(conflict);
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("changed somewhere else");
    expect(api.saveResumeFacts.mock.calls[0][1]).toBe("2026-02-02T08:00:00Z");
    await waitFor(() => expect(api.getResume).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
  });

  it("asks before re-reading and only then calls parse", async () => {
    api.getResume.mockResolvedValue(makeResume());
    api.parseResume.mockResolvedValue(makeResume());
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Read resume again" }));
    expect(screen.getByText(/This replaces your edits/)).toBeInTheDocument();
    expect(api.parseResume).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Yes, replace" }));
    await waitFor(() => expect(api.parseResume).toHaveBeenCalledTimes(1));
  });

  it("shows an action error from the API", async () => {
    api.getResume.mockResolvedValue(makeResume());
    api.confirmResume.mockRejectedValue(new Error("Could not confirm."));
    render(<ResumePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Confirm, this is correct" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not confirm.");
  });
});
