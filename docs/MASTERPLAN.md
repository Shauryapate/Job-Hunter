# JobHunter + Interview Coach: Master Plan

Written by the Lead on 2026-12-13 after reading `JobHunter_Master_Prompt.md` in full.
This is the plan in our own words. Owner decisions (section 4) and hard rules (section 5) are unchanged.

## 1. What we are building, in one paragraph

One app, one user for now, running on the owner's own laptop.
Every morning it looks for new data and AI jobs, reads each one, scores it against the owner's resume, and shows the best 15 or fewer.
For a good job it makes a tailored one-page resume (never inventing anything), writes a short email, and saves it as a Gmail **draft**.
The owner presses send. The app tracks each application until it ends.
Later, the Interview Coach adds MCQ practice and mock interviews built from the same resume and jobs.

## 2. Owner checklist result (section 0)

| Item | Status |
|---|---|
| Folder | The owner chose `Desktop\Job Hunter` instead of `jobhunter`. Fine. |
| Model and effort | Opus main session, ultracode on. OK. |
| Resume PDF | Found at the `data/Resume/` folder. Copied to `data/resume/master_resume.pdf`. OK. |
| Groq key, Gemini key, Gmail `credentials.json` | Not present yet. We build with mocks. Listed in `docs/OWNER_TODO.md`. |

## 3. Money: everything is free

| Need | Choice | Cost |
|---|---|---|
| Run-time LLM | Groq free tier first, Gemini free tier as backup | Rs 0 |
| Matching | Small local embedding model on CPU (about 90 MB, downloaded once) | Rs 0 |
| Database | PostgreSQL in Docker, or SQLite when running without Docker | Rs 0 |
| Job data | Public hiring-system feeds, company career pages, the owner's own alert emails | Rs 0 |
| Gmail | Google API with the owner's own free Google Cloud project | Rs 0 |
| Hosting | The owner's own laptop | Rs 0 |

No paid service is used anywhere. Free limits are small, so the app caches every LLM answer and counts every call.

## 4. How the system fits together

```
 sources (feeds, career pages, alert emails, manual)
        |
   normalise -> dedupe -> store
        |
   understand (LLM -> strict schema) -> flags -> hard filters -> score + reasons
        |
   Today shortlist (max 15)
        |
   tailor resume (truth guard) -> PDF from the owner's LaTeX template -> page and layout gate -> ATS check
        |
   email text -> Gmail DRAFT (never send) or apply pack
        |
   tracker (status history, follow-ups) -> analytics
```

Details are in `docs/ARCHITECTURE.md`.

## 5. Phases (same as the prompt, with our targets)

| Phase | Goal | Done when |
|---|---|---|
| 0 Foundation | Repo, venv, Docker, DB, config, LLM layer, logging, checks, resume facts bank | App and UI shell run. Owner can see and confirm the parsed resume. |
| 1 Job finder | Sources A, B, E. Normalise, dedupe, store, scheduler, Jobs screen | Manual run stores real jobs from 3+ hiring systems and 10+ watchlist companies with no duplicates |
| 2 Understanding and scoring | Extraction, flags, filters, scores, reasons, Today screen | Targets on 20 labelled postings are met (set in the phase plan) |
| 3 Resume tailoring | Tailor engine (reorder plus term swaps from an owner-controlled alias list; the AI only ranks), truth guard, keyword report, PDF from the owner's LaTeX template (ADR-011), engine check on every run, page and layout gate, ATS check, diff view, optional DOCX (off by default) | Adversarial tests pass: missing skills are never added and no swap outside the alias list is possible. Layout tests pass: A4, one page, same layout as the original PDF. Shown by `./jh.ps1 test-latex`, which runs the whole test suite in the Docker test stage with `JH_REQUIRE_LATEX=1`: pytest exit code 0; 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 deselected; the number of passed `latex` tests equals the number `pytest --collect-only -m latex` lists and is at least the number in `backend/tests/latex_expected_count.txt`; every test in `backend/tests/latex_required.txt` passed. |
| 4 Email, Gmail, tracker | Gmail, alert parsers, drafts, apply packs, tracker, follow-ups | Draft appears with right attachment. Nothing is ever sent. |
| 5 Insight and hardening | Analytics, digest, backup, run log, setup guide | Fresh machine can be set up from README alone |
| 6 Interview Coach | Section 11 of the prompt | Owner finishes a practice session and a mock interview |
| 7 Later | Login, many users | Design notes only |

## 6. Risks we see, and what we do about each

| # | Risk | What we do |
|---|---|---|
| R1 | **Gmail permission that can create drafts can also send.** Google has no "drafts only" permission. | We cannot rely on Google to block sending. We block it in our own code: one small Gmail wrapper that has no send function, plus a test that scans every file for any send call and fails the build. (ADR-006) |
| R2 | **Resume lies.** An LLM may add a skill the owner does not have. | The truth guard is plain code, not an LLM. Every output bullet must point to fact ids. Any skill, tool, number, employer or date not in the facts bank is rejected. Two failures means we use the original bullet. |
| R3 | **Free LLM limits are small** and model names change often. | Cache by content hash. Count calls per day. Cheap rule-based steps first, LLM only where needed. Model names live in config. Groq fails over to Gemini. |
| R4 | **Privacy on free tiers.** Some free LLM tiers may use prompts to improve their products. | Send the least personal data possible: phone and email are removed before any resume text goes to an LLM. The owner is told clearly in the README. (ADR-007) |
| R5 | **Career pages differ a lot.** Many need JavaScript. | First detect a known hiring system and use its public feed. Else read JobPosting structured data. No headless browser in version 1. Pages we cannot read are marked "needs manual check", not guessed. (ADR-005) |
| R6 | **150 seed companies may have wrong links.** | Every seed starts as "unverified". A checker confirms the feed answers before the company is used. |
| R7 | **Project folder is inside OneDrive.** OneDrive tries to sync `.venv` and `node_modules` (hundreds of thousands of small files). This is slow and can lock files. | Told the owner in `OWNER_TODO.md`. We use copy mode for installs. Best fix is to pause OneDrive sync for this folder. |
| R8 | **No `make` on Windows.** | `jh.ps1` gives the same commands on Windows. `Makefile` is kept for Docker and Linux. (ADR-008) |
| R9 | **The tailored resume must look exactly like the owner's own resume.** A new layout drawn by code would not. | Use the owner's LaTeX file as the only template and compile it with pdfLaTeX, the engine Overleaf used. Change content only: bullets keep the owner's words and are reordered, and the only word change is a swap of a term for its exact alias from a list the owner controls (for example ML and machine learning), only when the job ad uses the other form. The AI never writes resume text. A gate rejects any PDF that is not A4, not one page or has a different layout. The app also proves its engine on every tailoring run: it compiles the untouched file, compares it with the Overleaf PDF and runs a sandbox probe (the engine must not reach files outside its folder or start programs). The engine lives in the Docker image. With Docker nothing extra is needed. Without Docker (`./jh.ps1 dev`), tailored PDFs need a free TeX Live install. (ADR-011, replaces ADR-002) |
| R10 | **Docker Desktop is heavy on a student laptop.** | The app also runs without Docker, from the venv with SQLite. Docker Compose stays the official one-command start. (ADR-001, ADR-003) |
| R11 | **Parsing the resume wrongly** would poison everything after it. | Rule-based parser first, every fact must appear word for word in the PDF text, and the owner confirms the result on screen before it is used. |
| R12 | **Build cost.** Workflows use many tokens. | One workflow per phase, scoped tightly. Routine work goes to Sonnet, only hard work to Opus. |

## 7. Improvements we made to the plan

Each real change has a short ADR in `docs/adr/`.

1. **ADR-001** One Python virtual environment (`.venv`, made with `uv`) holds all dependencies. The owner asked for this. Docker uses the same lock file.
2. **ADR-002** PDF was planned with ReportLab. Replaced by ADR-011.
3. **ADR-003** Database is PostgreSQL in Docker and SQLite outside Docker and in tests. We only use column types that both support.
4. **ADR-004** Embedding model is a small CPU model, loaded only when needed. Tests use a fake embedder.
5. **ADR-005** No headless browser in version 1.
6. **ADR-006** Gmail: narrowest scopes, and "no send" is enforced in our code and tests.
7. **ADR-007** Run-time LLM models chosen from today's provider docs. Personal contact data is removed before LLM calls.
8. **ADR-008** `jh.ps1` task runner for Windows next to the `Makefile`.
9. **ADR-009** Source D (job search APIs): decision recorded in Phase 1 after reading each API's terms.
10. **ADR-010** Host ports 8100 and 8180. Ports 8000 and 8080 are used by other projects of the owner.
11. **ADR-011** The tailored resume is built from the owner's own LaTeX file with pdfLaTeX. Content changes only. A4, one page, same layout, checked by tests. DOCX is optional and off. The owner asked for this.
12. **ADR-012** Polite crawling: robots.txt (RFC 9309, through protego), one request every 2 seconds per domain, cache and back-off. Sources: Greenhouse, Lever and Ashby public feeds and careers pages. SmartRecruiters and Workday JSON are not used.
13. **ADR-013** Job intake: only role-family titles in India, remote or unknown locations are stored. Rules for when two openings are the same job. A job closes after two complete reads without it.

Small additions that cost little and help a lot:

- **Dry-run mode** for the pipeline: shows what would happen without saving.
- **LLM budget guard**: a daily call limit per provider in config, so a bug cannot burn the free quota.
- **"Needs manual check" state** for companies whose pages we cannot read. We never guess.
- **Redacting logger**: emails and phone numbers are masked in every log line by a filter, with a test.

## 8. How the team works

- Lead (main session, Opus): plans, writes contracts, reviews, signs off. Writes very little code.
- senior-engineer (Opus): LLM layer, resume parser, truth guard, scoring, dedupe, Gmail.
- builder (Sonnet): routine code, UI, config, docs.
- test-engineer (Sonnet): tests and coverage. Does not fix product code.
- qc-reviewer (Opus): independent gate at the end of every phase. Writes `docs/qc/phase-N.md`.

For each phase: plan, delegate, test, QC gate, fix, commit, update `docs/PROGRESS.md`, five-line report to the owner.
After three failed QC rounds on the same issue we stop and explain the problem to the owner.

## 9. When we stop and ask the owner

Only when a section 4 or 5 decision would have to change, when real credentials are needed to go further, or when data could be lost.
