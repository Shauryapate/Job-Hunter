import { describe, expect, it } from "vitest";
import type { RunCompanyLine } from "../api/types";
import { EVERY_KIND, FAILED_KINDS, NEEDS_CHECK_KINDS, RUN_LEVEL_KINDS, SKIPPED_KINDS } from "../test/codes";
import { makeAtsKinds, makeCompany, makeProbe } from "../test/fixtures";
import { companyReason, errorWords, isFeedKind, probeNotTried, probeParts, probeText, resultText, systemName, systemWords } from "./reasons";

const kinds = makeAtsKinds();

function line(status: RunCompanyLine["status"], error_kind: string | null): RunCompanyLine {
  return { slug: "kestrel-labs", kind: "careers_page", status, fetched: 0, kept: 0, new: 0, closed: 0, error_kind };
}

describe("resultText: run lines", () => {
  it.each([
    [line("ok", null), "OK"],
    [{ ...line("ok", null), detected: "greenhouse" }, "OK"],
    [line("needs_check", "not_read_system"), "Needs manual check: jobs are on a hiring system, which JobHunter does not read."],
    [{ ...line("needs_check", "not_read_system"), detected: "smartrecruiters" }, "Needs manual check: jobs are on SmartRecruiters, which JobHunter does not read."],
    [{ ...line("needs_check", "not_read_system"), detected: "workday" }, "Needs manual check: jobs are on Workday, which JobHunter does not read."],
    [{ ...line("needs_check", "not_read_system"), detected: "teamtailor" }, "Needs manual check: jobs are on Teamtailor, which JobHunter does not read."],
    [line("needs_check", "needs_browser"), "Needs manual check: the page shows its jobs only with JavaScript, which JobHunter does not run."],
    [line("needs_check", "no_jobs_found"), "Needs manual check: no jobs were found on the careers page."],
    [line("needs_check", "login_required"), "Needs manual check: the site refused our robot or needs a login."],
    [line("needs_check", "robots_disallowed"), "Needs manual check: the site's robots.txt does not allow JobHunter to read it."],
    [line("needs_check", "crawl_delay_too_long"), "Needs manual check: the site asks robots to wait too long between requests."],
    [line("needs_check", "too_large"), "Needs manual check: the page or job board is too big to read."],
    [line("needs_check", "board_not_found"), "Needs manual check: the job board was not found. Check the board name."],
    [line("needs_check", "bad_url"), "Needs manual check: the careers link is not a valid web address."],
    [line("needs_check", "not_public_host"), "Needs manual check: the careers link points to a private address."],
    [line("needs_check", "denied_domain"), "Needs manual check: this site does not allow robots, so JobHunter never reads it."],
    [{ ...line("needs_check", "too_large"), detected: "workday" }, "Needs manual check: the page or job board is too big to read. Hiring system found: Workday."],
    [line("needs_check", "something_new"), "Needs manual check (something_new)"],
    [line("needs_check", "constructor"), "Needs manual check (constructor)"],
    [line("failed", "timeout"), "Failed: the site did not answer in time."],
    [line("failed", "network"), "Failed: the site could not be reached."],
    [line("failed", "http_5xx"), "Failed: the site had a server error."],
    [line("failed", "http_404"), "Failed: the page was not found."],
    [line("failed", "rate_limited"), "Failed: the site asked JobHunter to slow down."],
    [line("failed", "host_circuit_open"), "Failed: the site failed too many times in this run."],
    [line("failed", "robots_unreachable"), "Failed: the site's robots.txt could not be read."],
    [line("failed", "internal"), "Failed: a JobHunter bug. See the log."],
    [line("failed", "too_many_redirects"), "Failed: the address kept pointing somewhere else, so JobHunter stopped following it."],
    [line("failed", "http_4xx"), "Failed: the site refused the request."],
    [line("failed", "bad_content_type"), "Failed: the site answered with the wrong kind of file."],
    [line("failed", "bad_json"), "Failed: the site's answer could not be read."],
    [line("failed", "schema"), "Failed: the job board answered, but not in the form JobHunter knows."],
    [line("failed", "something_new"), "Failed (something_new)"],
    [line("skipped", "run_page_cap"), "Skipped: the run reached its page limit."],
    [line("skipped", "run_time_limit"), "Skipped: the run reached its time limit."],
    [line("skipped", "no_source"), "Skipped: no careers link or job board is set."],
  ])("%o", (input, expected) => {
    expect(resultText(input, kinds)).toBe(expected);
  });

  it.each([
    ["phenom", "Phenom"],
    ["oraclecloud", "Oracle Cloud"],
    ["eightfold", "Eightfold"],
    ["turbohire", "TurboHire"],
  ])("needs_browser on %s names the system", (code, name) => {
    const input = { ...line("needs_check", "needs_browser"), detected: code };
    expect(resultText(input, kinds)).toBe(
      `Needs manual check: jobs are on ${name}, whose job list needs JavaScript, which JobHunter does not run.`,
    );
  });

  it.each(["pinpoint", "teamtailor", "workable", "greenhouse"])("an empty %s read lists no jobs; it is not the careers page", (kind) => {
    const input = { ...line("needs_check", "no_jobs_found"), kind };
    expect(resultText(input, kinds)).toBe("Lists no jobs: the job board lists no jobs right now; needs a check.");
  });

  it("knows a feed kind only from meta", () => {
    const input = { ...line("needs_check", "no_jobs_found"), kind: "pinpoint" };
    expect(resultText(input, [])).toBe("Needs manual check: no jobs were found on the careers page.");
    expect(isFeedKind("pinpoint", kinds)).toBe(true);
    expect(isFeedKind("careers_page", kinds)).toBe(false);
    expect(isFeedKind(null, kinds)).toBe(false);
  });
});

describe("systemName", () => {
  it("takes feed labels from meta, then the known names, and never gives the raw code", () => {
    expect(systemName("workable", [{ key: "workable", label: "Workable (meta)", may_close: false }])).toBe("Workable (meta)");
    expect(systemName("workable", [])).toBeNull();
    expect(systemName("oraclecloud", [])).toBe("Oracle Cloud");
    expect(systemName("newthing", kinds)).toBeNull();
    expect(systemName("constructor", kinds)).toBeNull();
  });

  it.each([
    ["own_site", "Own careers site"],
    ["oracle", "Oracle Cloud"],
    ["oraclecloud", "Oracle Cloud"],
    ["zoho", "Zoho Recruit"],
    ["zohorecruit", "Zoho Recruit"],
    ["freshteam", "Freshteam"],
    ["successfactors", "SAP SuccessFactors"],
    ["taleo", "Oracle Taleo"],
    ["icims", "iCIMS"],
    ["recruitee", "Recruitee"],
    ["workday", "Workday"],
    ["smartrecruiters", "SmartRecruiters"],
    ["keka", "Keka"],
    ["darwinbox", "Darwinbox"],
    ["phenom", "Phenom"],
    ["eightfold", "Eightfold"],
    ["turbohire", "TurboHire"],
  ])("names %s as %s", (code, name) => {
    expect(systemName(code, kinds)).toBe(name);
  });

  it("says another hiring system in a sentence for a code with no name", () => {
    expect(systemWords("newthing", kinds)).toBe("another hiring system");
    expect(systemWords("freshteam", kinds)).toBe("Freshteam");
  });
});

describe("companyReason", () => {
  it("is null when the last check had no error", () => {
    expect(companyReason(makeCompany({ last_error_kind: null }), kinds)).toBeNull();
  });

  it("names a JavaScript-only system", () => {
    const c = makeCompany({ ats: null, ats_token: null, last_error_kind: "needs_browser", detected_system: "oraclecloud" });
    expect(companyReason(c, kinds)).toBe("Jobs are on Oracle Cloud, whose job list needs JavaScript, which JobHunter does not run.");
  });

  it("reads an empty feed as lists no jobs", () => {
    const c = makeCompany({ ats: "workable", last_error_kind: "no_jobs_found" });
    expect(companyReason(c, kinds)).toBe("The job board lists no jobs right now; needs a check.");
  });

  it("keeps the careers page words for a careers page", () => {
    const c = makeCompany({ ats: null, ats_token: null, last_error_kind: "no_jobs_found" });
    expect(companyReason(c, kinds)).toBe("No jobs were found on the careers page.");
  });

  it("names a system the app only names, and never shows a code with no name", () => {
    const found = makeCompany({ ats: null, last_error_kind: "too_large", detected_system: "freshteam" });
    expect(companyReason(found, kinds)).toBe("The page or job board is too big to read. Hiring system found: Freshteam.");
    const zoho = makeCompany({ ats: null, last_error_kind: "too_large", detected_system: "zohorecruit" });
    expect(companyReason(zoho, kinds)).toBe("The page or job board is too big to read. Hiring system found: Zoho Recruit.");
    const odd = makeCompany({ ats: null, last_error_kind: "too_large", detected_system: "newthing" });
    expect(companyReason(odd, kinds)).toBe("The page or job board is too big to read.");
    const notRead = makeCompany({ ats: null, last_error_kind: "not_read_system", detected_system: "newthing" });
    expect(companyReason(notRead, kinds)).toBe("Jobs are on another hiring system, which JobHunter does not read.");
    expect(companyReason(notRead, kinds)).not.toContain("newthing");
  });

  it("uses failed words too, and words around an unknown code", () => {
    expect(companyReason(makeCompany({ last_error_kind: "timeout" }), kinds)).toBe("The site did not answer in time.");
    expect(companyReason(makeCompany({ last_error_kind: "bad_json" }), kinds)).toBe("The site's answer could not be read.");
    expect(companyReason(makeCompany({ last_error_kind: "something_new" }), kinds)).toBe("The reason code is something_new.");
  });
});

describe("probeText", () => {
  it.each([
    [makeProbe(), "Found"],
    [makeProbe({ status: "empty", job_count: 0 }), "Lists no jobs"],
    [makeProbe({ status: "not_found", error_kind: "board_not_found" }), "Not there"],
    [makeProbe({ status: "unsure", note: "moved to careers.example.com", error_kind: "board_not_found" }), "Could not check: the feed moved to careers.example.com."],
    [makeProbe({ status: "unsure", note: "request limit" }), "Could not check: this check reached its request limit. Press Look further to go on."],
    [makeProbe({ status: "unsure", note: "time limit" }), "Could not check: this check reached its time limit. Press Look further to go on."],
    [makeProbe({ status: "unsure", error_kind: "timeout" }), "Could not check: the site did not answer in time."],
    [makeProbe({ status: "unsure", error_kind: "rate_limited" }), "Could not check: the site asked JobHunter to slow down."],
    [makeProbe({ status: "unsure", error_kind: "robots_disallowed" }), "Could not check: the site's robots.txt does not allow JobHunter to read it."],
    [makeProbe({ status: "unsure", error_kind: "schema" }), "Could not check: the job board answered, but not in the form JobHunter knows."],
    [makeProbe({ status: "unsure", error_kind: "something_new" }), "Could not check: the reason code is something_new."],
    [makeProbe({ status: "unsure" }), "Could not check: no reason was given."],
  ])("%o", (probe, expected) => {
    expect(probeText(probe, kinds)).toBe(expected);
  });

  it("knows a board that was not tried: an unsure line stopped at a limit", () => {
    expect(probeNotTried(makeProbe({ status: "unsure", note: "request limit" }))).toBe(true);
    expect(probeNotTried(makeProbe({ status: "unsure", note: "time limit" }))).toBe(true);
    expect(probeNotTried(makeProbe({ status: "unsure", note: "moved to x.example.com" }))).toBe(false);
    expect(probeNotTried(makeProbe({ status: "unsure", error_kind: "timeout" }))).toBe(false);
    expect(probeNotTried(makeProbe({ status: "not_found", note: "time limit" }))).toBe(false);
    expect(probeNotTried(makeProbe())).toBe(false);
  });

  it("splits an unsure line into its bold label and its reason", () => {
    expect(probeParts(makeProbe({ status: "unsure", error_kind: "timeout" }), kinds)).toEqual({
      label: "Could not check:",
      reason: "the site did not answer in time.",
    });
    expect(probeParts(makeProbe(), kinds)).toEqual({ label: "Found", reason: null });
  });
});

describe("errorWords: run errors", () => {
  it.each([
    ["robots_unreachable", "The site's robots.txt could not be read."],
    ["http_404", "The page was not found."],
    ["run_time_limit", "The run reached its time limit."],
    ["run_page_cap", "The run reached its page limit."],
    ["internal", "A JobHunter bug. See the log."],
    ["abandoned", "This run ended without finishing. The computer may have slept, or the app was restarted."],
    ["stopped", "This run was stopped before it finished, because the app was closed."],
    ["worker_busy", "Another run was still going, so this one did not start."],
    ["something_new", "The reason code is something_new."],
  ])("%s", (kind, words) => {
    expect(errorWords(kind, kinds)).toBe(words);
  });
});

// The lists of codes are in test/codes.ts; backend/tests/api/test_frontend_reason_words.py keeps
// them equal to the backend. Here each one gets words, never the raw code.
describe("every error kind the backend has today gets plain words", () => {
  const runLines: [RunCompanyLine["status"], string][] = [
    ...NEEDS_CHECK_KINDS.map((k): [RunCompanyLine["status"], string] => ["needs_check", k]),
    ...FAILED_KINDS.map((k): [RunCompanyLine["status"], string] => ["failed", k]),
    ...SKIPPED_KINDS.map((k): [RunCompanyLine["status"], string] => ["skipped", k]),
  ];

  it.each(runLines)("run line %s %s", (status, kind) => {
    const text = resultText(line(status, kind), kinds);
    expect(text).toMatch(/^[A-Z][^:(]*: /);
    expect(text).not.toContain(`(${kind})`);
    expect(text).not.toContain("reason code");
  });

  it.each(EVERY_KIND)("company row %s", (kind) => {
    const text = companyReason(makeCompany({ last_error_kind: kind }), kinds);
    expect(text).not.toBeNull();
    expect(text).not.toContain("reason code");
  });

  it.each(EVERY_KIND)("unsure probe %s", (kind) => {
    const text = probeText(makeProbe({ status: "unsure", error_kind: kind }), kinds);
    expect(text).toMatch(/^Could not check: /);
    expect(text).not.toContain("reason code");
  });

  it.each([...FAILED_KINDS, ...RUN_LEVEL_KINDS])("run error %s", (kind) => {
    expect(errorWords(kind, kinds)).not.toContain("eason code");
  });
});
