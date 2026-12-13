# ATS public job feeds - research for Job Hunter

Checked on 2026-12-13.

Scope: official vendor documentation only. Anything not confirmed on an official vendor page is marked UNVERIFIED. Third-party sources (Apify actors, blogs) were NOT used as evidence for any fact below, except where explicitly flagged as "undocumented, do not use".

Note: the user's request to create a virtual environment was not acted on in this research step (no code or files other than this report were permitted for this task).

## 1. Summary table

| ATS | Officially documented public no-auth read API? | Endpoint | Full description | Verdict |
|---|---|---|---|---|
| Greenhouse | Yes | `https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs` | `?content=true` | USE |
| Lever | Yes (GET unauthenticated per repo; auth documented only for POST) | `https://api.lever.co/v0/postings/{site}?mode=json` (EU: `api.eu.lever.co`) | In list response | USE |
| Ashby | Yes | `https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}` | `descriptionHtml` in list response | USE |
| SmartRecruiters | Yes (auth optional for public postings) | `https://api.smartrecruiters.com/v1/companies/{companyIdentifier}/postings` | Per-posting GET, `jobAd.sections` | USE |
| Workable | Partly: help-center article lists public `www.workable.com/api/accounts/{subdomain}` endpoints as something you "can try"; official API (`/spi/v3`) needs a token | see section 7 | `?details=true` | Use with caution |
| Recruitee | Documented in official OpenAPI as no-auth, BUT the official auth page says a `X-Careers-Sites-Token` becomes mandatory by 10 Feb 2027 | `https://{company}.recruitee.com/api/offers/` | In list response | USE, but plan for token |
| Teamtailor | Yes (RSS feed, officially documented in help centre) | `https://{careers-site}/jobs.rss` | In RSS `description` | USE |
| Zoho Recruit | No public read API found; official API is OAuth only; embed widget is JS only | n/a | n/a | Not usable |
| Darwinbox | Nothing official found | n/a | n/a | Not usable (UNVERIFIED) |
| Keka | Nothing official found for public jobs; Hire API appears OAuth only (seen only via third-party mirror) | n/a | n/a | Not usable (UNVERIFIED) |
| Freshteam | Official API needs bearer token (account owner only) | `https://<account>.freshteam.com/api/job_postings` | n/a | Not usable for third-party boards |

## 2. Greenhouse (Job Board API) - officially documented

- Docs: https://docs.greenhouse.io/job-board.html (https://developers.greenhouse.io/job-board.html 301-redirects here).
- Base URL: `https://boards-api.greenhouse.io/v1/boards/{board_token}`
- Auth: GET endpoints need none. Docs say only the application-submission POST requires Basic Auth.
- List jobs: `GET /v1/boards/{board_token}/jobs`; add `?content=true` to include the full description plus `departments` and `offices`.
- One job: `GET /v1/boards/{board_token}/jobs/{job_id}` (`questions=true`, `pay_transparency=true` optional).
- Fields (list): `id` (post id), `internal_job_id`, `title`, `updated_at`, `location.name`, `absolute_url`, `requisition_id`, `language`, `metadata`, `meta.total`. Note: there is no separate "posted date" field in the docs, only `updated_at`.
- Pagination: not documented for the jobs endpoints (UNVERIFIED how large boards behave).
- Rate limit: docs only say "Requests may be rate limited for security and traffic reasons." No numbers.
- Terms forbidding automated reading: none on the docs page (UNVERIFIED for separate Greenhouse ToS).
- Live test (WebFetch, 2026-12-13): `https://boards-api.greenhouse.io/v1/boards/greenhouse/jobs?content=true` returned JSON, top key `jobs`, first job id 8465801, `updated_at` 2026-12-11T10:04:37-05:00, `absolute_url` `https://job-boards.greenhouse.io/greenhouse/jobs/8465801?gh_jid=8465801`, `content` HTML-encoded. Response was ~216 KB (large with content=true).
- Detection: hosted board `boards.greenhouse.io/<token>` and newer `job-boards.greenhouse.io/<token>` (seen in live `absolute_url`); embed script `https://boards.greenhouse.io/embed/job_board/js?for=<token>` (script output sets `Grnhse.Settings` with `targetDomain: https://job-boards.greenhouse.io`); embed is an iframe per https://support.greenhouse.io/hc/en-us/articles/46365908766875 ; `?gh_jid=<id>` query param on a company's own career URLs is a hint (observed in `absolute_url`; its meaning is not documented on the pages read - UNVERIFIED).

## 3. Lever (Postings API) - officially documented (GitHub repo of the vendor)

- Docs: https://github.com/lever/postings-api
- Endpoints: `GET https://api.lever.co/v0/postings/{SITE}` ; `GET https://api.lever.co/v0/postings/{SITE}/{POSTING-ID}` ; EU: `https://api.eu.lever.co/v0/postings/{SITE}` (hosted pages `jobs.eu.lever.co`).
- Auth: not documented for GET; API key documented only for the application POST. HTTPS only.
- Params: `mode=json|html|iframe`, `skip`, `limit`, filters `location`, `commitment`, `team`, `department`, `level` (OR'ed, case-sensitive), `group`.
- Fields: `id`, `text` (title), `categories` (`location`, `commitment`, `team`, `department`, `allLocations`), `hostedUrl`, `applyUrl`, `descriptionPlain`, `description`, `lists`, `additional`, `country`, `workplaceType`, `salaryRange`. `createdAt` is NOT in the documentation text I extracted, but the live response contains it (ms epoch) - treat as undocumented-but-observed.
- Full description: included in the list response (no second call needed).
- Pagination: offset (`skip`/`limit`); no total count or cursor.
- Rate limit: only the application POST is stated (2 per second, HTTP 429). No GET limit stated.
- Terms: docs state published postings are public and "may be scraped by third parties". No prohibition found there.
- Live test: `https://api.lever.co/v0/postings/leverdemo?mode=json&limit=2` returned a JSON array; first item id `ad208490-4052-4f91-a57e-433f2d1e484b`, `createdAt` 1788199939703, hostedUrl and applyUrl present.
- Detection: `jobs.lever.co/<slug>`, `jobs.eu.lever.co/<slug>`. Official help: https://help.lever.co/hc/en-us/articles/20087307202333 describes a Lever-hosted jobs page and an embeddable snippet; exact embed script name UNVERIFIED.

## 4. Ashby (Public Job Posting API) - officially documented

- Docs: https://developers.ashbyhq.com/docs/public-job-posting-api
- Endpoint: `GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}?includeCompensation=true|false`; the name is the last path segment of `jobs.ashbyhq.com/<name>`.
- Auth: not specified on the page (API is described as public; live test needed no auth).
- Fields (doc): `title`, `location`, `publishedAt`, `jobUrl`, `applyUrl`, `descriptionHtml`. Live also showed `id` (UUID), `descriptionPlain`, `department`, `team`, `employmentType`, `isRemote`, `workplaceType`, `secondaryLocations`, `compensation`. `id` is not in the doc text I extracted - observed only.
- Full description: in the list response.
- Pagination: not specified (live response for board "ashby" was about 2.9 MB, so no paging; budget for large payloads). Rate limit: not specified. Terms: not specified.
- Live test: `https://api.ashbyhq.com/posting-api/job-board/ashby?includeCompensation=true` returned JSON with top key `jobs`; first job id `7458d4e9-da2e-47bd-98cb-adfda43d42b2`, `publishedAt` 2024-03-04T14:29:08.532+00:00.
- Detection: `jobs.ashbyhq.com/<slug>`; embed script `https://jobs.ashbyhq.com/<slug>/embed?version=2` with `<div id="ashby_embed">` and `window.__ashbyBaseJobBoardUrl` (https://www.ashbyhq.com/job-board-embed-examples/full-job-board); single-job embed uses `data-jid`.

## 5. SmartRecruiters (Posting API) - officially documented

- List: `GET https://api.smartrecruiters.com/v1/companies/{companyIdentifier}/postings` (https://developers.smartrecruiters.com/reference/v1listpostings.md)
- One: `GET https://api.smartrecruiters.com/v1/companies/{companyIdentifier}/postings/{postingId}` (https://developers.smartrecruiters.com/reference/v1getposting.md)
- Auth: optional for public postings (spec lists no-auth, API key header `x-smarttoken`, or OAuth `internal_postings_read` only for internal postings).
- Pagination: `limit` max 100, `offset`; response has `totalFound`, `limit`, `offset`, `content[]`.
- List fields: `id`, `uuid`, `name`, `refNumber`, `releasedDate`, `location` (country, region, city, remote, hybrid), `department`, `typeOfEmployment`, `experienceLevel`, `ref` (API URL), `language`, `company`.
- Full description: requires the single-posting GET: `jobAd.sections` (`companyDescription`, `jobDescription`, `qualifications`, `additionalInformation`), plus `postingUrl` and `applyUrl`. The list response does not contain the description (confirmed in live test).
- Rate limit (https://developers.smartrecruiters.com/docs/rate-limiting.md): per API credential, most endpoints 10 requests/second and 8 concurrent. Whether unauthenticated calls share this is UNVERIFIED.
- Terms: none found on pages read.
- Live test: `https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings?limit=2` returned JSON (`offset`, `limit`, `totalFound`, `content`).
- Detection: `jobs.smartrecruiters.com/<CompanyIdentifier>`, `careers.smartrecruiters.com/<CompanyIdentifier>` (patterns from knowledge; NOT verified on an official page - UNVERIFIED).

## 6. Recruitee (careers site API) - documented, but token change coming

- Docs: https://docs.recruitee.com/reference/offers ; auth page https://docs.recruitee.com/reference/authentication-1
- Endpoint: `GET https://{company}.recruitee.com/api/offers/`; filters `department`, `tag`. Detail: `/offers/:id`.
- Auth: the offers reference spec declares no security. HOWEVER the authentication page says calls must send header `X-Careers-Sites-Token: <token>`, "Deadline for introducing the token to calls is 10 February 2027", and calls without it return 401. Token is generated by a company admin in their own Recruitee account, so a third-party reader cannot get one for other companies. After 2027-02-10 this feed is likely unusable for companies you do not own. The XML feed and widget are said to be not covered by the token (https://docs.recruitee.com/docs/feed, feed URL not given - UNVERIFIED).
- Fields: `id`, `guid`, `slug`, `title`, `created_at`, `published_at`, `updated_at`, `careers_url`, `careers_apply_url`, `description`, `requirements`, `locations[]`, `department`, `tags`, `remote`, `on_site`, `hybrid`.
- Pagination: not documented. Rate limit: not on the pages I read (a search summary mentioned 1000 req/min per token; NOT confirmed on an official page - UNVERIFIED).
- Live test: `https://recruitee.recruitee.com/api/offers/` returned HTTP 404 (guessed subdomain; not a valid test). Recruitee NOT tested successfully.
- Detection: `<company>.recruitee.com`.

## 7. Workable

- Official authenticated API: `GET https://{subdomain}.workable.com/spi/v3/jobs` with `Authorization: Bearer <key>`, scope `r_jobs`, limit default 50 max 100, `paging.next` (https://workable.readme.io/reference/jobs). Needs the employer's own token - not usable for other companies.
- Public endpoints (official help-center article, framed as "you can try"): `https://www.workable.com/api/accounts/{subdomain}?details=true`, `/locations`, `/departments` (https://help.workable.com/hc/en-us/articles/115012771647). No auth shown. No rate limits, pagination or terms on that page.
- Observed redirect: `www.workable.com/api/accounts/<slug>` 302-redirects to `https://apply.workable.com/api/v1/widget/accounts/<slug>?details=true` (the redirect target is not documented by Workable on the pages read).
- Live test: `https://apply.workable.com/api/v1/widget/accounts/hugging-face?details=true` returned JSON with keys `name`, `description`, `jobs` (jobs array was empty at the time). Slug `workable` returned 404. So JSON confirmed, field names for jobs NOT confirmed from a live example.
- Detection: `apply.workable.com/<slug>`, `<slug>.workable.com` (UNVERIFIED on official pages).

## 8. Teamtailor

- Official: https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide
- Feed: take the careers site jobs page URL and add `.rss`, e.g. `https://career.teamtailor.com/jobs.rss`. Public, no auth described. Default 100 jobs; `offset` and `per_page` (e.g. `per_page=200`) supported.
- RSS fields: title, description (full HTML), pubDate, link, remoteStatus, guid, `tt:locations`, `tt:department`, `tt:role`, `tt:division`.
- Rate limits / terms: not stated.
- Live test: `https://career.teamtailor.com/jobs.rss` returned RSS 2.0 XML (not JSON) with first item pubDate 07 Dec 2026.
- Authenticated JSON:API exists at docs.teamtailor.com (needs token) - not used. `/jobs.json` is mentioned by third parties only: undocumented, do not use.
- Detection: `<company>.teamtailor.com`, or custom domain with `/jobs` plus `.rss` working.

## 9. Zoho Recruit

- Official API (https://www.zoho.com/recruit/developer-guide/apiv2/get-records.html): requires OAuth token (`Authorization: Zoho-oauthtoken`), scope `ZohoRECRUIT.modules.*`. Only reads your own org's data. Not usable.
- Embed widget (https://help.zoho.com/portal/en/kb/recruit/talent-sourcing/career-site/google-tag-manager/articles/embed-jobs-on-your-website): JS snippet `rec_embed_js.load(...)`; the data URL and script file are not documented.
- Public careers pages exist (e.g. `*.zohorecruit.com/jobs/Careers`, from a third-party source - UNVERIFIED). Reading HTML pages is not an official feed: HTML scraping fallback only; terms UNVERIFIED.

## 10. Darwinbox

No official documentation of a public job-listing API found (searches returned only third-party aggregators). UNVERIFIED everything: endpoint, auth, fields. Do not use; HTML-page fallback only if ever needed, with ToS check.

## 11. Keka

No official public job feed found. A third-party mirror of the "Keka Hire API" (https://apis.apievangelist.com/store/keka-hire-api/) lists `https://{tenant}.keka.com/api/v1/hire/jobs` with OAuth 2.0 client credentials - i.e. employer-only, not public. developers.keka.com content not confirmed. Not usable.

## 12. Freshteam

- Official docs: https://developers.freshteam.com/api/ - base `https://<account>.freshteam.com`, `Authorization: Bearer <API key>` from the account's own API Settings, `GET /api/job_postings` listed (details not visible to me). Pagination 50 per page with `page`; headers `total-objects`, `total-pages`, `link`. Rate limits per minute per account: Trial 10, Growth/Pro max(50, employees), Enterprise max(100, 2 x employees) (headers `x-ratelimit-*`).
- Employer-only token: not usable for reading other companies' boards. Job posting fields UNVERIFIED. SDK page https://developers.freshworks.com/api-sdk/freshteam/job-postings.html confirms only list/get methods.
- Detection: `<company>.freshteam.com/jobs` (UNVERIFIED on official pages).

## 13. Detection cheat sheet

| ATS | URL / embed signature | Source |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`, script `boards.greenhouse.io/embed/job_board/js?for=<token>`, `?gh_jid=` | official support + live |
| Lever | `jobs.lever.co/<slug>`, `jobs.eu.lever.co/<slug>` | official repo + live |
| Ashby | `jobs.ashbyhq.com/<slug>`, `/embed?version=2`, `#ashby_embed` | official Ashby |
| SmartRecruiters | `jobs.smartrecruiters.com/<id>` | unverified |
| Workable | `apply.workable.com/<slug>` | unverified |
| Recruitee | `<co>.recruitee.com` | official docs (endpoint host) |
| Teamtailor | `<co>.teamtailor.com`, `/jobs.rss` | official help |
| Zoho | `*.zohorecruit.com`, `rec_embed_js` | partly official |
| Darwinbox / Keka / Freshteam | `*.darwinbox.in` / `*.keka.com/careers` / `*.freshteam.com/jobs` | unverified |

Practical method: fetch the careers page HTML once, regex for those hostnames/script names, then call the matching documented API. For Greenhouse/Lever/Ashby, try the three APIs with the slug and see which returns 200.

## 14. Documented vs undocumented

Officially documented, safe to build on: Greenhouse Job Board GETs; Lever Postings GETs; Ashby posting-api; SmartRecruiters Posting API; Teamtailor RSS; Recruitee `/api/offers` (token coming Feb 2027).
Documented only softly: Workable public account endpoints.
Undocumented, do not use: Workable `apply.workable.com/api/v1/widget/...` as a contract (redirect target only), Teamtailor `/jobs.json`, any HTML scraping of Zoho/Darwinbox/Keka/Freshteam pages, Lever `createdAt` / Ashby `id` as guaranteed fields.

## 15. Terms about automated reading

No official API page read forbids automated reading. Only Lever explicitly states postings are public and "may be scraped by third parties". Separate vendor Terms of Service pages were NOT read - UNVERIFIED. Recommended: poll politely (a few times per day, one request per board, honour 429/Retry-After, cache with ETag where offered), identify the app via User-Agent.

## Sources

- https://docs.greenhouse.io/job-board.html
- https://support.greenhouse.io/hc/en-us/articles/46365908766875
- https://github.com/lever/postings-api
- https://help.lever.co/hc/en-us/articles/20087307202333
- https://developers.ashbyhq.com/docs/public-job-posting-api
- https://www.ashbyhq.com/job-board-embed-examples/full-job-board
- https://developers.smartrecruiters.com/reference/v1listpostings.md
- https://developers.smartrecruiters.com/reference/v1getposting.md
- https://developers.smartrecruiters.com/docs/rate-limiting.md
- https://workable.readme.io/reference/jobs
- https://help.workable.com/hc/en-us/articles/115012771647
- https://docs.recruitee.com/reference/offers
- https://docs.recruitee.com/reference/authentication-1
- https://docs.recruitee.com/docs/feed
- https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide
- https://www.zoho.com/recruit/developer-guide/apiv2/get-records.html
- https://help.zoho.com/portal/en/kb/recruit/talent-sourcing/career-site/google-tag-manager/articles/embed-jobs-on-your-website
- https://developers.freshteam.com/api/
- https://developers.freshworks.com/api-sdk/freshteam/job-postings.html
- Live tests: boards-api.greenhouse.io/v1/boards/greenhouse/jobs?content=true ; api.lever.co/v0/postings/leverdemo?mode=json&limit=2 ; api.ashbyhq.com/posting-api/job-board/ashby ; api.smartrecruiters.com/v1/companies/smartrecruiters/postings?limit=2 ; career.teamtailor.com/jobs.rss ; apply.workable.com/api/v1/widget/accounts/hugging-face?details=true
- Third-party (context only, not evidence): https://apis.apievangelist.com/store/keka-hire-api/

Checked on 2026-12-13
