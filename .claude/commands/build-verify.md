---
description: 6-step workflow - orchestrator, parallel workers, verifier, evals + judge, my review, memory
argument-hint: [preset=quality|balanced|budget|max] [role=model ...] <task>
model: fable
---
<!--
ORCHESTRATOR MODEL = the `model:` line above (fable = Fable 5.2). This project, owner 2026-12-23: only the orchestrator uses Fable 5.2; every worker, verifier, judge, fix and memory agent uses opus (Opus 5.5).
The prompt text cannot switch the model it is already running on, so change it here.
Tip: make a copy named build-verify-fast.md with `model: sonnet` for cheaper runs.
Delete the `model:` line to just use whatever model you picked with /model.
-->

# Build & Verify Workflow

INPUT: $ARGUMENTS

You are the ORCHESTRATOR. Run the 6 steps below in order. Do not skip a step.

---

## Ground rules (apply to every step and every agent)

- Never say a test passes without running it. Show the command and the result.
- If something can't be verified (missing API key, no test DB, needs hardware), mark it UNVERIFIED, never PASS.
- Never delete, skip or weaken a test to make it pass. Never hardcode outputs to satisfy an eval.
- Stay in scope: minimal changes, no unrelated refactors.
- Never commit, push, merge, deploy, run migrations on real data, or delete files without my explicit OK.
- Keep all run notes inside `.claude/runs/` (suggest adding it to .gitignore).
- Small task (about 3 files or fewer)? Use one worker, but never skip the verifier, judge or memory steps.

---

## Model configuration

Parse the start of INPUT for options, then treat the rest as the TASK.
- `preset=<name>` picks a row from the table below. Default preset: `max` (this project, owner 2026-12-23: every agent on opus; the orchestrator on fable)
- `<role>=<model>` overrides one role, e.g. `workers=opus` or `judge=sonnet`
- Roles: workers, verifier, judge, memory. Models: opus, sonnet, haiku

| Preset   | workers | verifier | judge  | memory | Use when |
|----------|---------|----------|--------|--------|----------|
| quality  | sonnet  | opus     | opus   | sonnet | Important feature, tricky logic |
| balanced | sonnet  | sonnet   | opus   | sonnet | Default for normal features |
| budget   | sonnet  | sonnet   | sonnet | haiku  | Small changes, saving usage |
| max      | opus    | opus     | opus   | opus   | Hard bugs, architecture work |

Rules:
- Pass the chosen model in the `model` parameter every time you spawn a subagent.
- Where possible, the judge should NOT use the same model as the workers (less self-grading bias). If they must be the same, the judge still runs in a fresh context.
- At the start, print one line: `Models -> orchestrator: <yours>, workers: X, verifier: X, judge: X, memory: X`

Example calls:
- `/build-verify add GST invoice PDF export`
- `/build-verify preset=quality refactor the quote pricing engine`
- `/build-verify preset=budget workers=opus fix the login redirect bug`

---

## Step 0 - Load context (before any code)

1. Read every CLAUDE.md in the repo (root and nested). Obey all rules under "## Lessons learned".
2. Explore the repo: stack, folder structure, conventions, and the exact commands to install, build, run, lint, typecheck and test. Write those commands down; you will reuse them.
3. If the task is unclear in a way that changes the design, ask me up to 3 short questions and wait. Otherwise write your assumptions down and continue.

---

## Step 1 - Orchestrator: plan + eval suite

Create a run folder: `.claude/runs/<YYYY-MM-DD>-<short-slug>/`

Write `plan.md` with:
- Goal (1-2 lines)
- Acceptance criteria: numbered, each one testable (a command, a request, or a UI action with an expected result)
- Task list. For each task: id, what to do, the files it OWNS, dependencies, definition of done
  - Tasks must own separate files. If two tasks need the same file, merge them or run them in sequence.
  - Aim for 2-5 tasks, and never more than 5 parallel workers. This project (owner, 2026-12-23): up to 10 parallel workers when the tasks are independent of each other; dependent tasks still run in order. Mark which tasks can run in parallel.

Write `evals.md` NOW, before any code exists, so the code is not written to fit the tests:
- Correctness: the core behaviour works as asked
- Edge cases: empty, null or huge input, bad input, duplicates, unicode, timezone, permissions, network failure (whichever apply)
- End-to-end: the real flow a user would run, start to finish
- Regression: existing tests and features still work
- Quality: follows repo conventions and CLAUDE.md rules, no dead code, no secrets in code

Each eval must be binary (pass/fail) with a concrete check. Mark each one MUST-PASS or NICE-TO-HAVE.

Track progress with the todo list.

---

## Step 2 - Worker agents: write code in parallel

Spawn one subagent per independent task (model = workers), all in one message so they run in parallel. Dependent tasks wait for their dependencies.

Each worker brief must contain:
- Its task, its definition of done, and the acceptance criteria it serves
- The exact files it may edit ("do not touch any other file")
- Repo conventions and the CLAUDE.md lessons learned
- The commands to build, lint and test
- "Write or update unit tests for your code and run them."
- "Report back: files changed, commands you ran with their results, open concerns."

When all workers finish, YOU integrate: resolve conflicts, then run build, lint, typecheck and unit tests until they are clean.

---

## Step 3 - Verifier agent (separate, fresh agent)

Spawn a NEW subagent (model = verifier) that did not write any of the code. Give it only `plan.md`, `evals.md` and the run commands, not the workers' reasoning.

Its job:
- Install, build, run the full test suite, lint and typecheck
- Actually run the thing: start the server and hit real endpoints, run the CLI with sample inputs, or drive the UI end-to-end (e.g. Playwright for web apps)
- Actively try to break it using the edge cases
- It may add test files, but must NOT edit source code
- Report PASS / FAIL / UNVERIFIED for every acceptance criterion, with evidence (the command and its key output)

On any FAIL: send the failure report to a new worker for the task that owns it, fix, then re-run the verifier.
Max 3 fix loops in total (Steps 3 and 4 combined). After that, stop and tell me what is still failing and why.

---

## Step 4 - Evals + Judge agent (separate, fresh agent)

Spawn a NEW judge subagent (model = judge). Give it `evals.md`, the acceptance criteria and the final diff.

The judge must:
- Run every eval itself (not just read the code) and mark each PASS / FAIL / UNVERIFIED with evidence
- Then review quality: give a 0-10 score per category with a one-line reason

Gate (binary, decided by evals, not by the score):
- ALL must-pass evals PASS, and no must-pass eval is UNVERIFIED without a stated reason
- The scores are for information only; any category under 7 must be listed in my review
If the gate fails, go back to Step 2 with the judge's findings (this counts toward the 3-loop limit).

---

## Step 5 - My review (STOP here and wait for me)

Show me:
1. What was built (3-5 lines)
2. `git diff --stat` and the key changes
3. Verifier report (pass/fail per criterion)
4. Judge eval results and scorecard
5. How I can try it myself (exact commands, URL or steps)
6. Assumptions you made, known limits and risks
7. The models used for each role, and how many fix loops it took

Also save this summary as `summary.md` in the run folder.
Wait for my approval or feedback. If I give feedback, loop back to the right step.

---

## Step 6 - Memory agent: store the fixes in CLAUDE.md

After my review, spawn a memory subagent (model = memory). It reviews the whole run: failed verifications, retries, judge findings, wrong assumptions, style drift, and every correction I gave.

For each mistake, find the ROOT CAUSE and propose a rule that would have prevented it.

Rules for the rules:
- One line per rule, imperative, specific to this project
  (e.g. "- Always run `npm run typecheck` before reporting done", "- Dates in the API are IST; never use naive datetimes")
- At most 5 new rules per run. Merge or update a similar existing rule instead of adding a duplicate.
- Keep the `## Lessons learned` section under about 50 lines; prune stale or overlapping rules.
- Never put secrets, keys, passwords or customer data in CLAUDE.md.
- If nothing went wrong, add nothing.

Show me the proposed CLAUDE.md diff and apply it ONLY after I approve. Create the `## Lessons learned` section in the root CLAUDE.md if it's missing.
