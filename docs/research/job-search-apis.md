# Free official job-search APIs with India coverage

Checked on 2026-12-13. Scope: self-hosted, single-user, Rs-0 budget tool that stores results and shows them to one user.

Method note: WebFetch returns summaries by a small model, so quotes marked "(via fetch summary)" are not guaranteed character-exact. Several official pages returned 403/404 or did not list what was needed; those gaps are in "Unverified".

## Summary table

| API | India coverage | Free quota | Key | Attribution | Fits personal self-hosted tool that stores results? |
|---|---|---|---|---|---|
| Adzuna | Unverified (official docs fetched never list country codes) | Free key, "intended for evaluating the API"; numbers shown in account | app_id + app_key | Required: "Adzuna" label on each ad, source acknowledgement | Yes for "personal job search" (explicit permitted use). Storage not addressed. |
| Jooble | Has an India domain (in.jooble.org); each country needs its own key | 100 req/day per key per country | Key via country-site form | Not stated on docs | Unclear. API terms not found; site ToS bans bots but is about the Site. |
| Remotive | Remote jobs, worldwide; no India filter | Max 4 fetches/day, 2/min block | None | Required: link back and name Remotive | Plausible for personal display; 24h delay; no storage rule found. |
| Arbeitnow | No: Europe (and UK since 2026) | Not stated | None | Not stated | Free use implied, commercial needs a fee. Wrong geography. |
| RemoteOK | Remote jobs, worldwide; no India filter | Not stated | None | Required: follow-link back + mention source | Plausible for personal display; no storage rule found. |
| The Muse | Unverified (docs returned 403) | Unverified | Unverified | Unverified | Unverified |
| Himalayas | Remote jobs; `country` filter, one per request; India not confirmed | Keyed: 60/min, 10,000/UTC day; keyless shared | Optional free key | Required: visible credit + link | Yes: "You can show the jobs on your own site, board, or app" |
| JSearch | Unverified on official page | Unverified officially (third party says 100 req/month) | Key via OpenWeb Ninja/RapidAPI | Unverified | Unverified; scrapes Google for Jobs, so third-party-rights risk |
| Careerjet | en_IN appears in a community client only; official page does not list locales | Unverified | Publisher API key | Not stated on docs page | Publisher-oriented (needs end-user IP/UA); terms text not read |
| USAJobs | No (US federal jobs) | n/a | Key | n/a | Irrelevant |
| Findwork | Unverified (docs page behind login) | Third party: free developer tier | Token | Unverified | Unverified |

## Per-API detail

### Adzuna
- URL: https://developer.adzuna.com/overview and https://developer.adzuna.com/docs/terms_of_service
- Key: "Every request needs an app ID and an app key" (obligatory); "Every registered API user receives a free API key immediately, with no payment details required." The free tier is "intended for evaluating the API." (via fetch summary of ToS)
- Permitted use (via fetch summary of ToS): the API may be used for personal job search, publishing Adzuna ad listings, publishing Jobsworth salary estimates, and personal and academic research.
- "Any other use, including commercial analysis, resale of data, and sales prospecting or lead generation, requires our written agreement."
- "Paid plans are available for personal and academic use at higher volumes."
- Attribution: "An API user shall label each displayed advert with the phrase "Adzuna" at least 116 X 23 pixels in size" and "shall acknowledge Adzuna as the source of all salary and vacancies data wherever it is published."
- Storage: no sentence on caching. Closest: on termination "an API user shall immediately remove all insertion codes and data acquired from Adzuna from all pages". Also "An API user agrees to direct all queries via Adzuna" and aggregated outputs (vacancy counts) are restricted outside the trial for organisations.
- Limits: "The plans available to you, and their limits, are shown in your account." "We may vary limits from time to time."
- India: country code is a URL path segment (e.g. /v1/api/jobs/gb/search/1). The official docs I could fetch show only `gb`. A third-party scraper listing (https://apify.com/umararshad2/adzuna-jobs-scraper) claims 19 countries including India; not official.
- Verdict on ToS fit: best-fit of the keyed APIs, because "personal job search" is an explicitly permitted use. Keep stored results small (per-search cache, display with Adzuna label), and do not build aggregated statistics from it.

### Jooble
- URLs: https://jooble.org/api/about, https://jooblehelpcenter.freshdesk.com/en/support/solutions/articles/60001448238-rest-api-documentation, https://in.jooble.org/info/terms
- "Each Jooble domain (country) requires its own unique REST API key." Free plan: "100 requests per day per key for a specific country", resets midnight UTC, HTTP 429 beyond. (via fetch summary)
- Key via registration form: "This is required to obtain a key."
- India: an in.jooble.org domain exists, so an India key is plausibly obtainable; I did not confirm the India API registration page.
- Terms: the India site terms do not mention an API. Section 4(m): "You may not use any web spiders, bots, indexers, robots, crawlers, harvesters, or any other automatic process to access" the Site. Section 4(i): "Our Site content may not be copied for republication, either online or on paper" without written permission. Section 3(a) allows personal download/viewing. No explicit API storage or attribution rule found.
- Verdict: usable in practice (official key-based endpoint) but the legal basis for storing results is not written anywhere I could read. Medium risk; ask Jooble if relying on it.

### Remotive
- URL: https://github.com/remotive-com/remote-jobs-api (official repo)
- "Jobs displayed are delayed by 24 hours." Fetch at most about "4 times a day"; "excessive requests (more than 2x per minute) will be blocked." (via fetch summary)
- Attribution: "link back to the URL found on Remotive" and "mention Remotive as a source"; failure may end API access.
- Restrictions: do not pass jobs to third parties (Jooble, Neuvoo, Google Jobs, LinkedIn Jobs named); do not display jobs to collect signups/emails.
- No key on the public endpoint. Remote-only, no India filter; roles are global-remote, often with candidate-location restrictions.
- Verdict: personal display with link-back is within the stated rules. Low India value.

### Arbeitnow
- URL: https://www.arbeitnow.com/blog/job-board-api
- "There is no API key, signup or authentication"; "jobs are updated every hour"; up to 300 jobs per page; "For commercial use of the API, please get in touch and propose a monthly fee in EUR." Covers Europe, plus UK launched 2026.
- Reject for India (no India coverage).

### RemoteOK
- URL: https://remoteok.com/api (the legal field in the JSON response)
- "Please link back (with follow, and without nofollow!) to the URL on Remote OK and mention Remote OK as a source." Failure may suspend access. "Please don't use the Remote OK logo without written permission as it's a registered trademark." (via fetch summary; I read only the first 100,000 of about 805,000 characters)
- No key. Remote-only, global, no India filter. No rate limit or storage rule seen.

### The Muse
- URL tried: https://www.themuse.com/developers/api/v2 returned 403 on both attempts. Nothing confirmed from an official page. Third-party listings say an optional api_key raises rate limits and that jobs are searchable by category, level, company and location. Treat as unverified. The Muse is US-centric (not confirmed).

### Himalayas
- URL: https://himalayas.app/docs/remote-jobs-api
- "No API key is required" but a free key is recommended; keyed: "60 requests per minute and 10,000 per UTC day for the account"; cached responses do not count.
- Attribution: "visible Himalayas source credit" with a visible link to himalayas.app.
- Rules: "Every Apply action must use the API's applicationLink"; do not pass jobs to "other job boards, aggregators, Google Jobs or LinkedIn Jobs".
- "You can show the jobs on your own site, board, or app without asking first." (via fetch summary)
- Geography: `country` takes one country per request; `locationRestrictions` lists countries where applicants must be based, empty = worldwide. India is not confirmed as a filter value, but India-eligible worldwide-remote jobs can be found by client-side filtering.
- Verdict: clearest written permission and generous quota. Remote jobs only.

### JSearch (OpenWeb Ninja, formerly RapidAPI)
- URLs: https://www.openwebninja.com/api/jsearch, https://www.openwebninja.com/documentation. Official pages describe it as "a fast, reliable, and comprehensive job search API providing real-time job postings and salary data" from LinkedIn, Indeed, Glassdoor, ZipRecruiter and other sites via Google for Jobs. They give no quota, ToS, or India detail in what I could fetch. The RapidAPI pricing page also returned no numbers.
- Third party only (https://api.market/blog/openwebninja/jobsearch/job-search-api): free tier 100 requests/month hard cap; Pro $25/month for 10,000. Not official.
- Verdict: it is a reseller of third-party-board data and is not an official source for those boards; quota is tiny. Do not rely on it.

### Careerjet
- URLs: https://www.careerjet.com/partners/api, https://www.careerjet.im/partners/api
- "Each publisher website requires a unique API key." Basic auth, key as username, empty password. `user_ip` and `user_agent` of the end user are mandatory (403 otherwise). `locale_code` must match a supported list, default en_GB, 400 "Unsupported locale code." The list is not shown. Limits: page 1-10, page_size 1-100.
- en_IN: appears only in a community Ruby client README (https://www.rubydoc.info/gems/careerjet-api-client/3.1.2/file/README.md). Not official.
- Terms pages (/partners/terms) returned 404; terms text not read.
- Verdict: designed for publisher websites; self-hosted single user is a poor fit and the terms are unread.

### USAJobs
- https://developer.usajobs.gov/ : US Office of Personnel Management site. Irrelevant for India. Reject.

### Findwork
- https://findwork.dev/developers/ : the page was a sign-in wall, no docs visible. Third-party aggregators say token auth and a free developer tier with a daily quota (https://jentic.com/apis/findwork.dev/findwork). Findwork is a tech/remote board with no confirmed India coverage. Unverified.

## Recommendation

Add (in priority order):
1. **Adzuna** as the main India-capable source. Its ToS explicitly permits "personal job search", the key is free with no payment details, and attribution is clear (label "Adzuna", acknowledge source). First action: register, then call the India endpoint (`/v1/api/jobs/in/search/1`) to confirm India works before building on it. Do not build aggregate stats; do not resell.
2. **Himalayas** as the remote-jobs source. It is the only remote board whose docs explicitly say you may show jobs in your own app, with a generous quota and no key needed. Needs visible credit and applicationLink use.

Conditional: **Jooble** is the only other keyed source that likely covers India (in.jooble.org, 100 req/day), but no written API storage terms were found. Add only after emailing Jooble, or use it live-query-only without storing.

Reject:
- Arbeitnow: Europe/UK only.
- USAJobs: US only.
- JSearch: unofficial resale of other boards' data, tiny and unverified quota.
- Careerjet: publisher-site model (end-user IP/UA), India locale and terms unconfirmed.
- Findwork, The Muse: could not be verified from official pages; revisit manually.
- Remotive and RemoteOK: acceptable for personal use with link-back, but low value for India and Remotive allows only about 4 fetches a day; optional extras, not first picks.

## Unverified (could not confirm from an official page)
- Whether Adzuna's API supports India (`in`), and its free request quota (shown only in the account).
- Whether Adzuna or Himalayas allow storing results beyond display caching (no explicit sentence).
- Jooble API-specific terms (the API's own ToS, attribution, storage); whether India registration works.
- The Muse: all details (403).
- JSearch: official free quota, ToS, India coverage.
- Careerjet: supported locale list incl. en_IN, terms text, attribution.
- Findwork: rate limits, terms, geography.
- Arbeitnow and RemoteOK rate limits and storage terms; Remotive storage rules.
- Himalayas accepted `country` value for India.

## Sources
- https://developer.adzuna.com/overview
- https://developer.adzuna.com/docs/terms_of_service
- https://developer.adzuna.com/docs/search
- https://developer.adzuna.com/docs/regional
- https://jooble.org/api/about
- https://jooblehelpcenter.freshdesk.com/en/support/solutions/articles/60001448238-rest-api-documentation
- https://in.jooble.org/info/terms
- https://github.com/remotive-com/remote-jobs-api
- https://www.arbeitnow.com/blog/job-board-api
- https://remoteok.com/api
- https://himalayas.app/docs/remote-jobs-api
- https://www.themuse.com/developers/api/v2 (403)
- https://www.openwebninja.com/api/jsearch
- https://www.openwebninja.com/documentation
- https://api.market/blog/openwebninja/jobsearch/job-search-api (third party)
- https://www.careerjet.com/partners/api
- https://www.careerjet.im/partners/api
- https://www.rubydoc.info/gems/careerjet-api-client/3.1.2/file/README.md (third party)
- https://developer.usajobs.gov/
- https://findwork.dev/developers/ (login wall)
- https://jentic.com/apis/findwork.dev/findwork (third party)

Checked on 2026-12-13.
