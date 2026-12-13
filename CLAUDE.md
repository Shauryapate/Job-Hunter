# JobHunter + Interview Coach: project rules

Read `docs/PROGRESS.md` first. It says where the work stands.
Read `docs/ARCHITECTURE.md` before writing code. Follow it exactly.

## What this is

A self-hosted app for one user. It finds data and AI jobs daily, scores them against the resume of the owner, tailors the resume without inventing anything, writes the application email as a Gmail **draft**, and tracks applications. Phase 6 adds an Interview Coach. Budget is Rs 0: free tiers and local models only.

## Hard rules (never break; each has an automated test)

1. **No sending.** No code path may call a Gmail send endpoint, SMTP, or any other way of sending mail.
2. **No invented resume content.** Tailored resumes only select, reorder and reword facts from the facts bank. No new skill, tool, number, employer, date, degree or certificate.
3. **No scraping** of LinkedIn, Naukri, Indeed or any site that needs a login or forbids automated access. Those portals are read only from alert emails in the inbox of the owner.
4. **No automatic form filling or submitting** on any job portal. No browser automation.
5. **Polite crawling.** Obey robots.txt, identify the user agent, at most one request every 2 seconds per domain, cache, back off on errors.
6. **Privacy.** Personal data stays in `data/`. Secrets only in `.env`. Both are git-ignored. Nothing personal in logs, fixtures, tests or commits.
7. **Human approval** before anything leaves the machine.

Never put the real name, email, phone or resume text of the owner into source files, tests or fixtures. Use made-up people in fixtures (for example "Asha Mehta", `asha.mehta@example.com`).

## Commands (Windows, PowerShell or Git Bash)

All Python runs inside the project virtual environment `.venv` through `uv`. Never use global `pip` or global `python`.

| Task | Command |
|---|---|
| Install everything | `uv sync` (Lead only) |
| Run tests | `uv run pytest` |
| Tests with coverage | `uv run pytest --cov=jobhunter --cov-report=term-missing` |
| Lint | `uv run ruff check backend` and `uv run ruff format --check backend` |
| Types | `uv run mypy` |
| API (dev) | `uv run uvicorn jobhunter.main:create_app --factory --reload --app-dir backend --port 8000` |
| Migrations | `uv run alembic -c backend/alembic.ini upgrade head` |
| Frontend | `cd frontend`, then `npm install`, then `npm run dev` |
| Frontend checks | in `frontend`: `npm run typecheck`, `npm run build`, `npm test` |
| Everything in Docker | `docker compose up` |
| Shortcuts | `./jh.ps1 <task>` on Windows or `make <task>`. Tasks: `up`, `dev`, `test`, `lint`, `migrate`, `run-pipeline`, `backup` |

Windows notes:

- Set `UV_LINK_MODE=copy` and `PYTHONUTF8=1` before `uv` commands. The folder is inside OneDrive and the console is not UTF-8 by default.
- Only the Lead changes `pyproject.toml` and `uv.lock`. If you need a new package, stop and say so in your report. Never run `uv add`, `uv sync`, `uv lock` or `pip install` yourself: other agents may be working at the same time. Use `uv run --no-sync ...` for every command.
- Frontend packages: only the agent that owns `frontend/` runs `npm install`.
- There is no `make` on this machine. Test `jh.ps1`, not the Makefile.

## Code rules

- Python 3.12, type hints everywhere, `mypy --strict` clean, `ruff` clean. Small functions. No dead code.
- Every table has `user_id`. Portable column types only (see ARCHITECTURE section 4).
- Model names, weights, limits and schedules live in `config/*.yaml`, never in code.
- LLM output is always validated by a Pydantic schema. Never trust it raw.
- Requests that contain resume text are marked `personal=True`. Providers that are not allowed personal data are skipped for them (ADR-007).
- Tests never touch the live network, real Gmail or paid APIs. Use fixtures and mocks (`respx`).
- One failing source or one bad LLM reply must never crash a run. Catch, record, continue.
- Commits: plain message, no AI attribution lines.

## Team and model routing

| Work | Who | Model |
|---|---|---|
| Planning, architecture, decisions, ADRs, task breakdown, final sign-off | Lead (main session) | Opus |
| Hard or critical modules: tailoring and truth guard, matching and scoring, JD extraction, dedupe, Gmail, secrets, security, data loss | senior-engineer | Opus |
| Phase-end and critical-code review | qc-reviewer | Opus |
| Routine implementation, UI, config, docs | builder | Sonnet |
| Writing and running tests | test-engineer | Sonnet |

Always pass the model explicitly when spawning a subagent or writing a workflow.

## Phase loop

Plan (Lead), build (builder or senior-engineer), test (test-engineer), gate (qc-reviewer writes `docs/qc/phase-N.md`), fix, commit, update `docs/PROGRESS.md`, five-line report to the owner. Three failed QC rounds on the same issue: stop and explain to the owner.

## Writing for the owner

Reports and docs are in plain, simple English with short sentences. Explain any technical word in one line.
