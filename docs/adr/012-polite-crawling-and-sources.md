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
8. **Which feeds.** Only official, public feeds that the hiring system documents for reading
   published jobs. Since 2026-12-23 these are six:
   - the Greenhouse Job Board API (`boards-api.greenhouse.io`);
   - the Lever Postings API (`api.lever.co`, `api.eu.lever.co`);
   - the Ashby Job Posting API (`api.ashbyhq.com`);
   - the Pinpoint postings feed (`https://{company}.pinpointhq.com/postings.json`; never the old
     `/jobs.json` or the keyed `/api/v1`; no locale, filters or `utm_` tags are sent);
   - the Teamtailor RSS feed (`https://{careers host}/jobs.rss`, with `offset` and `per_page`;
     never the keyed REST API; links under `/jobs/internal/` are never opened);
   - the Workable public account endpoint, in its two documented forms
     `https://www.workable.com/api/accounts/{account}?details=true` and
     `https://www.workable.com/api/accounts/{account}` (never `/spi/v3`, which needs a key, and
     never `www.workable.com/j/...`, which robots.txt disallows). Its redirect is followed only
     when `apply.workable.com/robots.txt` allows it, and only to
     `apply.workable.com/api/v1/widget/accounts/{account}` for the same account, under every
     check below; we never build or call that address ourselves. If robots.txt does not allow
     it, Workable companies get "needs manual check".

   A company is read through one of these feeds when its system and board name (token) are set.
   Every other page goes through the careers-page reader (ADR-005: no headless browser). Job
   page links found in a feed are stored for the owner and never requested.
   - **A new feed needs this ADR first.** It must be documented by the vendor as public, allowed
     by the feed host's robots.txt, and read only through `sources/http.py`. It gets its own
     rules in `config/sources.yaml` (`feeds`, which must list every feed exactly once): whether
     an empty answer is proof that a board's jobs are gone, and whether its reads may close jobs
     at all. A new feed starts with both set to no.
   - **New feeds close nothing until a real sample (added 2026-12-23).** Pinpoint, Teamtailor
     and Workable give no promise that their list is never cut, that ids are stable or that the
     order is fixed. So their reads find and store jobs but close no job until one
     owner-approved sample of that system shows the list is whole and ids are stable. Then the
     Lead turns closing on for that one system, in config only.
   - **An empty answer from a new feed proves nothing (added 2026-12-23).** For Pinpoint,
     Teamtailor and Workable a wrong board name is not known to give "board not found"; it may
     give an empty list. So an empty list never counts against the company's older sources, and
     a company whose feed answers empty with nothing stored under that board gets "needs manual
     check". Greenhouse, Lever and Ashby keep today's rule (a wrong token gives "board not found").
   - **A feed never leaves its own address (added 2026-12-23).** A read of a new feed checks
     every redirect hop before it is requested: a hop that is not that board's own feed address
     is not requested (and its robots.txt is not read); the read stops with "board not found".
   - **A read that is not sure is not complete (added 2026-12-23).** A new feed's read counts as
     complete only when the answer has the documented shape, ends exactly on that board's own
     feed address (the same host and, for Workable, the same account), every entry has a
     readable id and no id is repeated. A read that ends anywhere else stores nothing, because
     the jobs may be another company's. A Teamtailor list that needed more than one page is
     stored but counts as not complete, because the order across pages is not promised. XML is
     read with entities, DTDs and network access turned off; a document with a DOCTYPE is
     refused before it is parsed.
   - **Finding a company's feed (added 2026-12-23).** For one company, at the owner's request,
     the app may try the company's slug (and the slug without hyphens) once on each of the six
     systems (Lever: global host only), through `sources/http.py`: at most 12 probes and 30
     requests in all per request, robots.txt and redirects included. It refuses while a run is
     going and holds the run lock while it fetches, so no run and no second check can fetch at
     the same time. A hit is only a suggestion, because a board name can belong to another
     company. Nothing is saved until the owner confirms the board after seeing its name, job
     count and sample titles. A board with no jobs cannot be confirmed this way.
   - **A board on the company's own page is proof (as before, made exact 2026-12-23).** A board
     found as a link on the company's own careers page is saved after a read without error.
     This holds only when the page links exactly one board; a page that links two or more
     different boards is read as a page, and no board is saved. A board with a known name wins
     over a not-read link on the same page, for every feed.
   - **SmartRecruiters is not used.** Its API robots.txt allows only LinkedIn's robot and disallows
     all others (checked on 2026-12-13).
   - **Workday is not used.** Its JSON endpoints are not documented for public use.
   - **Not used, checked on 2026-12-20:** Personio (robots.txt disallows all), Recruitee (company
     key needed from 10 Feb 2027), Breezy HR, JazzHR, Freshteam, Zoho Recruit and BambooHR (key,
     OAuth or undocumented script data only). Their careers pages may still be read as pages,
     except the not-read systems below. The same holds for Kula (`careers.kula.ai`) and Gem
     (`jobs.gem.com`) pages (added 2026-12-23): read as pages under robots.txt, never through an
     API; a robots refusal there gives "needs manual check".
   - Companies on systems we do not read, or with pages that need JavaScript, get the status
     "needs manual check".
   - **Not-read systems (made exact on 2026-12-20, after QC round 2).** The careers-page reader
     never reads a page hosted on Workday, SmartRecruiters, Keka or Darwinbox: not the careers
     URL, not a redirect target and not a job page reached through a link. Keka and Darwinbox are
     on the list because their job lists need JavaScript or a login (checked on 2026-12-19). Such
     a page gives "needs manual check" with the system named. Pinpoint, Teamtailor and Workable
     boards with a known board name are read through their feeds (above). Every other hosted
     system (Recruitee, Freshteam, Zoho Recruit and so on), and a Teamtailor or Workable page
     whose board name is not known, is read like any other careers page, under the normal
     robots.txt and politeness rules.
   - **Systems named as needing JavaScript (added 2026-12-23).** Phenom, Oracle Cloud, Eightfold
     and TurboHire load their job lists with JavaScript. When a careers page on one of them shows
     no job, the reason is "needs JavaScript" with the system named, not "no jobs found". They are
     not on the not-read list: the company's own careers page is still read once, as before, and
     nothing more is requested from them.
   - **Every hop is checked first (added 2026-12-21, after the owner's first real run).** The
     not-read check runs on every URL before it is requested: the first URL, each redirect hop,
     robots.txt and any redirect of robots.txt. A hop onto a not-read system is not requested;
     the read stops with the error kind `not_read_system`, which keeps the system name and the
     link and gives "needs manual check". This holds for the feeds too.
   - **Text is cleaned once at the door (added 2026-12-21).** Every text value read from a feed or
     a page is cleaned in one place before any other code uses it: lone surrogates and control
     characters (except new line and tab in descriptions) are removed, and the text is
     NFC-normalised. A link that still cannot be read after cleaning, or whose host cannot be
     turned into a valid IDNA name, is refused for that one posting (skipped_invalid), or answered
     with 422 for a pasted link. It never fails a whole board, page or request.
   - **Feed size (added 2026-12-21, widened 2026-12-23).** Pages keep the 5 MB limit. The official
     feed addresses above use a separate, larger limit in config. The rule is by host and path
     (and, for a Teamtailor board on the company's own domain, by the feed reader that asks for
     it), so the other pages of the same hosts (for example Workable's own site) and a
     `/jobs.rss` link met while reading a careers page keep the page limit. Greenhouse is read as
     the short list first, and full descriptions are fetched only for jobs whose title passes the
     intake filter.
9. **Robots files checked on 2026-12-13** (for the record): `boards-api.greenhouse.io` disallows only `/embed/`; `api.lever.co` allows all with `Crawl-delay: 1` (our 2 second gap is longer); `api.ashbyhq.com` answers 401, which the standard treats as "no rules"; `api.smartrecruiters.com` disallows all robots except LinkedIn's.

## Rejected

- **Python's `urllib.robotparser`.** It ignores `*` and `$` in paths, uses the first matching rule instead of the longest, and blocks a whole site on 401 or 403. Each could make us read a page we must not, or skip a feed for no reason.
- **A gap per host instead of per domain.** One company could then get two requests at once through two sub-hosts.
- **Reading SmartRecruiters anyway because it is "an API".** Its robots.txt is clear.
- **A headless browser for JavaScript pages.** ADR-005.

## Cost

One small new library (`protego`). A full run of about 150 companies takes several minutes, because of the 2 second gap. Some companies stay on "needs manual check".
