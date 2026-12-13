# Progress

A new session must be able to continue from this file alone.

## Now

- **Current phase:** 0 Foundation
- **Status:** in progress
- **Next task:** see "Phase 0 tasks" below

## Environment facts

- Windows 11. Python 3.12 through `uv`. One virtual environment: `.venv`. Node 24. Docker Desktop 29 with Compose v5.
- No `make` on this machine. Use `./jh.ps1`.
- Project folder is inside OneDrive (slow installs). Use `UV_LINK_MODE=copy` and `PYTHONUTF8=1`.
- No API keys and no Gmail credentials yet. Build with mocks.
- PyPI is very slow on this network. To add packages, use the hash-checked mirror install in ADR-001.
- Embedding library (`fastembed`) is not installed yet. Add it at the start of Phase 2 (ADR-004).
- Git repo is at the project folder, branch `main`. Commits carry no AI attribution lines.
- The real resume is at `data/resume/master_resume.pdf` (git-ignored). Never copy its content into tracked files.

## Done

- 2026-12-13 Read master prompt. Checked owner checklist.
- 2026-12-13 Step 1: `docs/MASTERPLAN.md` and ADRs 001 to 009.
- 2026-12-13 Step 2: `CLAUDE.md`, four agent files, `docs/ARCHITECTURE.md`, `docs/PROGRESS.md`, `docs/OWNER_TODO.md`.
- 2026-12-13 Research from official docs saved in `docs/research/` (Groq, Gemini, hiring-system feeds, job APIs, Gmail scopes).

## Phase 0 tasks

| # | Task | Owner | Status |
|---|---|---|---|
| 0.1 | Virtual environment and dependencies | Lead | done |
| 0.2 | Backend core: config, logging with redaction, DB base, models, Alembic, app shell, health | builder | todo |
| 0.3 | LLM layer: Groq, Gemini, router with fallback, cache, JSON repair, usage log | senior-engineer | todo |
| 0.4 | Resume: PDF text, facts bank schema, rule-based parser with grounding check | senior-engineer | todo |
| 0.5 | Resume API and status API | builder | todo |
| 0.6 | Frontend shell and Resume confirm page | builder | todo |
| 0.7 | Docker Compose, Dockerfiles, Makefile, `jh.ps1`, `.env.example`, README | builder | todo |
| 0.8 | Tests: hard rules, coverage 80 percent on core | test-engineer | todo |
| 0.9 | Phase gate | qc-reviewer | todo |

## Open issues

- None yet.

## Phase log

(Five-line phase reports go here.)
