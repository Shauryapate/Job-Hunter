# More job sources, and why run 1 "failed" (2026-12-20)

A note for the owner. It answers two questions:

- Why did 110 of 164 companies show "failed" in your first real run?
- Why does JobHunter read only Greenhouse, Lever and Ashby, and can it read more?

How this was made: the run-1 analysis uses only files already on disk (run1.json, run2.json, api.log, preview.db, the saved pages in `data/cache/http/`, the seeds and the code). Nothing new was fetched for it. The hiring-system research was done by one researcher per system, and then a second "skeptic" re-checked every claim against the vendor's own pages on 2026-12-21.

About nexthireconsulting.com: we did not open it, and JobHunter will not fetch it. If it lists jobs you care about, look at it yourself. If its job links go to one of the systems in part 2, tell us and we can add that company the normal way.

---

## 1. Your first real run

### The short answer

Most of the "failed" companies are not broken. In the database only **11 of the 110** are really `failed`. The other **99** are `needs_manual_check`. The run page counts them all as "failed" because of a small bug: `pipeline/run.py:562` marks a company "failed" whenever any error kind is set, and the line status only knows ok, failed and skipped. The page also shows raw codes like "failed (no_jobs_found)" and never shows which hiring system it found.

Run 2 shows the same pattern so far (71 of 91 "failed", same kinds).

### The groups

| Group | Count | What it means | The fix |
|---|---|---|---|
| (a) Bug in our code | 13 | 8 job lists are bigger than our 5 MB limit; 5 careers pages were misread | Ask Greenhouse for the small list first; allow bigger feeds; better reading of careers pages |
| (b) System we do not read | 22 | Jobs are on Workday, SmartRecruiters, Keka or Darwinbox. 16 show the wrong reason, and 3 even contacted Workday (a rule break) | Stop before any request to these systems, including redirects; show "needs manual check" with the link |
| (c) Page needs JavaScript | 25 | The jobs appear only when a browser runs the page's script. 9 show as `no_jobs_found` | No reader fix allowed (no headless browser). Show "needs manual check: page needs JavaScript" and name the system |
| (d) Site refused our robot | 4 | The site answered 403 | Keep as manual check; word it "the site refused our robot (403)" |
| (e) Seed wrong or out of date | 32 | The careers link points at a marketing page, or the jobs are on another site | Fix the seed links; optionally follow one "Open positions" link |
| (f) Worth one feed check | 14 | No hiring system known and none seen on the page | The company finder (part 3) tries Greenhouse, Lever and Ashby once each |
| **Total** | **110** | | |

**Fix for the counting bug:** add a status `needs_check` for the manual-check kinds and a count `companies_needs_check`. Call a run "partial" only when real failures happen. Show each reason in plain words, plus the system found and its link.

### The full list

#### (a) Bugs in our code: 13

**a1. Job list too big: 8.** databricks, mongodb, stripe, elastic, cloudflare, anthropic (Greenhouse), openai (Ashby), optum (careers page).

- Our limit is 5 MB (`config/sources.yaml`, `http.max_response_mb: 5`; stopped in `sources/http.py:416` and `:423`).
- Greenhouse is called with `?content=true` (`greenhouse.py:142`), which sends the full description of every job in one answer. Ashby always sends descriptions in two forms.
- Boards that passed are close to the limit already: Samsara 5.04 MB, Snowflake 5.04 MB, Datadog 4.87 MB, Zscaler 4.60 MB, Okta 4.25 MB. More will fail as they grow.
- The filter only needs title and location. In run 1, 4,985 of 5,363 jobs were dropped on title alone.

| Where | Fix |
|---|---|
| Greenhouse (main fix) | Call `/v1/boards/{token}/jobs` without `content=true` (small: id, title, location, link). Then fetch the description with the existing per-job call only for jobs that pass the filter. In run 1 that is about 37 extra calls, about 75 seconds. Closing old jobs still works. |
| Ashby | There is no lighter official call. Add a separate limit `http.max_feed_mb` (for example 20) for the three feeds only; keep pages at 5 MB. If OpenAI is still too big, show "needs manual check: board too big". |
| optum | Its careers page is over 5 MB and is a Phenom site that needs JavaScript anyway. Treat `too_large` on a careers page as needs manual check. |

**a2. Careers page misread: 5.**

| Company | What the saved page shows | Fix |
|---|---|---|
| scaler | 6 job links, none for data or AI | Report "ok, 0 matching" instead of `no_jobs_found` (`careers_page.py:165`) |
| rapidops | 3 job links, none for data or AI | Same |
| corover | One AI job, "Principal Research Scientist", and "principal" is excluded | Same |
| vahan | Job links say only "Apply", so the title filter drops them | Use the job page's own heading as the title when link text is generic |
| inexture-solutions | Jobs are in an iframe on its own domain | Follow a same-domain iframe once |

#### (b) Systems we do not read: 22

Three problems:

1. The page links to Workday (or similar), we notice it, but we keep reading and report `no_jobs_found`. That hides the real reason.
2. These systems are reported as `needs_browser`, which wrongly says "JavaScript".
3. **Rule break.** Our web client follows redirects and only checks for not-read systems after the fetch. robots.txt redirects are not checked at all. The evidence: the robots cache holds `visa.wd5.myworkdayjobs.com` (status 200, saved during run 2), and api.log in run 1 shows `host circuit open: domain=myworkdayjobs.com` during the Thomson Reuters read, which means 3 failed requests to Workday. ADR-012 point 8 says this must never happen. The QC should know about it.

| Companies | System | Link seen on the saved page (not fetched) |
|---|---|---|
| postman, uniphore, sprinklr, quantiphi, genpact, expedia-group, browserstack, fidelity-international | Workday | postman.wd108…/careers, uniphore.wd503…/Uniphore, sprinklr.wd1…/careers, quantiphi.wd1…/Careers_at_Quantiphi, genpact.wd108…/External_Careers, expedia.wd108…, browserstack.wd3…/External, fil.wd3…/en-US/001 |
| mastercard, citi | Workday link on a Phenom or Eightfold site | mastercard.wd1…/CorporateCareers, citi.wd5… |
| freshworks, nielseniq | SmartRecruiters | careers.smartrecruiters.com/Freshworks, join.smartrecruiters.com/NielsenIQ/… |
| perfios, unacademy, clevertap | Darwinbox | `<name>.darwinbox.in/ms/candidate/careers` |
| pine-labs | Darwinbox (seed only; link loaded by script) | none found |
| jupiter, maruti-techlabs, tridhya-tech | Keka | `<name>.keka.com/careers` |
| fractal-analytics, visa, thomson-reuters | Redirect onto Workday (shows as `robots_unreachable`; visa showed `rate_limited` in run 2) | the redirect target |

**Fix:**
1. Check every redirect hop against the not-read list before any request, robots.txt included. Raise a new kind `not_read_system` that keeps the system name and the link.
2. Stop reading a careers page as soon as a not-read system is found.
3. Put `not_read_system` in the manual-check kinds; stop using `needs_browser` for it.
4. Save the link found (`DetectedBoard.url` and a new column `companies.detected_url`, which needs a migration).
5. The page then shows: "Needs manual check: jobs are on Workday, which JobHunter does not read (ADR-012). Open: <link>".

#### (c) Page needs JavaScript: 25

| Companies | Shown as | Notes |
|---|---|---|
| dream-sports, urban-company, swiggy, target-india, incred, radixweb, hugging-face, verisk | needs_browser | Saved pages are almost empty. verisk is on Oracle Cloud, hugging-face on Workable |
| setu, sharechat, tredence, wns, walmart-global-tech, lowes-india, publicis-sapient, slb | needs_browser | Mostly marketing text. setu links to TurboHire, lowes-india is on Phenom |
| adobe, philips-india, bcg, upgrad | no_jobs_found | Phenom sites. bcg's seed says eightfold, but the page is Phenom |
| exl-service, jpmorgan-chase, kpmg-india, kotak-mahindra-bank | no_jobs_found | Links go to Oracle Cloud "CandidateExperience" pages |
| tiger-analytics | no_jobs_found | 163 "Apply now" links to apply.workable.com/j/…, which need JavaScript |

**Fix:** none in the reader (ADR-005: no headless browser). Show "needs manual check: page needs JavaScript", with the system named. If the Lead adds Phenom, Oracle Cloud, Eightfold, TurboHire and Workable job pages to a "known JavaScript systems" list, these get the right reason at once. That changes ADR-012 point 8, so it is the Lead's call. (Hugging Face and Tiger Analytics may become readable if the Workable feed in part 2 is built.)

#### (d) Site refused our robot: 4

lenskart, wells-fargo, fidelity-investments, paypal (careers.pypl.com). All answered 403; Lenskart's robots.txt too. That is most likely a bot wall, and we never get around one (hard rule 3). Keep as manual check, worded "the site refused our robot (403)" instead of "login_required".

#### (e) Seed wrong or out of date: 32

| Company | Evidence on the saved page | Suggested careers_url or ats |
|---|---|---|
| haptik | "Explore All Open Positions" link | `https://haptik.freshteam.com/jobs` |
| azilen-technologies | azilen.zohorecruit.in on the page | `https://azilen.zohorecruit.in` (seed says `zoho`, detection says `zohorecruit`) |
| moengage | 17 links | `https://careers.kula.ai/moengage` |
| cashfree | Links | `https://careers.kula.ai/cashfree` |
| hasura | Page is promptql.io (rebrand) | `https://jobs.gem.com/promptql` |
| navi, indium-software | TurboHire links | navi.turbohire.co, indium.turbohire.co/careerpage/… (likely JavaScript) |
| aditya-birla-capital | PeopleStrong; own "Jobs" link | `/careers/jobs` |
| mphasis | careers.html redirects to home.html | URL out of date |
| openxcell | Culture page, no openings | Needs a new URL |
| slice, crest-data | "Open positions" link | `/careers/open-positions` |
| acko | "See open positions" link | `/careers/jobs/` |
| sigmoid | "Explore open roles" link | `/careers/current-openings/` |
| rippling | "See open roles" link | `/careers/open-roles` |
| thoughtworks | "Search Jobs" link | `/careers/jobs` |
| neysa | "View Job Openings" link | `/careers/job-openings/` |
| innovaccer | Redirects to the .ai domain | `https://innovaccer.ai/careers/jobs` |
| evalueserve | "Explore Jobs" link | `/jobs/` |
| l-and-t-technology-services | Region links | `/careers/india` |
| zoho, mu-sigma, zs-associates, hsbc, deutsche-bank, deloitte-india, ey-india, standard-chartered, simform, space-o-technologies, mindinventory, rishabh-software | Landing page, no job links, no system in the HTML | You find the real job-list URL once by hand |

Code option: follow one same-domain link whose text means "jobs" or "open positions" (one level only), then read that page normally. Also make seed names match detection names (`oracle` vs `oraclecloud`, `zoho` vs `zohorecruit`).

#### (f) Worth one feed check: 14

gupshup, chargebee, whatfix, atlan, juspay, khatabook, gnani-ai, bharatpe, spinny, dbt-labs, clickhouse, course5-c5i, mathco, affine. All are `ats: unknown` and the saved pages show no system, which usually means the list is loaded by script. Also worth checking, though they did not fail: sentry and temporal (their job ids look like Ashby's), phonepe, and the JavaScript-only startups in (c). The company finder in part 3 handles these.

---

## 2. More hiring systems

### Why only three today

ADR-012 point 8 allows only official, documented, public job feeds. When it was written, only Greenhouse, Lever and Ashby qualified. Every other site is read as a plain page, under robots.txt and the 2 s gap, with no browser (ADR-005) and no login (hard rule 3). So adding a system is not just coding: each new feed needs a documented public feed and an ADR-012 update first.

### What we found

"Skeptic" means the second checker. Where the two disagreed, the stricter verdict is used and the reason is given.

| System | Final verdict | Endpoint we may use | Evidence links |
|---|---|---|---|
| Greenhouse | Allowed, with care (already in use) | `boards-api.greenhouse.io/v1/boards/{token}/jobs` (light list), `/jobs/{id}` (one job, has the posted date), `/v1/boards/{token}` (cheapest token check; 404 means wrong) | [docs](https://developers.greenhouse.io/job-board.html), [robots](https://boards-api.greenhouse.io/robots.txt) (blocks only /embed/), [agreement](https://www.greenhouse.com/master-subscription-agreement) (binds customers) |
| Lever | Allowed (already in use) | `api.lever.co/v0/postings/{site}?mode=json&skip=N&limit=50`; EU sites on `api.eu.lever.co` | [docs](https://github.com/lever/postings-api/blob/master/README.md) ("These jobs may be scraped by third parties"), [robots](https://api.lever.co/robots.txt), [terms](https://www.lever.co/legal/terms-of-service). Only call the api hosts, never jobs.lever.co pages |
| Ashby | Allowed, with care (already in use) | `api.ashbyhq.com/posting-api/job-board/{name}`. One call only, no paging, no light list. Skip jobs with `isListed: false`. Wrong name gives plain-text 404 | [docs](https://developers.ashbyhq.com/docs/public-job-posting-api), [terms](https://www.ashbyhq.com/resources/terms) (binds customers). The demo board was 2.6 MB for 60 jobs |
| Teamtailor | Allowed, with care (new) | RSS feed only: `https://<careers-host>/jobs.rss` (paging `?offset=N&per_page=N`, first 100 by default). Not the REST API, which needs a key | [RSS guide](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide) ("all of the data is publicly available"), [example robots](https://career.teamtailor.com/robots.txt), [terms](https://www.teamtailor.com/en/terms-and-conditions/) (binds customers; do not republish). Check robots.txt on each company's host, because custom domains differ |
| Workable | Allowed, with care (new) | `www.workable.com/api/accounts/{subdomain}?details=true` (no key). Never fetch `www.workable.com/j/…` (robots blocks it). Not `/spi/v3` (token) or the undocumented widget API | [help article](https://help.workable.com/hc/en-us/articles/115012771647) (calls them "public endpoints"), [robots](https://www.workable.com/robots.txt), [terms](https://www.workable.com/terms). Care: shown to customers for their own jobs, fields not documented, no rate limit stated |
| Pinpoint | Allowed (new) | `https://{company}.pinpointhq.com/postings.json`. Not `/jobs.json` (old) or `/api/v1` (key). No posted date, only a closing date | [docs](https://developers.pinpointhq.com/docs/jobs-json-endpoint) (expects job boards to show the feed), [example robots](https://workwithus.pinpointhq.com/robots.txt), [AUP](https://www.pinpointhq.com/security-privacy/acceptable-use-policy) (nothing against reading public postings) |
| Personio | Not allowed | none. The XML feed `{company}.jobs.personio.de/xml` exists, but robots.txt says `Disallow: /` | [docs](https://developer.personio.de/docs/retrieving-open-job-positions), [robots .de](https://myaccount.jobs.personio.de/robots.txt), [robots .com](https://myaccount.jobs.personio.com/robots.txt). Terms are behind a bot check, so not read. Suggest adding Personio to the not-read list |
| Recruitee | Not allowed | none. `{company}.recruitee.com/api/offers/` needs a company-only token from 10 Feb 2027; the XML feed is for partners | [auth page](https://docs.recruitee.com/reference/authentication-1), [help](https://support.recruitee.com/en/articles/1066282), [XML feed](https://docs.recruitee.com/docs/feed). Skeptic correction: a live board's robots.txt does allow /api/, so the reason is the token rule, not robots. Pages still go through the careers-page reader |
| Breezy HR | Not allowed | none. Only the token API `api.breezy.hr/v3/...`; the `/json` feed is not documented by Breezy | [API index](https://developer.breezy.hr/llms.txt), [customer guide](https://developer.breezy.hr/reference/customer-guide), [terms](https://breezy.hr/terms) (no access "other than our publicly supported interfaces"; blocks our robot with 403). Skeptic: whether every `{company}.breezy.hr` page should be manual check is a Lead decision, not proven by the terms |
| JazzHR | Not allowed | none. The API needs a private key. Skeptic correction: a per-company XML feed does exist, but its URL sits inside each employer's account, so we cannot find it | [API docs](https://www.resumatorapi.com/v1/), [help article](https://help.jazzhr.com/s/article/Integrate-JazzHR-with-Your-Career-Page-Website-Advanced-Methods) (read only through a search summary), [terms](https://www.jazzhr.com/terms-of-service). `{company}.applytojob.com` pages may go through the careers-page reader |
| Freshteam | Not allowed | none. The job API needs a key; robots blocks `/api`. `<account>.freshteam.com/jobs` pages stay with the careers-page reader. Freshteam is being shut down in 2026 | [API docs](https://developers.freshteam.com/api/), [robots](https://api.freshteam.com/robots.txt), [sunset FAQ](https://freshteambeta.freshdesk.com/support/solutions/articles/19000162935-freshteam-sunset-support-faqs), [terms](https://www.freshworks.com/terms/) |
| Zoho Recruit | Not allowed | none. The API needs OAuth; the XML feed goes only to job boards Zoho approves. Careers pages stay with the careers-page reader | [OAuth](https://www.zoho.com/recruit/developer-guide/apiv2/oauth-overview.html), [XML feed](https://help.zoho.com/portal/en/kb/recruit/talent-sourcing/job-boards/request-new-job-board/articles/request-new-job-board), [robots](https://recruit.zoho.com/robots.txt), [terms](https://www.zoho.com/en-in/terms.html) |
| BambooHR | Not allowed | none. The job API needs a key; the JSON the careers pages load is undocumented | [API](https://documentation.bamboohr.com/reference/get-job-summaries), [docs index](https://documentation.bamboohr.com/llms.txt), [terms](https://www.bamboohr.com/legal/terms-of-service) (no robots copying content). Skeptic: the stronger reason for the not-read list is the undocumented script-loaded JSON, same as Keka and Darwinbox |
| Hirist | Not allowed (already denylisted) | none | [terms](https://www.hirist.com/terms) ("exclude Robots etc from crawling"), [robots](https://www.hirist.com/robots.txt). Alert emails only |
| Cutshort | Not allowed (already denylisted) | none. API is for approved employers with a key | [developer docs](https://developers.cutshort.io/), [terms](https://cutshort.io/terms) (no automated access). Alert emails only |

Only real disagreement: **JazzHR**. The first researcher said no public feed is documented; the skeptic found JazzHR's own XML feed. The verdict stays "not allowed" (the stricter one), because the feed URL is private to each employer and meant for daily import, so we have no public way to find or use it.

The three new systems we may read (Teamtailor RSS, Workable, Pinpoint) are all outside today's ADR-012 point 8 list. Each needs that ADR updated before any code is written.

---

## 3. What I recommend building next

In this order:

| # | What | Why (one line) | Size |
|---|---|---|---|
| 1 | Fix `too_large` for big boards | Greenhouse light list plus per-job details, a separate feed limit for Ashby; 8 companies come back and more would fail as boards grow | M |
| 2 | Show not-read systems as "needs manual check" with the link | Fixes the Workday rule break (check every redirect hop and robots.txt before the request), gives 22 companies the right reason, and fixes the "failed" count | M |
| 3 | Company finder | For one company, try its slug once each on the official Greenhouse, Lever and Ashby endpoints (2 s apart; 404 means "not there") and save the board it finds after you confirm, since a token can belong to another company | M |
| 4 | New feed adapters: Pinpoint, then Teamtailor RSS, then Workable | Each is a documented public feed; update ADR-012 point 8 first. Pinpoint is the simplest; Workable last because its fields are undocumented | S (Pinpoint), M (Teamtailor), M (Workable) |
| 5 | Seed fixes | Use the corrected links in 1(e) and align seed names with detection names; cheap and fixes up to 20 companies | S |

Item 2 contains a rule break, so if the Lead wants to reorder, the redirect-hop check is the most urgent single change.

---

## 4. What we will not do, and why

Workday, SmartRecruiters, Keka and Darwinbox have no documented public feed (or their robots.txt or a login blocks us), so JobHunter shows "needs manual check" with the link and never contacts them (ADR-012 point 8).
Naukri and LinkedIn forbid bots in their terms and are on the built-in denylist (ADR-012 point 6), so we read them only from their job alert emails (Phase 4).
