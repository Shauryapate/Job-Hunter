# Gap analysis: JobHunter against the reference design (2026-12-19)

The reference is NextHire Auto-Apply, used **only as a design idea**. We never call its site.

Priority: **P0** = needed for the core daily use (find, rank, apply by hand); **P1** = clearly useful soon; **P2** = nice to have.
Effort: **S** = under a day of agent work, **M** = a few days, **L** = a phase of its own.

## 1. Job sources: what we may read

Eight researchers loaded each site's real robots.txt, developer docs and terms on 2026-12-19. A second researcher re-checked each verdict on their own. All eight checks agreed.

| Source | How it shares jobs | Verdict | What we do instead |
|---|---|---|---|
| Greenhouse, Lever, Ashby | Official public feeds | **Allowed** (already built) | — |
| Teamtailor | Official RSS feed per company | **Allowed** | Add a reader (cheap) |
| Workable | Public endpoint, only "soft" documented | **Allowed with care** | Add only if you say yes |
| Workday | Undocumented JSON; site terms forbid robots; many sites show a bot check | **Not allowed** for the JSON | Possible later: the sitemap plus job pages that robots.txt allows (an ADR-012 change; terms unclear) |
| SmartRecruiters | robots.txt blocks every bot except LinkedIn's | **Not allowed** | "Needs manual check", alert emails |
| Naukri | No API; blocks honest bots (403); terms forbid scraping | **Not allowed** (hard rule 3) | Naukri alert emails (Phase 4) |
| Instahyre | No API; every page behind a bot check | **Not allowed** | Instahyre alert emails (Phase 4) |
| LinkedIn (public pages) | robots.txt "Disallow: /"; terms ban bots, also for visitors | **Not allowed** (hard rule 3) | LinkedIn alert emails (Phase 4) |
| Keka | Paid API with keys; job lists load by JavaScript | **No adapter**. A single job page you paste may be read | Paste-a-link (needs a small fix: the job title is only in a heading) |
| Darwinbox | API for paying customers only; pages need JavaScript or redirect to login | **Unclear, so no** | "Needs manual check", alert emails |
| Oracle HCM, SuccessFactors, Taleo, iCIMS, Jobvite, Eightfold, Phenom, BambooHR, Zoho Recruit, PeopleStrong, RippleHire | No official public feed (keys, OAuth or undocumented) | **No adapter** | The careers-page reader where that site's robots.txt allows plain pages |
| Recruitee | Official feed, but it needs a token from 10 Feb 2027 | **Not worth building** | — |
| Wellfound, iimjobs, Amazon Jobs | Terms forbid robots (Amazon: unclear, no public API) | **Not allowed** | Alert emails |

**In short:** most of the platforms the reference reads are closed to an honest, polite bot. The reference most likely gets around bot checks; we will not. For Indian portals the clean route is the alert emails they send you, read from your own inbox in Phase 4.

## 2. Feature table

| Feature | Reference does | We have | Gap | Priority | Effort |
|---|---|---|---|---|---|
| Connector per source | One class per ATS, about 80 sources | One class per source behind a `Source` interface: 3 feeds, careers pages, manual add | New sources still touch 5 fixed lists | P1 | S |
| More ATS feeds | Workday, SmartRecruiters, iCIMS and many more | Greenhouse, Lever, Ashby | Only Teamtailor (and maybe Workable) are allowed (table 1) | P1 | S |
| Indian portals | Naukri, Instahyre, iimjobs, Keka, Darwinbox | Denylist; alert emails planned | Alert-email readers not built | P0 | M |
| `companies.yaml` | Company to ATS and tenant | Yes, 164 seeds, all "unverified" | Most seeds have no usable feed; needs a check pass | P1 | S |
| Workday/Keka/Darwinbox pages | Scraped | Read as normal web pages (**a bug** against ADR-012) | Mark "needs manual check" | P0 | S |
| Daily scheduled run | Yes | Yes: 07:30 India time, catch-up, dry run, run log | Runs only while the app runs; README should say so | P2 | S |
| Normalise to one job record | Rich record (table 3) | Most core fields | Skills, years, seniority, department, salary, logo, rank missing | P0 | M |
| Duplicates | By content hash | By source id, link, then company + similar title + level (ADR-013); content hash only spots changes | A "same text" rule is missing, but a hash across companies would wrongly merge | P2 | S |
| New / seen / closed | Yes | Yes: first seen, last seen, closes after 2 misses, reopens | None | — | — |
| AI enrichment | Skills, years, seniority with confidence, per job | AI layer built, never called | Whole step missing; must fit 800 Groq calls a day | P0 | M |
| Cache by content hash | Yes | AI cache keyed by the whole prompt | A per-job enrichment table keyed by content hash and prompt version | P0 | S |
| Match score, best first | Yes | No | Planned Phase 2 (`config/scoring.yaml` not yet written) | P0 | M |
| Fresher filter (0 to 2 years) | Years-of-experience filter | Only "principal, director, head" titles dropped | Needs the AI years value | P0 | S |
| Search | Hybrid keyword + vector (Vespa) | Substring match on title and company | Better keyword search; vectors only for scoring | P1 | M |
| Filters | Location, job type, workplace, level, date posted, exclude words, company, source, years, salary, "unlisted" toggles | Text, status, source, city, workplace, role family, company | Date posted, exclude words, level, years, salary, tier, job type, toggles, sort | P0 | M |
| Paging | `total` + `nextOffset` | `total` + `page` + `page_size` | Same use, other shape; keep ours | — | — |
| Job id | `source-tenant-nativeId` | Number id; per source: kind, key, external id | Show the reference-style id per source | P2 | S |
| Question Inbox + answer bank | Unknown questions in an inbox; answers saved and reused | Nothing | Whole feature; copy-paste use only (hard rule 4) | P1 | M |
| Review sheet before sending | Yes | Rule 7: nothing leaves without a click (planned Phase 4) | Part of the apply pack screen | P1 | S |
| Auto-apply browser extension | Fills ATS forms | Forbidden (hard rule 4, ADR-005) | **Not built, by your rules** | — | — |
| Resume tailoring | Builder, tailor, score | Facts bank only; design ADR-011 | Phase 3 | P0 | L |
| Cover letters | Yes | No | Draft-only text from facts (Phase 4) | P1 | M |
| Email drafts | Sends sequences | No (Gmail drafts planned, no send ever) | Phase 4 | P0 | M |
| Tracker with dates | Yes | Placeholder page | Phase 4 | P0 | M |
| Recruiter outreach (people search) | Apollo-style email finding | No | **Not built**: only emails printed in the job ad (master prompt 9.2) | — | — |
| Interview copilot | Yes | Phase 6 plan | Phase 6 | P2 | L |
| Live run status | WebSocket or SSE | Run page refreshes every 3 s | Server-sent events for the run page | P2 | S |
| Web look | Inter font, Heroicons, code split per page | System fonts, own icons, one bundle | Add icons, local font, split pages | P2 | S |
| Fuzzy search box | fuse.js | Server search on submit | Search as you type (server side) | P2 | S |
| Tests per scraper with saved samples | — | Yes for every source | Keep the same for new ones | — | — |
| End-to-end test fetch to draft | — | Fetch to store only | Grows with each phase; full chain after Phase 4 | P1 | M |
| README for Linux | — | Mostly Windows | Rewrite setup for Linux and Windows | P1 | S |

## 3. Job record fields against the reference

| Reference field | Ours |
|---|---|
| id `source-tenant-nativeId` | Can be built from `job_sources` (one per source; a merged job has several) |
| source, title, company, url | Present |
| location, locationCountry | `location_raw`, `country` |
| locationRegion | Partly: `cities`, `location_tier` |
| remote, workplaceType | `workplace` (onsite, hybrid, remote, unknown) |
| postedAt, createdAt | `posted_at`, `first_seen_at`, `created_at` |
| department | Only inside the source's extra data |
| experienceLevel, seniorityBucket, skills, skillsConfidence, yoeConfidence | Missing: Phase 2 enrichment |
| contentHash | Present, used to spot changed ads |
| logoUrl | Missing (low value) |
| rankPosition | Missing: the Phase 2 score |
| salary | Missing: Phase 2 enrichment, and turn on Ashby pay data |

## 4. Where your new wishes meet the project's own rules

I have **not** changed any rule. Each needs your answer. My recommendation comes first.

1. **Naukri, Instahyre, LinkedIn as scrapers.** Hard rule 3, and the research above, say no. **Recommend:** keep alert emails (Phase 4). LinkedIn becomes "skip, alert emails only".
2. **Workday and SmartRecruiters.** ADR-012 said no; the research confirms it. **Recommend:** no for both now. Workday's sitemap route could be tried later for sites whose robots.txt allows it, but Workday's terms are unclear.
3. **Keka and Darwinbox.** **Recommend:** no adapters. Fix paste-a-link so a Keka job link works.
4. **Teamtailor (official) and Workable (soft-documented).** **Recommend:** add Teamtailor; add Workable only if you are fine with "soft documented".
5. **"Remove duplicates by contentHash".** A plain hash across companies would merge two different jobs and hide one from you. **Recommend:** keep ADR-013, and add one safe rule: the same description text at the same company is the same job.
6. **Location order.** Your list says "Hyderabad, then anywhere in India, then remote". The project today ranks remote within India together with Hyderabad (tier 2), above the rest of India. **Which do you want?**
7. **"Edit content inside the .tex".** ADR-011 (your earlier choice) allows only reordering, dropping by you, and term swaps from your own list: your words stay word for word. **Recommend:** keep that, because it is the safest way to "not sound AI-written". If you want the AI to rewrite bullets, that reopens ADR-011 and hard rule 2.
8. **Answers "reused for application forms".** Auto-filling forms breaks hard rule 4. **Recommend:** the answer bank fills a copy-paste apply pack and email drafts; you paste into the form yourself.
9. **Tracker statuses.** Your list: saved, tailored, drafted, applied, interview, rejected/offer. The plan's list: New, Shortlisted, Drafted, Applied, Follow-up due, Replied, Interview, Offer, Rejected, Closed. **Recommend** one merged list: Saved, Tailored, Drafted, Applied, Follow-up due, Replied, Interview, Offer, Rejected, Closed, with a date for each change.
10. **Search engine.** pgvector and Postgres full-text break ADR-003, because tests and the laptop use SQLite. Meilisearch adds a fourth container. **Recommend:** no new engine. Search with SQL plus ranking in Python; vectors only for scoring, stored as JSON (needs a short ADR).
11. **New web packages** (Heroicons, Inter font, fuse.js, axios). Your global rule says ask first. **Recommend:** Heroicons and a locally bundled Inter font, yes (no call to a font site). fuse.js and axios, no: the server search and our `fetch` wrapper cover them.
12. **Recruiter email finding.** **Recommend:** not built. Only emails printed in the job ad are used (master prompt 9.2).

### Answers (2026-12-23)

The owner accepted the Lead's recommended answer for every question above ("yes to all 4", sprint start). Where a question had no written recommendation:

- **Q6 Location order:** the owner's own stated order. Tier 1 = Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore; then Hyderabad; then the rest of India; then remote in India (tier 4). Built in Phase 2a through config.
- **Q4 Workable:** added as a feed with care (owner approved the polite sample requests); it closes no jobs until a real sample is checked.
- **Q11 Fonts and icons:** superseded by the Hallmark redesign (Familjen Grotesk, IBM Plex Sans and JetBrains Mono bundled locally; inline SVG icons; no icon package).
- **Q10 Vectors:** fastembed is approved as a later, optional step after Phase 2; the score works without it.
