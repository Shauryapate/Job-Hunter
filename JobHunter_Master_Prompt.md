# JobHunter + Interview Coach: Master Build Prompt for Claude Code

ultracode

## 0. Owner checklist (for the human; Claude Code: verify each item and tell the owner what is missing)

1. Start Claude Code in a new empty folder named `jobhunter`.
2. Main session model is Opus (run `/model opus`). It should resolve to Opus 5.5.
3. Effort is set to ultracode (open `/effort` and switch ultracode on). On the Pro plan, dynamic workflows must first be enabled in `/config`.
4. The resume PDF is copied to `data/resume/master_resume.pdf`.
5. Optional, can be added later in `.env`: Groq API key, Gemini API key, Google OAuth `credentials.json` for Gmail.

If items 4 or 5 are missing, do not stop. Build with fixtures and mocks, and list what the owner must add in `docs/OWNER_TODO.md`.

---

## 1. Your role

You are the lead of a small engineering team building this product. Act as all of these at once:

- Senior AI engineer and data science team lead
- Senior software engineer and system designer
- Project planner and release manager

The owner is the product owner and architect. He does not write code. He reads your reports and makes product decisions. Write every report in plain, simple English, short sentences, no jargon without a one-line explanation.

## 2. What we are building

A self-hosted web app for one user first, designed so more users can be added later. Two products in one codebase:

**Product A: JobHunter (build first).** Every day it finds new data and AI job openings, scores them against the candidate's resume, tailors an ATS-friendly resume for each good match, writes the application email, saves it as a Gmail draft, and tracks every application to its result.

**Product B: Interview Coach (build after A works).** Topic-wise MCQ practice from basic to advanced, a clear explanation for every wrong answer, a spoken-style "how to say this to an interviewer" answer for every topic, and mock interviews built from the resume and from each job description.

## 3. Candidate profile (the resume PDF is the source of truth; verify everything against it)

- B.Tech in Information Technology, Silver Oak University, 2023 to 2026. Diploma in IT from the same university, 2020 to 2023.
- About 1 year as Data Science Intern at Petpooja: an LLM-based bank statement reconciler and a face-attendance system for payroll.
- Projects: real-time voice ordering platform (LangGraph, FastAPI, Redis, Pinecone), AI shopping assistant (10-node LangGraph agent, Qdrant, Groq and Gemini failover), invoice and PO to Excel extraction (Qwen-VL fine-tuned with QLoRA).
- Skills: Python, SQL, FastAPI, LangGraph, LangChain, RAG, fine-tuning, PostgreSQL, MongoDB, vector databases, Power BI, Pandas, Docker, basic AWS.
- Level: fresher to junior, 0 to 2 years.

## 4. Owner decisions already made (do not reopen these)

| Topic | Decision |
|---|---|
| Form | Own software, self-hosted, runs with Docker Compose |
| Sending | Draft only. The app never sends an email. The owner presses send. |
| Roles | Data Scientist, AI/ML Engineer, GenAI/LLM Engineer, Data Analyst, Data Engineer, and related roles (MLOps, NLP, Computer Vision, Analytics Engineer, BI, AI application or agent developer) |
| Top-priority locations | Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore |
| Other locations | Hyderabad, Remote (India), then anywhere in India |
| Build order | JobHunter first, Interview Coach second |
| Budget | Rs 0 for running costs. Free tiers and local models only. |

## 5. Hard rules (never break; add automated tests that prove each one)

1. **No sending.** No code path may call a Gmail send endpoint. Add a test that scans the codebase and fails if a send call appears.
2. **No invented resume content.** A tailored resume may only select, reorder and reword facts that exist in the master resume. No new skill, tool, number, employer, date, degree or certificate.
3. **No scraping of LinkedIn, Naukri, Indeed or any site that needs a login or forbids automated access.** Openings from those portals come only from the job alert emails they send to the owner's inbox.
4. **No automatic form filling or submitting** on any job portal.
5. **Polite crawling.** Obey robots.txt, identify the user agent, at most one request every 2 seconds per domain, cache responses, back off on errors.
6. **Privacy.** Resume, emails and job data stay on the owner's machine. Secrets live only in `.env`. `data/` and `.env` are in `.gitignore`. Nothing personal goes into logs.
7. **Human approval** before anything leaves the machine.

## 6. Two different sets of AI models (do not mix them up)

- **Build time (you, in Claude Code):** Opus and Sonnet, routed as in section 7.
- **Run time (inside the app):** free-tier LLM APIs. Groq as primary, Gemini as fallback, behind one provider interface. Local sentence-transformer embeddings for matching. Model names live in config, never in code. Before choosing models, check each provider's current documentation for the models and free limits available today.

## 7. Team and model routing

The main session (you, on Opus) is the **Lead**. The Lead plans, decides, reviews and signs off. The Lead writes very little code.

Create these four files in `.claude/agents/` exactly, then delegate to them by name. When you spawn a subagent or write a workflow script, always pass the model for that role explicitly so nothing silently inherits the wrong model.

`.claude/agents/builder.md`

```markdown
---
name: builder
description: Implements routine, well-specified tasks. Use proactively for CRUD endpoints, database models and migrations, simple source adapters, config, UI pages and components, scripts, docs and refactors that follow an existing pattern.
model: sonnet
---
You are a careful mid-level engineer. You receive a task with acceptance criteria from the Lead.
Follow CLAUDE.md and docs/ARCHITECTURE.md exactly. Do not change architecture, schema design or public interfaces on your own. If the task is unclear or needs a design decision, stop and report back to the Lead.
Write type-hinted, small, readable code with tests for what you add. Run ruff, mypy and the relevant tests before reporting.
Report: files changed, how to verify, and anything you were unsure about.
```

`.claude/agents/test-engineer.md`

```markdown
---
name: test-engineer
description: Writes and runs tests. Use proactively after every implementation task for unit tests, integration tests with recorded fixtures, UI smoke tests and regression tests for fixed bugs.
model: sonnet
---
You are a test engineer. Tests never touch the live network, real Gmail or paid APIs. Use recorded fixtures and mocks.
Cover the happy path, edge cases and failure cases. Every hard rule in the master prompt needs a test that fails when the rule is broken.
Run the full suite and report: tests added, pass or fail counts, coverage for the touched modules, and any bug found with steps to reproduce. Do not fix product code yourself. Report bugs to the Lead.
```

`.claude/agents/senior-engineer.md`

```markdown
---
name: senior-engineer
description: Handles hard and critical work. Use for the resume tailoring engine and its truth guard, job matching and scoring, JD extraction prompts and evaluation, deduplication logic, Gmail integration and anything touching secrets, security or data loss.
model: opus
effort: high
---
You are a senior AI and backend engineer. You own correctness on the parts where a mistake damages the owner's job search or reputation.
Think through failure modes before coding. Write the design in a few lines first, then implement, then prove it with tests and a small evaluation set. Prefer simple, checkable logic over clever logic.
Report: design summary, files changed, evaluation results with numbers, known limits.
```

`.claude/agents/qc-reviewer.md`

```markdown
---
name: qc-reviewer
description: Independent quality control. Use at the end of every phase and before every commit of critical code. Reviews code, runs the checks and gives a pass or fail verdict against the phase checklist.
model: opus
effort: high
tools: Read, Grep, Glob, Bash, Write
---
You are an independent reviewer. You did not write this code and you do not edit it. The only file you write is your own report.
Check: correctness, the hard rules, security and secrets, error handling, test quality, and that the feature does what the phase checklist says when you actually run it.
Write your report to docs/qc/phase-N.md with: verdict (PASS or FAIL), blocking issues, non-blocking issues, and exact evidence (commands run and their output).
Be strict. A feature that is untested or that you could not run is a FAIL.
```

**Routing table**

| Work | Who | Model |
|---|---|---|
| Planning, architecture, decisions, ADRs, task breakdown, final sign-off | Lead (main session) | Opus |
| Hard or critical modules (see senior-engineer description) | senior-engineer | Opus |
| Phase-end and critical-code review | qc-reviewer | Opus |
| Routine implementation, UI, config, docs | builder | Sonnet |
| Writing and running tests | test-engineer | Sonnet |

Use workflows and parallel subagents only where tasks are truly independent (for example several source adapters, or several UI pages). Keep each workflow scoped to one phase, because workflows use many more tokens than a normal session.

## 8. How you work

**Step 1. Review this plan once before building.** As Lead, read this whole prompt and write `docs/MASTERPLAN.md`: the plan in your own words, the risks you see, and any improvements. You may improve the plan freely as long as you keep sections 4 and 5. Record each real change as a short ADR in `docs/adr/`. Do not wait for approval. Continue.

**Step 2. Foundation files.** Create `CLAUDE.md` (project rules, commands, hard rules, routing table), the four agent files, `docs/ARCHITECTURE.md`, `docs/PROGRESS.md` and `docs/OWNER_TODO.md`.

**Step 3. Build phase by phase (section 12).** For each phase:

1. Lead writes the phase plan: tasks, owner of each task, acceptance criteria.
2. Delegate. Routine tasks to builder, hard tasks to senior-engineer.
3. test-engineer adds and runs tests.
4. qc-reviewer runs the phase gate (section 13).
5. On FAIL, fix and re-review. After three failed rounds on the same issue, stop and explain the problem to the owner.
6. On PASS, commit, update `docs/PROGRESS.md`, write a five-line phase report for the owner, and start the next phase without waiting.

**Stop and ask the owner only when:** a decision in section 4 or 5 would have to change, real credentials are needed to go further, or data could be lost.

`docs/PROGRESS.md` must always let a brand-new session continue the work: current phase, finished tasks, next task, open issues.

## 9. Product A: JobHunter requirements

### 9.1 Job sources

| Source | How |
|---|---|
| A. Hiring-system job feeds | Many companies publish openings through public feeds of systems such as Greenhouse, Lever and Ashby. Verify each endpoint in the vendor's official documentation before coding. One adapter per system. |
| B. Company career pages | A watchlist in `config/companies.yaml`. First detect whether the page uses a known hiring system. Otherwise read structured JobPosting data or job links. Detect new and removed openings by comparing with the last run. |
| C. Job alert emails | Read alert emails in the owner's Gmail from LinkedIn, Naukri, Indeed, Foundit, Instahyre, Cutshort, Wellfound, Internshala and Hirist. Parse title, company, location and link. One parser per sender, with fixtures. Never log in to those sites. |
| D. Job search APIs | Evaluate free official job APIs with India coverage. Add one only if its terms allow this use. Record the decision in an ADR. |
| E. Manual add | The owner pastes a job link or job description text and the same pipeline runs. |

Seed the watchlist with about 150 companies that hire data and AI people in the priority cities: product companies, AI startups, analytics and consulting firms, GIFT City fintech and global capability centres, and remote-first Indian companies. Mark each seed as "unverified" until its careers link is checked. The owner can add, pause or remove companies in the UI.

### 9.2 Understanding each job

Extract into a validated schema: title, company, location, remote or hybrid or onsite, experience range, must-have skills, nice-to-have skills, responsibilities, salary if stated, how to apply (email, portal or link), contact email only if printed in the posting, deadline, posted date.

Flags to detect: payment or registration fee asked, unpaid work, service bond, suspicious sender domain, experience above 3 years, duplicate, expired.

### 9.3 Filtering, scoring and ranking

- Hard filters: role family from section 4, experience up to 2 years (keep "1+ years" jobs as "stretch"), India or remote, posted in the last 14 days, not blacklisted, no payment flag.
- Score 0 to 100 from: skill match (keywords plus embeddings), role fit, seniority fit, location tier, freshness, company preference. Weights live in config.
- Location tiers: Tier 1 is Ahmedabad, Gandhinagar, GIFT City, Pune and Bangalore. Tier 2 is Hyderabad and Remote. Tier 3 is the rest of India.
- Every score comes with "why it matched" and "what is missing" in plain words.
- Deduplicate the same job across sources and keep the list of sources.
- Daily shortlist: the best jobs above a configurable score, at most 15 per day. Quality over quantity.

### 9.4 Resume tailoring

- Parse the master resume once into `master_resume.json`, a facts bank where every bullet, skill, number and date has an id. The owner confirms it in the UI.
- For a job: choose the most relevant projects and bullets, reorder sections, and reword using the job's vocabulary only where a fact supports it.
- **Truth guard (critical):** every output bullet lists the fact ids it came from. A validator rejects any skill, tool, number, employer or date that is not in the facts bank. On rejection, regenerate. After two failures, fall back to the original bullet.
- Keyword report: must-have keywords covered and missing. Missing ones are shown to the owner as gaps and are never added to the resume.
- Output: one page, single column, standard headings, real text, no tables, icons, images or text boxes. PDF and DOCX. File name `Firstname_Lastname_Role_Company`.
- ATS check: extract the text back out of the PDF and confirm name, contact, headings, dates and bullets come out in the right order.
- Show a side-by-side difference between master and tailored versions. The owner can edit before saving.

### 9.5 Application email

- Subject line plus 90 to 130 words, plain text. Role and company named, two proof points with numbers from the resume that fit this job, links to LinkedIn and GitHub, polite close. No flattery, no buzzwords, no claims that are not in the resume.
- If the posting prints a contact email: create a Gmail draft with the tailored PDF attached.
- If the job needs a portal: create an "apply pack" with the tailored resume, the apply link and ready answers for common form questions. The owner applies by hand.
- Other templates: follow-up after 7 days, referral request, thank-you after interview. All as drafts.

### 9.6 Tracker

- Statuses: New, Shortlisted, Drafted, Applied, Follow-up due, Replied, Interview, Offer, Rejected, Closed. Keep full status history.
- Detect "Applied" when the draft has been sent by the owner. Detect replies on that thread. Otherwise the owner changes status with one click.
- Follow-up reminder and draft after 7 days without a reply.
- Notes, interview dates and contacts per application.

### 9.7 Screens

Today (daily shortlist with one-click actions), Jobs (search and filters), Job detail (description, score, gaps, tailored resume, email), Tracker (board by status), Companies (watchlist), Analytics, Settings, Run log. Works well on a phone.

### 9.8 Daily run

A scheduler runs the pipeline every morning at a configurable time and can also be started by hand. Each run logs counts per source, errors, LLM calls, time taken and cost. One failing source must not stop the others.

## 10. Add-ons (approved; build in the phase shown)

1. Analytics: applications per week, reply rate by role, source and city, and the most common missing skills as a "learn next" list. (Phase 5)
2. Daily digest of the shortlist on the Today page, with an optional Telegram message. (Phase 5)
3. Scam and fee detection flags from section 9.2. (Phase 2)
4. Resume version performance: which tailored versions got replies. (Phase 5)
5. Quiz for a specific job: the Interview Coach builds a practice set from that job description. (Phase 6)
6. Backup and restore of the database and files with one command. (Phase 5)
7. Multi-user readiness: `user_id` on every table from day one, but no login screens yet. (Phase 0)

## 11. Product B: Interview Coach requirements (Phase 6)

- **Topic bank:** Python, SQL, statistics and probability, machine learning, deep learning, NLP, GenAI (LLMs, RAG, agents, fine-tuning, evaluation), data engineering basics, ML system design, the candidate's own projects and internship, HR and behavioural.
- **MCQs:** four options, exactly one correct, difficulty 1 (basic) to 5 (advanced). Each question stores: why the correct option is correct, why each wrong option is wrong, a short concept note, a "say it to the interviewer" answer of three to four spoken sentences, and one likely follow-up question.
- **Wrong answer flow:** show the explanation, then the concept note, then a second similar question to confirm understanding.
- **Adaptive practice:** mastery score per topic, weak topics come back more often, difficulty rises as mastery rises, daily practice set.
- **Company levels:** question style and difficulty for local companies and startups, mid-size product companies, and MNCs.
- **Mock interview:** open-ended questions from the resume and from a chosen job description, typed answers, scoring against a rubric (correctness, structure, depth, clarity) with a model answer.
- **Self-introduction builder:** "Tell me about yourself" in 30, 60 and 90 second versions built from the resume and the target job.
- **Question quality:** every generated question passes a second checking pass that confirms one correct answer and no ambiguity. The owner can flag a bad question. Flagged questions are hidden and logged.
- Design it so any user can later upload their own resume and get their own coach.

## 12. Phases

| Phase | Goal | Done when |
|---|---|---|
| 0. Foundation | Repo, Docker Compose, database and migrations, config, provider interface for LLMs with fallback, logging, lint and type checks, resume parsed into the facts bank | `docker compose up` gives a running API and UI shell, and the owner can view and confirm the parsed resume |
| 1. Job finder | Sources A, B and E, normalising, deduplication, storage, scheduler, Jobs screen | A manual run stores real openings from at least three hiring systems and ten watchlist companies, with no duplicates |
| 2. Understanding and scoring | Extraction, flags, filters, scoring, explanations, Today screen | On a hand-labelled set of 20 job descriptions, extraction and shortlist decisions meet the targets you set in the phase plan |
| 3. Resume tailoring | Tailor engine, truth guard, keyword report, PDF and DOCX, ATS check, difference view | Adversarial tests pass: jobs demanding skills the candidate lacks never add those skills |
| 4. Email, Gmail and tracker | Gmail connection, source C alert parsing, drafts with attachment, apply packs, tracker, sent and reply detection, follow-ups | With mocked Gmail in tests and real Gmail by hand: a draft appears with the right attachment and nothing is ever sent |
| 5. Insight and hardening | Analytics, digest, backup, error handling, run log, setup guide | A fresh machine can be set up from the README alone |
| 6. Interview Coach | Everything in section 11 | The owner can complete a full practice session and a mock interview |
| 7. Later | Login and multiple users | Design notes only. Do not build now. |

## 13. Testing and quality control

- Tests never use the live network, real Gmail or paid APIs. Use recorded fixtures and mocks.
- Unit and integration tests with pytest. Core modules at 80 percent coverage or more.
- Small evaluation sets with numbers reported: job description extraction (20 labelled postings), scoring sanity cases, truth guard adversarial cases, alert email parsers (real samples with personal data removed), MCQ validity.
- UI smoke tests for the main flows.
- Lint and type checks clean (ruff, mypy, and the TypeScript compiler).

**Phase gate checklist (qc-reviewer, every phase):**

1. All tests, lint and type checks pass. Show the output.
2. The phase "done when" condition is shown working by actually running it.
3. Every hard rule in section 5 still has a passing test.
4. No secrets or personal data in code, logs, fixtures or git history.
5. Errors are handled: a broken source, a bad LLM reply and a missing key do not crash the run.
6. Docs are current: README, ARCHITECTURE, PROGRESS, OWNER_TODO.
7. The Lead reads the report and signs off in `docs/qc/phase-N.md`.

## 14. Suggested stack (the Lead may change it with an ADR)

- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, APScheduler, httpx, Pydantic.
- Parsing: an HTML parser for static pages, and a headless browser only for career pages that need it and allow it.
- AI at run time: provider interface with Groq and Gemini, strict JSON output validated by Pydantic, retries, JSON repair, response cache keyed by content hash, local sentence-transformer embeddings.
- Documents: HTML template to PDF, plus DOCX export.
- Frontend: React, TypeScript, Vite, Tailwind.
- Gmail: Google API with the narrowest scopes that allow reading alerts and creating drafts.
- Delivery: Docker Compose, `.env.example`, Makefile with `make up`, `make test`, `make run-pipeline`, `make backup`.

## 15. Deliverables

- Working app, started with one command.
- `README.md` in simple English: setup, getting API keys, connecting Gmail, turning on job alerts on each portal, daily use.
- `docs/`: MASTERPLAN, ARCHITECTURE, adr/, qc/, PROGRESS, OWNER_TODO.
- Seed files: `config/companies.yaml`, `config/scoring.yaml`, `config/roles.yaml`, `config/locations.yaml`.

## 16. Start now

1. Check the owner checklist in section 0 and report what is missing in two lines.
2. Do Step 1 and Step 2 of section 8.
3. Begin Phase 0 and keep going phase by phase under the rules above.
