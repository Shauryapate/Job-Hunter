import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { CompanyOut, FeedProbeOut, FindFeedOut } from "../api/types";
import { apiError, makeCompany, makeConfirmFeed, makeMeta, makeProbe, makeRun } from "../test/fixtures";
import CompaniesPage from "./CompaniesPage";

// The feed check on the Companies page (t12-brief sections 1 and 2, design 4.8). Made-up companies only.

vi.mock("../api/client");
const api = vi.mocked(client);

const kestrel = makeCompany({
  id: 5,
  name: "Kestrel Labs",
  slug: "kestrel-labs",
  careers_url: "https://careers.example.com/kestrel",
  ats: null,
  ats_token: null,
  check_status: "needs_manual_check",
  last_error_kind: "no_jobs_found",
  open_jobs: 3,
});
const orion = makeCompany({ id: 6, name: "Orion Data", slug: "orion-data", ats: null, ats_token: null, open_jobs: 0 });

const LOOKING = "Looking on Greenhouse, Lever, Ashby, Pinpoint, Teamtailor and Workable. This usually takes less than a minute.";
const NO_BACKEND = "Cannot reach the backend. Start it with make dev. On Windows use ./jh.ps1 dev.";

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/companies"]}>
      <Routes>
        <Route path="/companies" element={<CompaniesPage />} />
        <Route path="/runs/:id" element={<p>Run page 11</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function held<T>() {
  let resolve: (v: T) => void = () => {};
  let reject: (e: unknown) => void = () => {};
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function rowOf(name: string): HTMLElement {
  return screen.getByText(name, { selector: ".co-name" }).closest("tbody") as HTMLElement;
}

async function pressFind(name = "Kestrel Labs") {
  await userEvent.click(await screen.findByRole("button", { name: `Find feed for ${name}` }));
}

const useName = (system: string, token: string, company = "Kestrel Labs") => `Use the ${system} board ${token} for ${company}`;

beforeEach(() => {
  vi.resetAllMocks();
  api.listCompanies.mockResolvedValue([kestrel]);
  api.getMeta.mockResolvedValue(makeMeta());
  api.patchCompany.mockResolvedValue(kestrel);
});

describe("Find feed button", () => {
  it.each<[string, Partial<CompanyOut>, boolean]>([
    ["no hiring system", {}, true],
    ["a system that is not a feed", { ats: "workday", ats_token: "kestrel" }, true],
    ["a feed system without a board name", { ats: "greenhouse", ats_token: null }, true],
    ["a paused company", { watch: "paused" }, true],
    ["a feed system with a board name", { ats: "lever", ats_token: "kestrel" }, false],
    ["a feed system from meta with a board name", { ats: "workable", ats_token: "kestrel" }, false],
    ["a removed company", { watch: "removed" }, false],
  ])("for %s: shown is %s", async (_what, overrides, shown) => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, ...overrides }]);
    renderPage();
    await screen.findByText("Kestrel Labs", { selector: ".co-name" });
    await waitFor(() => expect(api.getMeta).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByRole("button", { name: "Find feed for Kestrel Labs" }) !== null).toBe(shown);
  });

  it("is not shown when meta cannot be read (no list of systems in the page)", async () => {
    api.getMeta.mockRejectedValue(new Error("Cannot reach the backend."));
    renderPage();
    await screen.findByText("Kestrel Labs", { selector: ".co-name" });
    await act(async () => {});
    expect(screen.queryByRole("button", { name: /Find feed/ })).not.toBeInTheDocument();
  });

  it("shows the plain reason of the last check, not the code", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, last_error_kind: "needs_browser", detected_system: "turbohire" }]);
    renderPage();
    expect(await screen.findByText("Jobs are on TurboHire, whose job list needs JavaScript, which JobHunter does not run.")).toBeInTheDocument();
    expect(screen.queryByText("needs_browser")).not.toBeInTheDocument();
  });
});

describe("while a press runs", () => {
  it("is busy, blocks a second press and keeps the rest of the page usable", async () => {
    const slow = held<FindFeedOut>();
    api.findFeed.mockReturnValue(slow.promise);
    api.listCompanies.mockResolvedValue([kestrel, orion]);
    renderPage();
    await pressFind();

    // Busy, but still focusable (aria-disabled), so focus does not fall to the page body.
    const busy = screen.getByRole("button", { name: "Looking for a feed for Kestrel Labs" });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    expect(busy).toHaveAttribute("aria-busy", "true");
    // Both labels stay in the button (one width, the columns do not move); only the busy one shows.
    expect(busy.querySelector(".co-find-text")).toHaveAttribute("data-busy", "true");
    expect(busy.querySelector(".co-find-busy")).toHaveTextContent("Looking…");
    expect(busy).toHaveFocus();
    // aria-busy sits on the pressed button only: on the region it would hold the status line back.
    const region = screen.getByRole("region", { name: "Feed check for Kestrel Labs" });
    expect(region).not.toHaveAttribute("aria-busy");
    await waitFor(() => expect(within(region).getByRole("status")).toHaveTextContent(LOOKING));

    await userEvent.click(busy);
    busy.click();
    expect(api.findFeed).toHaveBeenCalledTimes(1);

    // The other row still works while the press is held.
    await userEvent.click(within(rowOf("Orion Data")).getByRole("button", { name: "Pause" }));
    expect(api.patchCompany).toHaveBeenCalledWith(6, { watch: "paused" });

    await act(async () => slow.resolve({ probes: [makeProbe({ status: "not_found", token: "kestrel-labs" })] }));
    expect(await screen.findByText("Not there")).toBeInTheDocument();
    const idle = screen.getByRole("button", { name: "Find feed for Kestrel Labs" });
    expect(idle).not.toHaveAttribute("aria-disabled");
    expect(idle.querySelector(".co-find-text")).not.toHaveAttribute("data-busy");
    expect(region).not.toHaveAttribute("aria-busy");
  });

  it("shows a press only on its own row", async () => {
    api.listCompanies.mockResolvedValue([kestrel, orion]);
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    renderPage();
    await pressFind();
    expect(await within(rowOf("Kestrel Labs")).findByText("Found")).toBeInTheDocument();
    expect(within(rowOf("Orion Data")).queryByText("Found")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Feed check for Orion Data" })).not.toBeInTheDocument();
    expect(api.findFeed).toHaveBeenCalledWith(5, { skip: [] });
  });
});

describe("probe lines", () => {
  it("shows every status in words, with the found board's facts", async () => {
    api.findFeed.mockResolvedValue({
      probes: [
        makeProbe({ system: "greenhouse", token: "kestrel-labs", status: "not_found", job_count: null, board_name: null, sample_titles: [], board_url: null, error_kind: "board_not_found" }),
        makeProbe({ system: "lever", token: "kestrel-labs", status: "empty", job_count: 0, board_name: null, sample_titles: [], board_url: null }),
        makeProbe({ system: "ashby", token: "kestrel-labs", status: "unsure", job_count: null, board_name: null, sample_titles: [], board_url: null, error_kind: "board_not_found", note: "moved to jobs.example.com" }),
        makeProbe({ system: "pinpoint", token: "kestrel-labs", status: "unsure", job_count: null, board_name: null, sample_titles: [], board_url: null, error_kind: "timeout" }),
        makeProbe({ system: "teamtailor", token: "kestrellabs", job_count: 50, more: true }),
      ],
    });
    renderPage();
    await pressFind();
    const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    await waitFor(() => expect(results).toHaveFocus());

    const lines = within(results).getAllByRole("listitem").filter((li) => li.classList.contains("co-probe"));
    expect(lines).toHaveLength(5);
    expect(lines[0]).toHaveTextContent("Greenhouse");
    expect(lines[0]).toHaveTextContent("Not there");
    expect(lines[1]).toHaveTextContent("Lever");
    expect(lines[1]).toHaveTextContent("Lists no jobs");
    expect(lines[2]).toHaveTextContent("Could not check: the feed moved to jobs.example.com.");
    expect(lines[3]).toHaveTextContent("Could not check: the site did not answer in time.");
    expect(lines[4]).toHaveTextContent("Teamtailor");
    expect(lines[4]).toHaveTextContent("kestrellabs");
    expect(lines[4]).toHaveTextContent("Found");
    expect(lines[4]).toHaveTextContent("50+ jobs");
    for (const title of ["Data Scientist", "ML Engineer", "Data Analyst"]) expect(within(lines[4]).getByText(title)).toBeInTheDocument();
    const board = within(lines[4]).getByRole("link", { name: "Open board" });
    expect(board).toHaveAttribute("href", "https://boards.example.com/kestrellabs");
    expect(board).toHaveAttribute("target", "_blank");
    expect(board).toHaveAttribute("rel", "noopener noreferrer");

    // Only the found line can be used.
    expect(screen.getAllByRole("button", { name: /^Use the / })).toHaveLength(1);
    expect(screen.getByRole("button", { name: useName("Teamtailor", "kestrellabs") })).toHaveTextContent("Use this board");
    await waitFor(() =>
      expect(within(results.parentElement as HTMLElement).getByRole("status")).toHaveTextContent(
        /^5 boards checked\. Nothing is saved until you choose "Use this board"\.$/,
      ),
    );
    expect(api.confirmFeed).not.toHaveBeenCalled();
  });

  it("shows the job count without + when the count is exact, and no link for a non-web address", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ job_count: 12, more: false, board_url: "javascript:alert(1)" })] });
    renderPage();
    await pressFind();
    expect(await screen.findByText("12 jobs")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open board" })).not.toBeInTheDocument();
  });

  it.each([
    ["request limit", "Could not check: this check reached its request limit. Press Look further to go on."],
    ["time limit", "Could not check: this check reached its time limit. Press Look further to go on."],
  ])("explains the %s and offers Look further", async (note, words) => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ status: "unsure", job_count: null, error_kind: null, note })] });
    renderPage();
    await pressFind();
    const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    expect(results.querySelector(".co-probe .status")).toHaveTextContent(words);
    expect(screen.getByRole("button", { name: "Look further for Kestrel Labs" })).toBeInTheDocument();
  });

  it("takes system labels from meta", async () => {
    api.getMeta.mockResolvedValue({
      ...makeMeta(),
      ats_kinds: [
        { key: "greenhouse", label: "Greenhouse (meta)", may_close: true },
        { key: "workable", label: "Workable (meta)", may_close: false },
      ],
    });
    const slow = held<FindFeedOut>();
    api.findFeed.mockReturnValue(slow.promise);
    renderPage();
    await pressFind();
    expect(await screen.findByText("Looking on Greenhouse (meta) and Workable (meta). This usually takes less than a minute.")).toBeInTheDocument();
    await act(async () => slow.resolve({ probes: [makeProbe({ system: "workable" })] }));
    expect(await screen.findByText("Workable (meta)")).toBeInTheDocument();
  });
});

describe("Look further", () => {
  it("skips every board shown so far and adds the new lines below", async () => {
    api.findFeed
      .mockResolvedValueOnce({
        probes: [
          makeProbe({ system: "greenhouse", token: "kestrel-labs", status: "not_found", job_count: null }),
          makeProbe({ system: "lever", token: "kestrellabs" }),
        ],
      })
      .mockResolvedValueOnce({ probes: [makeProbe({ system: "ashby", token: "kestrel" })] })
      .mockResolvedValueOnce({ probes: [makeProbe({ system: "workable", token: "kestrel", status: "not_found", job_count: null })] });
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: "Look further for Kestrel Labs" }));
    expect(api.findFeed).toHaveBeenLastCalledWith(5, {
      skip: [
        { system: "greenhouse", token: "kestrel-labs" },
        { system: "lever", token: "kestrellabs" },
      ],
    });
    expect(await screen.findByRole("button", { name: useName("Ashby", "kestrel") })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: useName("Lever", "kestrellabs") })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Look further for Kestrel Labs" }));
    expect(api.findFeed).toHaveBeenLastCalledWith(5, {
      skip: [
        { system: "greenhouse", token: "kestrel-labs" },
        { system: "lever", token: "kestrellabs" },
        { system: "ashby", token: "kestrel" },
      ],
    });
    await screen.findByText("Workable");
    // That press found nothing and hit no limit: nothing is left to try.
    expect(screen.queryByRole("button", { name: "Look further for Kestrel Labs" })).not.toBeInTheDocument();
  });

  it("keeps each replaced line in its place when the answers come back in another order", async () => {
    const untried = (system: FeedProbeOut["system"]) =>
      makeProbe({ system, status: "unsure", job_count: null, board_name: null, sample_titles: [], board_url: null, note: "time limit" });
    const none = (system: FeedProbeOut["system"]) => makeProbe({ system, status: "not_found", job_count: null, board_name: null, sample_titles: [] });
    const empty = (system: FeedProbeOut["system"]) => makeProbe({ system, status: "empty", job_count: 0, board_name: null, sample_titles: [] });
    api.findFeed
      .mockResolvedValueOnce({ probes: [untried("greenhouse"), none("lever"), untried("ashby"), untried("pinpoint")] })
      // Answered last to first, with a new board in the middle.
      .mockResolvedValueOnce({ probes: [makeProbe({ system: "pinpoint" }), none("teamtailor"), empty("ashby"), none("greenhouse")] });
    renderPage();
    await pressFind();
    const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    await userEvent.click(screen.getByRole("button", { name: "Look further for Kestrel Labs" }));
    await within(results).findByText("Found");
    const lines = [...results.querySelectorAll(".co-probe")].map(
      (li) => `${li.querySelector(".co-probe-system")?.textContent}: ${li.querySelector(".co-probe-label")?.textContent}`,
    );
    expect(lines).toEqual(["Greenhouse: Not there", "Lever: Not there", "Ashby: Lists no jobs", "Pinpoint: Found", "Teamtailor: Not there"]);
  });

  it.each(["time limit", "request limit"])(
    "after a press that stopped at its %s, skips only the boards tried and puts the new answers in place",
    async (note) => {
      const notFound = (system: FeedProbeOut["system"], token: string) =>
        makeProbe({ system, token, status: "not_found", job_count: null, board_name: null, sample_titles: [], error_kind: "board_not_found" });
      const untried = (system: FeedProbeOut["system"], token: string) =>
        makeProbe({ system, token, status: "unsure", job_count: null, board_name: null, sample_titles: [], board_url: null, note });
      api.findFeed
        .mockResolvedValueOnce({
          probes: [
            notFound("greenhouse", "kestrel-labs"),
            notFound("greenhouse", "kestrellabs"),
            notFound("lever", "kestrel-labs"),
            untried("lever", "kestrellabs"),
            untried("ashby", "kestrel-labs"),
            untried("ashby", "kestrellabs"),
          ],
        })
        .mockResolvedValueOnce({
          probes: [notFound("lever", "kestrellabs"), notFound("ashby", "kestrel-labs"), makeProbe({ system: "ashby", token: "kestrellabs" })],
        })
        .mockResolvedValueOnce({ probes: [notFound("pinpoint", "kestrellabs")] });
      renderPage();
      await pressFind();
      const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
      await waitFor(() => expect(results).toHaveFocus());
      await userEvent.click(screen.getByRole("button", { name: "Look further for Kestrel Labs" }));

      // Only the 3 boards that were really tried are skipped; the 3 left untried are asked again.
      expect(api.findFeed).toHaveBeenLastCalledWith(5, {
        skip: [
          { system: "greenhouse", token: "kestrel-labs" },
          { system: "greenhouse", token: "kestrellabs" },
          { system: "lever", token: "kestrel-labs" },
        ],
      });
      // The answers replace the untried lines in their place: 6 lines, each board once.
      await screen.findByRole("button", { name: useName("Ashby", "kestrellabs") });
      const lines = within(results).getAllByRole("listitem").filter((li) => li.classList.contains("co-probe"));
      expect(lines.map((li) => li.querySelector(".co-probe-system")?.textContent + " " + li.querySelector(".co-probe-token")?.textContent)).toEqual([
        "Greenhouse kestrel-labs",
        "Greenhouse kestrellabs",
        "Lever kestrel-labs",
        "Lever kestrellabs",
        "Ashby kestrel-labs",
        "Ashby kestrellabs",
      ]);
      expect(lines.slice(0, 5).map((li) => li.querySelector(".status")?.textContent)).toEqual(Array(5).fill("Not there"));
      expect(lines[5]).toHaveTextContent("Found");
      expect(within(lines[5]).getByRole("button", { name: useName("Ashby", "kestrellabs") })).toHaveTextContent("Use this board");
      expect(results).not.toHaveTextContent(note);
      await waitFor(() => expect(results).toHaveFocus());

      // Everything shown was tried now: a second Look further skips all 6 boards.
      await userEvent.click(screen.getByRole("button", { name: "Look further for Kestrel Labs" }));
      expect(api.findFeed).toHaveBeenLastCalledWith(5, {
        skip: [
          { system: "greenhouse", token: "kestrel-labs" },
          { system: "greenhouse", token: "kestrellabs" },
          { system: "lever", token: "kestrel-labs" },
          { system: "lever", token: "kestrellabs" },
          { system: "ashby", token: "kestrel-labs" },
          { system: "ashby", token: "kestrellabs" },
        ],
      });
      await screen.findByText("Pinpoint");
      expect(within(results).getAllByRole("listitem").filter((li) => li.classList.contains("co-probe"))).toHaveLength(7);
      // Nothing found and nothing left untried: nothing more to look for.
      expect(screen.queryByRole("button", { name: "Look further for Kestrel Labs" })).not.toBeInTheDocument();
    },
  );

  it("keeps Look further while a line is still untried, and never shows a board twice", async () => {
    const untried = makeProbe({ system: "workable", token: "kestrellabs", status: "unsure", job_count: null, note: "time limit" });
    api.findFeed
      .mockResolvedValueOnce({ probes: [makeProbe({ system: "teamtailor", token: "kestrellabs", status: "not_found", job_count: null }), untried] })
      // The next press stops at its limit again, and also names a board already shown as tried.
      .mockResolvedValueOnce({ probes: [makeProbe({ system: "teamtailor", token: "KestrelLabs", status: "empty", job_count: 0 }), { ...untried, token: "KestrelLabs" }] });
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: "Look further for Kestrel Labs" }));
    expect(api.findFeed).toHaveBeenLastCalledWith(5, { skip: [{ system: "teamtailor", token: "kestrellabs" }] });
    await waitFor(() => expect(screen.getByRole("button", { name: "Look further for Kestrel Labs" })).not.toHaveAttribute("aria-disabled"));
    const results = screen.getByRole("list", { name: "Feed check results for Kestrel Labs" });
    const lines = within(results).getAllByRole("listitem").filter((li) => li.classList.contains("co-probe"));
    expect(lines).toHaveLength(2);
    expect(lines[0]).toHaveTextContent("Not there");
    expect(lines[1]).toHaveTextContent("this check reached its time limit");
  });

  it.each([
    [49, true],
    [50, false],
  ])("with %i boards tried and 3 untried, Look further is shown: %s (the backend takes at most 50 skips)", async (count, shown) => {
    const tried = Array.from({ length: count }, (_, i) => makeProbe({ system: "lever", token: `kestrel-${i}`, status: "not_found", job_count: null }));
    const untried = ["a", "b", "c"].map((t) => makeProbe({ system: "ashby", token: `kestrel-${t}`, status: "unsure", job_count: null, note: "time limit" }));
    api.findFeed.mockResolvedValueOnce({ probes: [...tried, ...untried] });
    renderPage();
    await pressFind();
    await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    expect(screen.queryByRole("button", { name: "Look further for Kestrel Labs" }) !== null).toBe(shown);
  });

  it("a new Find feed press starts again with no skip", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ status: "not_found", job_count: null })] });
    renderPage();
    await pressFind();
    await screen.findByText("Not there");
    await pressFind();
    expect(api.findFeed).toHaveBeenNthCalledWith(2, 5, { skip: [] });
  });
});

describe("Use this board", () => {
  it("warns that jobs may close, and saves only after the second action", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ system: "greenhouse" })] });
    api.confirmFeed.mockResolvedValue(makeConfirmFeed());
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));

    const step = screen.getByRole("alertdialog", { name: "Use this board for Kestrel Labs" });
    expect(within(step).getByText("This company has 3 open jobs. Jobs that the new board does not list may close after 2 full reads of it.")).toBeInTheDocument();
    expect(step).not.toHaveTextContent("Some may close later.");
    expect(api.confirmFeed).not.toHaveBeenCalled();
    const yes = within(step).getByRole("button", { name: "Yes, use this board" });
    expect(yes).toHaveFocus();

    await userEvent.click(yes);
    expect(api.confirmFeed).toHaveBeenCalledTimes(1);
    expect(api.confirmFeed).toHaveBeenCalledWith(5, { system: "greenhouse", token: "kestrellabs" });
  });

  it("says nothing closes for a system whose reads close nothing", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ system: "pinpoint" })] });
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Pinpoint", "kestrellabs") }));
    const step = screen.getByRole("alertdialog", { name: "Use this board for Kestrel Labs" });
    expect(within(step).getByText("This company has 3 open jobs. This system does not close jobs yet.")).toBeInTheDocument();
    expect(step).not.toHaveTextContent("may close");
  });

  it.each([
    ["greenhouse", "Greenhouse", "This company has 1 open job. Jobs that the new board does not list may close after 2 full reads of it."],
    ["workable", "Workable", "This company has 1 open job. This system does not close jobs yet."],
  ])("words the warning for one open job (%s)", async (system, label, words) => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, open_jobs: 1 }]);
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ system: system as "greenhouse" | "workable" })] });
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName(label, "kestrellabs") }));
    const step = screen.getByRole("alertdialog", { name: "Use this board for Kestrel Labs" });
    expect(within(step).getByText(words)).toBeInTheDocument();
  });

  it.each([
    ["greenhouse", "Greenhouse", false, "This company has 3 open jobs. This system does not close jobs yet."],
    ["pinpoint", "Pinpoint", true, "This company has 3 open jobs. Jobs that the new board does not list may close after 2 full reads of it."],
  ])("the warning follows may_close from meta, not the system's name (%s)", async (system, label, may_close, words) => {
    api.getMeta.mockResolvedValue({ ...makeMeta(), ats_kinds: makeMeta().ats_kinds.map((k) => (k.key === system ? { ...k, may_close } : k)) });
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ system: system as "greenhouse" | "pinpoint" })] });
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName(label, "kestrellabs") }));
    const step = screen.getByRole("alertdialog", { name: "Use this board for Kestrel Labs" });
    expect(within(step).getByText(words)).toBeInTheDocument();
  });

  it("still needs the second action when no job is open, and Not now backs out", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, open_jobs: 0 }]);
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    renderPage();
    await pressFind();
    const use = await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") });
    await userEvent.click(use);
    const step = screen.getByRole("alertdialog", { name: "Use this board for Kestrel Labs" });
    expect(step).not.toHaveTextContent("open job");
    await userEvent.click(within(step).getByRole("button", { name: "Not now" }));
    expect(api.confirmFeed).not.toHaveBeenCalled();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: useName("Greenhouse", "kestrellabs") })).toHaveFocus());
  });

  it.each([
    [{ old_open_jobs: 3, may_close: true }, "3 jobs from the careers page will close after 2 full reads of the new board, unless the new board also lists them."],
    [{ old_open_jobs: 3, may_close: false }, "3 jobs from the careers page stay open. This system does not close jobs yet."],
    [{ old_open_jobs: 0, may_close: true }, "Saved. The next run reads this board."],
  ])("after the save says %o in words", async (answer, words) => {
    const saved = makeConfirmFeed(answer);
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    api.confirmFeed.mockResolvedValue(saved);
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    const { old_open_jobs: _o, may_close: _m, ...row } = saved;
    api.listCompanies.mockResolvedValue([row]);
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));

    const note = await screen.findByRole("status", { name: "Board saved for Kestrel Labs" });
    expect(note).toHaveTextContent(words);
    await waitFor(() => expect(note).toHaveFocus());
    // The row is the saved one, the list is read again, and the row has a feed now.
    await waitFor(() => expect(api.listCompanies).toHaveBeenCalledTimes(2));
    expect(within(rowOf("Kestrel Labs")).getByText("Greenhouse", { selector: ".chip" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Find feed for Kestrel Labs" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Feed check for Kestrel Labs" })).not.toBeInTheDocument();
  });

  it("offers Check now after the save", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    api.confirmFeed.mockResolvedValue(makeConfirmFeed());
    api.startRun.mockResolvedValue(makeRun({ id: 11, status: "running" }));
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    await userEvent.click(await screen.findByRole("button", { name: "Check Kestrel Labs now" }));
    expect(api.startRun).toHaveBeenCalledWith({ only: ["kestrel-labs"] });
    expect(await screen.findByText("Run page 11")).toBeInTheDocument();
  });
});

describe("refusals in plain words", () => {
  it.each([
    [apiError("A run is already in progress.", 409), "A run is already in progress. Try again when the run has finished."],
    [apiError("This company was removed. Add it back first.", 422), "This company was removed. Add it back first."],
    [apiError("Field required", 422), "JobHunter could not use this request. Reload the page and try again."],
    [apiError("Missing app header.", 403), "JobHunter could not tell that this press came from the app. Reload the page and try again."],
    [apiError("config/sources.yaml is missing or invalid.", 500), "config/sources.yaml is missing or invalid. Fix the file, then try again."],
    [apiError("config/roles.yaml is missing or invalid.", 500), "config/roles.yaml is missing or invalid. Fix the file, then try again."],
    [apiError(NO_BACKEND, 0), NO_BACKEND],
  ])("Find feed: %s", async (error, words) => {
    api.findFeed.mockRejectedValueOnce(error);
    renderPage();
    await pressFind();
    const region = await screen.findByRole("region", { name: "Feed check for Kestrel Labs" });
    expect((await within(region).findByRole("alert")).textContent).toBe(words);
    expect(within(region).getByRole("alert")).not.toHaveTextContent("Missing app header");
    // The owner can try again.
    api.findFeed.mockResolvedValueOnce({ probes: [makeProbe({ status: "not_found", job_count: null })] });
    await pressFind();
    expect(await screen.findByText("Not there")).toBeInTheDocument();
    expect(within(region).queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [apiError("A run is already in progress.", 409), "A run is already in progress. Try again when the run has finished."],
    [apiError("This board lists no jobs, so it cannot be confirmed.", 409), "This board lists no jobs, so it cannot be confirmed."],
    [apiError("This company was removed. Add it back first.", 422), "This company was removed. Add it back first."],
    [apiError("This board name is not valid for this hiring system.", 422), "This board name is not valid for this hiring system."],
    [apiError("Input should be 'global'", 422), "JobHunter could not use this request. Reload the page and try again."],
    [apiError("Missing app header.", 403), "JobHunter could not tell that this press came from the app. Reload the page and try again."],
    [apiError("config/sources.yaml is missing or invalid.", 500), "config/sources.yaml is missing or invalid. Fix the file, then try again."],
    [apiError("config/roles.yaml is missing or invalid.", 500), "config/roles.yaml is missing or invalid. Fix the file, then try again."],
    [apiError(NO_BACKEND, 0), NO_BACKEND],
  ])("Use this board: %s", async (error, words) => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    api.confirmFeed.mockRejectedValueOnce(error);
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    const region = screen.getByRole("region", { name: "Feed check for Kestrel Labs" });
    expect((await within(region).findByRole("alert")).textContent).toBe(words);
    expect(screen.queryByRole("status", { name: "Board saved for Kestrel Labs" })).not.toBeInTheDocument();
    // After a refusal the owner can try again.
    api.confirmFeed.mockResolvedValueOnce(makeConfirmFeed());
    await userEvent.click(screen.getByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    expect(await screen.findByRole("status", { name: "Board saved for Kestrel Labs" })).toBeInTheDocument();
  });
});

describe("late answers", () => {
  it("drops an answer for a row that changed while it was on its way", async () => {
    const slow = held<FindFeedOut>();
    api.findFeed.mockReturnValue(slow.promise);
    renderPage();
    await pressFind();
    api.listCompanies.mockResolvedValue([{ ...kestrel, watch: "paused" }]);
    await userEvent.click(screen.getByRole("button", { name: "Pause" }));
    await screen.findByText("Paused", { selector: ".status" });
    await act(async () => slow.resolve({ probes: [makeProbe()] }));
    expect(screen.queryByText("Found")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Feed check for Kestrel Labs" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Find feed for Kestrel Labs" })).toBeEnabled();
  });

  it("drops an answer for a row that went away", async () => {
    const slow = held<FindFeedOut>();
    api.findFeed.mockReturnValue(slow.promise);
    api.listCompanies.mockResolvedValue([kestrel, orion]);
    renderPage();
    await pressFind();
    api.listCompanies.mockResolvedValue([orion]);
    await userEvent.selectOptions(screen.getByLabelText("Watch"), "paused");
    await waitFor(() => expect(screen.queryByText("Kestrel Labs", { selector: ".co-name" })).not.toBeInTheDocument());
    await act(async () => slow.reject(apiError("A run is already in progress.", 409)));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Found")).not.toBeInTheDocument();
  });

  it("drops a confirm answer after the row changed: no note, but the list is read again", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    const slow = held<ReturnType<typeof makeConfirmFeed>>();
    api.confirmFeed.mockReturnValue(slow.promise);
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    expect(screen.getByRole("button", { name: "Saving…" })).toHaveAttribute("aria-disabled", "true");
    api.listCompanies.mockResolvedValue([{ ...kestrel, watch: "paused" }]);
    await userEvent.click(screen.getByRole("button", { name: "Pause" }));
    await screen.findByText("Paused", { selector: ".status" });
    const calls = api.listCompanies.mock.calls.length;
    await act(async () => slow.resolve(makeConfirmFeed()));
    expect(screen.queryByRole("status", { name: "Board saved for Kestrel Labs" })).not.toBeInTheDocument();
    // The server saved it, so the list is still read again to show the truth.
    await waitFor(() => expect(api.listCompanies.mock.calls.length).toBe(calls + 1));
  });
});

describe("focus never falls to the page body", () => {
  it("stays on Find feed while busy and after a refused press", async () => {
    const slow = held<FindFeedOut>();
    api.findFeed.mockReturnValue(slow.promise);
    renderPage();
    await pressFind();
    const button = screen.getByRole("button", { name: "Looking for a feed for Kestrel Labs" });
    expect(button).toHaveFocus();
    await act(async () => slow.reject(apiError("A run is already in progress.", 409)));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Find feed for Kestrel Labs" })).toHaveFocus();
    expect(document.body).not.toHaveFocus();
  });

  it.each([
    [apiError("This company was removed. Add it back first.", 422)],
    [apiError("config/sources.yaml is missing or invalid.", 500)],
    [apiError(NO_BACKEND, 0)],
  ])("stays on Find feed after a refusal: %s", async (error) => {
    api.findFeed.mockRejectedValueOnce(error);
    renderPage();
    await pressFind();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Find feed for Kestrel Labs" })).toHaveFocus();
  });

  it("stays on Look further while busy and after a refused press", async () => {
    const slow = held<FindFeedOut>();
    api.findFeed.mockResolvedValueOnce({ probes: [makeProbe({ status: "unsure", job_count: null, note: "time limit" })] }).mockReturnValueOnce(slow.promise);
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: "Look further for Kestrel Labs" }));
    const further = screen.getByRole("button", { name: "Look further for Kestrel Labs" });
    expect(further).toHaveAttribute("aria-disabled", "true");
    expect(further).toHaveTextContent("Looking…");
    expect(further).toHaveFocus();
    await userEvent.click(further);
    expect(api.findFeed).toHaveBeenCalledTimes(2);
    await act(async () => slow.reject(apiError("A run is already in progress.", 409)));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Look further for Kestrel Labs" })).toHaveFocus();
  });

  it("stays on the confirm button while saving, and goes back to Use this board after a refused confirm", async () => {
    const slow = held<ReturnType<typeof makeConfirmFeed>>();
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    api.confirmFeed.mockReturnValue(slow.promise);
    renderPage();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    const saving = screen.getByRole("button", { name: "Saving…" });
    expect(saving).toHaveFocus();
    await userEvent.click(saving);
    expect(api.confirmFeed).toHaveBeenCalledTimes(1);
    await act(async () => slow.reject(apiError("This board lists no jobs, so it cannot be confirmed.", 409)));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: useName("Greenhouse", "kestrellabs") })).toHaveFocus());
  });
});

describe("status line", () => {
  it("is put in empty first and filled after, so a screen reader reads it", async () => {
    api.findFeed.mockReturnValue(held<FindFeedOut>().promise);
    renderPage();
    const find = await screen.findByRole("button", { name: "Find feed for Kestrel Labs" });
    fireEvent.click(find);
    const status = within(screen.getByRole("region", { name: "Feed check for Kestrel Labs" })).getByRole("status");
    expect(status).toHaveTextContent(/^$/);
    await waitFor(() => expect(status).toHaveTextContent(LOOKING));
  });

  it("takes no space when a press fails before any result", async () => {
    api.findFeed.mockRejectedValueOnce(apiError("A run is already in progress.", 409));
    renderPage();
    await pressFind();
    const region = await screen.findByRole("region", { name: "Feed check for Kestrel Labs" });
    await within(region).findByRole("alert");
    const status = within(region).getByRole("status");
    expect(status).toHaveTextContent(/^$/);
    expect(status).toHaveAttribute("data-empty", "true");
  });
});

describe("long names", () => {
  const long = (word: string) => `${word} `.repeat(40).slice(0, 200);

  it("keeps the full board name, token and titles in a tooltip, in the classes that clip them", async () => {
    const titles = [long("Engineer"), long("Scientist"), long("Analyst")];
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ token: "k".repeat(200), board_name: long("Board"), sample_titles: titles })] });
    renderPage();
    await pressFind();
    const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    const line = within(results).getAllByRole("listitem").find((li) => li.classList.contains("co-probe")) as HTMLElement;
    expect(line.querySelector(".co-probe-token")).toHaveAttribute("title", "k".repeat(200));
    expect(line.querySelector(".co-probe-board")).toHaveAttribute("title", long("Board"));
    const shown = within(line).getByRole("list", { name: "Some jobs on the Greenhouse board" });
    expect(shown).toHaveClass("co-probe-titles");
    expect(within(shown).getAllByRole("listitem").map((li) => li.getAttribute("title"))).toEqual(titles);
  });
});

describe("company chip", () => {
  it("shows no raw code when the hiring system is not known", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, ats: "unknown" }]);
    renderPage();
    const row = rowOf(await screen.findByText("Kestrel Labs", { selector: ".co-name" }).then((el) => el.textContent ?? ""));
    await act(async () => {});
    expect(row.querySelector(".chip")).toBeNull();
    expect(within(row).queryByText("unknown")).not.toBeInTheDocument();
  });
});

describe("after a confirm", () => {
  it("says the new board is not checked yet, with no old date", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, last_checked_at: "2026-12-15T04:00:00Z" }]);
    api.findFeed.mockResolvedValue({ probes: [makeProbe()] });
    const saved = makeConfirmFeed({ last_checked_at: "2026-12-15T04:00:00Z" });
    api.confirmFeed.mockResolvedValue(saved);
    renderPage();
    expect(await screen.findByText(/Checked 15 Dec 2026/)).toBeInTheDocument();
    await pressFind();
    await userEvent.click(await screen.findByRole("button", { name: useName("Greenhouse", "kestrellabs") }));
    const { old_open_jobs: _o, may_close: _m, ...row } = saved;
    api.listCompanies.mockResolvedValue([row]);
    await userEvent.click(screen.getByRole("button", { name: "Yes, use this board" }));
    await screen.findByRole("status", { name: "Board saved for Kestrel Labs" });
    await waitFor(() => expect(api.listCompanies).toHaveBeenCalledTimes(2));
    const check = rowOf("Kestrel Labs").querySelector(".co-check") as HTMLElement;
    expect(check).toHaveTextContent("New board not checked yet");
    expect(check).not.toHaveTextContent("Checked 15 Dec 2026");
  });

  it("keeps the usual words on a row that was not confirmed here", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, check_status: "unverified", last_checked_at: "2026-12-15T04:00:00Z" }]);
    renderPage();
    const check = (await screen.findByText("Not checked yet", { selector: ".status" })).closest(".co-check") as HTMLElement;
    expect(check).toHaveTextContent("Checked 15 Dec 2026");
    expect(check).not.toHaveTextContent("New board");
  });
});

describe("system names, never raw codes", () => {
  it.each([
    ["own_site", "Own careers site"],
    ["oracle", "Oracle Cloud"],
    ["zoho", "Zoho Recruit"],
    ["freshteam", "Freshteam"],
    ["zohorecruit", "Zoho Recruit"],
  ])("the chip of %s reads %s", async (code, name) => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, ats: code }]);
    renderPage();
    await screen.findByText("Kestrel Labs", { selector: ".co-name" });
    await waitFor(() => expect(rowOf("Kestrel Labs").querySelector(".chip")).toHaveTextContent(name));
    expect(within(rowOf("Kestrel Labs")).queryByText(code)).not.toBeInTheDocument();
  });

  it("shows no chip for a code with no name, and words in its place in a sentence", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, ats: "newthing", last_error_kind: "not_read_system", detected_system: "newthing" }]);
    renderPage();
    expect(await screen.findByText("Jobs are on another hiring system, which JobHunter does not read.")).toBeInTheDocument();
    await act(async () => {});
    expect(rowOf("Kestrel Labs").querySelector(".chip")).toBeNull();
    expect(rowOf("Kestrel Labs")).not.toHaveTextContent("newthing");
  });

  it("names a system found on the way", async () => {
    api.listCompanies.mockResolvedValue([{ ...kestrel, last_error_kind: "too_large", detected_system: "freshteam" }]);
    renderPage();
    expect(await screen.findByText("The page or job board is too big to read. Hiring system found: Freshteam.")).toBeInTheDocument();
  });
});

describe("type in an unsure line", () => {
  it("puts only the label in the bold part; the reason is plain text after it", async () => {
    api.findFeed.mockResolvedValue({ probes: [makeProbe({ status: "unsure", job_count: null, error_kind: "timeout" })] });
    renderPage();
    await pressFind();
    const results = await screen.findByRole("list", { name: "Feed check results for Kestrel Labs" });
    const label = results.querySelector(".co-probe-label") as HTMLElement;
    expect(label.textContent).toBe("Could not check:");
    expect(label.parentElement).toHaveTextContent("Could not check: the site did not answer in time.");
  });
});

describe("Find feed button", () => {
  it("keeps the place of Find feed on a row without it, hidden from screen readers", async () => {
    api.listCompanies.mockResolvedValue([kestrel, { ...orion, ats: "lever", ats_token: "orion" }]);
    renderPage();
    await screen.findByRole("button", { name: "Find feed for Kestrel Labs" });
    const slot = rowOf("Orion Data").querySelector(".co-slot") as HTMLElement;
    expect(slot).toHaveAttribute("aria-hidden", "true");
    expect(within(rowOf("Orion Data")).queryByRole("button", { name: /Find feed/ })).not.toBeInTheDocument();
    expect(rowOf("Kestrel Labs").querySelector(".co-slot")).toBeNull();
  });
});
