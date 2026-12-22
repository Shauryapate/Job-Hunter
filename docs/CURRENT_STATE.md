# Current state of JobHunter (2026-12-19)

This is a snapshot for the upgrade plan. `docs/PROGRESS.md` stays the day-to-day record.

How this was made: six readers went through every area of the repo, and a critic spot-checked their claims against the code. Nobody ran the tests for this report; the test numbers below come from the Lead's own run on 2026-12-19.

## 1. Where the project stands

| Phase | What it delivers | State |
|---|---|---|
| 0 Foundation | Backend core, AI layer, resume reader, resume page, Docker, task runners | **Done.** Passed QC, committed (`5540860`). |
| 1 Job finder | Job sources, polite crawler, duplicates, daily run, Jobs/Companies/Runs pages | **Built, not committed.** All checks green (2832 backend tests, 93 web tests, 99 percent coverage). Its quality review is running now. |
| 2 Understanding and scoring | Read each job ad with AI, filters, match score, Today page | Planned only |
| 3 Resume tailoring | Tailored PDF from your own LaTeX file | Planned only (design ADR-011 is written, three review rounds, some points still open) |
| 4 Email, Gmail, tracker | Alert emails, Gmail drafts, apply packs, tracker, follow-ups | Planned only |
| 5 Insight and hardening | Analytics, digest, backup | Planned only |
| 6 Interview Coach | Practice and mock interviews | Planned only |

## 2. Tech stack in use

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, httpx, APScheduler, protego (robots.txt), BeautifulSoup and lxml, rapidfuzz.
- **Database:** SQLite on the laptop and in tests, PostgreSQL 16 in Docker. Only column types that work in both (ADR-003): no arrays, no JSONB, no pgvector.
- **AI at run time:** Groq first, Gemini as the fallback, both free tiers (ADR-007). Daily limits in `config/llm.yaml` (800 Groq, 200 Gemini calls). Resume text may go only to Groq.
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind 3.4, Vitest. Plain `fetch` in one file. System fonts, hand-drawn icons, no code splitting.
- **Tools:** uv (one `.venv`), Node 24, `make` on Linux, `jh.ps1` on Windows, Docker Compose with three services (database, backend, web). Ports 8100, 8180, 5173.
- **Quality:** ruff, mypy strict, pytest with respx (fake web), a test for each hard rule.

## 3. By area

### Job sources and the daily run (Phase 1)

What exists and works (tests pass, review pending):
- One `Source` interface with a registry. Three official feed readers: **Greenhouse, Lever, Ashby**.
- A **careers-page reader** that finds an embedded Greenhouse/Lever/Ashby board, else reads schema.org JobPosting data, else follows job links.
- **Manual add**: paste a job link or the job text.
- **Polite client**: robots.txt per RFC 9309, one request every 2 seconds per site, a named user agent, cache, back-off, no cookies, private addresses refused. A built-in denylist (LinkedIn, Naukri, Indeed, Instahyre, iimjobs, Wellfound and others) that config cannot remove.
- **Intake rules**: only data and AI role titles (`config/roles.yaml`), only India, remote or unknown locations (`config/locations.yaml`). Location tiers: 1 = Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore; 2 = Hyderabad and remote within India; 3 = rest of India.
- **Duplicates** (ADR-013): same source id, then same link, then same company with a very similar title and the same level words. Two companies are never merged. A job closes after two complete reads without it, and reopens if it comes back.
- **Daily run** at 07:30 India time inside the app, with catch-up if the laptop was off, one run at a time, dry run, run log per company. `make run-pipeline` runs it by hand.
- `config/companies.yaml`: 164 companies. Only 53 are on Greenhouse (35), Ashby (14) or Lever (4). The rest are Workday 14, unknown 57, own site 15, and a few each on Keka, Darwinbox, Oracle, Phenom, SmartRecruiters and others.

Half done or wrong:
- **Bug found in this review:** a company whose careers page is on Workday, Keka or Darwinbox is read as a normal web page and can end up "verified". ADR-012 says those must get "needs manual check". To fix in Phase 1.
- Adding a new source today touches several fixed lists (`sources/base.py`, `pipeline/config.py`, `pipeline/companies.py`, `api/jobs.py`, the web types). So it is not yet "add a file and done".
- ADR-009 promised an Adzuna reader (off until you add a key). It was not built, and the ADR's end-of-Phase-1 decision is still open.
- No experience filter yet: "senior" and "lead" titles are kept until Phase 2.
- Salary is not stored (Ashby is asked without pay data).

### Backend core and database

- Tables: users, resumes, llm_cache, llm_calls, app_settings (Phase 0); companies, jobs, job_sources, pipeline_runs (Phase 1). Every table has `user_id`. All times are stored as UTC.
- The AI layer is built (router, fallback, cache, JSON repair, budget, privacy flag) but **nothing calls it yet**.
- No tables yet for: AI job details (skills, years, seniority), scores, tailored resumes, applications, email drafts, saved answers.

### Resume

- Works: the resume PDF is read into a "facts bank" (every fact traced back to your PDF, no line dropped). You check and confirm it on the Resume page.
- Not built: tailoring, LaTeX compile, PDF page check, cover letters. No LaTeX engine on this laptop yet; the plan puts pdfLaTeX into the Docker image in Phase 3.

### Email, tracker, answers

- Not built: Gmail, alert-email readers, drafts, tracker, Question Inbox, answer bank, apply packs.
- Built: the "no sending" guard test. It fails if any code could send mail.

### API and web app

- Routes: health, status, resume (parse, edit, confirm), jobs (list, detail, manual add), companies (list, add, edit, remove), runs (list, detail, start), meta.
- Job list filters today: text, status, source, city, workplace, role family, company. Paged with `total`, `page`, `page_size`. Newest first.
- Pages: Resume, Settings, Jobs, Job detail, Companies, Runs, Run detail. Today, Tracker, Analytics and Coach are placeholders.
- The Run page refreshes every 3 seconds. There is no live push.

### Tests and tooling

- Hard-rule tests: no sending (1), no scraping of login sites (3), no browser automation (4), polite crawling (5), privacy (6). Rules 2 (truth guard) and 7 (click before anything leaves) are marked pending for Phases 3 and 4.
- One end-to-end test covers fetch, normalise, duplicates, store, close and reopen. Nothing covers enrich, match, tailor or draft yet, because those parts do not exist.
- Per-company error isolation is tested: one failing company never stops a run.
- README still explains setup mainly for Windows.

## 4. Docs that are out of date

- `docs/PROGRESS.md` says Phase 1 is "starting". Phase 1 is built.
- `docs/research/ats-feeds.md` still says "USE" for SmartRecruiters. ADR-012 later rejected it.
- `docs/OWNER_TODO.md` says you can allow Gemini to see resume text "in Settings". No such switch exists; it is only `allow_personal` in `config/llm.yaml`.
- `CLAUDE.md`, the README and some ADRs still describe Windows only.
