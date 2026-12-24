# Progress

A new session must be able to continue from this file alone.

## Now

- **Current phase:** 2 Understanding, scoring and search; a 2-day sprint with parallel builds started on 2026-12-23 (board: `.claude/runs/SPRINT.md`, git-ignored)
- **Status:** seed check and new portals committed on 2026-12-24 (ARCHITECTURE section 12, ADR-012, ADR-013, run notes `.claude/runs/2026-12-23-sources/`). The app now reads six official job feeds (Greenhouse, Lever, Ashby, Pinpoint, Teamtailor, Workable). "Find feed" on the Companies page suggests a board for a company; nothing is saved until the owner confirms. `seed-fixes` corrects 27 seed rows. Every page shows plain words, never a raw code.
- **In progress:** Phase 2a job details. It is built and passed three verification rounds in the work copy `.worktrees/p2a` (local branch `sprint/p2a`, never pushed), with the owner's stipend rule. Still to do: merge into main (overlaps: `pipeline/config.py`, `config/sources.yaml`, `api/schemas_jobs.py`, `pipeline/run.py`, `cli.py`, the rules registry test; add pinpoint, teamtailor and workable to `public_source_kinds`), write ARCHITECTURE section 14 and the ADR-013 update, integration check with PostgreSQL, judges, commit. Plan and notes: `.claude/runs/2026-12-23-phase2/plan-p2a.md`.
- **Next:** Phase 2b score, filters and screens (`.claude/runs/2026-12-23-phase2/design.md` section 2; the screens must show an internship as an internship with its stipend); Company Finder (write ADR-014 first; reuse `pipeline/feed_finder.py`); tracker and job-alert email reader; then Phase 3 tailoring, Gmail drafts, Phase 5 and 6
- **Owner to do now:** on the Companies page press "Find feed" for the companies whose hiring system is unknown (one press makes at most 30 polite requests) and confirm a board only when it is the right company; run `uv run --no-sync python -m jobhunter.cli seed-fixes` to see the 27 seed fixes, then the same with `--apply`; start a run from the Runs page.
- **Owner decisions (2026-12-23):** orchestrator on Fable 5.2 and every agent on Opus 5.5; up to 10 parallel workers for independent tasks; auto-commit when every gate, verifier and judge passes; the Lead's recommended answers to the 12 questions (GAP_ANALYSIS section 4); fastembed approved as a later optional step; polite real requests approved for the seed check
- **Owner decisions (2026-12-24):** after each such commit `main` is pushed to the owner's GitHub repository (only this repository, only `main`); a stipend with no currency written, in a job in India, is stored as rupees and marked as assumed; the website must show an internship as an internship with its stipend (Phase 2b)
- **Small follow-ups (not blocking, for the next frontend and backend passes):** Today "Up next" squeezes a job with no tier into a narrow column; the Companies edit form says "another hiring system" when the system is not known; on a phone a job with 3 sources pushes its date off the Jobs row; the `worker_busy` sentence is wrong when the app is closing; `find-feeds` goes on to the next company if its lock is lost while the computer sleeps (a normal run has the same gap); the command line still prints short codes; the sentences say "2 full reads" while the number lives in config; a smaller crawl-delay limit for the feed finder; for Greenhouse, Lever and Ashby a redirect to another board on the same feed host is followed; a probe counts entries a read would not store (fix before any new feed gets `may_close: true`); titles keep unicode direction marks and a posted date in year 9999 is accepted; dead safelist patterns in `tailwind.config.js`; no favicon; tests that hold a slow call for Saved Undo and the Job detail control; "Try again" on error states outside Today

## Handoff (2026-12-16): the project moved to a new device

Read this whole section before doing anything.

State of the code:
- **Nothing of Phase 0 is committed.** All work is in the working tree on branch `master` (2 old commits only).
- The full suite is green on the old device: `uv run pytest -q -rs` exit 0, only the 4 pending-phase skips (rules 2, 3, 5, 7). Coverage was 99 percent at round 3.
- Phase 0 QC (`docs/qc/phase-0.md`) failed rounds 1, 2 and 3. Rounds 1 to 3 closed B1 (no-send scanner), B2a, B2b, B2c (grounding) and every small item. B3 (parser glues or drops lines on resume layouts unlike the owner's) stayed open.
- The owner then approved **one last narrow fix** (rule: never drop a line; a line with a date or an entry separator starts a new entry; a short title line in Projects starts a project with a warning; any other line is joined to the bullet above, with a warning when unclear). Also: the no-send scanner now scans `config/` and `.env.example`, and `llm/provider.py` `_send` was renamed `_post_once`, so `ALLOWED_SEND_NAMES` is empty.
- That fix workflow (`handoff/workflows/phase0_final_fix.js`) was cut off when the old session ended. **Both fix agents finished** (the files are changed and the suite is green). **Its QC check step never ran.**

Steps 1 to 3 were done on 2026-12-16 on the new device (Linux). The final check failed on F1; the owner approved two more narrow fixes (F1, F1-rest) and the F1-rest re-check passed. See `docs/qc/phase-0.md`.

Next steps, in order (as written on the old device):
1. On the new device: `uv sync`, `cd frontend; npm install`, then `./jh.ps1 test` and `./jh.ps1 lint`. All must be green.
2. Run only the scoped QC check: one qc-reviewer (model opus) with the CHECK prompt of `handoff/workflows/phase0_final_fix.js` (scripts in `handoff/qc_scripts/`, baseline in `handoff/qc_scripts/real_resume_baseline.txt`: real resume 0 warnings, 128 facts, the same sha256). It adds "Verdict (final, owner-approved fix)" to `docs/qc/phase-0.md`.
3. If PASS: Lead sign-off in `docs/qc/phase-0.md`; ARCHITECTURE section 6 must describe the line-joining rule and the `<group id>.name` facts; update the Phase 0 task table (0.2 to 0.9 done) and "Open issues" here; commit Phase 0 with a plain message and no AI attribution lines; five-line owner report. If FAIL: stop and tell the owner (the QC round limit is used up).
4. Start Phase 1 from `handoff/phase1_draft/` (see `handoff/README.md`): copy the contract files into place, then run `handoff/workflows/phase1_build.js` after changing its `ROOT` and `SCR` paths. Run `uv sync` first: the Lead already added `protego` to `pyproject.toml` and `uv.lock`.

Decisions already taken (do not reopen):
- SmartRecruiters is not used: its API robots.txt disallows every robot except LinkedIn's (ADR-012 draft). Workday JSON endpoints are not used (not documented).
- robots.txt follows RFC 9309 through `protego`: 4xx (not 429) means allowed, 429/5xx/no answer means skip the host for the run.
- Phase 1 stores only role-family titles in India, remote or unknown locations (ADR-013 draft). A job closes after two complete reads without it.
- ADR-011 (resume tailoring, Phase 3) stopped after three review rounds. Open findings and the Lead recommendation (term swaps off by default; a conftest hook that writes `gate.json`; `apply_hand_edits` works on the stored plan) are in `docs/qc/adr-011-review-round3.md`. The owner may still answer about swaps before Phase 3.

Open non-blocking items from the Phase 0 QC, already planned into Phase 1 (ARCHITECTURE draft section 12.8): request safety (TrustedHost, `X-JobHunter` header, Origin check), uvicorn loggers redacted, httpx/httpcore at WARNING, PDF page and text caps, docs off in prod, 422 without input echo, stale-write check on resume routes, LLM budget per attempt, `bad_json` kind, `UTCDateTime`, frozen clock in budget tests.

## Environment facts

- Since 2026-12-16 the project runs on **Linux** (moved from Windows 11 with a zip). Project folder: `~/Desktop/Job Hunter`. Git branch: `main`.
- `uv` 0.13 is in `~/.local/bin` and Node 24 comes from nvm (`~/.nvm/versions/node/v24.24.0/bin`). Neither is on the default PATH of agent shells: start each command with `export PATH="$HOME/.local/bin:$HOME/.nvm/versions/node/v24.24.0/bin:$PATH"`.
- Python 3.12 through `uv`. One virtual environment: `.venv`. Docker is installed.
- No PowerShell on this machine. Use `make <task>` (same task names as `jh.ps1`). `jh.ps1` stays for Windows.
- `UV_LINK_MODE=copy` and `PYTHONUTF8=1` are harmless here; the Makefile sets them.
- Line endings: all tracked text files use LF. Files written on the old Windows device were converted on 2026-12-16.
- Groq and Gemini keys are in `.env` since 2026-12-13. Both were checked live and all three models in `config/llm.yaml` are available. Tests still use mocks only.
- The Gemini key does not start with `AIza` (newer key format). Secret-scanning tests must not rely on that prefix alone.
- No Gmail credentials yet (needed in Phase 4).
- PyPI is very slow on this network. To add packages, use the hash-checked mirror install in ADR-001.
- Embedding library (`fastembed`) is not installed yet. Add it at the start of Phase 2 (ADR-004).
- Git repo is at the project folder, branch `main`. Commits carry no AI attribution lines.
- The real resume is at `data/resume/master_resume.pdf` (git-ignored). Never copy its content into tracked files.
- The LaTeX source of the resume is at `data/resume/template/main.tex` (git-ignored). It is the only template for tailored resumes (ADR-011). Engine: pdfLaTeX. Original PDF: A4, 1 page.
- No LaTeX engine is installed on the host. It goes into the backend Docker image in Phase 3.
- `protego` (robots.txt reader, BSD licence) is in `pyproject.toml` and `uv.lock` since 2026-12-13. Run `uv sync` to install it.

## Done

- 2026-12-13 Read master prompt. Checked owner checklist.
- 2026-12-13 Step 1: `docs/MASTERPLAN.md` and ADRs 001 to 009.
- 2026-12-13 Step 2: `CLAUDE.md`, four agent files, `docs/ARCHITECTURE.md`, `docs/PROGRESS.md`, `docs/OWNER_TODO.md`.
- 2026-12-13 Research from official docs saved in `docs/research/` (Groq, Gemini, hiring-system feeds, job APIs, Gmail scopes).

- 2026-12-16 Moved to a Linux device. Installed uv and Node 24 in the home folder (owner approved). Phase 0 QC passed, Lead sign-off, Phase 0 committed.

- 2026-12-13 Owner change request for resume tailoring recorded as ADR-011 (LaTeX template, pdfLaTeX, A4, one page, content changes only, DOCX off). ADR-002 is replaced. MASTERPLAN, ARCHITECTURE 6.1, OWNER_TODO and CLAUDE.md updated.

## To do at the start of Phase 3 (from ADR-011)

- Lead: move `reportlab` to the dev group (only tests use it). `python-docx` stays a normal dependency: only `tailor/render_docx.py` imports it, and only when `docx.enabled` is true. DOCX stays off in config.
- Lead: add `pdfminer.six` as a run-time dependency (free, MIT licence). It measures letter positions for the layout checks. pypdf alone is not enough (see the research note).
- Lead: in `pyproject.toml` register the pytest marker `latex` (strict markers are on) and add `-rs` to `addopts`, so skip reasons always show.
- Add pdfLaTeX (TeX Live) to `Dockerfile.backend` as its own build step. Follow `docs/research/latex-toolchain.md`: base image `python:3.12-slim-trixie`, four pinned Debian packages, build argument `DEBIAN_MIRROR`. Then run a real `docker build`: the trial ran the same commands by hand only.
- Name the stages of `Dockerfile.backend`: the app stage, and a `test` stage on top of it that adds the dev dependency group (same TeX build step). The app image stays without dev packages.
- `docker-compose.yml`, backend service: set `build.target` to the app stage, so the test stage never changes what `docker compose up --build` builds. Pass the build argument `DEBIAN_MIRROR: ${DEBIAN_MIRROR:-}` from `.env` (empty default). List `DEBIAN_MIRROR` with a comment in `.env.example` and in the README note on slow downloads.
- `docker-compose.yml`, backend service: mount a memory-only folder (`tmpfs`) at `/app/data/tmp` with `uid=1000,gid=1000,mode=0700`. `./jh.ps1 up` (and `make up`) creates `data/tmp` on the host first. Check that the app user can write there, on a fresh clone and on a second start.
- The compile code sets `openin_any=p`, `openout_any=p`, `max_print_line=10000` and `SOURCE_DATE_EPOCH` itself, passes no variable from `.env`, and stores `SOURCE_DATE_EPOCH` with the tailored row.
- `ensure_engine(cfg, template, original_pdf, state_file, work_root)` runs fresh on every tailoring run, with the sandbox probe. It never reads `data/resume/engine_check.json` to skip the check.
- Add `./jh.ps1 test-latex` and `make test-latex`. They create `data/tmp` on the host if it is missing, build `--target test`, and run the image with `./data` read-only at `/app/data` and `--tmpfs /app/data/tmp:uid=1000,gid=1000,mode=0700,size=64m`. Tests never write to the read-only part; the state file and work root of `ensure_engine` point into `/app/data/tmp`. Inside the container: the **whole** test suite (not only `-m latex`) with `JH_REQUIRE_LATEX=1`, a JUnit XML report written into `/app/data/tmp`, and a small check of that report that prints one line of counts.
- Add `backend/tests/latex_expected_count.txt` (the minimum number of `latex` tests) and `backend/tests/latex_required.txt` (the engine check test on the real files and the four real-file tests of ADR-011 point 7, by test name).
- In conftest: a `latex` test that carries `xfail` fails. The helper that skips when the engine or the real files are missing fails a test that does not carry the `latex` marker.
- Add `config/tailoring.yaml` and its loader. Loader limits: `position_tolerance_pt` at most 0.2, `page_size_tolerance_pt` at most 0.5, `pass_timeout_seconds` 5 to 120, `max_passes` at most 3, `max_drops` at most 6, `max_bullets` at most 5, `max_swaps_per_bullet` at most 2, `min_bullets_per_entry` at least 1. It also rejects bad synonym groups (ADR-011 point 8).
- Write a LaTeX template of a made-up person for tests, **from scratch**, with its reference PDF. Never copy or adapt the real one. It must have the shapes listed in ADR-011 point 7, and a second full-page fixture where one swap adds a line.
- Phase 3 plan: decide how the leak test of ADR-011 point 11 lists the tracked files inside test-latex (the image has no `docs/` and no `.git`). It must never skip.
- The Phase 3 gate passes only if `./jh.ps1 test-latex` shows: pytest exit code 0; 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 deselected; the number of passed `latex` tests equals the number `pytest --collect-only -m latex` lists and is at least the number in `latex_expected_count.txt`; and every test in `latex_required.txt` passed (ADR-011 point 7).

## Phase 0 tasks

| # | Task | Owner | Status |
|---|---|---|---|
| 0.1 | Virtual environment and dependencies | Lead | done |
| 0.2 | Backend core: config, logging with redaction, DB base, models, Alembic, app shell, health | builder | done |
| 0.3 | LLM layer: Groq, Gemini, router with fallback, cache, JSON repair, usage log | senior-engineer | done |
| 0.4 | Resume: PDF text, facts bank schema, rule-based parser with grounding check | senior-engineer | done |
| 0.5 | Resume API and status API | builder | done |
| 0.6 | Frontend shell and Resume confirm page | builder | done |
| 0.7 | Docker Compose, Dockerfiles, Makefile, `jh.ps1`, `.env.example`, README | builder | done |
| 0.8 | Tests: hard rules, coverage 80 percent on core | test-engineer | done |
| 0.9 | Phase gate | qc-reviewer | done |

## Open issues

From the Phase 0 QC (non-blocking, all warned or harmless; see `docs/qc/phase-0.md`). Take them into Phase 1 next to the items of ARCHITECTURE draft section 12.8:
- Parser: a capitalised header longer than 8 words with a comma, inside an open Projects tool list, is taken as tools with no warning (X4). Idea: warn on any capitalised line that joins an open tool list right before a bullet.
- Parser: a header ending with a comma joins the tool list without its own warning; the next line is warned (X1).
- Parser: in Experience, an undated `Company, Role` or bare `Company` line after an open tool list joins it, with the old "kept as a bullet" warning (X5, N4, N9).
- Parser: a lower-case project header after an open tool list is taken as a tool (N8); a lone wrapped tool word like `Flask` becomes a guessed project with a warning (N2).
- Parser: a wrapped line ending in a date range becomes a new dated entry (A5); a comma-ended bullet then a bare company name joins with no warning (A8).
- Parser: a dated header written `Name | Date` keeps the pipe in the name (`Name |`).
- Docs: CLAUDE.md and some ADRs still describe Windows only.

## Phase log

(Five-line phase reports go here.)

**Phase 0 Foundation (2026-12-16)**
1. Done: backend core, LLM layer, resume parser with grounding, resume and status API, frontend shell, Docker files, task runners, tests.
2. Checks: 1627 backend tests and 41 frontend tests pass, 99 percent coverage, ruff, mypy and tsc clean.
3. QC: passed after 3 rounds plus 3 owner-approved narrow fixes (never drop a line; F1; F1-rest).
4. Real resume: parses with 0 warnings and 128 facts, unchanged.
5. Next: Phase 1 job intake from `handoff/phase1_draft/`.

**Phase 1 Job intake (2026-12-22)**
1. Done: polite client, Greenhouse, Lever and Ashby feeds, careers-page reader, manual add, intake, duplicates, closing, runs, scheduler, API, CLI, Jobs, Companies and Runs screens.
2. Checks: 4950 backend tests pass (9 expected skips), 115 frontend tests, 99 percent coverage (sources/ and pipeline/ 100), ruff, mypy and tsc clean.
3. QC: 4 rounds plus a short fix pass and the job-word removal; fresh verifier and judge passed with 0 fix loops.
4. Real runs: two owner-started preview runs; most careers pages need a manual check (JS shells, not-read systems, bad seeds), see `docs/research/more-sources-2026-12-20.md`.
5. Next: swipe view backend, redesign, more portals, Company Finder.

**Redesign with Today and Saved (2026-12-23)**
1. Done: Cobalt design system (tokens, local fonts, inline icons), every screen redesigned for desktop and phone, the Today swipe screen (Keep, Skip, Undo, keys, touch) and the Saved page, the Decision filter on Jobs and the restore control on Job detail.
2. Checks: 182 frontend tests, typecheck and build; 5154 backend tests (17 expected skips); Hallmark screenshot checks 0 FAIL on 13 routes; contrast AA in light and dark.
3. QC: 11 builder agents, a fresh design review, 3 fresh verifiers twice, 3 fresh judges; 2 fix loops (7 design polish items, then 6 small defects such as the Today counter and the phone menu focus).
4. Judges' scores: correctness 9, accessibility 9, design quality 8, test strength 8, project rules 8.
5. Next: seed check and new portals, Phase 2a, then Phase 2b.

**Seed check and new portals (2026-12-24)**
1. Done: Pinpoint, Teamtailor and Workable feed readers; one adapter list; the feed finder with "Find feed", "Look further" and a confirm step (API, command line and Companies page); feed rules for closing; 27 seed fixes; naming of JavaScript-only systems; plain words for every code on every page.
2. Checks: 6343 backend tests (17 expected skips: PostgreSQL and two later-phase rules), 521 frontend tests, typecheck and build; sources/, pipeline/ and tracker/ at 100 percent line and branch coverage; ruff and mypy clean; Hallmark screenshot checks 0 FAIL on /companies and /runs.
3. QC: two verification rounds (three verifiers and a design review, then a fresh verifier and a fresh design review), three judges, then fresh re-judges after two fix loops. Found and fixed: one press could send 32 requests against the limit of 30; a pasted link could answer 500 on a hostile feed body; the time limit was checked only between probes; the confirm used a cached answer; "Look further" skipped boards that were never tried; the older three systems could say "found" for an answer from another host; raw codes on screen (found twice, then closed with one code list and a test that scans every page).
4. Final judges' scores: backend correctness 9, safety 8, test strength 9, code quality 8, project rules 9; frontend correctness 9, accessibility 9, design quality 7, test strength 9, wording 8.
5. Next: the owner presses "Find feed" for the unknown companies and runs `seed-fixes`; Phase 2a goes into main.
