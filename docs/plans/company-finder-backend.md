# Company Finder: backend plan (Phase 1.5)

Date: 2026-12-21. Author: senior-engineer. Status: proposal, rewritten on 2026-12-21 after the QC review (kept below as history), the owner's choice of option (a) and the Lead's decisions. Nothing here is built yet.
Read with: `docs/plans/company-finder-owner-decisions.md` (final), `.hallmark/plan/company-finder.md` (the screen plan), ADR-005, ADR-007, ADR-012 (with its 2026-12-21 additions), ARCHITECTURE section 12.

**One contract.** This file and the screen plan describe one backend and one screen. Section 9 of this file is the contract for routes, fields, status values, codes and limits. The screen plan uses the same names. If the two ever differ, section 9 of this file wins for the API, and the screen plan wins for layout and words.

## 0. What the owner asked for, and what we will build

The owner picks a role family (for example AI/ML Engineer), one or more cities, or "remote", and maybe a company type. JobHunter then:

1. collects company names from allowed sources,
2. checks each company on its own website: the site is real, it is the right company, it has an office in a chosen city,
3. finds its careers page and its hiring system, so the job finder can read its jobs,
4. shows the addresses the company **itself publishes** for applicants or general contact, each with the page it came from,
5. lets the owner add a company to the watchlist with one click.

The owner reads, applies and writes emails himself. JobHunter never sends anything. "Copy address" and a plain `mailto:` link (it opens the owner's own mail app) are the only contact actions. Gmail drafts come in Phase 4.

**No search API (owner decision, option a).** JobHunter calls no web-search API: not Brave, not Google, not Bing. It never drives Chrome and never reads a search result page. The screen shows plain **"Search in your own browser"** links (Google, LinkedIn and a few others). The owner clicks one, his own Chrome opens it, he reads the results himself, and he pastes the companies he likes into the finder. The app never fetches those links.

## 1. Sources

| Source | Verdict | How the finder uses it |
|---|---|---|
| Watchlist (`companies` table) | ours | No network. Off by default per search ("Re-check your watchlist"). When off, a found company that is already watched is only marked "On watchlist". |
| Jobs already found (`jobs` table) | ours | No network. Companies that posted a job of the chosen role family in a chosen city but are not on the watchlist. Always on. |
| Owner list (pasted) | ours | Names or links, one per line, or CSV text. Only `name`, `website` and `city` are read. Every cell with `@` is dropped. |
| Owner file (CSV the owner exported by hand) | ours | The browser reads the file and sends its text. Same parser and same rules as the pasted list. The owner says where it came from (Wikidata, OpenStreetMap, MCA, GitHub, other). |
| Groq name ideas | allowed | Company names (and an untrusted website hint) for each chosen city. Every name stays unchecked until the company's own site passes the checks. Inside the ADR-007 budget. |
| Greenhouse, Lever, Ashby slug checks | allowed | For a candidate whose own site shows no board: at most 3 names per system. Section 4.4. |
| The company's own website | allowed | Home, careers, contact and about pages, a few per site, through the PoliteClient. All verification and every address come from here (and from the company's confirmed board). |
| "Search in your own browser" links | the owner's own browsing | Plain links built by the screen (Google, LinkedIn, Wikipedia, Wikidata query service, overpass-turbo, GitHub). The app never fetches them. |
| Wikidata, OpenStreetMap (Overpass, Nominatim), MCA, data.gov.in, Startup India, GitHub, Wikipedia | never called by the app | robots.txt or terms block apps. The owner may run a saved search by hand and import the list. They are on the finder never-fetch list (section 7). |
| Google, Bing, DuckDuckGo result pages, any search API, Crunchbase, Tracxn, LinkedIn, email-finder services | never called | On the built-in denylist or the finder never-fetch list (section 7). |

## 2. Where the code goes

A new package `backend/jobhunter/finder/`. It never imports `httpx` (the one network door stays `sources/http.py`), never imports `jobhunter.resume` or `db.models.resume`, and nothing in `sources/` or `pipeline/` imports it.

| Module | Job | Reuses |
|---|---|---|
| `finder/config.py` | Loads `config/finder.yaml` into a strict model. Own error class `FinderConfigError` with the public message "config/finder.yaml is missing or invalid." | the `_Strict` pattern of `pipeline/config.py` (imported, not edited) |
| `finder/criteria.py` | `Criteria`: role family keys, cities, remote, company type. The tier lists for meta. | `load_roles`, `load_locations` |
| `finder/owner_input.py` | Reads pasted lines and CSV text: `name`, `website`, `city` only; drops every cell with `@`; counts. | none |
| `finder/gather.py` | Builds the candidate list from section 1, applies the "not relevant" skips, merges duplicates, caps. | `normalise_company`, `role_family`, `registrable_domain` |
| `finder/suggest.py` | The Groq call and its strict reply schema. | `LLMRouter.complete_json`, `LLMRequest(personal=False)` |
| `finder/client.py` | `make_finder_client()`: a `PoliteClient` with the `sources.yaml` http settings plus the finder never-fetch hosts as extra denied domains. | `PoliteClient`, `HttpConfig`, `FINDER_NEVER_FETCH` |
| `finder/site.py` | Reads a few pages of one company site. | `detect_board`, `is_hiring_system_host` (new), `not_read_system`, `html_to_text`, `job_postings` |
| `finder/verify.py` | Plain functions, no network: the four checks, levels, reasons, evidence lines. | `normalise_company`, rapidfuzz, location aliases |
| `finder/contacts.py` | Plain functions, no network: published addresses from one page. | `registrable_domain` |
| `finder/probe.py` | Greenhouse, Lever and Ashby slug checks, with the probe cache. | the adapters' URL shapes and list readers |
| `finder/worker.py` | `FinderWorker`: one thread, a cancel flag per search, shutdown. | none (not `RunWorker`, see 9.4) |
| `finder/run.py` | `start_search`, `execute_search`, `launch_search`, `abandon_stale_searches`. | the `pipeline/run.py` pattern |
| `finder/store.py` | Writes candidates; "Add to watchlist"; contact point upserts; skips. | `make_slug`, `existing_slugs` |
| `db/models/finder.py` | The five tables in 8.1. | `UserOwnedMixin`, `TimestampMixin`, `UTCDateTime` |
| `api/finder.py`, `api/schemas_finder.py` | The routes in 9.2. | `deps.get_current_user_id`, `get_db`, the request safety middleware |

One client per search, closed at the end. The gap per domain lives in the process-wide `DomainGate`, so a finder search and a job run at the same time still never hit one domain more than once every 2 seconds.

## 3. The search flow

```
POST /api/finder/searches {criteria, sources, owner_list?, owner_file?}
  -> start_search: stale running rows become failed (abandoned); one discovery_searches row, status running
     (409 if a finder search is running; a job run does not block it)
  -> FinderWorker.submit(search_id, task): execute_search(search_id, cancel)

execute_search:
  stage "gathering" (no web requests; the Groq call is the only outside call)
     a. owner list and owner file   -> names, links, cities (cities only order the checks)
     b. watchlist (only if sources.watchlist) -> watched companies in the chosen cities
     c. jobs already found          -> company names of the role family in those cities, not watched
     d. Groq names (only if sources.llm)   -> one call per chosen city, in the owner's order
     drop candidates on the "not relevant" list (domain, else normalised name)
     merge by registrable domain, else by normalised name; keep every source
     cap at limits.max_candidates_per_search, in the order a, b, c, d
  stage "checking", one candidate at a time, each in its own try and its own short transaction:
     0. before each candidate: the cancel flag, the time limit, the page limit
     1. pick a website: owner link > a stored job's apply URL > Groq hint (untrusted) > none.
        A host that detect_board knows (Greenhouse, Lever, Ashby, Workday, ...) is never a website:
        its board token is kept as a board lead instead
     2. site.read(website): home page, then careers, contact and about pages (section 5)
     3. verify: the four checks (4.5); rejected when the site is not the company's own
     4. careers page found -> detect_board; a not-read system is named and never fetched
     5. no board yet -> probe.check (4.4)
     6. contacts.extract on every page read and on the job ads of a confirmed board
     7. level, reasons, addresses; save the candidate; heartbeat and progress
  finish: counts, gaps, errors (short codes only); status done, stopped or failed
```

One failing candidate never stops the search, the same rule as job runs.

## 4. Verification rules

Every check uses only pages the PoliteClient fetched from the candidate's own site (robots.txt obeyed on every hop, named user agent, 2 second gap, cache, denylist and never-fetch list on every hop), plus the board APIs in 4.4. A page we could not fetch is never guessed. Nothing from Groq, from the owner's list or from an import counts as evidence.

### 4.1 The website is real and is the company's own site

- `http` or `https`, a public host (the PoliteClient's `check_public_url`, also after DNS), not denied (built-in list, finder never-fetch list, the owner's `extra_denied_domains`).
- Not a hiring-system host: every host `detect_board` knows (`is_hiring_system_host`, a new small function in `sources/detect.py` over its existing host lists). A website on such a host, or a home page that redirects onto one, gives no company domain; its board token becomes a board lead (4.4).
- Not a social, directory or hosting site: the built-in list `NOT_COMPANY_HOSTS` in `finder/verify.py` (facebook.com, instagram.com, x.com, twitter.com, youtube.com, medium.com, justdial.com, indiamart.com, ambitionbox.com, linktr.ee, wixsite.com, blogspot.com), plus `verify.not_company_hosts` from config, which can only add. Reject reason `not_company_site`.
- The home page answers 2xx with HTML.
- A redirect to another registrable domain is allowed only when the new site passes the name check too. Reason `redirect_other_domain` is shown, and the final domain is saved.
- A parked or for-sale page (very little text plus "domain for sale", "buy this domain", "parked"): reject reason `parked`.
- The home page cannot be read: level `not_read` with a reason code from the table in 9.3. A Cloudflare "checking your browser" answer is a 503 to us; the PoliteClient retries 5xx as it does for every site, then gives `http_5xx`. The finder words it "site not answering" (`site_not_answering`). There is no special rule for bot checks, and nothing is done to get past one.

### 4.2 The site names the company (check `right_company`)

Names on the site, after `normalise_company` (legal suffixes dropped):

- a schema.org `Organization` (or `Corporation`, `LocalBusiness`) in JSON-LD on the home, about or contact page: `name`, `legalName`, `alternateName`;
- `og:site_name`, the `<title>`, or a copyright line ("© 2026 Acme Labs Pvt Ltd").

Match: rapidfuzz `token_sort_ratio` at least `verify.name_similarity` (88), or one name is the other plus whole words ("Acme" and "Acme Labs"). Pass: a match on any of them. No match anywhere: reject reason `name_mismatch`. This also catches a Groq website hint that points at another company.

### 4.3 An office in a chosen city (check `city`)

Pass on any of these, strongest first:

1. a schema.org `PostalAddress` on the company's own pages whose `addressLocality`, `addressRegion` or `streetAddress` names a chosen city (whole words, through the `locations.yaml` aliases);
2. an address line on the contact or about page (a line with a 6-digit PIN code, or the words "office", "address", "headquarters") that names a chosen city. A PIN prefix that fits the city (`verify.pin_prefixes`) is shown with it, never enough alone;
3. a job on the company's **confirmed** board whose location names a chosen city.

Never enough: the city in the owner's list or file, the city of a stored job, Groq's city. For "remote": pass when the careers page or a confirmed board shows a remote job open to India. Only other cities found: fail with reason `other_city_only`, and those cities are listed.

**The evidence line** (`detail`, at most 160 characters) keeps only the one line that names the city or the PIN code. Before saving: every word with `@` is removed; every run of 7 or more digits, spaces, dashes, dots or brackets (with or without `+91`) is removed, so phone numbers go and a 6-digit PIN stays; and the line is dropped entirely when it holds a job-title or person word from a fixed list (hr, manager, director, founder, ceo, cto, head, recruiter, contact person, mr, ms, mrs, dr). A dropped line still lets the check pass; the screen then shows only the page link.

### 4.4 Board slug checks (Greenhouse, Lever, Ashby)

- Only for a candidate with no board on its own site. Slugs come from the name only: for "Acme Labs India" try `acmelabs`, `acme-labs`, `acme`. At most `limits.slug_guesses_per_system` (3) per system, at most `limits.probes_per_candidate` (9) in all. A board lead from step 1 of the flow is checked first and counts as one guess.
- Endpoints, all through the PoliteClient:
  - Greenhouse `GET https://boards-api.greenhouse.io/v1/boards/{token}` (returns the board name).
  - Lever `GET https://api.lever.co/v0/postings/{site}?mode=json&limit=1`.
  - Ashby `GET https://api.ashbyhq.com/posting-api/job-board/{name}`.
  - Never `jobs.ashbyhq.com/api` (its robots.txt disallows `/api/`). Not Lever's EU host until its robots.txt is checked.
- **The full job list is read only after a 200**, with the same list readers the job adapters use (Greenhouse short list; Lever paged; Ashby one list). A 404 ends that guess.
- A 404 does not count toward the circuit breaker (`sources/http.py` counts only network errors, 429 and 5xx), so probes never close a host for the job run.
- Every answer (200 or 404) is saved in `board_probes` for `limits.probe_cache_days` (30), so the next search does not ask again.
- **When a board counts as the company's** (else reason `board_not_tied`, and the careers check does not pass from it):
  - Greenhouse: the board name matches the company name (4.2 rule) **and** (a job or apply URL is on the company's own registrable domain **or** a job location is in India). The board-name match is as before.
  - Lever and Ashby: they return no board name, so the slug counts as the name. Confirmation **needs the company-domain clause**: a job's apply URL, or a link in a job description, is on the company's own registrable domain. A job in India alone is not enough. A candidate with no known domain probes Greenhouse only.

### 4.5 The four checks and the level (Lead decision)

There are four pass or fail checks. Each keeps its evidence: the page URL, the evidence line and the date seen.

| Key | Passes when |
|---|---|
| `right_company` | 4.2 |
| `city` | 4.3 |
| `careers` | a careers page on the company's own domain answered 2xx, **or** a careers link on its own page points to a hiring-system host (a not-read system is named, not fetched), **or** a board confirmed in 4.4 |
| `roles` | a job open now on its confirmed board or in a JSON-LD `JobPosting` on its careers page has a title that `role_family` puts in a chosen family, **or** its careers page text holds an include phrase of a chosen family from `roles.yaml` |

Level, from the checks only (no points, no score number):

- `high`: all four pass.
- `medium`: `right_company` and `city` pass, and exactly one of `careers` and `roles` fails.
- `low`: the site was read and `right_company` passes, but fewer checks pass than for medium (for example the city fails).
- `not_read`: the home page could not be read, or there is no website. The reason code is shown.
- Rejected candidates (`name_mismatch`, `parked`, `not_company_site`) get no level; they are not companies to show.

The screen shows "n of 4 checks" and every check with its evidence. The order of results: the owner's city order (the chosen city that passed), then remote, then level (high, medium, low, not read), then name. The server returns them in this order.

## 5. Reading a company site politely

- Pages per site: at most `limits.max_pages_per_site` (6). All searches together: `limits.max_pages_per_search` (300). Probes are not pages.
- Order: the home page; then links on it whose text or path matches `site.careers_words` (at most 2) and `site.contact_words` (contact, about, at most 2); only when no such link was found, the paths in `site.guess_paths` (at most 2, same host, absolute paths such as `/careers` and `/contact`). Each is still checked against robots.txt by the PoliteClient.
- Links are followed only on the company's own registrable domain. A careers link onto a hiring-system host is recorded (`detect_board`); a not-read system (Workday, SmartRecruiters, Keka, Darwinbox) is named and never fetched.
- Job pages are not crawled by the finder. After "Add to watchlist", the job finder reads the jobs.
- The never-fetch hosts are passed to the finder's client as extra denied domains (section 7), so the PoliteClient refuses them on the first URL, on every redirect hop and on a cache hit. `finder/site.py` has no second, separate list.
- A site whose terms forbid bots is not visible in robots.txt. The owner adds it to `http.extra_denied_domains` in `config/sources.yaml` (can only add), which stops the finder and the job finder at once. The Why row says how.
- Logs: one line per candidate (search id, candidate number, level or reject code, error kind, pages). Never page text, never an address, never a query string. The redacting logger masks any email that slips through.

## 6. Contact addresses: the rule

**Only addresses the company itself publishes for applicants or general contact, on its own website or in its own job ad.** Each one is saved with the page it came from and the date seen. Never personal addresses, never guessed patterns, never email-finder services, never an address from an import. JobHunter never sends.

How `finder/contacts.py` enforces it (plain code, no LLM):

1. **Where.** Only pages fetched from the candidate's own registrable domain, and job ads: a JSON-LD `JobPosting` on that domain, or a job description from the company's **confirmed** board.
2. **How it is written.** Only a `mailto:` link or plain visible text that matches one strict address pattern. A `mailto:` value is cut at `?`, percent-decoded, and each comma-separated address is checked alone.
3. **Seen in the raw page.** An address counts only if it appears, compared without case, in the raw response body (the text before any HTML entity decoding), or in a raw `mailto:` href after the same cut and percent-decoding as in rule 2. One function, `seen_in_page(address, raw_body)`, decides this, and the store calls it again before every insert.
4. **Hidden stays hidden.** An address that shows up only after HTML entity decoding (`&#99;areers@...`), Cloudflare email protection (`/cdn-cgi/l/email-protection`, `data-cfemail`) and "name [at] domain [dot] com" text are never decoded and never stored. The candidate gets reason `hidden_email_on_page` with the page link, and the owner opens it himself.
5. **Same domain.** The address's registrable domain must equal the company site's registrable domain. `careers@gmail.com` is not saved.
6. **Allow-list (Lead decision).** The part before `@`, lower-cased, must be exactly one of: `careers`, `jobs`, `job`, `hr`, `talent`, `recruit`, `recruitment`, `recruiting`, `hiring`, `people`, `internships` (kind `hiring`), `info`, `contact`, `hello` (kind `general`). Nothing else is stored: not `careers.india@`, not `priya.shah@`, not `hr.priya@`. The list is in code. Config can only remove words (`contacts.disabled_local_parts`), never add. Adding a word is a code change with the Lead's yes. Display order: careers, jobs, job, hiring, recruit, recruitment, recruiting, talent, hr, people, internships, info, contact, hello.
7. **Seen, never made.** `FoundAddress` is created only inside `contacts.extract()`. No code builds an address from a name and a domain.
8. **Limits.** At most `contacts.max_per_company` (5) addresses per company. No phone numbers. Addresses are never sent to an LLM and never logged.
9. **Use.** The screen shows the address, its kind, the page link and the date, with "Copy address" and "Open in mail app" (`mailto:` with the address only, no subject or body; the owner writes and sends). A Gmail draft comes in Phase 4.

Storage: a candidate keeps its addresses in its `addresses` JSON (this search only). The durable store is `contact_points`, one row per company and address: it is upserted by `(user_id, company_id, address)` on "Add to watchlist", and again whenever a later search finds the same address for a watched company. The upsert sets `last_seen_at`, `source_url` and `page_kind`, and keeps `first_seen_at`.

## 7. Denylist and the never-fetch list: one place

Both lists live in `sources/denylist.py`, and nowhere else.

- `DENIED_DOMAINS` (built-in, every client, hard rule 3) gains `nexthireconsulting.com`, `crunchbase.com`, `tracxn.com` and a named part `EMAIL_FINDER_DOMAINS`: `hunter.io`, `snov.io`, `apollo.io`, `rocketreach.co`, `lusha.com`, `zoominfo.com`, `clearbit.com`, `voilanorbert.com`, `skrapp.io`, `findthatlead.com`, `contactout.com`, `signalhire.com`, `kaspr.io`. `DENIED_DOMAINS` is the union, so `is_denied` and its tests see them with no other change. The job finder is not affected (none are job feeds).
- `FINDER_NEVER_FETCH` (finder only): `google.com`, `google.co.in`, `bing.com`, `duckduckgo.com`, `wikidata.org`, `wikipedia.org`, `openstreetmap.org`, `overpass-api.de`, `github.com`, `mca.gov.in`, `data.gov.in`, `startupindia.gov.in`. Subdomains are included by `is_denied` (`query.wikidata.org`, `nominatim.openstreetmap.org`, `html.duckduckgo.com`).
- `finder/client.py` builds the finder's `HttpConfig` from `sources.yaml` with `extra_denied_domains` = the owner's list plus `FINDER_NEVER_FETCH`, validated by `HttpConfig.model_validate`. The PoliteClient then checks them on every hop and on every cache hit, the same way as the built-in list (ADR-012, 2026-12-21: every hop is checked first). A refused URL gives `denied_domain`, worded "on the never-read list".
- The cost: the finder cannot read a company site on those domains (for example Google's own site). The job finder still can, because the job run's client does not get `FINDER_NEVER_FETCH`.
- The two lists are used only for refusing: only `sources/denylist.py` and `finder/client.py` read `FINDER_NEVER_FETCH`, and only `sources/denylist.py` reads `EMAIL_FINDER_DOMAINS`. A test checks it (9.6).

## 8. Data

### 8.1 Tables (migration `0005_company_finder`, `down_revision = "0004"`)

The swipe view plan takes `0004_tracker_entries` (`.hallmark/plan/today-swipe-backend.md`). The finder takes `0005` and depends on it.

Every table has `id`, `user_id`, `created_at`, `updated_at` (`UserOwnedMixin`, `TimestampMixin`) and only portable types (ADR-003): `String`, `Integer`, `Boolean`, `JSON`, `UTCDateTime`. Partial unique indexes use `sqlite_where` and `postgresql_where`, as `pipeline_runs` does.

| Table | Columns and keys |
|---|---|
| `discovery_searches` | `criteria` (JSON: `role_families` [str], `cities` [str], `remote` bool, `company_type` str or null), `sources` (JSON: `llm`, `watchlist`, `owner_list`, `owner_file` bools, `owner_file_origin` str or null), `trigger` (`manual`/`cli`), `status` (`running`/`done`/`stopped`/`failed`), `started_at`, `heartbeat_at`, `finished_at` (nullable), `duration_ms` (nullable), `progress` (JSON: `stage`, `done`, `total`, `current_host`), `counts` (JSON, 9.1), `gaps` (JSON list of `{kind, count, limit}`), `errors` (JSON list of `{stage, kind}`), `llm_calls` (int). Partial unique index: one `running` row per user. The pasted text and the file text are never stored. |
| `company_candidates` | `search_id` (FK, index), `name` (200), `norm_name` (200, index), `website` (1000, nullable), `domain` (registrable, 200, nullable, index), `status` (`pending`/`checking`/`checked`/`rejected`), `level` (`high`/`medium`/`low`/`not_read`, nullable), `checks` (JSON, 9.1), `not_read_reason` (code, nullable), `reject_reason` (code, nullable), `reasons` (JSON list of `{code, url}`), `city` (nullable), `remote` (bool), `cities_found` (JSON list), `careers_url` (1000, nullable), `contact_page_url` (1000, nullable), `ats`, `ats_token`, `ats_region`, `detected_system` (nullable, same lengths as `companies`), `open_jobs`, `matching_jobs` (int, nullable), `sources` (JSON list of `{source, origin}`), `type_hint` (nullable), `addresses` (JSON list, 9.1), `hidden_address_url` (1000, nullable), `pages_read` (JSON list of `{url, outcome}`), `dismissed` (bool), `company_id` (FK to `companies`, nullable), `checked_at` (nullable). **Two partial unique indexes:** `(user_id, search_id, domain)` where `domain IS NOT NULL`; `(user_id, search_id, norm_name)` where `domain IS NULL`. |
| `finder_skips` | The "not relevant" list. `domain` (200, nullable), `norm_name` (200), `candidate_id` (FK, nullable). Two partial unique indexes: `(user_id, domain)` where `domain IS NOT NULL`; `(user_id, norm_name)` where `domain IS NULL`. |
| `contact_points` | `company_id` (FK, index), `address` (320), `kind` (`hiring`/`general`), `found_as` (`mailto`/`text`), `page_kind` (`home`/`careers`/`contact`/`about`/`job_ad`), `source_url` (1000), `first_seen_at`, `last_seen_at`. Unique `(user_id, company_id, address)`; written by upsert only. |
| `board_probes` | `system` (`greenhouse`/`lever`/`ashby`), `token` (200), `found` (bool), `board_name` (200, nullable), `checked_at`. Unique `(user_id, system, token)`. |

Changes to existing tables in the same migration: `companies.website` (1000, nullable). The new `origin` value `finder` needs only `schemas_jobs.CompanyOut.origin` to become `Literal["seed", "owner", "finder"]` (the column is a plain `String`). No other change to Phase 1 tables.

### 8.2 `config/finder.yaml`

All finder limits live here. The loader refuses unknown keys, so a removed switch (a search API, GitHub, Wikipedia) cannot be turned back on by config.

```yaml
# Company Finder (Phase 1.5). See docs/plans/company-finder-backend.md and ADR-014.
sources:                       # which candidate sources may be used at all
  llm_suggest: true            # Groq name ideas, inside the ADR-007 budget
  board_probe: true            # Greenhouse, Lever, Ashby slug checks
  owner_list: true
  owner_file: true
  watchlist: true              # the per-search "Re-check your watchlist" box
  stored_jobs: true            # no network
limits:
  max_candidates_per_search: 40   # at most 100
  max_owner_lines: 100            # per list and per file; at most 500
  max_pages_per_site: 6           # at most 8
  max_pages_per_search: 300       # at most 500
  slug_guesses_per_system: 3      # at most 3
  probes_per_candidate: 9         # at most 9
  probe_cache_days: 30
  max_minutes: 40                 # time limit for one search; at most 60
  stale_minutes: 15               # a running row with no heartbeat this long is abandoned
  recent_searches: 10             # how many past searches the list route returns; at most 50
llm:
  max_calls_per_search: 3         # one call per chosen city, in the owner's order
  max_names_per_call: 25
  daily_calls: 20                 # all finder calls in a day; the llm.yaml provider limits apply too
  ask_website_hint: true          # the hint is untrusted and must pass every check on the site
verify:
  name_similarity: 88
  not_company_hosts: []           # added to the built-in list, never replaces it
  pin_prefixes:
    Ahmedabad: ["380", "382"]
    Gandhinagar: ["382"]
    GIFT City: ["382"]
    Pune: ["411", "412"]
    Bangalore: ["560", "562"]
    Hyderabad: ["500"]
site:
  careers_words: [careers, career, jobs, "join us", "work with us", openings, "we're hiring", hiring]
  contact_words: [contact, about, "reach us", office, locations]
  guess_paths: [/careers, /contact]   # at most 2, same-host absolute paths
contacts:
  max_per_company: 5
  disabled_local_parts: []        # may only remove words from the built-in allow-list
```

The loader also refuses: any limit above its maximum; `guess_paths` with more than 2 items or any item that is not a same-host absolute path (it must start with one `/`, and hold no scheme, no host, no `//`, no `..`, no `?` and no `#`); `daily_calls` above the smallest provider `daily_call_limit`; a `pin_prefixes` city that is not in `locations.yaml`; and a `disabled_local_parts` word that is not in the allow-list (a typo would silently do nothing).

**Worst-case time.** The gap is 2 seconds per domain. One candidate can need: robots.txt plus 6 pages on its own site (7 requests on one domain, so at least 12 seconds of waiting), and up to 9 probes plus up to 2 list reads on three board hosts (3 requests per host in a row, so about 12 seconds of waiting). With answers of about 1 second, that is about 35 seconds. A full search of 40 candidates is then about 25 minutes. A dead site costs more: robots.txt with 2 retries and a 20 second time-out is about 66 seconds. A daily job run reading the same board hosts at the same time can double the probe waits. So a search with many slow sites can reach the limit. At `limits.max_minutes` (40) the loop stops before the next candidate, the status is `done`, and the gap line reads "Time limit reached (40 minutes). n names were not checked."

## 9. API, worker, LLM, tests

### 9.1 Shapes (`api/schemas_finder.py`)

```
CriteriaIn   = { role_families: [str] (1..5, keys of roles.yaml), cities: [str] (0..12, canonical names
                 from locations.yaml), remote: bool = false, company_type: str | null (a Category key) }
               cities must not be empty unless remote is true
SourcesIn    = { llm: bool = true, watchlist: bool = false }
OwnerFileIn  = { name: str (1..120), origin: "wikidata" | "openstreetmap" | "mca" | "github" | "other",
                 text: str (at most 200 000 characters) }
SearchStartIn= { criteria: CriteriaIn, sources: SourcesIn, owner_list: str | null (at most 50 000
                 characters), owner_file: OwnerFileIn | null }
               at least one of: sources.llm, sources.watchlist, a non-empty owner_list, an owner_file

Progress     = { stage: "gathering" | "checking" | "done", done: int, total: int,
                 current_host: str | null }          # host and path only, never a query string
Counts       = { names, from_llm, from_owner_list, from_owner_file, from_watchlist, from_stored_jobs,
                 checked, not_read, rejected, careers_pages, boards, addresses,
                 companies, in_city, with_address, pages, probes }   # all int
Gap          = { kind: GapKind, count: int, limit: int | null }
SearchOut    = { id, status: "running" | "done" | "stopped" | "failed", criteria, sources:
                 { llm, watchlist, owner_list, owner_file: bool, owner_file_origin: str | null },
                 started_at, finished_at: str | null, duration_ms: int | null, progress, counts,
                 gaps: [Gap], errors: [{ stage, kind }], llm_calls: int }

Check        = { key: "right_company" | "city" | "careers" | "roles", passed: bool,
                 url: str | null, detail: str | null, seen_at: str | null }
Address      = { address, kind: "hiring" | "general", found_as: "mailto" | "text",
                 page_kind: "home" | "careers" | "contact" | "about" | "job_ad", source_url, seen_at }
CandidateOut = { id, search_id, name, website: str | null, domain: str | null,
                 status: "pending" | "checking" | "checked" | "rejected",
                 level: "high" | "medium" | "low" | "not_read" | null, checks_passed: int (0..4),
                 checks: [Check] (always four, in the order above, once checked),
                 not_read_reason: NotReadCode | null, reject_reason: RejectCode | null,
                 reasons: [{ code: ReasonCode, url: str | null }],
                 city: str | null, remote: bool, cities_found: [str],
                 careers_url: str | null, contact_page_url: str | null,
                 ats: str | null, ats_token: str | null, detected_system: str | null,
                 open_jobs: int | null, matching_jobs: int | null,
                 sources: [{ source: "llm" | "owner_list" | "owner_file" | "watchlist" | "stored_job",
                             origin: str | null }],
                 attribution: str | null,           # "© OpenStreetMap contributors, ODbL" or null
                 type_hint: str | null,             # a Category key; always shown as "suggested"
                 addresses: [Address] (0..5, in the allow-list display order),
                 hidden_address_url: str | null, pages_read: [{ url, outcome }],
                 dismissed: bool, company_id: int | null, checked_at: str | null }

FinderMetaOut= { families: [{ key, label }],
                 tiers: [{ key: "tier1" | "tier2" | "rest", cities: [str] }],
                 company_types: [str], max_candidates: int, max_owner_lines: int,
                 llm_ready: bool, llm_reason: "off" | "no_key" | "daily_limit" | null,
                 allowed_local_parts: [str], owner_file_origins: [str] }
```

- `tiers`: `tier1` and `tier2` in the order of `locations.yaml` (the owner's order: Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore; then Hyderabad); `rest` holds every other city in the `aliases` table, A to Z. Remote is the `remote` box, after the cities. The screen types no city name and no tier list.
- `llm_ready` is true when `sources.llm_suggest` is on, a provider key is set (the same `_has_key` test as `/api/status`) and today's finder calls are under `llm.daily_calls`. Otherwise `llm_reason` says why.
- `type_hint` is set only for a Groq name asked with a company type.
- `attribution` is set when `owner_file.origin` is `openstreetmap`.
- `origin` in `sources` is the owner file's origin, else null.
- The screen holds the words for every code. The backend sends codes only.

### 9.2 Routes (all under `/api`, with the existing request safety: trusted hosts, the `X-JobHunter: 1` header on writes, the Origin check)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/finder/meta` | `FinderMetaOut`. The finder screen's only meta route. A broken `finder.yaml` gives 500 "config/finder.yaml is missing or invalid." and does not touch `/api/meta`. |
| POST | `/api/finder/searches` | `SearchStartIn` -> 202 `SearchOut`. 409 `{"detail": "A company search is already running.", "running_search_id": n}`. 422 with one message from 9.3. A running job run does not block it. |
| GET | `/api/finder/searches` | The latest `limits.recent_searches` (10) `SearchOut`, newest first. |
| GET | `/api/finder/searches/{id}` | `SearchOut` or 404. The screen asks again every 3 seconds while `running`. |
| POST | `/api/finder/searches/{id}/stop` | 202 `SearchOut`. Sets this search's cancel flag; the loop stops before its next candidate, status `stopped`, gap `stopped_by_owner`. A `running` row that the worker is not running (left by a restart) becomes `failed` (`abandoned`) at once. 409 "This search is not running." 404 unknown. |
| GET | `/api/finder/searches/{id}/candidates` | All candidates of the search with status `checking`, `checked` or `rejected`, in the order of 4.5, rejected last. `pending` rows are not returned; the gaps count them. |
| POST | `/api/finder/candidates/{id}/watch` | 201 `CompanyOut`: a `companies` row with `origin = finder`, `website`, `careers_url`, board fields, `cities` (the passed city, or `cities_found`), `check_status = unverified`; the addresses are upserted into `contact_points`. 409 `{"detail": "This company is already on your watchlist.", "company_id": n}` when its domain, board token or normalised name is already watched. 422 "A rejected company cannot be added." |
| POST | `/api/finder/candidates/{id}/dismiss` | 200 `CandidateOut` with `dismissed = true`; adds a `finder_skips` row (domain, else normalised name), so later searches leave it out. |
| POST | `/api/finder/candidates/{id}/undismiss` | 200 `CandidateOut` with `dismissed = false`; removes the skip. Used by "Undo" and by "Mark relevant again". |

There is no route that builds or fetches a search link. The screen builds the "Search in your own browser" links from fixed templates in its own code, filled with the labels and city names from meta. A test keeps search URLs out of the backend (9.6).

CLI: `python -m jobhunter.cli find-companies --family ml_engineer --city Ahmedabad [--remote] [--list-file path] [--no-llm]` runs in the foreground and prints counts only. `./jh.ps1 find-companies` and `make find-companies` pass the arguments on.

### 9.3 Codes (the screen holds the words; the same table is in the screen plan, section 7.12)

**Search status:** `running`, `done`, `stopped`, `failed`. There is no `partial` and no `abandoned` status. A search that ends with one or more gaps is drawn with the gap box; the badge keeps the status word. A stale `running` row becomes `failed` with the error `{stage: "run", kind: "abandoned"}`.

**Gap kinds:** `stopped_by_owner`, `app_shutdown`, `time_limit` (limit = minutes), `page_limit`, `candidate_limit` (limit = the cap; count = names left out), `llm_off`, `llm_no_key`, `llm_daily_limit`, `llm_failed`, `llm_city_cap` (count = cities not asked), `not_read`, `rows_unreadable`, `email_cells_dropped`, `skipped_not_relevant`.

**Error kinds** (status `failed` only): `abandoned`, `internal`, `config`.

**Not-read codes** (from the PoliteClient's error kind):

| Client error kind | `not_read_reason` |
|---|---|
| `robots_disallowed`, `crawl_delay_too_long` | `robots_blocked` |
| `login_required` (401, 403) | `no_entry` |
| `http_5xx` (a Cloudflare check page too), `timeout`, `network`, `rate_limited`, `robots_unreachable`, `host_circuit_open` | `site_not_answering` |
| `denied_domain` | `denylisted` |
| `not_public_host`, `bad_url` | `not_public` |
| `http_404`, `http_4xx`, `bad_content_type`, `too_large`, `too_many_redirects` | `page_missing` |
| (home page has almost no text, only scripts) | `needs_browser` |
| (no website found) | `no_site` |
| `internal` | `internal` |

There is no `bot_check` and no `terms_forbid` code: terms are not read, and a site the owner bans is `denylisted`.

**Reject codes:** `name_mismatch`, `parked`, `not_company_site`.

**Reason codes:** `redirect_other_domain`, `other_city_only`, `board_not_tied`, `hidden_email_on_page`, `not_read_system`, `no_careers_page`, `no_matching_jobs`.

**422 messages:** "Pick at least one role.", "Pick at least one city or Remote.", "Pick at least one place to get names from.", "Unknown role family.", "Unknown city.", "Unknown company type.", "Your list has more than {n} lines.", "Your file has more than {n} lines."

### 9.4 Worker, progress and stop

- **Its own worker, not `RunWorker`.** `RunWorker.stop()` sets one Event that is never cleared, so after it `submit()` refuses for ever (`pipeline/run.py`). It is a shutdown switch. The finder gets `finder/worker.py`:
  - `FinderWorker.submit(search_id, task)` makes a **new** `threading.Event` for that search and starts one daemon thread. False when a search is still running or the worker is shutting down.
  - `cancel(search_id)` sets the flag of that search only, if it is the current one. The next `submit` gets a fresh, clear flag.
  - `shutdown(timeout)` sets a separate closing flag (no new submits) and the current search's flag, then waits.
  - `busy` and `current_search_id` for the routes.
- `app.state.finder_worker = FinderWorker()` and `app.state.finder_executor` (tests pass their own) in `create_app`. In the lifespan: `abandon_stale_searches` at startup, and at shutdown `app.state.finder_worker.shutdown(STOP_WAIT_SECONDS)` after the job runner's stop, with one log line if a search was still going. A search stopped by shutdown ends `stopped` with the gap `app_shutdown`; one killed outright is abandoned at the next start.
- One finder search at a time per user: the partial unique index plus `busy` -> 409. A job run may run at the same time (Lead decision). Politeness holds because the gap per domain is in the process-wide `DomainGate`. Each candidate is written in its own short transaction to keep SQLite lock time small.
- Before each candidate: the cancel flag, `limits.max_minutes`, `limits.max_pages_per_search`. After each candidate: heartbeat, `progress`, `counts`. `progress.current_host` is set before each page request (host and path, never a query string).
- Status at the end: `done` when the loop ended on its own (also at the time or page limit, with a gap); `stopped` after a cancel; `failed` when nothing could be gathered because of an error, or an error outside the candidate loop.

### 9.5 LLM use (ADR-007)

- One request per chosen city (remote counts as one "city"), in the owner's order, at most `llm.max_calls_per_search` (3) per search and `llm.daily_calls` (20) per day. The day count comes from `llm_calls` rows whose `purpose` starts with `finder`. The provider limits in `llm.yaml` still apply, and the router cache answers a repeated search for free.
- `LLMRequest(task="extract", personal=False, purpose="finder_suggest", temperature=0)`. The prompt holds only the role family labels, the city and the company type label. **Never resume text, never the owner's name, never anything from the database.** `finder/suggest.py` builds the prompt from `Criteria` alone and refuses a request with `personal=True`.
- Reply schema: `{"companies": [{"name": str, "website_hint": str | null}]}`. There is no `note` field. Names 2 to 80 characters. An item whose name holds `@`, a phone-like number or a person title ("CEO", "founder", "HR manager") is dropped. `website_hint` must be a bare host or an `https://host/` URL, and not a hiring-system, never-fetch, denied or not-company host; else null. The hint is untrusted: it only says where to start, and every check runs on that site. A hint that points at another company fails `right_company` and is rejected.
- A failure (`no_key`, `budget`, `all_failed`, `bad_json`) is one gap; the search goes on with the other sources.
- The LLM never verifies, never scores and never sees page text in Phase 1.5.

### 9.6 Tests

All tests use no network (the autouse socket guard in `tests/conftest.py`). The web is a fake: an `httpx.MockTransport` serving made-up sites under `tests/fixtures/finder/` (`.test` domains only, made-up companies, `careers@acme-ai.test`-style addresses). The LLM is the fake provider from `tests/llm/`. Times use the fake clock.

Fixture sites, at least: a good Ahmedabad AI company (JSON-LD Organization and PostalAddress, careers page with a Greenhouse embed, `mailto:careers@...` on the contact page); same name with a Pune office only; a different company at Groq's website hint; a parked domain; a JavaScript-only site; robots.txt that disallows `/contact`; a Cloudflare-protected address; a "careers [at] ... [dot] com" address; an entity-encoded address (`&#99;areers@...`); a percent-encoded `mailto:`; an upper-case address; an employee address (`priya.shah@...`); `careers.india@...`; `careers@gmail.com`; a careers link onto Workday; a redirect to another domain; a home page that redirects onto `query.wikidata.org`; a home page that redirects onto `jobs.lever.co`; a 403; a 503 "checking your browser" page; a contact block "Contact: Priya Shah, HR Manager, +91 98765 43210, 3rd floor, Ahmedabad 380015"; a Greenhouse slug owned by another company (name matches, US jobs only, job URLs elsewhere); a Lever slug with jobs in India but no link to the company domain.

Unit and flow tests (new files under `tests/finder/`):

- `test_finder_config.py`: every loader refusal in 8.2, one case each (also 3 guess paths, `//evil.test/x`, `https://x/`, `/a?b`).
- `test_owner_input.py`: lines, links, CSV with and without a header; only `name`, `website`, `city` are read; every cell with `@` is dropped and counted; a pasted `director@x.test` is in no table, no JSON field and no log line after a full search; over the line limit gives the 422.
- `test_verify.py`: each check passes and fails on its own evidence; the levels table; rejected cases; the evidence line keeps only the city or PIN line, removes `@` words and phone numbers, keeps the PIN, and drops a line with a job-title word.
- `test_contacts.py`: every rule in section 6, one case each; the exact allow-list (`careers.india@` refused); upper case found case-insensitively; entity-only gives zero addresses and `hidden_email_on_page`; the 5-address cap.
- `test_probe.py`: at most 3 guesses per system and 9 in all; Greenhouse name plus domain or India confirms; Lever and Ashby need the domain clause (India alone gives `board_not_tied`); the full list is read only after a 200; a 404 is cached for 30 days and not asked again; a 404 never opens the circuit; `jobs.ashbyhq.com/api` is never called; no domain means Greenhouse only.
- `test_site.py`: page limits per site and per search; links only on the own domain; guess paths only when no link was found; a not-read system is named and not fetched; a redirect onto a never-fetch host is refused at that hop with no request to it; a cache entry whose final URL is on a never-fetch host is refused; a hiring-system host is never taken as the company domain (from an owner link, a job URL, a Groq hint or a redirect).
- `test_suggest.py`: the prompt holds only the criteria; there is no `note` field and an extra key is dropped; bad items are dropped; a hint on another company's site ends `name_mismatch`; the per-search and daily caps; a budget error is a gap and the search goes on.
- `test_worker.py`: **stop one search, then start a second, which runs**; cancel of an old id does nothing; shutdown refuses new submits and stops the current search.
- `test_run.py`: one failing candidate does not stop the others; stop gives `stopped` and the gap; the time limit gives `done` and the `time_limit` gap; the page limit; heartbeat, progress and `current_host` (no query string); 409 for a second search; a job run at the same time is allowed; stale rows become `failed` (`abandoned`); merge of one company from three sources; a "not relevant" company is left out of the next search and counted.
- `test_store.py`: the two partial unique indexes (two "Nexus AI" with different domains both save; two without a domain merge); `contact_points` upsert keeps one row per company and address, updates `last_seen_at`, keeps `first_seen_at`.
- `tests/api/test_finder_api.py`: every route, 404, 409, 422 with the 9.3 messages; meta tiers in the owner's order with `rest`, `llm_ready` and `llm_reason`, the allow-list; "Add to watchlist" makes one `companies` row with `origin = finder` and upserts its addresses, 409 the second time; dismiss and undismiss; the request safety header on writes.
- `tests/core/test_migration_0005.py`: upgrade from 0004, the schema matches the models, downgrade to 0004 drops the five tables and `companies.website` and keeps every other row.
- Evaluation set `tests/finder/verify_cases.yaml`: at least 30 labelled fake sites (right company and city, wrong company, wrong city, parked, unclear). Target: **0 wrong companies at `high` or `medium`**, and at least 80 percent of the right ones at `high` or `medium`. The test prints both numbers. This set tests our rules against our own cases only; the real measure is section 10, step 7.

Hard-rule tests:

- `hard_rules/test_no_scraping.py` (rule 3): add `finder/` to `SCANNED_DIRS`, so only `sources/http.py` imports `httpx` and no finder file opens sockets. Each new built-in denied domain is refused before any request and after a redirect (the existing parametrised tests pick them up from `DENIED_DOMAINS`).
- New `hard_rules/test_never_fetch_named_once.py` (rule 3): (1) no backend product file names an `EMAIL_FINDER_DOMAINS` host, a `FINDER_NEVER_FETCH` host or the strings `google.com/search`, `bing.com/search`, `duckduckgo.com/html`, `query.wikidata.org/sparql`, `overpass-api.de/api`, **except inside the literal sets of `DENIED_DOMAINS`, `EMAIL_FINDER_DOMAINS` and `FINDER_NEVER_FETCH` in `sources/denylist.py`** (an AST check by file and constant name); (2) the names `FINDER_NEVER_FETCH` and `EMAIL_FINDER_DOMAINS` are read only in `sources/denylist.py` and `finder/client.py`; (3) the finder client refuses every host on both lists, also after a redirect; (4) a planted file in a temporary folder proves the scanner catches each shape.
- `hard_rules/test_polite_crawling.py` (rule 5): a finder search with the fake clock: two pages of one site at least 2 seconds apart (also robots.txt and the probes on one board host); robots.txt disallow is obeyed for the contact page; every request carries the user agent; the finder client is a `PoliteClient` with the `sources.yaml` http settings plus `FINDER_NEVER_FETCH`.
- `hard_rules/test_no_browser_automation.py` (rules 3, 4): ban the standard `webbrowser` module and `subprocess` in `finder/` and `api/finder.py`, and the text `--headless`, `--remote-debugging-port`, `google-chrome`, `chrome.exe` anywhere in backend product code.
- `hard_rules/test_no_send.py` (rules 1, 7): one case that the finder routes and modules hold no send call and no SMTP or mail port use.
- New `hard_rules/test_contacts_published_only.py` (rule 6 and the owner's contact rule):
  1. **No built addresses.** An AST scan of `finder/`, `api/finder.py` and the frontend finder files fails if any string with `@` is joined with anything (`+`, f-string, `.format`, `%`, `.join`), or if `FoundAddress(` is called outside `contacts.extract`. A planted bad file proves it.
  2. **Seen, never made.** For every fixture site, every saved address passes `seen_in_page` against the raw body at its `source_url`: present without case in the raw body or in a raw, percent-decoded `mailto:` href. The percent-encoded `mailto:` fixture passes; the entity-only fixture gives zero addresses. A page that names an employee and the domain but shows no address gives zero addresses.
  3. **Hidden stays hidden.** The Cloudflare, "[at]" and entity fixtures give zero addresses and `hidden_email_on_page`.
  4. **No finder services.** The finder client refuses every `EMAIL_FINDER_DOMAINS` host. (Where these hosts may be written is checked by `test_never_fetch_named_once.py`.)
  5. **No personal mailbox.** `first.last@`, `hr.priya@`, `careers.india@` are refused; config cannot add a word.
  6. **Nothing to the LLM.** A spy provider sees no `@` and no page text in any finder request, `personal` is always False, and the finder package does not import `jobhunter.resume` or `db.models.resume`.
  7. **Imports drop addresses.** A pasted list and a file with an email column leave no `@` text in any table.
- `hard_rules/test_rules_registry.py`: list the two new test files under rules 3 and 6, and the finder flow test under rule 5.

## 10. Steps

**Before any code:**

1. QC round 4 ends and the owner commits Phase 1.
2. The Lead writes ADR-014 and the ADR-012 additions from the text below.
3. The swipe view backend (`0004`) is built first (section "Build split").

**Phase 1.5 (now):**

4. Sources: owner list and file, watchlist, jobs already found, Groq names, board slug checks. Own-site reading, the four checks, careers page and hiring system, published addresses.
5. Tables, `config/finder.yaml`, routes, worker with progress and stop, CLI.
6. Every test in 9.6, including the evaluation set and the hard-rule tests.
7. **The owner labels real results (the real precision measure).** After the first real searches, the owner marks at least 20 real results with three answers each: right company (yes or no), office in that city (yes or no), address correct (yes, no, none shown). A CLI command `python -m jobhunter.cli finder-label --search <id>` asks the questions in the terminal and writes `data/finder/labels.yaml` (local data, not in the repo). `finder-precision` prints: wrong companies at `high` or `medium` (target 0), right ones at `high` or `medium` (target 80 percent), and wrong addresses (target 0). If a target is missed, the rules or thresholds change before the finder is called done. The fake evaluation set is kept as a guard; this step is the real measure.

**Later (each needs its own yes):**

- Gmail draft to a published address (Phase 4, drafts only; the owner sends).
- A monthly re-check of watched finder companies, and marking addresses gone from their page.
- "Check the rest" after a stop or a limit.
- Faster searches by working on two or three domains in turn.
- Lever's EU host for probes, after its robots.txt is checked. New feed adapters (Pinpoint, Teamtailor, Workable) from the 2026-12-20 research note.
- A "block this site" button that adds a domain to the owner's denylist from the screen.

## 11. Settled decisions

| Question | Answer (who) |
|---|---|
| Search API | None. "Search in your own browser" links (owner, option a) |
| GitHub, Wikipedia, Wikidata, OpenStreetMap, MCA by the app | Never called; by hand and import (Lead) |
| Entry point | "Find companies" button on the Companies header; `/companies/find`, `/companies/find/:id`; no rail row (Lead) |
| Address allow-list | The 14 words in section 6; nothing else stored (Lead) |
| Confidence | Four pass or fail checks, "n of 4", reasons, no points (Lead) |
| "Not relevant" | Remembered across searches, with undo (Lead) |
| Contact actions | "Copy address" and a `mailto:` link; Gmail drafts in Phase 4 (Lead) |
| Groq website hint | Allowed, untrusted, every check on the site; no note field (Lead) |
| Finder during a job run | Allowed; one finder search at a time (Lead) |
| Denylist additions | `nexthireconsulting.com`, `crunchbase.com`, `tracxn.com`, email-finder services (Lead) |

Still for the owner (screen plan section 12): the new words, the company type labels and the list of "Search in your own browser" links.

## 12. Risks and limits

- **Thin coverage for the top cities.** Small Ahmedabad, Gandhinagar and GIFT City startups are rarely in an open list, and Groq does not know new startups. The owner's own browser searches, pasted in, matter most there.
- **Same name, different company.** The name and city checks and the board rules guard this. A company with a generic name may land at `low`. Nothing is added to the watchlist without the owner's click.
- **Made-up Groq companies** fail the website and name checks and cost only calls inside the cap.
- **Terms that forbid bots** are not in robots.txt. We rely on the built-in list, the never-fetch list and the owner's denylist, and read at most 6 pages per site.
- **The never-fetch list blocks a few real company sites for the finder** (Google's own site, a company on github.com). The job finder is not affected.
- **Addresses go stale.** Each shows its page and date; the re-check is later.
- **SQLite locks** when a search and a job run write at once. Short transactions per candidate. If tests show "database is locked", make the start refuse while a job run is going (one line in `start_search`) and tell the Lead.
- **Time.** About 25 minutes for a full search on normal sites; the 40 minute limit stops slower ones with a gap line.

## ADR text for the Lead

The Lead writes these files. The wording below is ready to paste.

### `docs/adr/014-company-finder.md`

```markdown
# ADR-014: Company Finder: sources, checks, contact rule, never-fetch list

Date: 2026-12-21. Status: accepted.

## Problem

The owner wants to find companies he has never heard of, in his cities, that may hire for data and AI roles, and to see where each one publishes its careers page and its contact address. Hard rule 3 forbids reading sites that need a login or forbid automated access. Hard rule 5 asks for polite crawling. Hard rule 6 protects personal data. The finder needs exact rules for where names come from, how a company is checked, and which addresses may be kept.

## Decision

1. **Sources the app reads itself.** Only these: the watchlist and the jobs already stored (no network); names and links the owner pastes; a CSV the owner exported by hand; Groq name ideas; the Greenhouse, Lever and Ashby slug checks (ADR-012); and the company's own website (home, careers, contact and about pages, ADR-012). Nothing else.
2. **No search API.** The app calls no web-search API (Brave, Google, Bing or any other) and reads no search result page. Google's search API is closed to new users; Brave's needs a card and allows only short-lived use of results. The screen shows plain "Search in your own browser" links instead. The owner opens them in his own browser and reads them himself; the app never fetches them.
3. **Manual imports.** Wikidata, OpenStreetMap, MCA, data.gov.in, Startup India, GitHub and Wikipedia are never called by the app. The owner may run a search there by hand and paste or import the result. Only the name, website and city columns are read; every cell that holds "@" is dropped; the pasted or imported text is never stored. OpenStreetMap rows keep the credit "© OpenStreetMap contributors, ODbL".
4. **Checks.** A company counts only on evidence from its own site or its own confirmed board. Four pass or fail checks: right company (its own pages name it), office in a chosen city (its own address or its own job ads), careers page, hires for the chosen roles. The level comes from the checks: high (4 of 4), medium (right company and city, and one of the other two), low (the rest of the sites read), not read (with the reason). No points and no score. Groq names, Groq website hints and imported cities are never evidence. A website on a hiring-system host is never the company's domain.
5. **Contact rule.** Only addresses the company itself publishes on its own domain or in its own confirmed job ads, seen as plain text or a mailto: link in the raw page (an address visible only after decoding HTML entities, Cloudflare protection or "[at]" text counts as hidden and is not stored), on the company's own domain, and with a part before "@" that is exactly one of: careers, jobs, job, hr, talent, recruit, recruitment, recruiting, hiring, people, internships, info, contact, hello. Config may remove words, never add. Each address keeps its page and date. Never personal addresses, guessed patterns or email-finder services. Addresses never go to an LLM or a log. The app never sends; the owner copies the address or opens his own mail app.
6. **Never-fetch list.** `sources/denylist.py` holds the only lists: the built-in denylist (every client) and `FINDER_NEVER_FETCH` (google.com, google.co.in, bing.com, duckduckgo.com, wikidata.org, wikipedia.org, openstreetmap.org, overpass-api.de, github.com, mca.gov.in, data.gov.in, startupindia.gov.in). The finder's polite client gets `FINDER_NEVER_FETCH` as extra denied domains, so every hop and every cache hit is checked. The job finder's client does not get it.
7. **LLM.** Groq is asked only for company names and an optional website hint, from the role family, the city and the company type. Never resume text, the owner's name or anything from the database; `personal=False`. At most 3 calls per search and 20 a day, inside ADR-007.
8. **Running.** One finder search at a time, in its own worker with a stop flag per search, stopped on app shutdown. It may run while the daily job run runs; the shared per-domain gap keeps both polite. Limits are in `config/finder.yaml`.

## Rejected

- **Brave Search API.** Needs a card, and its terms allow only short-lived use of results.
- **Reading Google, Bing or DuckDuckGo results, or driving Chrome.** Their robots.txt and terms forbid it (ADR-005).
- **Wikidata SPARQL, Overpass, Nominatim, GitHub search and Wikipedia by the app.** robots.txt or policy blocks apps, or a contact in the user agent would be needed. Manual import covers them.
- **Decoding hidden addresses.** It gets around a protection meant to keep bots away.
- **A points score.** Four plain checks are easier to trust and to test.

## Cost

A full search takes about 25 minutes. Coverage of small new startups depends on the owner's own browser searches. The finder cannot read a company site on a never-fetch domain.
```

### Additions to `docs/adr/012-polite-crawling-and-sources.md`

Under point 6 (built-in denylist), add:

```markdown
   - **Added 2026-12-21 (Company Finder, ADR-014).** The built-in list gains nexthireconsulting.com, crunchbase.com, tracxn.com and the email-finder services hunter.io, snov.io, apollo.io, rocketreach.co, lusha.com, zoominfo.com, clearbit.com, voilanorbert.com, skrapp.io, findthatlead.com, contactout.com, signalhire.com and kaspr.io (kept as a named part, `EMAIL_FINDER_DOMAINS`). The same file holds `FINDER_NEVER_FETCH`, the finder's own never-fetch list; the finder's client gets it as extra denied domains, so it is checked on every hop like the built-in list. No other file lists these hosts.
```

Under point 8 (which feeds), add:

```markdown
   - **Board slug checks (added 2026-12-21, Company Finder).** For a candidate company whose own site shows no board, the finder may try at most 3 board names per system on Greenhouse (`boards-api.greenhouse.io/v1/boards/{token}`), Lever (`api.lever.co/v0/postings/{site}`) and Ashby (`api.ashbyhq.com/posting-api/job-board/{name}`), built from the company name only, and at most 9 in all. Never `jobs.ashbyhq.com/api`, and not Lever's EU host until its robots.txt is checked. The full job list is read only after a 200. Every answer is cached for 30 days; a 404 does not count toward the circuit breaker. A Greenhouse board belongs to the company only when its name matches and a job or apply link is on the company's domain or a job is in India; a Lever or Ashby board only when a job's apply link or description links to the company's own domain.
   - **Reading a candidate company's own site (added 2026-12-21, Company Finder).** Source B covered careers pages. The finder may also read a candidate company's home page and the careers, contact and about pages linked from it (at most 6 pages per site, and at most 2 guessed same-host paths such as /careers and /contact when no link is found), to check the company and find its published addresses. Every rule of this ADR applies to each page: robots.txt, the gap, the user agent, the cache, the denylist and the not-read systems on every hop.
```

## Build split

Each file has one owner at a time. A file passes to the next owner only when the step before it is done.

### Agents

| Agent | Who | What it builds |
| --- | --- | --- |
| **L** (Lead) | Lead | ADR-014, the ADR-012 additions, `docs/ARCHITECTURE.md` and `docs/PROGRESS.md` lines, the note in `.hallmark/plan/README.md` |
| **F** (finder backend) | senior-engineer | every backend file, `config/finder.yaml`, the task-runner lines and every backend test |
| **FF** (finder frontend) | builder | the client contract, the two finder pages, the routes, the Companies header button and their tests |

### Files and owners

| File | Owner | New or edit |
| --- | --- | --- |
| `docs/adr/014-company-finder.md` | L | new |
| `docs/adr/012-polite-crawling-and-sources.md` | L | edit |
| `docs/ARCHITECTURE.md`, `docs/PROGRESS.md`, `.hallmark/plan/README.md` (note) | L | edit |
| `backend/jobhunter/finder/` (every module in section 2) | F | new |
| `backend/jobhunter/db/models/finder.py` | F | new |
| `backend/jobhunter/db/models/__init__.py` (exports) | F, after B | edit |
| `backend/alembic/versions/0005_company_finder.py` | F | new |
| `backend/jobhunter/sources/denylist.py` (`EMAIL_FINDER_DOMAINS`, the additions, `FINDER_NEVER_FETCH`) | F, after L | edit |
| `backend/jobhunter/sources/detect.py` (`is_hiring_system_host`) | F | edit |
| `backend/jobhunter/api/finder.py`, `backend/jobhunter/api/schemas_finder.py` | F | new |
| `backend/jobhunter/api/schemas_jobs.py` (`CompanyOut.origin` gains `finder`) | F, after B | edit |
| `backend/jobhunter/main.py` (router, `finder_worker`, `finder_executor`, stale searches, shutdown) | F, after B | edit |
| `backend/jobhunter/cli.py` (`find-companies`, `finder-label`, `finder-precision`) | F | edit |
| `Makefile`, `jh.ps1` (`find-companies`) | F | edit |
| `config/finder.yaml` | F | new |
| `backend/tests/finder/` (every file in 9.6), `backend/tests/fixtures/finder/` | F | new |
| `backend/tests/api/test_finder_api.py`, `backend/tests/core/test_migration_0005.py` | F | new |
| `backend/tests/core/test_db.py` (five tables in `test_all_tables_exist`) | F, after B | edit |
| `backend/tests/devops/test_task_runners.py` (only if it lists every task) | F | edit |
| `backend/tests/hard_rules/test_no_scraping.py`, `test_polite_crawling.py`, `test_no_browser_automation.py`, `test_no_send.py`, `test_rules_registry.py` | F | edit |
| `backend/tests/hard_rules/test_never_fetch_named_once.py`, `test_contacts_published_only.py` | F | new |
| `frontend/src/api/types.ts`, `frontend/src/api/client.ts`, `frontend/src/test/fixtures.ts` | FF, after Z | edit |
| `frontend/src/api/client.finder.test.ts` | FF | new |
| `frontend/src/pages/CompanyFinderPage.tsx`, `CompanyFinderSearchPage.tsx`, `CompanyFinderPage.css`, `finderLinks.ts`, `finderWords.ts` | FF | new |
| `frontend/src/pages/CompanyFinderPage.test.tsx`, `CompanyFinderSearchPage.test.tsx`, `finderLinks.test.ts`, `finderWords.test.ts` | FF | new |
| `frontend/src/App.tsx` (two routes, two imports) | FF, after Z | edit |
| `frontend/src/pages/CompaniesPage.tsx` (the header button, the `finder` origin word) | FF, after Z | edit |
| `frontend/src/components/icons.tsx` (copy icon) | FF, after Z | edit |

`pipeline/config.py`, `pipeline/run.py`, `api/meta.py` and `MetaOut` are not touched: the finder has its own config loader, its own error class and its own meta route.

### How it fits the other work

1. **QC round 4 ends, and the owner commits Phase 1.** Migration `0003` is not committed yet.
2. **L writes ADR-014 and the ADR-012 additions** (docs only; it can happen while step 3 runs).
3. **Agent B builds the swipe view backend** (`0004_tracker_entries`), as in `today-swipe-backend.md`. B edits `main.py`, `schemas_jobs.py`, `db/models/__init__.py` and `test_db.py`; F takes them after B is done.
4. **Agent F builds the finder backend** (`0005_company_finder`, after `0004`). It does not wait for any frontend step. F edits `sources/denylist.py` only after L has written the ADR-012 addition.
5. **The redesign runs as planned:** Agent 0, then T1, then wave 2 (J, D, C, R, M, S and T2), then Z (`README.md` section 23 and the Lead additions). Nobody in the redesign touches a finder file, and the finder adds nothing to the redesign.
6. **Agent FF builds the finder screen after Z**, in the new kit, so no wave-2 agent shares its files. FF runs `npm run typecheck`, `npm test` and `npm run build`, then the Hallmark sweep for its two pages, and runs the pages against F's real backend.
7. **The owner labels real results** (section 10, step 7) before the finder is called done.
## Review

Reviewer: qc-reviewer, 2026-12-21. Read in full: this plan and `.hallmark/plan/company-finder.md` (the screen plan). Code read only to check claims: `sources/http.py`, `sources/denylist.py`, `sources/robots.py`, `pipeline/run.py` (`RunWorker`, `launch_run`), `main.py`, `api/meta.py`, `api/schemas_jobs.py`, `db/models/company.py`, `llm/usage.py`, `hard_rules/test_no_scraping.py`, `config/*.yaml`. Nothing was run (Phase 1 QC is running). Nothing else was changed.

**Verdict: NOT READY TO BUILD as written. Ready after the fixes below.** The hard-rule design is sound. Every source matches its verdict in the skeptic-checked list: only the "allowed" ones (Groq names, Greenhouse, Lever and Ashby slug checks, the company's own site) are called by the app. Every "unclear" source is off and manual. Every "not_allowed" source is never called. There is no browser automation and no search-page scraping, "use Google Chrome" is answered with a plain link, nothing is sent, and the contact rule cannot store a guessed or personal address. The blockers are (a) two places where the plan's own tests contradict the plan, (b) one reuse claim the code does not support, and (c) many places where the two plans disagree on fields, routes and states. All are fixes to the plan text, not a redesign.

### Blocking

1. **The "never named" tests contradict section 7.** Section 7 puts `hunter.io`, `snov.io` and the other finder services into `sources/denylist.py`, and the never-fetch list in `finder/site.py` holds `bing.com/search`, `duckduckgo.com/html` and `query.wikidata.org`. But 9.4 test 4 says "No backend file names an email-finder host", and the last source scan bans `bing.com/search` and `duckduckgo.com/html` in every backend product file. Both tests would fail on the files the plan tells us to write. Fix: the scans exempt exactly `sources/denylist.py` and the never-fetch constant in `finder/site.py` (by file and constant name), and a second test checks those two lists are only used for refusing.
2. **`RunWorker` cannot be reused "with no new thread code" for "Stop search".** `RunWorker.stop()` sets one `threading.Event` that is never cleared, and `submit()` returns False forever after it (`pipeline/run.py` lines 799-833). It is a shutdown switch, not a per-run stop. If `POST /searches/{id}/stop` calls it, the Finder refuses every later search until the app restarts. Also `main.py` stops only `app.state.runner` at shutdown. Fix: a per-search stop (a `stop_requested` column on `discovery_searches`, or a new Event made for each submit) that `execute_search` checks before each candidate; and the lifespan stops `finder_runner` too. Add a test: stop one search, then start a second one, which must work.
3. **Never-fetch is checked only on the first URL.** The PoliteClient follows redirects inside `_get`, and only the denylist and robots.txt are checked on each hop. A company home page that redirects to `query.wikidata.org` or `overpass-api.de` would pass the `finder/site.py` check. Fix: give the Finder's client the never-fetch hosts (`query.wikidata.org`, `overpass-api.de`, `nominatim.openstreetmap.org`, `data.gov.in`, `startupindia.gov.in`) as extra denied domains (they are checked on every hop and in `_cache_hit`). Keep the path rule for `google.*/search` in `site.py`, and check the final URL too. Add a redirect case to `test_site.py`.
4. **The two plans disagree on routes and fields** (the screen plan says to ask the backend, so the backend plan must answer each one):
   - Meta: the screen reads `GET /api/meta` (with tier lists and the company limit added), but this plan adds `GET /api/finder/meta`. Its `tiers` has only "1" and "2", while the screen shows "Rest of India" (tier 3) and `CriteriaIn.tier` allows only 1 or 2. The owner's order includes the rest of India. Pick one route, add `rest_of_india: [str]` (from the `locations.yaml` aliases not in tier 1 or 2), `max_candidates_per_search`, `llm_ready` (the screen turns the Groq box off without a key) and the contact allowlist.
   - Hand-search links: the screen says "built by the server" (screen plan 5.3 and 11.3), but this plan says the frontend builds them and a test bans `google.com/search` in the backend. Pick the frontend (it keeps the backend test). Then the screen plan must drop "built by the server" and build the links only from the labels that meta returns.
   - Per-search source switches: the screen has checkboxes (Groq, your list, a file, re-check watchlist), but `SearchStartIn` has none, and this plan says watchlist companies are "not re-checked". Add `sources?: {llm: bool, watchlist_recheck: bool}` (each within config), or remove them from the screen.
   - CSV file and dry read: the screen has a file input with a server "n rows read" dry read, but this plan makes file upload "Later" (pasted CSV text only). Remove it from the screen for Phase 1.5, or add a `POST /api/finder/owner-lines/check` dry read.
   - "Not relevant" is remembered across searches and has Undo on the screen, but this plan has only per-candidate `dismiss`. Add `POST /candidates/{id}/undismiss` and a skip list by domain and `norm_name` that later searches honour, or make the screen per search only (owner item 9 on the screen plan).
   - The running notice "Now reading company-a.example/contact" and the four step counts on the screen ("n from Groq, n from your list", "n not read", "n careers pages, n on Greenhouse, Lever or Ashby"): `progress` and `counts` hold none of these. Add `progress.current_host` (the host and path only, never a query string) and counts `from_llm`, `from_owner`, `from_stored_jobs`, `not_read`, `careers_pages`, `boards`.
   - Found-via and the OSM credit: `sources[].source` has no "your file (OpenStreetMap)" and no attribution field, but the screen shows the ODbL credit for each row. Add `sources[].label` and `attribution` (null or "OpenStreetMap contributors, ODbL"), set from a header line or a `source` column in the pasted CSV.
   - Type suggestion: the screen shows a company type chip marked "suggested". Add `type_hint` (nullable) to `company_candidates` and `CandidateOut`.
5. **The two plans disagree on states and on confidence.**
   - Search status: here `running/ok/partial/failed/abandoned/stopped`; on the screen `running, done, partial, stopped, failed`, and screen plan 6.1 also says a stopped search "shows as partial". Fix: the screen uses this plan's six values ("ok" shown as "done", "abandoned" shown in plain words), and stopped stays its own badge.
   - Confidence: here a point score (70/45) with `high/medium/low` and a stored `confidence` number; on the screen four pass/fail checks ("n of 4", high = all four), a "not read" level, and "No score number is shown". These rank the same company differently. Pick one. Recommendation: keep the points for ranking, but return `checks: {right_company, city, careers, roles}` each with pass/fail and evidence URL, and define `confidence_level` from them so the screen's words are true. Map `needs_check` with a fetch error to "not read".
   - "Not read" reason codes: the screen shows `robots_blocked`, `bot_check`, `denylisted`, `terms_forbid`, `timeout`, `no_site`. The client gives `robots_disallowed`, `login_required`, `denied_domain`, `timeout`, `http_5xx`, and this plan uses `no_website`. Nothing can produce `terms_forbid` (terms are not read; a terms-banned site is in the owner denylist and gives `denied_domain`). Publish one table from client error kind to screen code, and drop `terms_forbid`.
   - Rejected candidates: the screen never says how a `rejected` row is shown. Say it (hidden by default, behind "Show them", with its reason), so a name mismatch is never shown as a company.
   - Contact allowlist: the screen calls it "owner-editable" and asks the owner to "Add or drop words". Here config can only remove words. The words also differ (the screen lacks `career`, `apply`, `join`, `joinus`, `resume`, `cv`, `internship`, `talentacquisition`, `contactus`, `enquiry`, `enquiries`, `inquiry`, and the suffix rule). Fix: the screen shows the list from meta and offers "drop" only. Adding a word is a code change with the Lead's yes. Keep this plan's rule.
   - Job run at the same time: screen plan 11.4 says "none while a job run is going"; this plan allows it (decision 6). Choose before building. The safer default is one at a time, and the start error says which run blocks it.

### Non-blocking (fix in the plan text before building)

6. **Lever and Ashby do not return a board name.** 4.4 confirms a board only when "the board's name matches", but only Greenhouse `GET /v1/boards/{token}` returns a name. Lever `postings/{site}` and Ashby `job-board/{name}` return jobs only. With `limit=1`, Lever also gives a single job, so "a job location is in India" and "jobs in the city" (+15) are judged on one job. Fix: for Lever and Ashby the name check is "the slug came from this name", and confirmation needs the domain clause (a job or apply URL on the company's own domain). India location alone gives `board_name_only`. Read the full list (as the adapters do) only after a 200.
7. **A Cloudflare 503 "checking your browser" is retried, not stopped.** The PoliteClient retries 429 and 5xx with backoff, then raises `http_5xx`. It drops the body and keeps no `cf-mitigated` header, so the Finder cannot tell a bot check from a broken server. Only 401 and 403 become `login_required`. A plain retry with backoff is not getting around anything, but the plan's sentence "We never retry around it" and the `bot_check` code promise more than the code can do. Fix: either say "5xx after retries: needs_check, reason site_not_answering", or (with the Lead's yes, since it touches the network door) keep `cf-mitigated` and treat `cf-mitigated: challenge` as `bot_check` with no retry. Add a fixture.
8. **Pasted owner lines and CSV text: drop emails and extra columns.** The screen says "Any email column is ignored and never stored" (screen plan 11.7); this plan says nothing about it. An MCA or OSM export pasted as text can hold director or personal email columns. Fix: read only `name, website, city`; drop any cell or line with `@`, and say so in a counts line; never store the text (already the rule). Add a test that a pasted `director@x.test` is not in any table or log.
9. **The LLM `note` can carry people's names.** Items are dropped only for `@`, phone-like numbers or titles like "founder", but "Started by Ramesh Patel in 2019" passes and is shown. Fix: drop `note` in Phase 1.5 (it adds little), or keep it to 60 characters and drop any note with a capitalised two-word run that is not the company name. Add a `test_suggest.py` case.
10. **Entity-encoded addresses.** `html_to_text` decodes `&#99;areers@...`, a common way to hide an address from bots. Rule 6 says "in the page text", which is the decoded text. Fix: check the address against the raw body (or the raw `mailto:` href, after the same percent-decoding the extractor used), compared without case. If it is present only after entity decoding, treat it as hidden (`hidden_email_on_page`). Add a fixture. In the same change, make the 9.4 "appears exactly in the page body" test match the extractor's rule, or every percent-encoded `mailto:` case fails it.
11. **Evidence `detail` can hold a person's name.** The "address line" from a contact block often reads "Contact: Priya Shah, HR Manager, 3rd floor...". Fix: keep only the line with the city or PIN code, strip any part with `@` or digits that look like a phone number, and drop the line when it holds a job-title word. Add one fixture.
12. **Unique key on candidates.** `Unique(user_id, search_id, norm_name)` breaks when two different companies share a name but have different domains (for example two "Nexus AI"). Merging is by domain first, so both reach the insert and the second fails. Fix: unique on `(user_id, search_id, domain)` when the domain is set, and keep `norm_name` only for rows with no domain (two partial unique indexes, both portable, as `pipeline_runs` already does).
13. **A domain found through a board job URL.** In flow step 2 the job URL is often on `boards.greenhouse.io` or `jobs.lever.co`. Exclude every host `detect_board` knows before taking a domain from a job URL.
14. **Limits in config.** Most are there. Still in code or prose: the points table (needed to tune with the evaluation set: move it to `verify.points`), "latest 20" searches (the screen shows 10: pick one, `limits.recent_searches`), the 3 second poll (frontend constant: fine), and `site.guess_paths`. The loader must refuse more than 2 paths and anything that is not a same-host absolute path, to match section 5.
15. **The time estimate leaves out the probes.** "About 6 requests" per candidate becomes up to 16 (robots.txt, 6 pages, 9 probes). The probes are on other hosts, so the extra wait is small, but `max_minutes: 30` may cut a 40-candidate search. Give the worst case, and show a "stopped at the time limit" gap line (the screen's Partial state already has room for it).
16. **`contact_points` grow on every search.** It is unique per candidate, so a watched company gets the same address once per search. On "Add to watchlist" (and later re-checks), upsert by `(user_id, company_id, address)` and update `last_seen_at`.
17. **The evaluation set uses only our own fake sites.** "0 wrong companies verified" on 30 sites we wrote tests only our rules against our own cases. Keep it, and add a later step where the owner labels 20 real results. Say in the plan that this is the real measure.

### Checked and fine

- Sources: exactly the allowed ones are called by the app. Wikidata, Overpass, Nominatim, data.gov.in, Startup India, GitHub, Wikipedia and Brave are off or manual, with the right reasons. Google, Bing, DuckDuckGo, CSE, Crunchbase, Tracxn and LinkedIn are never called. `nexthireconsulting.com` goes into `DENIED_DOMAINS` (it is not there today, so the addition is needed). Owner decision 1 (one free search key) is answered honestly in section 11.1.
- Browser: a link only; `webbrowser`, `subprocess`, `--headless`, `google-chrome` and `chrome.exe` are banned in the backend; `rel="noopener noreferrer"`.
- Polite crawling: the one network door (`finder/` added to `SCANNED_DIRS`), the process-wide `DomainGate` (checked: `_GATE` is module level and shared across threads), robots.txt on every hop, the named UA, the cache, the denylist (config can only add), the 404 cache. A 404 resets and does not count toward the circuit (checked: `_exchange` counts only network errors, 429 and 5xx). Ashby only on `api.ashbyhq.com`, no Lever EU host.
- Contacts: same domain, role allowlist with a fixed suffix list (`priya.shah@` and `hr.priya@` cannot pass), no decoding of Cloudflare or "[at]" text, created only in `contacts.extract`, re-checked before insert, never logged, never sent to the LLM, at most 5, no phone numbers, "Copy address" only. Drafts only, in Phase 4.
- Data: `UserOwnedMixin` and `TimestampMixin` on every new table, only portable types, a partial unique index in the same form as `pipeline_runs`, the pasted text not stored. `companies.origin` is a plain `String`, so `finder` needs only the schema `Literal` change named in 8.1.
- LLM: `personal=False`, criteria-only prompt, a spy-provider test, per-search and daily caps counted from `llm_calls.purpose` (the column exists), failures do not stop the search.
- The tests name their rules and can fail for them (planted bad files, a fake clock gap test, a spy LLM, fixtures for each contact rule). The exceptions are items 1 and 10 above.

## Fixes applied (2026-12-21)

Author: senior-engineer. Plan text only; no code, test, config or other doc was changed, and nothing was run. Each review item, and each item of the owner's and Lead's decisions, maps to where this plan and the screen plan (`.hallmark/plan/company-finder.md`) now handle it.

| Review item | What changed | Where (backend plan; screen plan) |
|---|---|---|
| 1. "Never named" tests contradict section 7 | One place lists the hosts: `DENIED_DOMAINS` (with the named part `EMAIL_FINDER_DOMAINS`) and `FINDER_NEVER_FETCH`, both in `sources/denylist.py`. The new `test_never_fetch_named_once.py` allows the hosts and the search URL strings only inside those literal sets, and checks the constants are read only by `denylist.py` and `finder/client.py`. Contacts test 4 now checks refusal only | 7, 9.6; screen 10 |
| 2. `RunWorker` cannot be reused for "Stop search" | `finder/worker.py` `FinderWorker`: a new cancel Event per search, cleared for the next search; `shutdown()` in the `main.py` lifespan; stale searches at startup. Test: stop one, then start a second | 2, 9.4, 9.6, Build split; screen 6.1 |
| 3. Never-fetch checked only on the first URL | The never-fetch hosts go to the finder's `PoliteClient` as extra denied domains, so every hop and every cache hit is checked (ADR-012, 2026-12-21). No second list in `site.py`. Redirect and cache tests | 5, 7, 9.6 |
| 4. Routes and fields disagree | One meta route `GET /api/finder/meta` with `tiers` (tier1, tier2, rest), `max_candidates`, `max_owner_lines`, `llm_ready` and `llm_reason`, `allowed_local_parts`, `owner_file_origins`. Search links built by the screen from fixed templates (no server-built links). Per-search `sources: {llm, watchlist}`. The file is read by the browser and sent as `owner_file` (no dry-read route; counts and gaps after the search). "Not relevant" remembered: `finder_skips`, dismiss and undismiss routes. `progress.current_host` and the step counts. `sources[].origin` and `attribution`. `type_hint` | 9.1, 9.2, 8.1; screen 5, 6, 7, 11 |
| 5. States and confidence disagree | Status values `running`, `done`, `stopped`, `failed` only; gaps carry what the old `partial` meant; stale rows become `failed` (`abandoned`). Confidence exactly as the Lead decided: four checks, "n of 4", reasons, no points; level from the checks. One not-read code table from the client error kinds; `bot_check` and `terms_forbid` dropped. Rejected rows hidden behind "Show them". Allow-list from meta, the screen offers no add. A job run does not block a search (Lead) | 4.5, 9.1, 9.3; screen 5.4, 7.2, 7.5, 7.12, 8 |
| 6. Lever and Ashby return no board name | Greenhouse: board-name match as before. Lever and Ashby: the company-domain clause is required; India alone gives `board_not_tied`. The full list is read only after a 200. No domain: Greenhouse only | 4.4, 9.6; ADR-012 addition |
| 7. Cloudflare 503 is retried | No special rule: a bot-check page is a 5xx, retried like any site, then `site_not_answering` ("site not answering"). Fixture added | 4.1, 9.3, 9.6; screen 2, 7.12 |
| 8. Pasted lines and CSV can hold emails | Only `name`, `website`, `city` are read; every cell with `@` is dropped and counted (`email_cells_dropped`); the text is never stored. Test that `director@x.test` is nowhere | 1, 9.6 (`test_owner_input.py`, contacts test 7); screen 5.3 |
| 9. The LLM note can carry names | The `note` field is gone. The website hint stays, untrusted; every check runs on the site | 9.5, 9.6 |
| 10. Entity-encoded addresses | `seen_in_page`: the raw body or the raw percent-decoded `mailto:` href, compared without case. Seen only after entity decoding: hidden, not stored. The "seen" test uses the same rule, so percent-encoded `mailto:` passes | 6, 9.6 |
| 11. Evidence detail can hold a name | Only the city or PIN line; `@` words and phone numbers stripped; a line with a job-title word is dropped. Fixture added | 4.3, 9.6 |
| 12. Unique key on candidates | Two partial unique indexes: domain when set; `norm_name` when there is no domain. Same for `finder_skips` | 8.1, 9.6 (`test_store.py`) |
| 13. Domain from a board job URL | Every host `detect_board` knows (`is_hiring_system_host`) is never a company domain: owner link, job URL, Groq hint or redirect | 3, 4.1, 9.6 |
| 14. Limits in config | All in `config/finder.yaml`: `recent_searches` (10), `guess_paths` (at most 2, same-host only), `max_minutes`, `probes_per_candidate`, and the rest, each with a loader maximum. The points table is gone (no points) | 8.2; screen 5.4 |
| 15. Time estimate leaves out probes | The worst-case arithmetic (about 35 seconds per candidate, about 25 minutes per search, dead sites and a parallel job run more), and the "Time limit reached" gap line | 8.2, 9.3; screen 8 |
| 16. `contact_points` grow per search | `contact_points` is per company: upsert by `(user_id, company_id, address)` with `last_seen_at`; the candidate keeps its own `addresses` JSON | 6, 8.1, 9.6 |
| 17. The evaluation set is only our own fakes | Kept as a guard; a new step where the owner labels at least 20 real results, with the precision numbers and targets | 9.6, 10 (step 7) |

| Decision | Where |
|---|---|
| Owner, option (a): no search API; "Search in your own browser" links | 0, 1, 11, ADR-014 point 2; screen 2, 5.3. Brave and Google API paths, the `web_search_api`, `github_orgs` and `wikipedia` switches and the Brave screen line are removed |
| Lead: entry point, routes, no rail row | 11; screen 3 |
| Lead: GitHub, Wikipedia, Wikidata, OSM, MCA never called; import name, website, city only | 1, 7, ADR-014 point 3; screen 5.3 |
| Lead: the 14-word allow-list, nothing else (the old suffix rule and extra words are dropped) | 6; screen 7.5 |
| Lead: four checks, "n of 4", no points | 4.5; screen 7.5 |
| Lead: "Not relevant" remembered, with undo | 8.1, 9.2; screen 7.6 |
| Lead: "Copy address" and `mailto:` | 6; screen 7.6 |
| Lead: website hint allowed, note dropped | 9.5 |
| Lead: a search may run during the daily run; one search at a time | 9.4; screen 8 |
| Lead: denylist additions | 7, ADR-012 addition |
| Migration number: `0005`, after the swipe view's `0004` | 8.1, Build split |
| ADR text and build split | "ADR text for the Lead", "Build split" |

## Re-check (2026-12-21)

Reviewer: qc-reviewer. Read in full: `company-finder-owner-decisions.md`, this plan and `.hallmark/plan/company-finder.md`. Read ADR-012. Code read only to check claims: `sources/http.py`, `sources/denylist.py`, `sources/detect.py`, `sources/base.py`, `pipeline/config.py`, `pipeline/run.py`, `main.py`, `cli.py`, `api/status.py`, `api/security.py`, `api/schemas_jobs.py`, `db/models/company.py`, `llm/types.py`, `config/sources.yaml`, `config/locations.yaml`, `alembic/versions/0003_job_finder.py`, `tests/core/test_migration_0003.py`, `.hallmark/plan/today-swipe-backend.md`. Nothing was run. No other file was changed.

**Verdict: NOT READY TO BUILD. Two small blocking fixes, then ready.** All 17 review items are handled. The owner's option (a) and every Lead decision are followed. The two plans now agree on every route, field, status, code and string (table below). The design is sound. Two holes remain in the hard rules, and both are fixes to the plan text.

### Blocking

1. **A personal address can still be stored through free text.** The cleaning in 4.3 (drop `@` words, phone runs and lines with a job-title word) applies only to the city evidence line. The `roles` check keeps "the line of text" from the careers page (4.5; screen 7.5), and `right_company` keeps the matched text. A careers page line such as "Send your CV for Data Scientist roles to priya.shah@acme.test" holds an include phrase, so it would pass the `roles` check and be saved in `checks[].detail`. That stores a personal address and breaks the contact rule. Stored page URLs (`pages_read`, `reasons[].url`, `careers_url`, `contact_page_url`, `source_url`) can also carry a query string.
   Fix: one `clean_detail()` in `finder/verify.py` runs on every `detail` of all four checks, using the 4.3 rules. Strip the query string and fragment from every stored page URL. Add a test: after a full search over the fixtures, including the line above, no `@` appears in any `company_candidates` column except `addresses`, and none in `contact_points` except `address`.
2. **Politeness breaks across processes.** `DomainGate` is per process (`_GATE` in `sources/http.py`). This plan adds a foreground CLI `find-companies`, and the Lead allows a search during a job run. So these pairs run in two processes with two gates: a CLI finder search with the server's daily run, or a server finder search with `cli run-pipeline`. Both read the same board hosts, so one domain can get two requests inside 2 seconds. Section 2's claim "still never hit one domain more than once every 2 seconds" is then false. A second problem comes with it: the stop route turns a `running` row that this worker is not running into `failed`. A live CLI search would be marked failed while it keeps going, and the partial unique index would then let a second search start.
   Fix:
   - Drop `find-companies` from Phase 1.5, or make it refuse while any job run or finder search has a fresh heartbeat.
   - `start_search` refuses (409, with its own message) while a `pipeline_runs` row is running and `app.state.runner` is not busy, because that run is in another process.
   - `cli run-pipeline` (in `cli.py`, which F owns) refuses while a finder search has a fresh heartbeat.
   - The stop route marks a row `failed` only when its heartbeat is stale. Otherwise it answers 409.
   - Add one test for each refusal.

### Should fix (in the plan text, before or during the build)

1. **Not-read table misses `not_read_system`.** A home page on Workday, SmartRecruiters, Keka or Darwinbox, or a redirect onto one, raises `NotReadSystemError` (kind `not_read_system`). Section 9.3 does not map it. Map it to a not-read code (and add its words to screen 7.12), and keep `detected_system`.
2. **`FINDER_NEVER_FETCH` readers.** Test (2) in `test_never_fetch_named_once.py` lets only `denylist.py` and `finder/client.py` read it. But 4.1 (`verify.py`) and 9.5 (`suggest.py`) must refuse never-fetch hosts. Name one helper in `finder/client.py`, for example `finder_refuses(host)`, and make the others call it.
3. **Re-check before insert in the watch route.** Rule 3 in section 6 says the store runs `seen_in_page` "before every insert". The watch route upserts `contact_points`, but it has no raw body and must not fetch. Say that the re-check runs when the candidate is saved during the search, and that the watch route copies only those addresses, with no network call.
4. **Limits.**
   - These have no loader maximum: `probe_cache_days`, `stale_minutes`, `llm.max_calls_per_search`, `llm.max_names_per_call`, `verify.name_similarity` and `contacts.max_per_company`. The last must be at most 5, to match `addresses (0..5)`.
   - These live outside config: 1 to 5 roles, 12 cities, 50 000 and 200 000 characters, and at most 2 careers links and 2 contact links. Name them fixed code constants or move them to `finder.yaml`.
   - The screen says it "types no limit", yet it shows "at most 5" and "at most 12". Send `max_roles` and `max_cities` in meta.
   - Add 422 messages for text that is too long. Today it would get pydantic's default words.
5. **Config source switches.** If `sources.owner_list`, `owner_file`, `watchlist` or `board_probe` is false, meta does not tell the screen, and there is no 422 message or gap kind for it. Add the flags to meta, or drop the switches.
6. **Fields that are not fully defined.**
   - The `pages_read[].outcome` value for a page that was read.
   - `ats` and `ats_token` are set only for a confirmed board. The screen's "board: {token}" depends on this.
   - The meaning of `counts.companies`.
   - `company_id` is set at gather time for a company that is already watched (domain, board token or normalised name). Is such a company checked when "Re-check your watchlist" is off?
   - Where rows with no passed city sort.
   - The Greenhouse short list has no descriptions, so job-ad addresses come only from Lever and Ashby, or from JSON-LD.
7. **LLM failures and gaps.** Map every router error kind (`no_key`, `budget`, `rate_limit`, `timeout`, `http`, `bad_json`, `all_failed`) to `llm_no_key`, `llm_daily_limit` or `llm_failed`. Say whether router cache hits count toward `llm.daily_calls`.
8. **Contacts test 1** calls the frontend check an "AST scan". Python's AST cannot read TypeScript. Use a text scan for the `.ts` and `.tsx` files, and say what happens before FF's files exist (F builds first).
9. **The evaluation set** only "prints" its two numbers, so it cannot fail. Make it assert 0 wrong companies at `high` or `medium`, and at least 80 percent of the right ones there.
10. **CLI tests.** No test covers `finder-label` or `finder-precision` (or `find-companies`, if it stays). Add them to 9.6.
11. **Screen.**
    - "Stopping…" waits for `stopped`, but the stop route can return `failed`. End that state on any status that is not `running`.
    - Say how the "every code has words" test works, for example code unions in `types.ts` with `Record<Code, string>` in `finderWords.ts`.
12. **ADR-012 wording.** "No other file lists these hosts" is not true of `finderLinks.ts`. Write "no other backend file".

### The two plans, field by field

| Item | Backend plan | Screen plan | Match |
| --- | --- | --- | --- |
| Routes | meta, start, list, get, stop, candidates, watch, dismiss, undismiss (9.2) | the same nine calls (10, 11) | yes |
| Meta | families, tiers (tier1, tier2, rest), company_types, max_candidates, max_owner_lines, llm_ready, llm_reason, allowed_local_parts, owner_file_origins | uses all of them (5.2, 5.3, 7.5) | yes (role and city caps missing, should-fix 4) |
| Start body | criteria, sources {llm, watchlist}, owner_list, owner_file {name, origin, text} | the same fields (5.2, 5.3) | yes |
| Search status | running, done, stopped, failed | the same four | yes |
| Progress | stage gathering, checking, done; done; total; current_host | the same (6.2) | yes |
| Counts | 17 keys | uses 14 of them, all present | yes |
| Gap kinds | 14 | the same 14 with words | yes |
| Error kinds | abandoned, internal, config | the same | yes |
| Level | high, medium, low, not_read; rejected rows have none | the same; "rejected" badge | yes |
| Checks | right_company, city, careers, roles; passed, url, detail, seen_at | the same (7.4, 7.5, 7.8) | yes |
| Not-read codes | 9 | the same 9 | yes (`not_read_system` unmapped, should-fix 1) |
| Reject and reason codes | 3 and 7 | the same 3 and 7 | yes |
| Address | address, kind, found_as, page_kind, source_url, seen_at; 14 words in one order | the same, the same order | yes |
| Sources and origins | llm, owner_list, owner_file, watchlist, stored_job; 5 origins | the same | yes |
| Company types | Category keys | the same 8 keys with labels | yes |
| 422 strings | 8 messages | the same words in 5.2 and 9 | yes |
| 409 strings | "A company search is already running." with `running_search_id` | the same, with "Open it" | yes |
| Entry and routes | Companies header button, `/companies/find`, `/companies/find/:id` | the same | yes |
| Files and owners | Build split | section 10 | yes |

### Checked and fine

- **Sources.** No search API, no browser automation, no result page read. `finder.yaml` refuses unknown keys, so a removed switch cannot come back. The search links are built only in `finderLinks.ts`. No never-fetch or email-finder host is named in backend code today (checked).
- **Every hop.** `_admit` runs on every redirect hop and on robots.txt redirects, and `_cache_hit` re-checks `_allowed_host`. So never-fetch hosts given as `extra_denied_domains` are refused on every hop and on every cache hit. All 12 hosts pass `_DOMAIN_RE`.
- **Contact rule.** Raw-body check, hidden stays hidden, same domain, the exact 14 words, config can only remove words, created only in `extract`, nothing sent. Apart from blocking item 1, no personal, guessed or hidden address can be stored.
- **Worker.** `FinderWorker` makes a new flag for each search, so the `RunWorker` problem is gone. There are a lifespan shutdown, a startup clean-up and a stop-then-start test.
- **Board checks.** A 404 resets the failure count (`_exchange`), so probes never trip the circuit. The Lever and Ashby domain clause, and the full list read only after a 200, match the adapters' URLs. The ADR-012 point 9 robots notes still apply.
- **Migration.** `0005` has `down_revision = "0004"`, and `0004` has `down_revision = "0003"`. The migration tests upgrade to head and compare with the models, so B's `0004` test still passes after F. Partial unique indexes use the same form as `pipeline_runs`.
- **Decisions.** Owner option (a), published addresses only, drafts only. Every Lead item is followed: entry point, never-called sources, allow-list, four checks, "not relevant" remembered with undo, copy and `mailto:`, hint without note, one search at a time beside the daily run, denylist additions.

## Lead decisions on the re-check (2026-12-21)

These settle "## Re-check (2026-12-21)". Where this section and an earlier one disagree, this section wins.

- **Blocking 1 (personal data in free text).** One `clean_detail()` in `finder/verify.py` runs on the detail of all four checks and on every stored text: it drops any word with "@", phone-number runs and lines with a job-title word. Every stored page URL keeps only scheme, host and path (no query string, no fragment). Test: after a full search over the fixtures, no "@" appears in any `company_candidates` column and none in `contact_points` except the `address` column.
- **Blocking 2 (politeness across processes).** The CLI `find-companies` command is dropped from Phase 1.5. The earlier Lead decision is changed: a finder search and a job run never overlap. `start_search` answers 409 while any `pipeline_runs` row is running with a fresh heartbeat; a job run start (API and `cli run-pipeline`) answers 409 or refuses while a finder search has a fresh heartbeat. The stop route marks a search failed only when its heartbeat is stale; otherwise it sets the cancel flag, or answers 409 if this worker does not hold it. One test per refusal.
- **Should-fix items: all accepted as the re-check states.** In short: map `not_read_system` to a not-read code with its own words and keep `detected_system`; one helper `finder_refuses(host)` in `finder/client.py`, which verify.py and suggest.py call; the address re-check runs when the candidate is saved during the search, and the watch route only copies saved addresses (no network call); every limit gets a loader maximum (`contacts.max_per_company` at most 5); the other should-fix items as written.
- **Trade-off confirmed.** A company whose own site is on google.com, github.com or wikipedia.org cannot be checked by the finder. That is accepted.
- **ADR-014 and the ADR-012 additions** are written by the Lead from "## ADR text for the Lead" before Agent F starts.

Status: ready to build after the Phase 1 commit, the swipe backend (migration 0004) and the redesign, in the order in "## Build split".
