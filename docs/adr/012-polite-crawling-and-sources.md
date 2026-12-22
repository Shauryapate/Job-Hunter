# ADR-012: Polite crawling and which job sources we read

Date: 2026-12-13. Status: accepted.

## Problem

Phase 1 reads job openings from hiring-system feeds (source A), company career pages (source B) and links the owner pastes (source E). Hard rule 3 forbids reading sites that need a login or forbid automated access. Hard rule 5 asks for polite crawling: obey robots.txt, say who we are, at most one request every 2 seconds per domain, cache, back off on errors. These rules need exact meanings, so that code and tests can check them.

`robots.txt` is a small file at the top of a website. It tells robots which pages they may read.

## Decision

1. **One network door.** All source requests go through `sources/http.py` (`PoliteClient`). No other module in `sources/` or `pipeline/` imports `httpx`. A test checks the imports.
2. **robots.txt follows the official standard (RFC 9309)**, read with the free library `protego` (BSD licence, no other dependencies):
   - The file answered with 2xx: its rules apply. The longest matching rule wins, and `*` and `$` work as the standard says.
   - The file answered with 4xx (except 429): there are no rules, so we may read the site. This is what the standard says. Python's own robots reader instead blocks the whole site on 401 and 403, so we do not use it.
   - The file answered with 429 or 5xx, or did not answer: we read nothing from that host in this run.
   - We match the name `JobHunterBot`, and the `*` group when no group names us.
   - A `Crawl-delay` longer than our gap makes the gap longer. More than 30 seconds: the host is skipped.
3. **Gap per domain.** At most one request every 2 seconds per registrable domain (the part of the host name a company owns, so `boards-api.greenhouse.io` and `job-boards.greenhouse.io` share one gap). robots.txt fetches, redirects and retries count. The config loader refuses a gap below 2 seconds.
4. **Who we are.** Every request sends `JobHunterBot/0.1 (personal job search tool, self-hosted; polite crawler)`. It names the tool, never a person, and holds no email address. No cookies, no login, no auth header.
5. **Cache and back-off.** Responses are cached in `data/cache/http/` (60 minutes, then a conditional request). 429, 5xx, time-outs and network errors are retried at most twice, waiting `Retry-After` or a doubling wait. 401 and 403 mean "needs a login": the domain is not asked again in this run. Three failures in a row close the domain for the rest of the run.
6. **Built-in denylist** (hard rule 3), in code so config cannot remove it, only add to it: LinkedIn, Naukri, Indeed (all its domains), Glassdoor, Foundit and Monster, Instahyre, Cutshort, Wellfound (and angel.co), Internshala, Hirist, iimjobs, Shine, TimesJobs, Apna. Every redirect hop is checked again. These portals are read only from alert emails (Phase 4).
7. **Only public hosts.** No `localhost`, no private or reserved addresses, also after DNS. This matters for links the owner pastes.
8. **Which feeds.** Only official, documented, public feeds: the Greenhouse Job Board API, the Lever Postings API and the Ashby Job Posting API. Everything else goes through the careers-page reader (ADR-005: no headless browser).
   - **SmartRecruiters is not used.** Its API robots.txt allows only LinkedIn's robot and disallows all others (checked on 2026-12-13).
   - **Workday is not used.** Its JSON endpoints are not documented for public use.
   - Companies on those systems, or with pages that need JavaScript, get the status "needs manual check".
   - **Not-read systems (made exact on 2026-12-20, after QC round 2).** The careers-page reader never reads a page hosted on Workday, SmartRecruiters, Keka or Darwinbox: not the careers URL, not a redirect target and not a job page reached through a link. Keka and Darwinbox are on the list because their job lists need JavaScript or a login (checked on 2026-12-19). Such a page gives "needs manual check" with the system named. Every other hosted system (Teamtailor, Workable, Recruitee, Freshteam, Zoho Recruit and so on) is read like any other careers page, under the normal robots.txt and politeness rules.
   - **Every hop is checked first (added 2026-12-21, after the owner's first real run).** The not-read check runs on every URL before it is requested: the first URL, each redirect hop, robots.txt and any redirect of robots.txt. A hop onto a not-read system is not requested; the read stops with the error kind `not_read_system`, which keeps the system name and the link and gives "needs manual check".
   - **Text is cleaned once at the door (added 2026-12-21).** Every text value read from a feed or a page is cleaned in one place before any other code uses it: lone surrogates and control characters (except new line and tab in descriptions) are removed, and the text is NFC-normalised. A link that still cannot be read after cleaning, or whose host cannot be turned into a valid IDNA name, is refused for that one posting (skipped_invalid), or answered with 422 for a pasted link. It never fails a whole board, page or request.
   - **Feed size (added 2026-12-21).** Pages keep the 5 MB limit. The three official feeds use a separate, larger limit in config. Greenhouse is read as the short list first, and full descriptions are fetched only for jobs whose title passes the intake filter.
9. **Robots files checked on 2026-12-13** (for the record): `boards-api.greenhouse.io` disallows only `/embed/`; `api.lever.co` allows all with `Crawl-delay: 1` (our 2 second gap is longer); `api.ashbyhq.com` answers 401, which the standard treats as "no rules"; `api.smartrecruiters.com` disallows all robots except LinkedIn's.

## Rejected

- **Python's `urllib.robotparser`.** It ignores `*` and `$` in paths, uses the first matching rule instead of the longest, and blocks a whole site on 401 or 403. Each could make us read a page we must not, or skip a feed for no reason.
- **A gap per host instead of per domain.** One company could then get two requests at once through two sub-hosts.
- **Reading SmartRecruiters anyway because it is "an API".** Its robots.txt is clear.
- **A headless browser for JavaScript pages.** ADR-005.

## Cost

One small new library (`protego`). A full run of about 150 companies takes several minutes, because of the 2 second gap. Some companies stay on "needs manual check".
