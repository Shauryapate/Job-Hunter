# Upgrade plan (2026-12-19, draft for the owner's approval)

Goal: bring the useful ideas of the reference design into JobHunter while keeping your rules: draft only, polite and allowed sources only, your own LaTeX resume, Rs 0, runs on your laptop.

Read `docs/GAP_ANALYSIS.md` first. Section 4 there has 12 questions; the plan below assumes my recommended answers. A different answer changes only the step it names.

## What stays the same

- The stack: FastAPI, SQLAlchemy, SQLite and PostgreSQL, React with Vite and Tailwind, Groq and Gemini free tiers, Docker Compose with three services. Nothing in it is wrong for this job, and every part is already tested.
- The phase order 1 to 6 of `docs/MASTERPLAN.md`. The reference ideas slot into those phases instead of starting a new plan.
- The way of working: plan (Lead, Opus), build (senior-engineer on Opus for hard parts, builder on Sonnet for routine parts), tests (test-engineer, Sonnet), quality review (qc-reviewers on Opus, with skeptics who try to disprove each problem), commit, five-line report to you.

## Small stack additions (each needs your yes)

| Addition | Why | Cost |
|---|---|---|
| fastembed with a small local model (already decided in ADR-004) | Match scoring by meaning, on the CPU | Free, about 100 MB download |
| Heroicons and a locally bundled Inter font | The cleaner look of the reference | Free; no call to any font site |
| Server-sent events from FastAPI | Live run status instead of the 3-second refresh | No new package |
| TeX Live inside the backend Docker image (already decided in ADR-011) | Compile and check your tailored resume | Free, about 300 MB image layer |

Not added: Meilisearch, pgvector, Vespa, axios, fuse.js, any browser automation or extension.

## Step A: finish Phase 1 (now)

1. **Phase 1 quality review.** It is running. Fix every blocking problem it confirms.
2. **Fix the Workday, Keka and Darwinbox careers-page bug.** Those companies get "needs manual check", as ADR-012 says. Add a test.
3. **Never call the reference site.** Put its domain on the built-in denylist, with a test.
4. **Make new sources cheap.** Replace the five fixed source lists with one list built from the registry. Then a new connector is one new file, its test file, its sample responses and one line in the registry. (Lead change to the contract files.)
5. **Teamtailor RSS reader**, plus Workable if you say yes. Saved sample responses and tests, like the other three.
6. **Paste-a-link fix for Keka job pages** (read the title from the page heading).
7. **ADR-009 (Adzuna):** close the open decision. Without a key it stays off.
8. **One real run, with your approval.** The Phase 1 exit test needs real jobs from 3+ hiring systems and 10+ companies. It calls only the public feeds, politely. Then mark each seed in `companies.yaml` verified or "needs manual check".
9. **Docs:** README setup for Linux and Windows, PROGRESS, the stale research note. Then the Phase 1 commit.

## Step B: Phase 2, understanding, scoring and search

1. **AI job details (enrichment).** For each kept job: skills, years of experience (min, max), seniority bucket, job type, department and salary if printed. Each value gets a confidence from 0 to 1. Every value is checked by a Pydantic schema; a bad reply never crashes the run.
2. **Cache by content hash.** A new `job_details` table, keyed by the job's content hash and the prompt version. A job is read once; a changed ad is read again.
3. **Budget.** The job text has no resume text, so Gemini may be the fallback. A daily cap in config keeps room for other AI tasks inside the 800 Groq calls. Unread jobs wait for the next day, newest first.
4. **Fresher filter.** Jobs that ask for more than 2 years are marked "above your level", not hidden. You can show them with one switch.
5. **Match score, best first.** Score 0 to 100 from skills match, role fit, level fit, location tier, freshness and company. Weights in `config/scoring.yaml`. Each job shows "why it matched" and "what is missing". Target: 20 postings you label by hand.
6. **Search and filters.** Add: date posted, exclude words, level, years, salary, location tier, job type, the "include unlisted salary/years" switches, and sort by score, date or tier. Keyword search over title, company and description, ranked in Python, so it works the same on SQLite and PostgreSQL.
7. **Today page.** The best 15 new jobs of the day.
8. **Web app polish.** Load pages separately, add the new icons and font, and add live run status.
9. **Tests.** Saved AI replies (good, broken, unsafe) for enrichment; the labelled set for scoring; filter and search tests on both databases.

## Step C: Phase 3, resume tailoring (ADR-011)

1. First close the open points of the ADR-011 review (`docs/qc/adr-011-review-round3.md`). Term swaps stay off until you turn them on.
2. Build exactly the ADR-011 design. The AI only ranks your own bullets. Your words stay word for word, except a swap from your own synonym list. A test fails if any skill, tool, number, employer or date is new.
3. pdfLaTeX in the Docker image. Every PDF must pass the page check: A4, exactly one page, the same layout as your original, and every kept bullet read back from the PDF. The full test suite runs inside the image (`make test-latex`).

## Step D: Phase 4, email, tracker and answers

1. **Gmail** with read and draft rights only. There is no code path that sends.
2. **Alert-email readers** for LinkedIn, Naukri, Instahyre, Indeed, iimjobs, Wellfound and others you subscribe to. Their jobs join the same job list, with duplicates removed.
3. **Tracker** with the agreed status list and a date for every change, plus follow-up reminders.
4. **Question Inbox and answer bank.** When an apply pack needs an answer the app does not have (notice period, expected pay, "why us"), the question goes to the inbox. Your answer is saved, and later packs and drafts reuse it. The app never fills a form.
5. **Apply pack and review sheet.** For one job: the tailored PDF, a cover note drafted only from your facts, ready answers to copy, and the Gmail draft. You check it, and you send or submit by hand.
6. **The full end-to-end test:** fetch, enrich, match, tailor, draft email, on made-up data with fake web, fake AI and fake Gmail.

## Step E: Phases 5 and 6

As planned: analytics, daily digest, backup, setup guide; then the Interview Coach.

## What I need from you before any code

1. Your answers to the 12 questions in `docs/GAP_ANALYSIS.md` section 4 ("same as your recommendation" is fine).
2. A yes or no for each stack addition in the table above.
3. A yes or no for the one real Phase 1 run (step A.8).
