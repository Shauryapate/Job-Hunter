# Company Finder: owner decisions (2026-12-21)

1. **Search key: yes.** The owner approves one free web-search API key (Brave Search API free tier or Google Programmable Search JSON API, whichever the skeptic-checked research marks allowed and still open to new users). Free tier only, no card-backed paid plan. The key lives only in `.env` (name chosen in the backend plan, for example `JH_SEARCH_API_KEY`), never in code, config, logs or the UI. Without a key the finder still works with the no-key sources.
2. **Contact addresses: published only.** Only addresses the company itself publishes for applicants or general contact on its own website or in a job ad (careers@, hr@, jobs@, talent@ and the like), each saved with the page it came from. Never personal employee addresses, never guessed patterns, never third-party email finders.
3. **Drafts only.** The finder never sends mail. A Gmail draft comes in Phase 4, and the owner sends it.

## Update after the research (2026-12-21)

Decision 1 cannot be used as approved:
- Google Programmable Search JSON API is closed to new customers and ends on 1 January 2027.
- Brave Search API needs a payment card even for its free credits, and its terms allow only short-lived use of results (no storing).

Waiting for the owner: (a) no search API, with "search in your own browser" links instead (Lead's recommendation), or (b) Brave with a card on file, results kept in memory only.

**Owner decision (2026-12-21): option (a).** No search API. The finder shows "search in your own browser" links; the owner reads the results and pastes the companies he wants. Decision 1 above is replaced by this.

## Lead decisions for the plan fix (2026-12-21)

- Entry point: a "Find companies" secondary button on the Companies page header; routes /companies/find and /companies/find/:id; no new rail row.
- GitHub, Wikipedia, Wikidata, OpenStreetMap and MCA: never called by the app. The owner may run them by hand and paste or import (name, website and city only; every cell with "@" is dropped).
- Address allow-list: careers, jobs, job, hr, talent, recruit, recruitment, recruiting, hiring, people, internships, info, contact, hello. Nothing else is stored.
- Confidence: four pass/fail checks (right company, office in the chosen city, careers page found, hires for the chosen roles), shown as "n of 4" with the reasons; no points number.
- "Not relevant" is remembered across searches (the owner can undo it).
- Contact actions: "Copy address" and a mailto: link that opens the owner's own mail app (the owner writes and sends). Gmail drafts come in Phase 4.
- The AI may give a website hint per name; every hint must pass every check on the company's own site. The AI "note" field is dropped.
- A finder search may run while the daily run runs; the shared per-domain gate keeps it polite. Only one finder search at a time.
- Built-in denylist gains nexthireconsulting.com, crunchbase.com, tracxn.com and known email-finder services.
