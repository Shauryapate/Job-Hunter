# Find companies: screen plan

Hallmark, new app screen inside the redesigned shell. Theme: Cobalt (palette, faces, radius and surfaces only).
Plan only. Nothing in `frontend/`, `backend/`, `docs/` or config was changed. Nothing was run. Rewritten on 2026-12-21 after the QC review, the owner's choice of option (a) (no search API) and the Lead's decisions.

This screen is built from `README.md` (the merged rules), `shell.md` and `companies.md`. Where this file and `README.md` disagree, `README.md` wins, except for the rules in section 2, which come from the project's hard rules and ADRs and beat any design choice.

**One contract.** Every route, field, status value, code and limit on this screen is the one in `docs/plans/company-finder-backend.md` section 9. This file uses the same names. If the two ever differ, the backend plan wins for the API, and this file wins for layout and words. The words for every server code are in section 7.12 and nowhere else.

- Routes (new): `/companies/find` (the criteria form and past searches) and `/companies/find/:id` (one search: progress, then results).
- Reached from: a **"Find companies" secondary button in the Companies page header** (Lead decision). No new rail row. No tab.
- Picks row: `Screen · find companies: a criteria form, then one search page with a step line and a results table where every claim shows the page it came from · states: idle, loading, starting, running, full, gaps, empty, error`
- Signature: **the proof line.** Every fact on a result row (the city, the careers page, the hiring system, the contact address) is shown together with the company page it was read from and the date. No fact comes without its source. Facts that came from an AI guess or an import are never shown as facts.

---

## 1. What the owner does here

The owner is a fresher looking for data and AI roles. He wants to find companies he has never heard of, in his cities, in his order: Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore, then Hyderabad, then the rest of India, then remote.

He picks what he wants (role family, cities or remote, maybe a company type). JobHunter collects company names from allowed sources, then checks each company on its own website:

1. Is the website real, and is it the right company?
2. Does the company's own site say it has an office in a chosen city?
3. Where is its careers page, and which hiring system does it use (so the job finder can read its jobs)?
4. Does it hire for these roles?
5. Which address does the company itself publish for job applications or general contact?

He then adds the good ones to his watchlist, opens their careers pages, copies the published address or opens it in his own mail app, and (in Phase 4) asks JobHunter for a Gmail draft that he reads and sends himself.

He will run a search now and then, not every day. A search is slow on purpose (2 seconds between requests on one site; a full search takes about 25 minutes). So he must be able to start it, leave, and come back.

---

## 2. Hard rules this screen follows (not design choices)

These come from `CLAUDE.md`, ADR-005, ADR-006, ADR-012, ADR-014 (written by the Lead from the backend plan) and the owner's decisions.

1. **No search API, no Chrome automation.** The owner chose option (a). JobHunter calls no web-search API, will not drive Chrome or run a hidden browser (ADR-005), and will not read Google, Bing or DuckDuckGo result pages. What it does instead: it shows **plain "Search in your own browser" links** (Google, LinkedIn and a few others). They open in the owner's own Chrome. He reads the results himself and pastes the companies he likes into "Your list". The app never fetches those links. The screen says this in one sentence.
2. **Polite crawling only.** robots.txt obeyed, the named `JobHunterBot` user agent, at most one request every 2 seconds per site, a cache, a few pages per site only (home, about, contact, careers). No login, no cookies.
3. **Sites that do not let us in.** A site that says no to robots, asks for a login, does not answer (a "checking your browser" page counts as not answering), or is on the never-read list: the row shows "not read" with the reason in words (section 7.12). JobHunter does nothing to get past it. The owner may open the site by hand.
4. **Published addresses only.** An address is shown only if the company itself publishes it as plain text or a `mailto:` link on its own website (same domain) or in its own job ad, and only for the role words in the allow-list (section 7.5). Each one is shown with the page it came from and the date it was seen.
   - Never a person's address. Never a guessed pattern. Never an email-finder service. Never an address from an import file: every cell with "@" in a pasted list or file is dropped and never stored.
   - **Hidden addresses are not decoded.** If a page hides its address from bots, JobHunter shows "Address hidden on the page" and the page link. The owner opens it and reads it himself.
5. **AI suggests names, nothing else.** Groq may suggest company names and a website to start from. The website is only a place to start: every check runs on that site, and a site that names a different company is rejected. Nothing Groq says is shown as a fact. No personal data goes into the prompt.
6. **The app never sends.** No "Send", no "Apply now", no "Submit". "Open in mail app" opens the owner's own mail app with the address only; he writes and sends. The Phase 4 "Draft email" makes a Gmail draft only (ADR-006).
7. **No source the research did not allow.** Sources are shown in plain groups (section 5.3): what the app reads itself, where names come from, what the owner looks up by hand, and what is never used.

---

## 3. Where the screen lives: a header button, a route of its own

**Decision (Lead): a "Find companies" button in the Companies page header, which opens its own route `/companies/find`. No tab. No new rail row.**

Why:

- The finder is a task the owner does sometimes. It ends by adding companies to the watchlist. It is not a second view of the same list, so a tab would promise a flip between two lists that is not there.
- A search runs for a long time. It needs its own address (`/companies/find/:id`) so the owner can leave, come back, or reload and still see it.
- The rail keeps nine rows. `NavLink to="/companies"` (no `end`) is already marked current on `/companies/find`, so the rail shows Companies as the current page with no new code.
- The finder feeds the watchlist and has no meaning without it. Ten rows would also take the slot `README.md` keeps for the Question Inbox.

On the Companies page header (added by Agent FF after the redesign, section 10):

```
Companies                                    [ Find companies ] [ + Add company ]
```

- "Find companies" is a router `<Link>` drawn as `.btn-secondary`, 40px, with the search icon before the words. It is not the primary.
- Placement: in the `PageHeader` `actions` slot, left of the "Add company" disclosure summary. If the header grid cannot hold both on the right (`README.md` § 13, risk 9), the fallback is the link at the left end of the results line under the toolbar. The words "Find companies" are new on that page and match no existing query.

On the finder pages, the `PageHeader` `back` slot holds "Back to companies" (`.link` with chevron-left), like Job detail and Run detail.

---

## 4. The screens at a glance

| Route | What it shows | Primary (the one filled key) |
| --- | --- | --- |
| `/companies/find` | the criteria form, then the list of past searches | "Find companies" (submit) |
| `/companies/find/:id` while running | the step line, then the results table filling in as companies are checked | none ("Stop search" is secondary) |
| `/companies/find/:id` when finished | a short summary line, the gap box if any, the results toolbar, the results table | none. Row actions are secondary or ghost |
| a row with "Draft email" open (Phase 4) | the draft panel in the row's second line | "Save as Gmail draft" |

Cobalt (the accent) marks only: the one primary, the running state (the running badge and the current step), the meter fill, the row being worked on (`accent-wash` on a row whose Why or draft panel is open), the focus ring and a link underline on hover. Confidence uses the state colours with an icon and a word. Nothing else is cobalt.

---

## 5. The criteria form (`/companies/find`)

The form's lists all come from one call: `GET /api/finder/meta` (`FinderMetaOut`). The page types no family name, no city name, no tier list and no limit.

### 5.1 Header

- `PageHeader`: `back` "Back to companies", title "Find companies", no `tags`, no `actions`.
- One plain line under the hairline, `ink-2`, max 72ch: "Pick roles and cities. JobHunter collects company names, then checks each one on its own website. It reads slowly and politely, so a search can take a while."

### 5.2 The form

One `<form>`, no card, on paper. Each group is a `<fieldset>` with a `<legend>` (`.label` look, but 14px weight 500 `ink`, since it heads a group). Groups are parted by 24px and a `rule` hairline. The form caps at 56rem.

| Group | Control | Values (field sent) | Notes |
| --- | --- | --- | --- |
| **Roles** | checkboxes, one per role family | meta `families` (`criteria.role_families`) | At least one, at most 5. Desktop: 3 columns. Phone: 1 column. |
| **Cities** | checkboxes in three groups: "Tier 1" (`TierTag` full), "Tier 2" (`TierTag` full), "Rest of India" (words only, inside a closed "Show more cities" disclosure) | meta `tiers` in its order: `tier1`, `tier2`, `rest` (`criteria.cities`) | The groups and the cities keep the server's order (tier 1 in the owner's order, not A to Z; the rest A to Z). Tier 1 and Tier 2 each have a quiet "All in tier 1" / "All in tier 2" ghost button that ticks its boxes (`aria-describedby` the group legend). At most 12 cities. |
| **Remote** | one checkbox "Remote-first companies in India" | `criteria.remote` | After the cities. A city or Remote is needed. With Remote, the city check becomes "remote, India" from the careers page or the company's board. |
| **Company type (optional)** | native `<select>` in `.select-wrap`, label "Company type (optional)" | "Any" plus meta `company_types`, with the labels in section 7.12 (`criteria.company_type`, null for Any) | Helper line, `muted`: "Used to steer name ideas. A type is never checked, so it shows as a suggestion." |
| **Where to look** | see 5.3 | | |
| **How many** | none | | One `muted` line from meta: "Checks up to {max_candidates} companies per search." |

Submit row: "Find companies" (`.btn-primary`, 40px, search icon that becomes a spinner with `aria-busy` while the start request runs). Beside it, `muted`: "You can leave this page while it runs."

Validation (the same rules the server checks, with the same words as its 422 messages): the Roles, Cities and "Where the names come from" fieldsets each keep a `.field-msg` line. On submit with a group empty, the line says "Pick at least one role.", "Pick at least one city or Remote." or "Pick at least one place to get names from." in `error` with a cross-circle icon, and focus moves to the first control of that group. The form is not sent. A 422 from the server is shown in the same `.field-msg` of its group, or in the `ErrorBox` (section 8) when it names no group.

### 5.3 "Where to look" (sources, shown plainly)

The owner must see in plain words what the app will read and what it will not. Four blocks inside the fieldset, each a short heading line (14px, 500) and a ruled list.

**A. JobHunter checks these itself** (always on, not checkboxes):

| Line | Plain words on screen |
| --- | --- |
| The company's own website | "Reads the home, about, contact and careers pages of each company. Obeys robots.txt and waits 2 seconds between pages." |
| Greenhouse, Lever and Ashby boards | "Tries up to 3 board names per company on these official job feeds. A match also lets the job finder read its jobs." |
| Jobs already found | "Companies that posted a matching job the job finder already found." |

**B. Where the names come from** (at least one; the fields in `SearchStartIn`):

| Control | Default | Plain words | Field |
| --- | --- | --- | --- |
| "AI name ideas (Groq)" checkbox | on when meta `llm_ready` | "Groq suggests company names for these roles and cities. Names only. Each one is checked on the company's own site. Very new startups may be missing." | `sources.llm`. When `llm_ready` is false: the box is off and disabled, with the `llm_reason` line from section 7.12. |
| "Your list" textarea, 6 rows, `font-body` | empty | "Company names or website links you found yourself, one per line. CSV text works too (name, website, city). Any cell with an email address is dropped and never stored." | `owner_list`; at most meta `max_owner_lines` lines |
| "A file you exported by hand" file input, label "List file (CSV)", plus a select "Where is this file from?" | none | "A CSV you made yourself from Wikidata, OpenStreetMap (overpass-turbo), the MCA company list or a GitHub search. Only the name, website and city columns are read. Any cell with an email address is dropped and never stored." | `owner_file` = `{name, origin, text}`. The browser reads the file (`FileReader`, text only) and sends its text with the start request. The select lists meta `owner_file_origins` (labels in 7.12). After choosing: the file name in mono and "{n} lines", counted in the browser. More lines than `max_owner_lines`: the `.field-msg` says "Your file has more than {n} lines." and the form is not sent. There is no upload route and no server dry read. |
| "Re-check your watchlist" checkbox | off | "Check your own watchlist companies in these cities again. Useful to fill in careers pages and addresses." | `sources.watchlist` |

**C. Search in your own browser** (links, not checkboxes):

One line: "JobHunter does not read search engines or these sites by itself. These links open them in your own browser with your choices filled in. Copy any companies you like into Your list."

A ruled list of `ExternalLink` text links, one set per ticked city (the first ticked city shows; a "Show all cities" disclosure lists the rest):

- "Search Google for {family} companies in {city}"
- "Search LinkedIn for {family} companies in {city}"
- "Wikipedia: companies based in {city}"
- "Wikidata query for companies in {city}" (the owner presses Run and downloads the CSV)
- "OpenStreetMap offices in {city} (overpass-turbo)", with the credit line "© OpenStreetMap contributors, ODbL" under it
- "GitHub organisations in {city}"

With Remote ticked, one more set with "remote-first {family} companies in India" in place of the city.

The page builds these links itself, from fixed templates in `frontend/src/pages/finderLinks.ts`, filled with `encodeURIComponent` of the family labels and city names that meta returned. The server builds no link and fetches none. All open with `target="_blank"` and `rel="noopener noreferrer"` through the `safeHttpUrl` guard.

**D. Never used** (a closed `<details>`, summary "What JobHunter never uses", `.btn-ghost` look):

"Search engines and their result pages (Google, Bing, DuckDuckGo) and any search API, LinkedIn, Crunchbase, Tracxn, the Wikidata, OpenStreetMap, MCA, GitHub and Wikipedia servers by robot, and any email-finder service. Their rules forbid robots, or they need a login or a paid plan."

### 5.4 Past searches (under the form)

- `h2` "Past searches" (display 19.2px).
- `.table .table-hover`: Started (the only link, `.link`, to `/companies/find/:id`, `formatIstParts`), Looked for (one flat sentence from `criteria` and the meta labels: "AI/ML Engineer, Data Scientist in Ahmedabad, Pune"), Status (`Badge` with the status word from 7.12), Result (one flat sentence from `counts`: "{companies} companies, {careers_pages} with a careers page, {with_address} with an address").
- The rows are what `GET /api/finder/searches` returns (the latest ones, as many as `limits.recent_searches` in config). No pager.
- A running search sits on top with `.is-current`.

### 5.5 Desktop wireframe, 1280 wide (rail 232, content 984)

```
+----------+------------------------------------------------------------------------------------------+
|JobHunter |  < Back to companies                                                                     |
|          |  Find companies                                                                          |
| Today    |  ----------------------------------------------------------------------------------------|
| Jobs     |  Pick roles and cities. JobHunter collects company names, then checks each one on its   |
| Tracker  |  own website. It reads slowly and politely, so a search can take a while.               |
| -------- |                                                                                          |
|>Companies|  Roles                                                                                   |
| Runs     |  [x] AI/ML Engineer        [x] GenAI/LLM Engineer     [ ] Data Scientist                 |
| -------- |  [ ] Data Analyst          [ ] Data Engineer                                             |
| Resume   |  ----------------------------------------------------------------------------------------|
| Analytics|  Cities                                                                                  |
| Coach    |  [1] Tier 1                                                     All in tier 1            |
|          |  [x] Ahmedabad  [x] Gandhinagar  [x] GIFT City  [ ] Pune  [ ] Bangalore                  |
|          |  [2] Tier 2                                                     All in tier 2            |
|          |  [ ] Hyderabad                                                                           |
|          |  > Show more cities (Rest of India)                                                      |
|          |  [ ] Remote-first companies in India                                                     |
|          |  ----------------------------------------------------------------------------------------|
|          |  Company type (optional)                                                                 |
|          |  [ Any                         v]                                                        |
|          |  Used to steer name ideas. A type is never checked, so it shows as a suggestion.         |
|          |  ----------------------------------------------------------------------------------------|
|          |  Where to look                                                                           |
|          |  JobHunter checks these itself                                                           |
|          |    The company's own website    Reads the home, about, contact and careers pages ...     |
|          |    Greenhouse, Lever, Ashby     Tries up to 3 board names per company ...                |
|          |    Jobs already found           Companies that posted a matching job ...                 |
|          |  Where the names come from                                                               |
|          |    [x] AI name ideas (Groq)     Names only. Each one is checked on the company's site.  |
|          |    Your list                    [ textarea, one name or link per line ............ ]    |
|          |    List file (CSV)              [ Choose file ]  Where is this file from? [ Wikidata v] |
|          |    [ ] Re-check your watchlist                                                           |
|          |  Search in your own browser                                                              |
|          |    Search Google for AI/ML Engineer companies in Ahmedabad  ->                           |
|          |    Search LinkedIn for AI/ML Engineer companies in Ahmedabad  ->                         |
|          |    Wikipedia: companies based in Ahmedabad  ->                                           |
|          |    OpenStreetMap offices in Ahmedabad (overpass-turbo)  ->   (c) OSM contributors, ODbL  |
|          |    > Show all cities                                                                     |
|          |  > What JobHunter never uses                                                             |
|          |  Checks up to n companies per search.                                                    |
|          |                                                                                          |
|          |  [[ (o) Find companies ]]   You can leave this page while it runs.                      |
|          |                                                                                          |
|          |  Past searches                                                                           |
|          |  Started                 Looked for                          Status      Result          |
|          |  ----------------------------------------------------------------------------------------|
|          |  <date, time IST>        <roles> in <cities>                 (v) done    n companies ... |
| Settings |  ----------------------------------------------------------------------------------------|
+----------+------------------------------------------------------------------------------------------+
[[ x ]] filled cobalt   [ x ] outlined   ->  external link icon   [1] [2] TierTag   n = a count from the server
```

### 5.6 Phone wireframe, 390 wide

```
+--------------------------------------+
| [=] JobHunter                        |
+--------------------------------------+
| < Back to companies                  |
| Find companies                       |
| ------------------------------------ |
| Pick roles and cities. JobHunter     |
| collects company names, then checks  |
| each one on its own website. ...     |
|                                      |
| Roles                                |
| [x] AI/ML Engineer                   |
| [x] GenAI/LLM Engineer               |
| [ ] Data Scientist                   |
| [ ] Data Analyst                     |
| [ ] Data Engineer                    |
| ------------------------------------ |
| Cities                               |
| [1] Tier 1           All in tier 1   |
| [x] Ahmedabad    [x] Gandhinagar     |
| [x] GIFT City    [ ] Pune            |
| [ ] Bangalore                        |
| [2] Tier 2           All in tier 2   |
| [ ] Hyderabad                        |
| > Show more cities (Rest of India)   |
| [ ] Remote-first companies in India  |
| ------------------------------------ |
| Company type (optional)              |
| [ Any                             v] |
| ------------------------------------ |
| Where to look                        |
| ... the same four blocks, stacked,   |
| one item per line                    |
| ------------------------------------ |
| [[      (o) Find companies       ]]  |
| You can leave this page while it     |
| runs.                                |
+--------------------------------------+
```

Checkbox rows are 44px tall on a phone. City boxes sit in two columns; every other group is one column.

---

## 6. The search page while it runs (`/companies/find/:id`, status `running`)

The page polls `GET /api/finder/searches/{id}` and `GET /api/finder/searches/{id}/candidates` every 3 seconds while the status is `running` (the same pattern as Run detail).

### 6.1 Header

- `PageHeader`: `back` "Back to companies", title "Find companies", `tags` = `Badge tone="blue" icon="spinner"` "running", `meta` = one flat sentence: "Started 21 Dec 2026, 3:10 pm IST. AI/ML Engineer, GenAI/LLM Engineer in Ahmedabad, Gandhinagar, GIFT City." (from `started_at` and `criteria`; the date is a sample of the format).
- `actions`: "Stop search" (`.btn-secondary`, pause icon). No confirm: stopping keeps every result found so far. On press it calls `POST /api/finder/searches/{id}/stop`; the button then reads "Stopping…", disabled, until the poll returns `stopped`. Then the badge reads "stopped" and the gap box shows "Stopped by you. n names were not checked."

### 6.2 The step line (this screen's progress view)

A `<ol>` of four ruled steps across the page on desktop (one row, hairlines between, like `.strip`), stacked on a phone. Each step: a state icon, the step name, and one line of counts. Every number comes from `counts` or `progress`.

| Step | Counts line | Fields |
| --- | --- | --- |
| 1. Collect names | "{names} names: {from_llm} from Groq, {from_owner_list} from your list, {from_owner_file} from your file, {from_watchlist} from your watchlist, {from_stored_jobs} from jobs already found" (parts that are 0 are left out) | `counts.names`, `counts.from_*` |
| 2. Check websites | "{checked} of {total} checked, {not_read} not read" | `counts.checked`, `progress.total`, `counts.not_read` |
| 3. Find careers pages | "{careers_pages} careers pages, {boards} on Greenhouse, Lever or Ashby" | `counts.careers_pages`, `counts.boards` |
| 4. Find published addresses | "{addresses} addresses found" | `counts.addresses` |

- Step states, from `progress.stage`: `gathering`: step 1 current, the rest waiting. `checking`: step 1 done; step 2 current (the spinner, the only cobalt in the line); steps 3 and 4 show their counts as they grow, with the waiting icon, because they happen inside the same check of each company. `done`: all done. A step part that did not run shows the skipped icon (slash-circle, `muted`) with its gap words, for example "Skipped: Groq's daily limit for name ideas is used up." (gap `llm_daily_limit`).
- Under the steps: a 6px meter for "{done} of {total} companies checked" (`progress.done`, `progress.total`; `paper-3` track, `accent` fill, `aria-hidden`; the words beside it carry the meaning). Only shown once `progress.total` is more than 0.
- The running notice, one element with `role="status"` (the page's only one), `accent-wash`, 8px radius: "Now reading {current_host}. JobHunter waits 2 seconds between pages on one site. You can leave this page; the search keeps going." (`progress.current_host` is a host and path, never a query string; when it is null the first sentence is left out.) The notice changes at most once per poll.
- No time estimate is shown. The page never guesses one.

### 6.3 Results fill in while it runs

The results table (section 7) is shown under the step line from the first checked company. Rows appear as companies finish. The row with status `checking` shows its name, `.is-current`, and "Checking…" in the Confidence cell. The toolbar is hidden while running; the results line reads "{n} companies checked so far."

### 6.4 Desktop wireframe, running

```
|  < Back to companies                                                                         |
|  Find companies  (*) running                                                 [ || Stop search ]|
|  Started <date, time IST>. AI/ML Engineer, GenAI/LLM Engineer in Ahmedabad, Gandhinagar.     |
|  --------------------------------------------------------------------------------------------|
|  (v) 1 Collect names    | (*) 2 Check websites  | ( ) 3 Careers pages   | ( ) 4 Addresses     |
|  n names: n from Groq,  |  n of n checked,      |  n careers pages,     |  n addresses found  |
|  n from your list       |  n not read           |  n on Greenhouse ...  |                     |
|  [############..........................]  n of n companies checked                          |
|  +------------------------------------------------------------------------------------------+|
|  | Now reading company-a.example/contact. JobHunter waits 2 seconds between pages on one    ||
|  | site. You can leave this page; the search keeps going.                                   ||
|  +------------------------------------------------------------------------------------------+|
|  n companies checked so far.                                                                 |
|  Company              City           Careers            Contact            Confidence        |
|  --------------------------------------------------------------------------------------------|
|  Company A ...  (the full result row, section 7)                                             |
|  --------------------------------------------------------------------------------------------|
|  Company B                                                                 Checking…   (wash)|
|  --------------------------------------------------------------------------------------------|
(*) spinner, cobalt     (v) done     ( ) waiting     [####....] meter, cobalt fill
```

### 6.5 Phone, running

```
| < Back to companies                  |
| Find companies  (*) running          |
| Started <date, time IST>. AI/ML      |
| Engineer in Ahmedabad, Gandhinagar.  |
| [ || Stop search ]                   |
| ------------------------------------ |
| (v) 1 Collect names                  |
|     n names: n from Groq, n from     |
|     your list                        |
| (*) 2 Check websites                 |
|     n of n checked, n not read       |
| ( ) 3 Careers pages                  |
| ( ) 4 Addresses                      |
| [##########.....................]    |
| n of n companies checked             |
| +----------------------------------+ |
| | Now reading company-a.example/   | |
| | contact. JobHunter waits 2 ...   | |
| +----------------------------------+ |
| n companies checked so far.          |
| ... result blocks (section 7.9)      |
```

---

## 7. The results (`/companies/find/:id`, status `done`, `stopped` or `failed`)

### 7.1 Header and summary

- `PageHeader` as in 6.1, `tags` = the status `Badge` (words and icons in 7.12: done, stopped, failed). `actions` = "New search" (`.btn-secondary`, a `<Link>` to `/companies/find` with the same criteria filled in through router state).
- The step line shrinks to one flat summary sentence under the hairline, from `counts`: "{companies} companies found. {in_city} with an office in your cities, {careers_pages} with a careers page, {with_address} with a published address."
- When `gaps` is not empty: the gap box (section 8, "Gaps").

### 7.2 Results toolbar

`<form role="search">` per `README.md` § 15, one row on desktop, labels above:

| Control | Label | Values |
| --- | --- | --- |
| select | City | "All your cities" plus each chosen city in the owner's order, and "Remote" when chosen |
| select | Confidence | Any, high, medium, low, not read |
| checkbox | Only with an address | |
| checkbox | Hide ones on my watchlist | |

Filters apply on change, to the rows already loaded (a search holds at most `max_candidates`, so the page filters in memory; no new call). A set filter shows `data-active`.

Results line, `muted`, `text-label`: "Showing {n} of {n}." Then, only when there are some, two ghost toggle buttons (`aria-pressed`):

- "{n} marked not relevant. Show them" (rows with `dismissed = true`);
- "{n} were not the right company or not a real company site. Show them" (rows with status `rejected`).

Both kinds are hidden by default. A shown rejected row has no "Add to watchlist"; its Confidence cell shows the reject words (7.12), so a name mismatch is never drawn as a company.

### 7.3 Order

The server returns the rows in their order: the owner's city order (the chosen city that passed the city check), then remote, then confidence (high, medium, low, not read), then name; rejected rows last. The page keeps that order. Sorting by column is Later.

### 7.4 The results table

`.table .table-sticky .table-hover` in a `.table-wrap`. One `<tbody>` per company: the main row, plus a second full-width row when "Why" or "Draft email" is open. Explicit roles (`table`, `rowgroup`, `row`, `columnheader`, `cell`) because the rows restack.

| # | Head | Width (wide) | Cell content (fields of `CandidateOut`) |
| --- | --- | --- | --- |
| 1 | Company | flexible, at least 13rem | Line 1: `name`, body 500, 16px, `ink`. Line 2: `website` as an `ExternalLink` whose words are `domain` (**Open website**). Line 3, `muted`: `type_hint` as `.chip` with the type label, followed by "suggested"; then "Found via" and the source words from 7.12 (`sources[].source`, and `sources[].origin` for a file: "your file (Wikidata)"); then `attribution` when set ("© OpenStreetMap contributors, ODbL"). |
| 2 | City | 10rem | **The city check** (`checks` key `city`). Passed: `city` with `TierTag compact` before it (or "Remote, India" when `remote`). Line 2, `muted`: "from" + an `ExternalLink` to the check's `url`, words = its path (`/contact`), then `seen_at`. Not passed: "Not on its site" (`muted`, dashed-circle), and with reason `other_city_only` one more `muted` line: "Its site names {cities_found}." A city from Groq or an import is never shown here. |
| 3 | Careers | 11rem | Line 1: `careers_url` as `ExternalLink` "Careers page" (**Open careers page**) or "No careers page found" (`muted`). Line 2: `ats` as `.chip` (`lever`) with "board: {ats_token}" in mono when a board is confirmed; or "custom page" in `muted`; or "{detected_system}, read by hand" for a not-read system. Line 3, `muted`: "{open_jobs} open jobs, {matching_jobs} match your roles" when a board was read. |
| 4 | Contact | 14rem | **The proof line for the address.** Line 1: the first of `addresses`, `ink`, selectable, `overflow-wrap: anywhere`. Line 2, `muted`: "from" + `ExternalLink` to its `source_url` (its path, or "job ad" for `page_kind = job_ad`), then `seen_at`. Line 3: "Copy address" (`.btn-ghost .btn-sm`, copy icon) and "Open in mail app" (`.link`, a `mailto:` link with the address only), each `aria-describedby` the company name cell. More addresses: "{n} more" opens the Why row. `hidden_address_url` set and no address: "Address hidden on the page" (`muted`, eye-off icon) and that page link. None: "No published address" (`muted`) and, if `contact_page_url` is set, its link. |
| 5 | Confidence | 8rem | Line 1: `Badge` with the `level` words from 7.12 (high, medium, low, not read). For `not_read`, one `muted` line under it with the `not_read_reason` words. For status `rejected`: `Badge` "rejected" with the `reject_reason` words. Line 2, `muted`, tabular: "{checks_passed} of 4 checks" (not for rejected rows). Line 3: "Why" (`.btn-ghost .btn-sm`, chevron-down, `aria-expanded`, `aria-controls` the second row). |
| 6 | Actions (head visually hidden) | 10rem | See 7.6. |

Rows: content-driven height, 12px block padding, 16px column gap, at least 44px. Hover `paper-2` (mouse only). The row whose second row is open takes `accent-wash` (`.is-current`). Rows are not clickable as a whole: they hold several links.

### 7.5 How confidence is worked out (shown in the Why row)

Four pass or fail checks (Lead decision). Each passes only on evidence from the company's own site or its own confirmed job board. Nothing from Groq or an import counts as evidence. The rules are the backend plan's section 4.5; this is the screen's plain summary.

| Check (key) | Passes when | Evidence shown |
| --- | --- | --- |
| Right company (`right_company`) | its own home, about or contact page names the company | the page link and the matched name |
| Office in your city (`city`) | its own pages show an address in a chosen city, or a job on its own confirmed board is in that city | the page link and the address line (only the line with the city or PIN code) |
| Careers page (`careers`) | a careers page on its own domain, a careers link to a hiring system, or a Greenhouse, Lever or Ashby board that is tied to the company (a Greenhouse board whose name matches and whose job links are on the company's domain or that lists a job in India; a Lever or Ashby board only when a job links to the company's domain) | the page or board link |
| Hires for these roles (`roles`) | an open job on its board or careers page matches a chosen role, or its careers page names those roles | up to 3 job titles, or the line of text |

- **high**: all four pass. **medium**: right company and city pass, and one of the other two does not. **low**: the site was read but fewer checks passed. **not read**: the site could not be read (the reason is shown).
- No score number is shown beyond "n of 4 checks". The words come from the checks, not from a model.

"Addresses JobHunter keeps" (shown in the Why row, from meta `allowed_local_parts`, in its order): careers, jobs, job, hiring, recruit, recruitment, recruiting, talent, hr, people, internships, info, contact, hello. An address whose part before `@` is not exactly one of these is never stored (it may be a person). The domain after `@` must be the company's domain. The screen offers no way to add a word: adding one is a code change with the Lead's yes. The owner may only switch words off in `config/finder.yaml`.

### 7.6 Row actions

| Action | Control | Shown when | What it does |
| --- | --- | --- | --- |
| Add to watchlist | `.btn-secondary .btn-sm`, plus icon | status `checked`, `company_id` is null | `POST /api/finder/candidates/{id}/watch`. While the request runs: spinner, disabled. After 201: the cell shows "On watchlist" (`Badge tone="green" icon="eye"`) and "Open in Companies" (`.link` to `/companies`). A 409 (already watched) gives the same "On watchlist" state. |
| (already on watchlist) | text | `company_id` is set | "On watchlist" and "Open in Companies". No add button. |
| Open website | the domain link in the Company cell | when a safe link | new tab |
| Open careers page | the "Careers page" link in the Careers cell | when found | new tab |
| Copy address | the ghost button in the Contact cell | when an address was found | Copies the address. The button words change to "Copied" for 2 seconds (the button keeps its width). If the browser refuses: the address text is selected and the line says "Press Ctrl+C to copy." |
| Open in mail app | the `mailto:` link in the Contact cell | when an address was found | Opens the owner's own mail app with the address only (no subject, no body). He writes and sends. |
| Not relevant | `.btn-ghost .btn-sm` | `dismissed` is false | `POST /api/finder/candidates/{id}/dismiss`. Hides the row; later searches leave this company out. The shared `UndoStrip` shows "{name} marked not relevant." with "Undo" (`POST .../undismiss`). |
| Mark relevant again | `.btn-ghost .btn-sm` | `dismissed` is true (seen through "Show them") | `POST /api/finder/candidates/{id}/undismiss`. |
| Draft email (Phase 4) | `.btn-secondary .btn-sm`, envelope icon | Phase 4 only: Gmail is connected **and** the row has a published address | See 7.7. **Not built before Phase 4** (README rule 9). No placeholder, no disabled button before then. |

Every button keeps its bare words as its name and gets `aria-describedby` pointing at the company name cell. Each control has a 44px hit target.

### 7.7 Draft email (Phase 4, place kept)

Opens in the row's second line, on `accent-wash`, like the Companies Edit row.

- Heading line (14px, 500): "Draft an email to careers@company-a.example". Under it, `muted`: "from /careers, seen <date>". The To address is read-only and is always the published one.
- Fields: "Subject" (input), "Message" (textarea, 10 rows), written by the AI from the owner's checked resume facts and the company's careers page. The truth guard applies. Under the message, `muted`: "Written from your resume facts. Read it before you send it."
- "Attach my resume (PDF)" checkbox, on, when a Phase 4 resume exists.
- Buttons: "Save as Gmail draft" (`.btn-primary`) and "Cancel" (`.btn-secondary`). No "Send" anywhere.
- After saving: `Badge tone="green"` "draft saved" and "It is in your Gmail drafts. Open Gmail, read it, and send it yourself." with `ExternalLink` "Open Gmail drafts". A second draft for the same company needs "Draft again" (ghost).
- One company at a time. No "draft all" button.

### 7.8 The Why row

A full-width second row (`.well` inside the row, `paper-2`), opened by "Why":

```
Checks                                         Pages read
(v) Right company     "Company A" on /about    /  /about  /contact  /careers
(v) Office in city    "Ahmedabad, Gujarat 380015" on /contact, seen <date>
(v) Careers page      lever board "companya" (apply links on company-a.example)
(x) Hires for roles   no open job matches AI/ML Engineer or GenAI/LLM Engineer today
Addresses             careers@company-a.example (from /careers), info@company-a.example (from /contact)
Found via             Groq idea                     Addresses JobHunter keeps: careers, jobs, ...
Notes                 (the reason words from 7.12, one line each)
To stop JobHunter reading a site, add its domain to http.extra_denied_domains in config/sources.yaml.
```

- Checks: the four `checks`, each with its icon (state colours), `detail` and `url`. A check with no `detail` shows only its page link.
- Pages read: `pages_read`, each a path link; one that was not read shows its outcome words (7.12) after it.
- Notes: each of `reasons` with its words and its `url`.

### 7.9 Three layouts by the table's own width (container queries in `CompanyFinderPage.css`)

| Box width | Layout |
| --- | --- |
| 68rem and up | **Wide.** Six columns on one line. |
| 44rem to 68rem | **Mid** (the common desktop at 1280). Five columns (Company, City, Careers, Contact, Confidence). The actions drop to their own line at the bottom of the row, right-aligned. |
| under 44rem | **Phone.** Each company is a labelled block (labels from `data-label` and CSS): name, then the website; City, Careers, Contact and Confidence as labelled lines; the actions wrapped in one row at 44px. The head row is visually hidden, not removed. |

### 7.10 Desktop wireframe, done (1280, mid layout)

```
|  < Back to companies                                                                         |
|  Find companies  (v) done                                                     [ New search ]  |
|  Started <date, time IST>. AI/ML Engineer, GenAI/LLM Engineer in Ahmedabad, Gandhinagar.     |
|  --------------------------------------------------------------------------------------------|
|  n companies found. n with an office in your cities, n with a careers page, n with an address.|
|  City              Confidence                                                                 |
|  [All your cities v] [Any          v]   [ ] Only with an address   [ ] Hide ones on my watchlist|
|  Showing n of n.  n marked not relevant. Show them                                            |
|  Company                   City             Careers              Contact                Confidence|
|  --------------------------------------------------------------------------------------------|
|  Company A                 [1] Ahmedabad    Careers page ->      careers@company-a.example (v) high|
|  company-a.example ->      from /contact -> [lever] board:       from /careers ->       4 of 4   |
|  [AI startup] suggested    <date>           companya             <date>                 Why v    |
|  Found via Groq idea                        n open, n match      Copy address  Open in mail app |
|                                          [ + Add to watchlist ]  Not relevant                  |
|  --------------------------------------------------------------------------------------------|
|  Company B                 [1] Gandhinagar  Careers page ->      Address hidden on the  (!) medium|
|  company-b.example ->      from /about ->   custom page          page. /contact ->      3 of 4   |
|  Found via your list       <date>                                                       Why v    |
|                             (eye) On watchlist  Open in Companies   Not relevant                 |
|  --------------------------------------------------------------------------------------------|
|  Company C                 Not on its site  No careers page      No published address  (!) not read|
|  company-c.example ->                       found                                       Site not |
|  Found via Groq idea                                                                    answering|
|                                                                                         0 of 4   |
|                                          [ + Add to watchlist ]  Not relevant                  |
|  --------------------------------------------------------------------------------------------|
Company A, B, C and the .example domains are placeholders. Every n and <date> comes from the server.
```

### 7.11 Phone wireframe, done (390)

```
| Find companies  (v) done             |
| [ New search ]                       |
| ------------------------------------ |
| n companies found. n with an office  |
| in your cities, n with a careers     |
| page, n with an address.             |
| City              Confidence         |
| [All your citi v] [Any            v] |
| [ ] Only with an address             |
| [ ] Hide ones on my watchlist        |
| Showing n of n.                      |
| ------------------------------------ |
| Company A                            |
| company-a.example ->                 |
| [AI startup] suggested               |
| City        [1] Ahmedabad            |
|             from /contact, <date>    |
| Careers     Careers page ->          |
|             [lever] board: companya  |
| Contact     careers@company-a.example|
|             from /careers, <date>    |
|             [ Copy address ]         |
|             Open in mail app         |
| Confidence  (v) high, 4 of 4 checks  |
|             [ Why v ]                |
| [ + Add to watchlist ] [Not relevant]|
| ------------------------------------ |
| Company C                            |
| company-c.example ->                 |
| City        Not on its site          |
| Careers     No careers page found    |
| Contact     No published address     |
| Confidence  (!) not read             |
|             Site not answering       |
|             0 of 4 checks            |
| [ + Add to watchlist ] [Not relevant]|
+--------------------------------------+
```

### 7.12 Words for every server code (`frontend/src/pages/finderWords.ts`)

The backend sends codes only (backend plan section 9.3). This table is the one place for their words. A test checks that every code in the backend's lists has words here.

**Search status** (`Badge`):

| Code | Words | Badge |
| --- | --- | --- |
| `running` | running | blue, spinner |
| `done` | done | green, check-circle |
| `stopped` | stopped | slate, pause |
| `failed` | failed | red, cross-circle |

**Level** (`Badge`): `high` "high" (green, check-circle); `medium` "medium" (amber, alert-triangle); `low` "low" (slate, dashed-circle); `not_read` "not read" (amber, alert-triangle). Rejected rows: "rejected" (slate, cross-circle).

**Not-read reasons** (`not_read_reason`, and the outcomes in `pages_read`):

| Code | Words |
| --- | --- |
| `robots_blocked` | robots.txt asks robots not to read it |
| `no_entry` | The site did not let our robot in (it may need a login) |
| `site_not_answering` | Site not answering |
| `denylisted` | On the never-read list |
| `not_public` | Not a public website |
| `page_missing` | The page is missing or cannot be read |
| `needs_browser` | The site shows its pages only with JavaScript |
| `no_site` | No website found |
| `internal` | Something went wrong while reading it |

**Reject reasons:** `name_mismatch` "The site names a different company."; `parked` "The domain is parked or for sale."; `not_company_site` "A social, directory or hosting site, not the company's own site."

**Reasons (Notes):** `redirect_other_domain` "Its website moved to another domain."; `other_city_only` "Its site names other cities only."; `board_not_tied` "A job board with this name exists, but nothing ties it to this company."; `hidden_email_on_page` "Address hidden on the page."; `not_read_system` "Its careers page is on a system JobHunter does not read. Open it by hand."; `no_careers_page` "No careers page found."; `no_matching_jobs` "No open job matches your roles today."

**Gaps** (the gap box, section 8; `{count}` and `{limit}` from the gap):

| Kind | Words |
| --- | --- |
| `stopped_by_owner` | Stopped by you. {count} names were not checked. |
| `app_shutdown` | The app stopped. {count} names were not checked. |
| `time_limit` | Time limit reached ({limit} minutes). {count} names were not checked. |
| `page_limit` | Page limit for one search reached. {count} names were not checked. |
| `candidate_limit` | Only the first {limit} names were checked. {count} more were left out. |
| `llm_off` | AI name ideas are switched off in config/finder.yaml. |
| `llm_no_key` | AI name ideas need the Groq key. See Settings. |
| `llm_daily_limit` | Groq's daily limit for name ideas is used up. |
| `llm_failed` | Groq did not answer. The other sources were used. |
| `llm_city_cap` | AI name ideas were asked for the first cities only. {count} cities were left out. |
| `not_read` | {count} sites were not read. Open them by hand from the rows marked not read. |
| `rows_unreadable` | {count} lines in your list or file had no name or website. |
| `email_cells_dropped` | {count} cells with an email address were dropped from your list or file. They are never stored. |
| `skipped_not_relevant` | {count} companies you marked not relevant were left out. |

**Failed search errors** (`errors[].kind`): `abandoned` "The app stopped before this search ended."; `internal` "Something went wrong in the search. The log has the details."; `config` "config/finder.yaml is missing or invalid."

**Groq box** (`llm_reason`): `off` "AI name ideas are switched off in config/finder.yaml."; `no_key` "Add the Groq key first. See Settings."; `daily_limit` "Groq's daily limit for name ideas is used up. Try again tomorrow."

**Sources** ("Found via"): `llm` "Groq idea"; `owner_list` "your list"; `owner_file` "your file ({origin})"; `watchlist` "your watchlist"; `stored_job` "a job already found". File origins: `wikidata` "Wikidata", `openstreetmap` "OpenStreetMap", `mca` "MCA", `github` "GitHub", `other` "other".

**Company types:** `product` "Product company", `ai_startup` "AI startup", `analytics` "Analytics firm", `consulting` "Consulting", `gcc` "Global capability centre (GCC)", `gift_city_fintech` "GIFT City fintech", `remote_first` "Remote-first", `gujarat_tech` "Gujarat tech".

---

## 8. States

| State | When | How it is drawn |
| --- | --- | --- |
| **Idle** | `/companies/find` | The form (section 5) and Past searches. No past searches: `Empty` "No searches yet." with hint "Pick roles and cities above, then press Find companies." |
| **Loading** | first load of meta, or of a search | `Loading what="search"` (`role="status"`, "Loading search…") plus a still `Skeleton`: the step line's four cells and 4 result rows. Fades in after 200ms. On the form, the checkbox groups show skeleton bars until meta arrives; the submit stays disabled. |
| **Starting** | the start request is in flight | "Find companies" disabled with its spinner, `aria-busy`. Fields stay as typed. |
| **Running** | status `running` | Section 6. One `role="status"`: the running notice. A job run going at the same time does not block a search (Lead decision). |
| **Full** | status `done`, no gaps | Section 7. |
| **Gaps** | status `done` or `stopped` with one or more `gaps` | The results as in Full. Under the summary sentence, one `.well` with an alert-triangle in `warn` and one flat line per gap, with the words from 7.12 (for example "Time limit reached (40 minutes). 6 names were not checked."). The badge keeps the status word ("done" or "stopped"); there is no "partial" badge. No retry button for sites that were not read, ever. "Check the rest" is Later. |
| **Empty** | finished, no row with status `checked` | No table. `Empty` "No companies found for these choices." with hint "Try more cities or another role, add names in Your list, or use the Search in your own browser links on the form." and `action` = "New search" (secondary). Then the gap box if there are gaps. |
| **Error, start** | the start request failed | `ErrorBox` under the submit row with the server's message. A 409 shows "A company search is already running." with "Open it" (`.link` to `/companies/find/{running_search_id}`). The form keeps every value. |
| **Error, load** | the search page cannot load | `ErrorBox` under the header. No table. |
| **Error, failed search** | status `failed` | Header `Badge` "failed". `ErrorBox` with the words of `errors[].kind` (7.12). Any rows checked before the failure are shown below it. |
| **Row errors** | Add to watchlist, Not relevant or Mark relevant again failed | One `role="alert"` line above the table with the message (like Companies `actionError`). The row stays as it was. |
| **Copy failed** | the clipboard refused | In the row: the address is selected and "Press Ctrl+C to copy." in `muted`. Not an alert. |

One `role="status"` at a time (loading, or the running notice). One `role="alert"` at a time.

---

## 9. Words (new strings, all on the owner list)

Page: "Find companies", "Back to companies", the intro line in 5.1, "Roles", "Cities", "Tier 1", "Tier 2", "Rest of India", "Show more cities", "All in tier 1", "All in tier 2", "Remote-first companies in India", "Company type (optional)", "Any", the helper line in 5.2, "Where to look", every source line in 5.3, "Your list", "List file (CSV)", "Where is this file from?", "{n} lines", "Re-check your watchlist", "Search in your own browser", the link words in 5.3 C, "Show all cities", "What JobHunter never uses", "Checks up to {n} companies per search.", "Find companies" (submit), "You can leave this page while it runs.", "Past searches", "Pick at least one role.", "Pick at least one city or Remote.", "Pick at least one place to get names from.", "Your list has more than {n} lines.", "Your file has more than {n} lines.".

Running: "Stop search", "Stopping…", the four step names and count lines, the running notice, "{n} of {n} companies checked", "{n} companies checked so far.", "Checking…".

Results: "New search", the summary sentence, "City", "Confidence", "All your cities", "Remote", "Only with an address", "Hide ones on my watchlist", "Showing n of n.", "marked not relevant. Show them", "were not the right company or not a real company site. Show them", column heads "Company", "City", "Careers", "Contact", "Confidence", "Actions" (hidden), "Found via …", "suggested", "from", "Not on its site", "Its site names …", "Remote, India", "Careers page", "No careers page found", "custom page", "read by hand", "open jobs", "match your roles", "No published address", "Address hidden on the page", "n more", "Copy address", "Copied", "Press Ctrl+C to copy.", "Open in mail app", "n of 4 checks", "Why", "Add to watchlist", "On watchlist", "Open in Companies", "Not relevant", "Mark relevant again", "{name} marked not relevant.", "Undo", the Why row labels ("Checks", "Pages read", "Addresses", "Found via", "Notes", "Addresses JobHunter keeps", the denylist line), and every word in 7.12.

Phase 4: "Draft email", "Draft an email to …", "Save as Gmail draft", "It is in your Gmail drafts. Open Gmail, read it, and send it yourself.", "Open Gmail drafts", "Draft again".

Copy rules: sentence case, a true ellipsis, no em dash, no "Send", no "Apply now". Dates through `formatIst` / `formatIstParts` (India time).

---

## 10. Build notes for the frontend agent (Agent FF)

- **When:** after the redesign is done (Agent Z finished), so the screen is written in the new kit and no wave-2 agent shares its files. The backend plan's "Build split" has the full order and the owners.
- **Files, new:** `frontend/src/pages/CompanyFinderPage.tsx` (`/companies/find`), `CompanyFinderSearchPage.tsx` (`/companies/find/:id`), `CompanyFinderPage.css` (root class `.pg-finder`, imported by both), `finderLinks.ts` (the link templates in 5.3 C), `finderWords.ts` (the words in 7.12), and their tests: `CompanyFinderPage.test.tsx`, `CompanyFinderSearchPage.test.tsx`, `finderLinks.test.ts`, `finderWords.test.ts`, `api/client.finder.test.ts`.
- **Files, edited (all after Z):** `api/types.ts` and `api/client.ts` (the shapes and calls below; `CompanyOut.origin` gains `"finder"`), `test/fixtures.ts`, `App.tsx` (two routes under `companies`, two imports), `CompaniesPage.tsx` (the header button and the words "Found by the finder" for `origin = finder`), `components/icons.tsx` (copy icon).
- **Client calls (one per route of the backend plan 9.2):** `getFinderMeta`, `startCompanySearch`, `listCompanySearches`, `getCompanySearch`, `stopCompanySearch`, `listSearchCandidates`, `watchCandidate`, `dismissCandidate`, `undismissCandidate`. Types: `FinderMeta`, `CompanySearch`, `SearchCandidate`, `CandidateCheck`, `CandidateAddress`, `SearchGap`, with the field names of the backend plan 9.1.
- Reuse only: `PageHeader`, `Badge` (with `icon`), `TierTag`, `.chip`, `.table` and its modifiers, `.toolbar`, `.select-wrap`, `.input`, `.label`, `.field-msg`, `.btn-*`, `.well`, `ExternalLink`, `Loading`, `Skeleton`, `Empty`, `ErrorBox`, `UndoStrip`, the meter recipe from Settings, `formatIstParts`.
- One DOM node per control and per text. Phone layouts are CSS only.
- No literal colour, no `transition-all`, accent only per section 4.
- Every external link through `safeHttpUrl`. A link the server sends from a company page is still checked. The `mailto:` link is built only from an address the server sent, and only when it matches one strict address pattern with no `?`, `&`, `,`, `%` or space (a small `safeMailto` guard with its own test).
- Never render an address the server did not send. The page has no logic that finds, builds or guesses an address. The backend's `test_contacts_published_only.py` scans the finder frontend files for an `@` string joined with anything.
- `finderLinks.ts` holds the only search-engine URLs in the app; the backend has none (backend plan 9.6). Its test checks that every link is `https`, that the query parts are `encodeURIComponent` of meta values only, and that no link is ever fetched (no `fetch` or client call in the file).

---

## 11. What the backend gives

Everything this screen needs is in `docs/plans/company-finder-backend.md` section 9:

1. `GET /api/finder/meta`: families, the three tier lists in the owner's order, company types, `max_candidates`, `max_owner_lines`, `llm_ready` and `llm_reason`, `allowed_local_parts`, `owner_file_origins`. The screen does not use `/api/meta` for this form.
2. The search record (`SearchOut`): status (`running`, `done`, `stopped`, `failed`), criteria, sources, `progress` (with `current_host`), `counts` (every number in sections 5.4, 6.2 and 7.1), `gaps`, `errors`.
3. Each row (`CandidateOut`): the four `checks` with evidence, `level`, `checks_passed`, the not-read and reject codes, `reasons`, city fields, careers and board fields, job counts, `sources` with `origin`, `attribution`, `type_hint`, `addresses`, `hidden_address_url`, `contact_page_url`, `pages_read`, `dismissed`, `company_id`.
4. Calls: start, list recent, get one, stop, list rows, add to watchlist, not relevant, undo. No server-built links. No CSV dry read: the browser reads the file and sends its text.
5. One finder search at a time. A job run may run at the same time; the shared per-site gap keeps both polite.
6. Everything goes through the existing PoliteClient: robots.txt, `JobHunterBot` UA, 2 seconds per domain, cache, the denylist and the finder never-fetch list on every hop.

---

## 12. What needs the owner

The Lead settled the entry point, the routes, the allow-list, the confidence rules, "Not relevant" being remembered, the contact actions, the sources and the search links approach. Still for the owner:

1. **All new words** in sections 9 and 7.12.
2. **Company type labels** in 7.12, and showing a type as "suggested".
3. **The "Search in your own browser" links** in 5.3 C: keep all six (Google, LinkedIn, Wikipedia, Wikidata, OpenStreetMap, GitHub), or drop some.
4. **Phase 4 draft rules:** one company at a time, the To address is always the published one, a second draft needs "Draft again", the resume attached by default.

---

## 13. Later (places kept, nothing built now)

| Later part | Its place |
| --- | --- |
| Tick several rows and "Add selected" | a checkbox column before Company, a bulk bar in the results line |
| Sort by column | the column heads |
| Presets ("AI roles" ticks the three AI families) | above the Roles checkboxes |
| A saved search that re-runs weekly | Past searches, a "Repeat weekly" toggle; needs the scheduler |
| "Check the rest" after a stop or a limit | the gap box |
| "Update entry" for a watchlist company the finder knows more about | the Actions cell (7.6) |
| Link from a result to its matching jobs on the Jobs screen | line 3 of the Careers cell; needs filters in the URL |
| Question Inbox items for "not read" rows | the rail's tenth row, later |

---

## 14. Risks

1. **Thin results in the top cities.** Groq misses new startups, and open lists hold few small Ahmedabad firms. Most good names will come from the owner's own list, files and browser searches. The screen says so (block C and the Empty hint). Do not promise coverage in any copy.
2. **Slow by design.** About 25 minutes for a full search; the time limit ends slower ones with a gap line. The page makes leaving safe and says so. No time estimate.
3. **Wrong-company matches.** A board name like "acme" may belong to another Acme. The board rules in 7.5 and the "low" level guard this; the Why row shows the evidence so the owner can judge. The owner's labelling step (backend plan section 10, step 7) measures it on real results.
4. **Address rules are easy to break in code.** The backend has a test for each rule; the page only shows what the server sent.
5. **The Phase 4 draft can look like cold spam if overused.** One at a time, no bulk, and a visible "draft saved" mark per company.
6. **The table is wide.** Six columns fit only above a 68rem container; the mid layout is the normal desktop view. Tested by eye at 1280 and 390.
7. **Two "Find companies" strings** (the Companies header link and the form submit) live on different routes, so no test sees both. Never render the form inside `CompaniesPage`.
8. **Copy to clipboard** needs a secure context. `localhost` counts; a LAN address may not. The fallback (select the text, say Ctrl+C) covers it.
9. **No outside site was opened for this plan.** The source verdicts come from the skeptic-checked research and the owner's decisions.
