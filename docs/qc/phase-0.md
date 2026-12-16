# Phase 0 quality gate

Reviewer: qc-reviewer (independent). Round 1 and round 2: 2026-12-13. Round 3: 2026-12-14. Final fix check: 2026-12-16 (Linux device). F1 re-check: 2026-12-16 (Linux device). F1-rest re-check: 2026-12-16 (Linux device).

## Verdict (F1-rest re-check)

**PASS for Phase 0.** F1-rest is closed.

N1 (`Sales Dashboard, Streamlit`) and N7 (`Sales Dashboard [Streamlit]`) are still joined to the open tool list, as the owner chose, but now each carries exactly one warning: `line 7 (Projects): line joined to the bullet above; please check`. Nothing is dropped and every fact is grounded. All gates pass. The real resume is unchanged: 0 warnings, 128 facts, every count line equal to the baseline, same sha256. No blocking item is left. The non-blocking notes below are for Phase 1 or later.

## F1-rest re-check

What I did: I read the change in `_Grouper._take` and the new and changed tests. I ran every Python gate, replayed all earlier attacks, wrote new attacks around this one branch, and parsed the real resume (counts and hashes only). Made-up people only (Asha Mehta, Acme Corp, Globex Analytics). The only project file I changed is this report. Scratch script: session scratch folder, `qcF1b/f1b.py`.

**The change.** In the tool-list branch of `_take`, when the section is Projects and `_looks_like_project` accepts the line, a "line joined" warning goes into `run_warnings`. This branch can only see such a line when it holds a comma or the closing `]` (`_continues_tools` turns the others away), so the warning fires exactly in the F1-rest case. The warning reaches `ParseResult.warnings` once, through `_close` and `_parse_projects`. I counted: no duplicate warning in any shape below. The docstring says the same.

**The three changed tests.** Each new warning follows the owner's rule, and the tools and bullets they check are the same as before, so they do not hide a regression:

- honest wrapped list: `Scikit-learn, Flask` is short, capitalised, holds a comma and comes right before a bullet, so it could be a project header. Warned. Tools and bullets unchanged.
- bracket closed on a short line: `Flask]` is capitalised, closes the list and comes before a bullet. Warned. Unchanged otherwise.
- `Redis, Docker` before `– Built it.`: same reason. All 4 tools and the bullet are kept.

The new "stays silent" test checks that a wrap that is not before a bullet, or that is lower case, adds no warning. So the warning does not fire on every wrapped list.

**Gates** (all as `uv run --no-sync ...`, pytest with `-p no:cacheprovider`):

| Command | Tail |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `96 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs` | JUnit: `tests="1631" failures="0" errors="0" skipped="4"` (1627 passed). The 4 skips are the same pending markers (rules 2, 3, 5, 7). |
| `pytest --cov=jobhunter --cov-branch` | `TOTAL 1993 stmts, 3 missed, 400 branches, 6 partial, 99%`. `parser.py 590 stmts, 0 missed, 204 branches, 2 partial, 99%` (partials `852->exit`, `1007->1009`). |

**Replays:** A1, A1b, A1c, A1d and A2 give the same result as in the F1 re-check. N1 and N7 now have 1 warning each (see verdict). N2 to N6, N8, N9, H1 and H2 are the same as before. `b3.py` E1 to E8, G1 to G4 and L1 to L3 are the same as before (L1 and L2 keep every bullet). `b3g.py`: all three joined bullets `grounded`. No line is lost in any replay.

**New attacks and one honest layout** (`qcF1b/f1b.py`):

| Shape | Result |
|---|---|
| X1 Projects: open list / `Sales Dashboard, Streamlit,` (ends with a comma) / `Plotly` / bullet | The header line joins the tools of `proj1` with no warning of its own, because it is not right before a bullet. `Plotly` becomes a guessed project with the bullet, 1 warning. Nothing dropped. A project header that ends with a comma is very unlikely, and the warning one line below points the owner at the right spot. Non-blocking. |
| X2 Projects: open list / `Sales Dashboard, Streamlit` / `Tools: Plotly` / bullet | Joined and warned (line 7). `Tools: Plotly` is kept as a bullet, warned. 2 warnings, nothing dropped. |
| X3 Projects: open list / `Sales Dashboard, Streamlit` / `2023` / bullet | Joined and warned (line 7). `2023` becomes a guessed dated entry with the bullet, warned. Nothing dropped. |
| X4 Projects: open list / a 9-word header with a comma / bullet | **Taken as tools with 0 warnings.** The line is longer than the 8-word limit of `_looks_like_project`, so the parser does not see it as a project header. Owner rule 2 covers short lines only, like N8 covers capitalised lines only, so this is outside the rule. It also needs a stray comma plus a 9-word title. Non-blocking (see notes). |
| X5 Experience: open list / `Globex Analytics, Data Intern` (no dates) / bullet | Glued into the tools line, which is kept as an Acme bullet with its old warning. Same as N4 (owner rule 3). Non-blocking. |
| X6 Projects: two projects, each with an open list and a comma header | Each joined line is warned once, 3 warnings in all, no duplicates, nothing dropped. |
| H3 honest: `Tech Stack: Python, FastAPI,` / `PostgreSQL, Redis,` / `Docker, AWS` / bullet | One tool list with all 6 tools, bullet kept. 1 warning on `Docker, AWS` (it could be a header). The middle line is silent. Acceptable under the owner rule (joined with a warning). |

**Real resume** (`read_pdf_bytes` then `parse_resume`, counts and hashes only): 0 warnings, 128 facts, 128 unique ids, every count line equal to `handoff/qc_scripts/real_resume_baseline.txt`. sha256 of `FactsBank.model_dump_json()` = `362333be2e5a2ff4e786541752d51dc95aa85fde50a6e328eeb58584f494a197` (same). `regrounded_bad: 0`. `data/resume/master_resume.json` does not exist.

**Closed:** F1-rest (N1, N7).

**Non-blocking notes:** X4 (a long header line over the 8-word limit goes into an open tool list with no warning). A simple follow-up for Phase 1: warn on any capitalised line that joins an open tool list right before a bullet, whatever its length, or when it holds a piece longer than 4 words (real tool names are short). X1 (a header ending with a comma is warned only one line below). N2, N4, N8, N9 and X5 stay as before. All older notes in the earlier sections still stand.

## Verdict (F1 re-check)

**FAIL, on one very narrow shape that is left over from F1.**

The fix works for every shape I asked for. A1, A1b and A1c are now a new project with its own bullet and one warning. A1d is unchanged. A2 is better than before. All gates pass. The real resume is unchanged (0 warnings, 128 facts, same sha256). No line is dropped in any case.

One shape still breaks the owner rule:

- **F1-rest. A project header that holds a comma is still swallowed by an open tool list, with 0 warnings.** `Tools: Python, Pandas,` then `Sales Dashboard, Streamlit` then a bullet: `Sales Dashboard` and `Streamlit` become tools of the project above, and the bullet `Built a sales dashboard for 5 teams` goes under the project above. No warning. The same happens with `Sales Dashboard [Streamlit]` inside an open `[` list. This is the engineer's own doubt (c).

How realistic: low. It needs a tool list that ends with a stray comma, and right after it a project header with a comma or a `]`. But the owner rule says silent misfiling blocks, and owner rule 2 says this line starts a new project. I blocked A1b in the last check on the same stray comma, so I block this too.

The parser cannot tell `Sales Dashboard, Streamlit` from an honest wrapped list such as `Scikit-learn, Flask` by shape alone, so it should not guess harder. The fix is one more small step: in `_Grouper._take`, when a line that `_looks_like_project` accepts is taken into an open tool list only because it holds a comma or the closing `]`, add the "line joined; please check" warning to that tool line. Then this case is "joined WITH a warning", which the owner accepts. I checked with a scratch probe (no project file changed): this would add 0 warnings on the real resume, because no such line exists there. The test `test_an_honest_wrapped_tool_list_stays_one_tool_list` would then expect one warning; add the `Sales Dashboard, Streamlit` shape as a test.

## F1 re-check

What I did: I read the new `_continues_tools` and the new tests, ran every Python gate, replayed A1 to A2 and the round 3 scripts, wrote 9 new attacks around open tool lists and 2 honest layouts with wrapped tool lists, and parsed the real resume (counts and hashes only). Made-up people only (Asha Mehta, Acme Corp, Globex Analytics). The only project file I changed is this report. Scratch scripts: session scratch folder, `qcF1/f1.py` and `qcF1/probe.py`.

**Gates** (all as `uv run --no-sync ...`, pytest with `-p no:cacheprovider`):

| Command | Tail |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `96 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs` | exit 0. JUnit: `tests="1627" failures="0" errors="0" skipped="4"` (1623 passed). The 4 skips are the same pending markers (rules 2, 3, 5, 7). |
| `pytest --cov=jobhunter --cov-branch` | `TOTAL 1991 stmts, 3 missed, 398 branches, 6 partial, 99%`. `parser.py 588 stmts, 0 missed, 202 branches, 2 partial, 99%` (partials `849->exit`, `1004->1006`). |

The frontend was not touched by this fix, so I did not rerun the npm gates.

**Replays:**

| Shape | Result |
|---|---|
| A1 `Tools: Python, Pandas,` / `Scikit-learn, Flask,` / `Sales Dashboard – Streamlit app` / bullet | Closed. New project `proj2` "Sales Dashboard", subtitle "Streamlit app", own bullet. 1 warning (`dates not recognised`). Tools of `proj1` are the 4 tools only. |
| A1b `Tech Stack: Python, Pandas, Flask,` / `Sales Dashboard` / bullet | Closed. `proj2` with its own bullet, 1 warning (`project header guessed`). |
| A1c `Tools: [Python, Pandas, Flask` (no `]`) / `Sales Dashboard` / bullet | Closed. `proj2` with its own bullet, 1 warning (`project header guessed`). |
| A1d control (list closed) | Same as before: `proj2`, 1 warning. |
| A2 Experience `Tools: Python, SQL,` / `Globex Analytics – Data Intern` / bullet | Better than before. Globex is its own entry `exp2` with its own bullet. 2 warnings (the old "tools line kept as a bullet", and `dates not recognised`). Doubt (b) is fine. |
| `b3.py` E1 to E8 | Same as the final check: Globex always its own entry, 1 warning each. |
| `b3.py` L1, L2, L3 | L1: all 3 Acme bullets and both Globex bullets kept, joined right, 4 join warnings. L2: all bullets kept, 2 warnings. L3: 0 warnings, all kept. Same as before. |
| `b3g.py` | All three full bullets `grounded`. |

**New attacks** (`qcF1/f1.py`):

| Shape | Result |
|---|---|
| N1 Projects: `Tools: Python, Pandas,` / `Sales Dashboard, Streamlit` / bullet | **Silent misfile (F1-rest).** Header becomes 2 tools of `proj1`, its bullet goes under `proj1`, 0 warnings. Nothing dropped. |
| N2 Projects: `Tools: Python, Pandas,` / `Flask` / bullet (doubt a) | `Flask` becomes a guessed project with its own bullet, 1 warning. If `Flask` was an honest wrapped tool, this is wrong, but it is warned and nothing is lost. Acceptable under the owner rule. |
| N3 Projects: open `[` list / `Sales Dashboard` / its own `Tools:` line / bullet | Right. `proj2` with its own tools and bullet, 1 warning. |
| N4 Experience: `Tools: Python, SQL,` / bare `Globex Analytics` / bullet | Glued into the tools line, which is kept as an Acme bullet with its old warning; the Globex bullet goes under Acme. Same as before the fix (the Experience path for bare lines did not change). It fits owner rule 3 (a line after an open end joins), like A8 in the final check. Non-blocking. |
| N5 Projects: open list / `Sales Dashboard` / `2023` / bullet | Right. `proj2` dated 2023, own bullet, 1 warning. |
| N6 Experience: open list / `Globex Analytics (3 months)` / bullet | Right. `exp2` with its own bullet, 2 warnings. |
| N7 Projects: `Tools: [Python, Pandas,` / `Sales Dashboard [Streamlit]` / bullet | **Silent misfile (F1-rest, same cause as N1).** The `]` closes the list, the header becomes a tool, 0 warnings. Less likely than N1. |
| N8 Projects: open list / lower-case `sales dashboard` / bullet | Taken as a tool, 0 warnings. Owner rule 2 only covers capitalised lines, so this is outside the rule. Non-blocking. |
| N9 Experience: open `[` list / bare `Globex Analytics` / bullet | Same as N4. Non-blocking. |

**Honest layouts with wrapped tool lists:**

- H1 Projects: `Tech Stack: React, Node.js, MongoDB,` / `Express, Redis, Docker,` / `scikit-learn` / bullet, then an undated project with a `Tools: [Streamlit,` / `Plotly]` list after its bullet. All 7 tools of the first project in one list, both projects found, all bullets kept, 1 warning (the guessed second project). Right.
- H2 Experience: `Tools: Python, SQL, Airflow,` / `dbt, Snowflake`, then a dated second employer, then `Tools: [Pandas,` / `NumPy, Power BI]`. Both tool lists stay whole, Globex is its own entry, 2 warnings (the old "tools line kept as a bullet" for each). Right.

In every case, every word of the input is in a fact (only the labels `Tools:` and `Tech Stack:` are not, as before) and every fact is grounded.

**Real resume** (`qc0final/qc_real.py`, `read_pdf_bytes` then `parse_resume`):

```
warnings: 0
education: 2
experience: 1 bullets=[2]
projects: 3 bullets=[4, 3, 2] tools=[10, 10, 7]
skills: 8 items=[6, 6, 7, 7, 5, 5, 6, 4]
languages: 3 links: 3
facts: 128 unique_ids: 128
sha256 (model_dump_json()): 362333be2e5a2ff4e786541752d51dc95aa85fde50a6e328eeb58584f494a197
facts_without_group_names: 120
group_name_facts: 8
regrounded_bad: 0
```

Every line is equal to `handoff/qc_scripts/real_resume_baseline.txt`. Met.

**Non-blocking notes:** N2 (a lone wrapped tool before a bullet becomes a warned guessed project), N4 and N9 (bare company after an open Experience tool list joins, rule 3), N8 (lower-case header). All older notes in "Final fix check" still stand.

**Cleanup:** no server or container was started. `data/resume/master_resume.json` does not exist. Scratch scripts stay in the session scratch folder only.

## Verdict (final, owner-approved fix)

**FAIL, on one narrow item.**

Almost everything is fixed. All gates pass. Every round 3 blocking shape is closed. The real resume is unchanged (0 warnings, 128 facts, same sha256). B1 is closed: `config/**` and `.env.example` are scanned and the allow list is empty.

One gap is left in the Projects part of the parser:

- **F1. An open tool list swallows the next project header, with 0 warnings.** When the last tools line of a project ends with a comma (`Tech Stack: Python, Pandas, Flask,`) or a `[` list is not closed, the next undated project header (`Sales Dashboard` or `Sales Dashboard – Streamlit app`) is stored as a **tool** of the project above. Its bullets are then filed under the project above. No warning. This breaks owner rule 2 (a short capitalised line before a bullet starts a new project) and rule 1 (a line with an entry separator starts a new entry). The owner said silent misfiling blocks, so this blocks.

The fix is small: in `_Grouper._take` (`backend/jobhunter/resume/parser.py`), an open tool list must not take a line that has an entry separator or that `_looks_like_project` accepts. Such a line should go to `_plain` (new guessed project, with its warning). Add the three shapes below as tests. Nothing else needs to change.

## Final fix check

What I did: I ran every gate myself on this Linux device, replayed the round 3 scripts (`handoff/qc_scripts/b3.py`, `b3g.py`, `b1.py`, run from scratch copies), wrote 8 new attacks on the never-drop rule and 2 new honest layouts, and parsed the real resume (counts and hashes only). Made-up people only (Asha Mehta, Acme Corp, Globex Analytics). I changed no project file except this report. My scratch scripts are in the session scratch folder under `qc0final/`.

**Gates** (all Python as `uv run --no-sync ...`, pytest with `-p no:cacheprovider`):

| Command | Tail |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `96 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs` | JUnit: `tests="1621" failures="0" errors="0" skipped="4"` (1617 passed). The 4 skips are the pending markers: rule 2 (phase 3), rule 3 (phase 1), rule 5 (phase 1), rule 7 (phase 4). |
| `pytest --cov=jobhunter --cov-branch` | `TOTAL 1986 stmts, 3 missed, 396 branches, 6 partial, 99%`. `parser.py` 99% (partials `839->exit`, `994->996`), `cli.py` 94%, `pdf_text.py` 96%, `config.py` 98%, all others 100%. |
| `npm run typecheck` | `tsc --noEmit`, exit 0 |
| `npm run build` | `built in 802ms`, exit 0 |
| `npm test` | `Test Files 5 passed (5)`, `Tests 41 passed (41)` |

**Round 3 items, replayed:**

| Item | Result |
|---|---|
| E1 to E8 (second employer after `C++`, `3.10+`, a comma, `eClerx`, `iMerit`, `06.20`, no dates, `Jun–Aug 2020`) | All closed. Globex is always its own entry `exp2` with its own bullet, and each case has 1 warning (`dates not recognised` or `entry header guessed; please check`). Nothing glued. |
| L1 (wraps start with capitals and `ROC-AUC`) | All 3 Acme bullets and both Globex bullets kept, joined right, 4 "joined" warnings. |
| L2 (wrap starts with `10 hours`) | All 3 bullets kept. 2 warnings (the old title-line warning and one join). |
| L3 | 0 warnings, all kept (as before). |
| `b3g.py` restore check | All three full bullets are grounded now. |
| G1, G3 (odd marks) | Kept as bullets with `unknown bullet mark`. |
| B1 config shape (`config/gmail.yaml` with `submit_path: /drafts/send`, and `.env.example`) | Both are scan targets and both are flagged. Extra checks: nested `config/mail/gmail.yml`, `config/gmail.json`, `config/gmail.toml`, `docker/.env.example` flagged; a broken YAML is a finding; an honest LLM config is clean. Real repo: 0 findings. |
| Allow list | `ALLOWED_SEND_NAMES = ()`. `llm/provider.py` uses `_post_once`. A test reports the old `_send` entry as stale. |
| Other `b1.py` shapes | Same as round 3: all flagged except the deliberate trick `'se' + 'nd'` and Gmail auto-forwarding (notes). |

**New attacks on the never-drop rule** (`qc0final/b3f.py`, `b3v.py`):

| Shape | Result |
|---|---|
| A1 Projects: `Tools: Python, Pandas,` / `Scikit-learn, Flask,` then `Sales Dashboard – Streamlit app` then a bullet | **Silent misfile (F1).** `Sales Dashboard – Streamlit app` becomes a tool of the project above; its bullet goes under the project above. 0 warnings. |
| A1b same, `Tech Stack: ... Flask,` then `Sales Dashboard` | **Silent misfile (F1)**, 0 warnings. |
| A1c `Tools: [Python, Pandas, Flask` (no `]`) then the header | **Silent misfile (F1)**, 0 warnings. |
| A1d control: tool list closed, then the same header | New project `proj2`, 1 warning. Good. |
| A2 Experience: `Tools: Python, SQL,` then `Globex Analytics – Data Intern` | Glued into the tools line, kept as a bullet of Acme, with 1 warning on that item (`line kept as a bullet; please check`). Warned, not silent. Non-blocking. |
| A3 bare `Globex Analytics` / `Data Intern` / dates line | Both lines joined with warnings; the date line starts a new entry (warned). Nothing lost. |
| A4 project header after a bullet ending `with` | Joined with a warning. Nothing lost. |
| A5 wrap line `Oracle to Postgres Jan 2021 – Mar 2021` | Becomes a new dated entry with 0 warnings. This is what owner rule 1 says (a dated line after a bullet starts an entry). Non-blocking. |
| A7 `zomato Data Intern Jun 2020 – Aug 2020` (no separator) | Own entry, right bullets; company and title stay together. Non-blocking. |
| A8 bullet ends with a comma, then bare `Globex Analytics`, no dates | Joined with 0 warnings. This is exactly owner rule 3 (open end, no warning). Non-blocking, but a known gap of the rule. |
| Footer check: a wrapped line that is only `40` | Dropped as a page footer, with a warning. Rule 5 allows it. Non-blocking. |

No line was dropped in any attack except the warned footer line. Every fact in every case is grounded.

**Honest layouts:** H1 (pipe headers `Acme Corp | Data Scientist | Pune`, dates on the next line, wraps that start with `18%` and `Kubernetes`, a wrapped `Tech Stack` line): all bullets and tools kept, 3 warnings (2 guessed headers, 1 join). H2 (fresher, two undated projects with `Tools:` lines): both projects found, all bullets and tools kept, 2 `project header guessed` warnings.

**Real resume** (`qc0final/qc_real.py`: `read_pdf_bytes` as the service uses it, then `parse_resume`; the hash is sha256 of `FactsBank.model_dump_json()`, which is the method that reproduces the baseline):

```
warnings: 0
education: 2
experience: 1 bullets=[2]
projects: 3 bullets=[4, 3, 2] tools=[10, 10, 7]
skills: 8 items=[6, 6, 7, 7, 5, 5, 6, 4]
languages: 3 links: 3
facts: 128 unique_ids: 128
sha256: 362333be2e5a2ff4e786541752d51dc95aa85fde50a6e328eeb58584f494a197
facts_without_group_names: 120
group_name_facts: 8
regrounded_bad: 0
```

Every line is equal to `handoff/qc_scripts/real_resume_baseline.txt`. Met.

**Non-blocking notes:** numbered bullets (`1. ...`, `2. ...`) become one bullet with warnings; a Word-style title line is kept as a bullet with a warning (old); A2, A5, A8 and the footer line above; N5 (ARCHITECTURE must describe the line rules) is still the Lead's item. The docs still talk about Windows; the project now runs on Linux.

**Cleanup:** no server or container was started. `data/resume/master_resume.json` does not exist. Scratch scripts stay in the session scratch folder only.

## Verdict (round 3)

**FAIL.**

All gate commands pass. Coverage is 99 percent with branches. The real resume gives the same facts (same sha256, 0 warnings).
B2c, N1 and N2 are closed. Every round 2 attack shape for B1, B2c and B3 is now caught.

Two items are still open. This was the last round the rules allow, so the Lead must stop and explain to the owner.

- **B3 is not closed, from both sides.**
  - *Silent misfiling is still possible.* A second employer line with an entry separator (` – `) is glued into the bullet above with **0 warnings** when the bullet ends with `C++`, `3.10+` or a comma, or when the company name starts with a small letter (`eClerx`, `iMerit`), and the date form is one the parser does not know (`06.20 – 08.20`) or missing. Its bullets then go under the first employer. This is the round 1 harm.
  - *Honest content is now dropped.* A wrapped bullet line that starts with a capital word or a number (`Tableau dashboards ...`, `ROC-AUC by 8%`, `10 hours a week`) is treated as a "possible entry header". It is skipped, and **every later bullet of that job is skipped too**. In two of my three made-up honest layouts, 2 of 3 bullets of a job were lost. Worse, if the owner types the full bullet back in the UI, it is flagged "not found in the PDF", because grounding uses the same line units. The task rule says false warnings that drop content block.
- **B1 is not closed (coverage).** `config/` and `.env.example` are never scanned. The project already keeps API base URLs in `config/llm.yaml`. A Phase 4 Gmail client written the same way (`submit_path: /drafts/send` in `config/gmail.yaml`, `self._http.post(cfg.base_url + cfg.submit_path)` in code) gives **0 findings**. The code part alone is clean, and the yaml would be flagged at once if it were scanned. ADR-006 says the test "scans the whole codebase".

Both fixes are small. The simple rules I expect are under "Round 3, what the Lead should do".

## Round 3

### What was re-checked

1. Every gate command, run by me.
2. The round 2 attack shapes for B1, B2c, B3, N1 and N2, replayed on the new code (my `qc0r2` scripts and the engineer's `qc0r3/before_after.py`).
3. New attacks: at least 4 per item against the NEW rules, plus at least 2 honest-input checks per item, and 3 made-up honest resume layouts for the stricter B3 rule.
4. The real resume, counts and hash only.
5. The scanner mutation check (the engineer's `qc0r3/mutate.py`, run by me).

My new scratch scripts are in the session scratch folder under `qc0r3/rev/`: `b1.py`, `g3.py`, `b3.py`, `b3g.py`. They use made-up people only (Asha Mehta, Acme Corp, Globex Analytics). I changed no project file except this report.

### Gate commands and output tails

All Python ran as `uv run --no-sync ...` with `UV_LINK_MODE=copy PYTHONUTF8=1`. Pytest ran with `-p no:cacheprovider`.

| Command | Result (tail) |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `95 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs --cov=jobhunter --cov-branch --cov-report=term-missing` | exit 0. JUnit: `tests="1520" failures="0" errors="0" skipped="4"`. The 4 skips are the pending markers: rule 2 (phase 3), rule 3 (phase 1), rule 5 (phase 1), rule 7 (phase 4). `TOTAL 1862 stmts, 3 missed, 362 branches, 6 partial, 99%`. Lowest: `cli.py` 94%, `pdf_text.py` 96%, `config.py` 98%, `parser.py` 99% (partials `660->exit`, `800->802`). `schema.py` 100%. |
| `npm run typecheck` | `tsc --noEmit`, exit 0 |
| `npm run build` | `built in 7.12s`, exit 0 |
| `npm test` | `Test Files 5 passed (5)`, `Tests 41 passed (41)` |
| `docker compose config -q` | exit 0, no output |
| Scanner mutation check (`qc0r3/mutate.py`) | 9 of 9 mutants make a test fail (no product Python pass, no product script pass, no send strings, empty allow list, nothing is product, allow list drops all, underscores not ignored, JS member rule gone, no def names). |

### Real resume (counts and hash only)

`qc0r2/qc_real.py` on `data/resume/master_resume.pdf`:

```
warnings: 0
education: 2
experience: 1 bullets=[2]
projects: 3 bullets=[4, 3, 2] tools=[10, 10, 7]
skills: 8 items=[6, 6, 7, 7, 5, 5, 6, 4]
languages: 3 links: 3
facts: 128 unique_ids: 128
sha256: 362333be2e5a2ff4e786541752d51dc95aa85fde50a6e328eeb58584f494a197
regrounded_bad: 0
```

The first 8 lines are identical to the engineer's `real_after.txt`. The first 6 lines are identical to my round 2 output. The sha256 of the facts bank is unchanged, so the stored facts are the same. The count is 128, not 120: the 120 old facts plus the 8 skill group names, which are facts now because of N1. I accept 128 as the new baseline. Met.

### Each open item

#### B1. No-send scanner (hard rule 1): round 2 shapes CLOSED, coverage NOT CLOSED

**Round 2 shapes, replayed.** All 9 shapes that passed in round 2 (A1 property, A2 helper, A3 lambda, A4 for loop, A5 dict, A6 `'/'.join`, A7 `urljoin`, A13 TS helper, A16 function argument) are now flagged at the product level. The 7 round 1 shapes and A8, A9, A10, A12, A14, A15 stay flagged. A11 `__import__('smtp' + 'lib')` is still clean (deliberate trick, note).

**New attacks on the strict rule (`rev/b1.py`):**

| Shape | Result |
|---|---|
| `@property resource`, then `self.resource.send(...)` | flagged |
| `http.post(f'{base}/users/me/drafts/{i}/send')` | flagged |
| `posixpath.join(base, 'drafts', 'send')` | flagged |
| `class Action(StrEnum): DELIVER = 'send'` | flagged |
| Outlook COM `item.Send()` | flagged |
| `METHOD = 'gmail.users.drafts.send'` | flagged |
| `getattr(res, 'SEND'.lower())` | flagged |
| TS ``fetch(`${GMAIL}/users/me/drafts/${id}/send`)``, `const { send: go } = client.users.drafts`, `drafts['send']` | flagged |
| **URL path kept in `config/gmail.yaml` (`submit_path: /drafts/send`), code `self._http.post(self._cfg.base_url + self._cfg.submit_path, ...)`** | **0 findings.** In a scratch repo with the same layout, `scan_targets()` lists only the `.py` file. The yaml alone, if scanned, gives `text /drafts/send` and `send endpoint string`. `.env.example` with the same URL is not scanned either. |
| Gmail `users().settings().updateAutoForwarding(...)` | clean (note: needs a settings scope the app never asks for) |
| `getattr(res, 'se' + 'nd')` | clean (deliberate trick, note) |

**Honest input stays clean:** the draft-only wrapper (create, update, delete), LLM chat body with `sender` and `resend` fields, TSX prose "Open Gmail and send it yourself.", TS `api.put('/api/resume/facts', facts)`. `config/llm.yaml`, `.env.example` and `README.md` give 0 findings at both levels today, so scanning them costs nothing.

**Why this blocks.** The project rule says settings live in `config/*.yaml`, and `config/llm.yaml` already holds the providers' `base_url`. A Gmail client written the same way is ordinary code, not a trick. ADR-006 promises a scan of "the whole codebase", and the app reads `config/` at run time.

#### B2c. Part of a word or number counts as grounded (hard rule 2): CLOSED

**Round 2 shapes, replayed (`qc0r2/qc_g.py`).** Not grounded now: `5%` and `87` (from `87.5%`), `200` (from `1,200`), `5M`, `5 years`, `92%`, `.NET`, `NET`, `js`, `Node`, `Python 3`, `12`, `TensorFlow 2`, `1-8B`, `8B`, `Llama-3`, `learn`, `SQL` (from `T-SQL`), `Spark`. Grounded: `87.5%`, `1,200`, `2.5 years`, `$1.5M`, `ASP.NET`, `Node.js`, `C++`, `C#`, `T-SQL`, `R&D`.

**New attacks (`rev/g3.py`):**

| Source | Fact tried | Result |
|---|---|---|
| `1,50,000 rows at 0.92 F1` | `50,000 rows`, `92 F1` | not grounded (good) |
| `₹1.5 lakh; 3.5+ years` | `5 lakh`, `5+ years` | not grounded (good) |
| `v2.1`, `8.5/10`, `1.3x`, `10K+ rows` | `2.1`, `5/10`, `3x`, `10K` | not grounded (good) |
| `5-10 engineers`, `80-90%`, `5–10 engineers` | `10 engineers`, `90%` | grounded (note: whole numbers of a range; a Phase 3 truth-guard case) |
| `-12%` | `12%` | grounded (note: sign dropped) |
| `1 200 users` (space or no-break space as thousands mark) | `200 users` | grounded (note: rare in Indian resumes) |

**Honest input:** `Python 3.12`, `ASP.NET`, `Node.js`, `C++`, `C#`, `87.5%`, `1,200 users`, `1,50,000 rows`, `0.92 F1`, `3.5+ years`, `8.5/10`, `10K+ rows` are all grounded. Number tokens and grounding use the same edge function, so they agree (`extract_numbers` gives `['3.12', '87.5%', '1,200']` for the honest bullet). The three notes above are whole tokens, not parts of a token, so they are outside B2c.

#### B3. Parser files lines in the wrong place: NOT CLOSED

**Round 2 shapes, replayed (`qc0r2/qc_p.py`, `qc_p2.py`).** `May'20`, `06/20`, `Jun '20`, `Jun 20`, `2020-21`, with or without a full stop on the bullet above: the second employer is its own entry `exp2`, with the right dates and 0 warnings. `Summer 2020`, `(3 months)`, the date on the next line, and the undated project header give warnings, not silent gluing. No entry is named after a month. Closed for those shapes.

**New attacks (`rev/b3.py`).** Each has Acme as the first employer and a second employer, Globex, after one bullet.

| Bullet above, then second employer line | Result |
|---|---|
| `• Optimised inference kernels in C++`, then `Globex Analytics – Data Intern 06.20 – 08.20` | **glued into Acme's bullet, Globex's bullet filed under Acme, 0 warnings** |
| `• ... in C++`, then `Globex Analytics – Data Intern` (no dates) | **glued, Globex's bullet under Acme, 0 warnings** |
| `• Built dashboards for 12 teams,` (comma), then `Globex Analytics – Data Intern 06.20 – 08.20` | **glued, 0 warnings** |
| `• Ported services to Python 3.10+`, then the same `06.20` line | **glued, 0 warnings** |
| `• Built dashboards for 12 teams`, then `eClerx Services – Data Intern 06.20 – 08.20` (brand starts with a small letter) | **glued, 0 warnings** |
| `... C++`, then `Globex Analytics – Data Intern` / `Jun 2020 – Aug 2020` | glued, but the date line is warned (not silent) |
| `iMerit Technology – Data Intern` / `Jun 2020 – Aug 2020` | glued, date line warned (not silent) |
| `Globex Analytics – Data Intern Jun–Aug 2020` | not glued, 2 warnings (good) |

The cause: `_continues` glues any line without a date-like token when it starts with a small letter or when the bullet ends with an open mark (`+`, `,`, `&`, ...) or a connector word. `C++` ends with `+`. It never looks at the entry separator. My round 2 fix asked for exactly this: "a capitalised line that holds an entry separator must not be joined to a bullet silently".

**Honest input, three made-up layouts (`rev/b3.py`):**

| Layout | Result |
|---|---|
| L1, LaTeX style, `•` bullets, some wraps start with a capital (`...for the finance team` / `Tableau dashboards now used by 40 analysts`; `...improving` / `ROC-AUC by 8%`) | **7 warnings. Acme keeps 1 of its 3 bullets; Globex keeps 1 of 2.** Each wrapped line is "possible entry header not recognised; skipped", and the next bullet is "bullet without an entry header skipped". |
| L2, Word style, `●` bullets, one wrap starts with a number (`...saving` / `10 hours a week`) | **4 warnings. Acme keeps 1 of 3 bullets** (the title line `Data Analyst` warning is old behaviour). |
| L3, Canva style, `-` bullets, every wrap starts with a small letter | 0 warnings, all 3 bullets and the project bullet kept (good) |

Control on the round 2 code (a scratch copy with the old resume package): L1 kept 2 of 3 Acme bullets and L2 kept 2 of 3. So the loss was there before, but round 3 makes it more frequent.

**The owner cannot repair it cleanly (`rev/b3g.py`).** Typing the full honest bullet back in gives "not found in the PDF" for `Trained a churn model, improving ROC-AUC by 8%` and for the Tableau bullet, because grounding uses the same units and the two lines were never joined. Only the unwrapped `Cut report time by 15%` is grounded. In Phase 3 the truth guard would refuse these honest bullets.

**Why this blocks.** Data and AI bullets wrap before capitalised tool names, acronyms and numbers all the time. The task rule for this round says too many false warnings are non-blocking unless content is dropped. Here whole bullets are dropped, and they cannot be restored without a false warning. On the other side, a second employer can still vanish silently.

#### N1. Skill group names not grounded: CLOSED

`iter_facts` now yields `<group id>.name` (`skill.programming.name`, `skill.cloud.name`). Changing the name to `Kubernetes Certified Administrator` or to the part `Program` gives `ungrounded=['skill.programming.name']`. The real names `Programming` and `Cloud: AWS` stay grounded. An item whose id equals a group-name id is rejected (`ValidationError`, duplicate id). Every scalar field of every model is now a fact (I checked the field tuples against the models). The engineer's API test covers `PUT /api/resume/facts`. The real resume has 8 group-name facts, all grounded.

#### N2. Unknown glyph lines glued silently: CLOSED

`➤`, the private-use Word bullet and Word's `o ` now start bullets. Lines that start with `🔹`, `★`, `☐` or `⬤` are no longer glued: each gives a warning. Nothing is glued silently. Note: those lines, and numbered bullets (`1. Built ...`), are dropped with warnings rather than kept as bullets (non-blocking; the B3 fix below also fixes it).

### New findings (round 3)

| # | Finding | Where | Fix in phase |
|---|---|---|---|
| N7 | The allow list has 1 entry: `provider.py` `_send` (the LLM HTTPS POST helper). It is exact-line and a test fails if it goes stale. | `test_no_send.py` `ALLOWED_SEND_NAMES`, `llm/provider.py:95,106` | Now or Phase 1. Rename `_send` (for example `_post_once`), then delete the entry, so the list is empty. |
| N8 | Range ends and dropped signs are grounded: `10 engineers` from `5-10 engineers`, `90%` from `80-90%`, `12%` from `-12%`. Also `200 users` from `1 200 users`. | `schema.at_word_edges` | Phase 3 truth guard: compare numbers in context. |
| N9 | Undated projects are never recognised (a project header needs a date). Each one is warned and its bullets are dropped. This is old behaviour. | `parser._is_project_header` | Phase 1, together with the B3 fix. |
| N10 | Known limits, all with a warning: `2016-Present` and `Jan 2019-Dec 2019` written with no spaces lose the start date; `9/10` or `May 20` in a wrapped line counts as a date. | `parser.py`, `schema.py` | Phase 1. |
| N5 | (Still open) ARCHITECTURE section 6 must describe the edge rule, the `<group id>.name` ids and the line-joining rule. | `docs/ARCHITECTURE.md` | Before sign-off (Lead). |

### Round 3, what the Lead should do

Simple rules that close each class:

1. **B3, joining lines.**
   - Never join a line that has a date-like token, an entry separator (` – `, ` — `, ` | `, or ` - ` between words), or a leading symbol. This closes all 5 silent rows.
   - Join every other line to the open bullet, whatever its first letter. When the line starts with a capital letter or a digit and the bullet does not end open, join it **and** add one warning ("line N: joined to the bullet above; check it is not a new entry"). Then an undated header is never silent, and no honest text is lost.
   - A reported line must never cost the bullets after it. Start a new entry from that line (company is the text before the separator, dates empty, warning "dates not recognised"), so the bullets that follow go under it.
   - Add tests for the 5 silent rows, L1 and L2 (all bullets kept), and the restore check in `b3g.py` (the full wrapped bullet is grounded). Check that the real resume still has 0 warnings and the same sha256.
2. **B1, coverage.** Scan `config/` at the strict level (for YAML, check every key and value with `is_send_string`), and scan `.env.example`. Better, and simpler: scan every repo text file except `docs/`, `data/`, tests and lock files, and treat `config/` like product code. Add the config shape above as a self-test.

### Hard rules after round 3

| Rule | Status |
|---|---|
| 1 No sending | Strict product-code rule passes and can fail (9 of 9 mutants caught). **`config/` and `.env.example` are not scanned (B1).** |
| 2 No invented resume content | B2a, B2b, B2c and N1 closed. The parser can still glue a second employer into a bullet without a warning (B3). |
| 3, 4 No scraping, no form filling | Met for Phase 0. |
| 5 Polite crawling | Not applicable in Phase 0; pending marker visible. |
| 6 Privacy | Met. This report holds no personal data, no resume text and no key values. `.env` was never read. |
| 7 Human approval | Met for Phase 0; pending marker visible. |

### Round 3 cleanup

No server or container was started. The mutation check's scratch folder and my scratch copy of the round 2 code were deleted. `data/resume/master_resume.json` does not exist. The only Python process running belongs to the IDE and was started before this round.

## Verdict (round 2)

**FAIL.**

All gate commands pass. Coverage is 99 percent. The real resume parses exactly as before.
The seven small items (QC 6, 13, 14, 15, 20, 21, 23) are done, and their new tests can fail.
B2a and B2b are closed. The exact round 1 shapes of B1, B2c and B3 are now caught.

But for B1, B2c and B3 I found realistic ways around the new rules. Each one brings back the same harm as the original issue:

- **B1 is not closed.** A `.send()` on the drafts resource still passes when the resource comes from a property or helper with a plain name (`self.resource.send(...)`, `self._api().send(...)`). That is a normal Phase 4 wrapper shape. 10 of my 16 attack shapes passed with no finding (9 realistic, 1 deliberate trick).
- **B2c is not closed.** A part of a number split at a decimal point or a thousands comma still counts as grounded. `5%` from `87.5%`, `92%` from `78.92%`, `5M` from `$1.5M` and `5 years` from `2.5 years` all pass. Decimals are in almost every data or AI resume.
- **B3 is not closed.** When bullets have no full stop at the end (very common), a second employer whose dates use a short form (`06/20 – 08/20`, `Jun 20 – Aug 20`, `May'20 – Aug'20`, `2020-21`) is glued into the bullet above. Its bullets go under the first employer, and there are 0 warnings. This is the round 1 symptom: a whole employer is lost, silently.

All three fixes are small. Details and the fixes I expect are under "Each round 1 blocking issue" and "Blocking issues (round 2) in short".

## Round 2

### What was re-checked

1. Every gate command, run by me.
2. The original reproductions of B1, B2a, B2b, B2c and B3, with my own scratch scripts. Then at least 4 attacks per issue and at least 2 honest-input checks per issue.
3. The real resume, counts and hashes only.
4. The small items QC 6, 13, 14, 15, 20, 21, 23, and whether their new tests can fail.

All scratch scripts are outside the project, in the session scratch folder (`qc0r2/qc_g.py`, `qc_p.py`, `qc_p2.py`, `qc_dup.py`, `test_qc_api_dup.py`, `qc_b1.py`, `qc_real.py`, `qc_mut.py`). They use made-up people only ("Asha Mehta", Acme Corp, Globex). I changed no project file except this report.

### Gate commands and output tails

All Python ran as `uv run --no-sync ...` with `UV_LINK_MODE=copy PYTHONUTF8=1`. Pytest ran with `-p no:cacheprovider`.

| Command | Result (tail) |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `92 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs` | exit 0. JUnit: `tests="1167" failures="0" errors="0" skipped="4"`. The 4 skips are the pending markers: rule 2 (phase 3), rule 3 (phase 1), rule 5 (phase 1), rule 7 (phase 4). One Starlette notice about `httpx` in the test client. |
| `pytest --cov=jobhunter --cov-branch --cov-report=term-missing` | exit 0. `TOTAL 1835 stmts, 3 missed, 352 branches, 6 partial, 99%`. Lowest: `cli.py` 94%, `config.py` 98%, `parser.py` 99% (partials `634->exit`, `767->769`). |
| `npm run typecheck` | `tsc --noEmit`, exit 0 |
| `npm run build` | `built in 8.85s`, exit 0 |
| `npm test` | `Test Files 5 passed (5)`, `Tests 41 passed (41)`, exit 0 |
| `docker compose config -q` | exit 0, no output |

### Real resume (counts and hashes only)

My script `qc_real.py` read `data/resume/master_resume.pdf` and printed counts only:

```
warnings: 0
education: 2
experience: 1 bullets=[2]
projects: 3 bullets=[4, 3, 2] tools=[10, 10, 7]
skills: 8 items=[6, 6, 7, 7, 5, 5, 6, 4]
languages: 3 links: 3
facts: 120 unique_ids: 120
sha256: 362333be2e5a2ff4e786541752d51dc95aa85fde50a6e328eeb58584f494a197
regrounded_bad: 0
```

The first 8 lines are identical to the engineers' `real_before.txt` and `real_after.txt` (`diff` gave no output). Every stored fact is still grounded against the new rule. The real resume parses the same. Met.

### Each round 1 blocking issue

#### B1. No-send scanner (hard rule 1): NOT CLOSED

**Original problem, replayed (`qc_b1.py`, through `scan_source`).** All 7 round 1 shapes are now flagged: `self._drafts` stored then `.send`, `drafts_api` alias, `gmail_drafts.send`, short alias `m`, `getattr(..., 'send')`, `BASE + '/drafts' + '/send'`, and TypeScript `.drafts` with `.send` on the next line.

**Attacks (16 shapes):**

| Shape | Result |
|---|---|
| A1. `@property def resource(self): return self._svc.users().drafts()`, then `self.resource.send(...)` | **missed** |
| A2. helper method `def _api(self): return self._svc.users().drafts()`, then `self._api().send(...)` | **missed** |
| A3. `res = lambda: service.users().drafts()`, then `res().send(...)` | **missed** |
| A4. `for r in [service.users().drafts()]: r.send(...)` | **missed** |
| A5. `RES = {'d': service.users().drafts()}`, then `RES['d'].send(...)` | **missed** |
| A6. `'/'.join([BASE, 'users', 'me', 'drafts', 'send'])` posted with a session | **missed** |
| A7. `urljoin(DRAFTS_URL + '/', 'send')` | **missed** |
| A13. TypeScript `const res = () => client.users.drafts; await res().send({ id })` | **missed** |
| A16. `def fire(res, i): return res.send(...)`, called with the drafts resource | **missed** |
| A8. `batch.add(service.users().drafts().send(...))` | flagged |
| A9. `fire = service.users().drafts().send` (stored bound method) | flagged |
| A10. `import aiosmtplib as a` | flagged |
| A12. TypeScript ``fetch(`${API}/drafts/${id}/send`)`` | flagged |
| A14. PowerShell `Invoke-RestMethod .../users/me/messages/send` | flagged |
| A15. `subprocess.run(['/usr/sbin/sendmail', '-t'])` | flagged |
| A11. `__import__('smtp' + 'lib')` | missed (deliberate obfuscation: a note, not blocking) |

**Honest input stays clean:** a full draft-only wrapper (`self._drafts = ...drafts()`, then `create`, `update`, `list`, `get`, `delete`, plus `messages().list` for alerts): `[]`. LLM chat `json={'messages': messages}`: `[]`. `await ws.send(...)` with no mail word: `[]`. TypeScript `api.put('/api/resume/facts', ...)`: `[]`.

**Why this blocks.** ADR-006 says the Gmail scope we will use also allows sending, and this scanner is one of the two guards. A1 and A2 are ordinary ways to write the Phase 4 wrapper. A developer or a coding model could write them by accident, and the test would pass. The test engineer found A2 too, and the engineer listed it as a known limit. But the fix is cheap today: `grep` finds **0** `.send` calls in `backend/jobhunter` and `frontend/src`.

**Fix I expect:**

- In product Python (`backend/jobhunter`, `backend/alembic`) and in `frontend/src`, flag **every** call of a send verb (`.send(`, `.send_message(`, and the rest of `SEND_VERBS`), whatever the object is. Keep an explicit allow list in the test, empty for now. If a later phase needs `socket.send` or similar, it is added to the list by name, in review.
- In product code, also flag a string constant that equals a send verb (`'send'`). This catches A6, A7 and `getattr(x, verb)` with `verb = 'send'`.
- Keep the mail-word rules for the other files (scripts, Docker files, Makefile).
- Add A1 to A7, A13 and A16 to `BAD_SNIPPETS`, and keep the draft-only wrapper as a passing case.

#### B2a. Text glued across lines (hard rule 2): CLOSED

**Original problem, replayed (`qc_g.py`).** Source lines `Programming: Python, Java` and `Scripting: Bash, PowerShell`. `JavaScript` and `Python, JavaScript` are no longer grounded. Before the fix both were.

**Attacks:**

| Attack | Result |
|---|---|
| Skill line ending with a comma, next group joined (`Java,` / `Scripting: Bash`): `JavaScript`, `Java Scripting` | not grounded (good). `Java, Scripting` is grounded: that text is really in the joined unit. |
| Hyphen wrap in a skills run (`Java-` / `Script`): `JavaScript` | not grounded (good). `Java-Script` is grounded: the hyphen is kept, which is the real text. |
| Bullet wrapped with no hyphen (`in Java` / `script runners`): `Javascript` | not grounded (good) |
| Two lines of an unread section (`AWS Cloud` / `Practitioner Essentials`): `AWS Cloud Practitioner`, `CloudPractitioner` | not grounded (good) |
| Tool list in brackets across lines (`[Python, Type` / `Script, SQL]`): `TypeScript` | not grounded (good) |

**Honest input:** a wrapped bullet over two lines is grounded as one text (`Built dashboards in Power BI for 12 teams across 3 regions.`). A hyphen wrap in a skill line (`Event-` / `Driven Systems`) grounds `Event-Driven Systems`. `C++`, `C#`, `React Native` are grounded. The real resume: 120 of 120 facts grounded.

I agree with the engineer's reading: ground inside one logical unit of the source. It is stricter than the old text and the real resume is unchanged. The Lead should still update ARCHITECTURE section 6 (see new finding N5).

#### B2b. Duplicate fact ids (hard rule 2): CLOSED

**Original problem, replayed (`qc_dup.py`).** Two bullets both `exp1.b1`, the first invented: `FactsBank.model_validate` now raises `duplicate_fact_id` with input `'exp1.b1'` only.

**Attacks:**

| Attack | Result |
|---|---|
| A bullet whose id equals a field id (`exp1.company`) | rejected, `duplicate_fact_id` |
| A bullet that reuses a skill item id (`skill.languages.1`) | rejected |
| API: duplicate skill item id in `PUT /api/resume/facts` (scratch test with the project fixtures) | 422, detail names only the id, the invented text is not in the body |
| API: a bullet that reuses a skill id, across sections | 422, same |
| Two education entries with the same id but different fields (one with an invented degree) | accepted, but every fact is checked: `edu1.degree` is flagged. No hiding. |
| Ids that differ by a trailing space | accepted as two ids; the invented one is flagged. No hiding. |

**Honest input:** a normal bank is accepted with no flag. Reversing a skill group's items through the API gives 200 with 0 warnings. Control: an invented bullet edit through the API gives 200 with `Edited text is not found in the PDF (fact id: exp1.b1).`

New gap found while testing, not about duplicate ids: a skill group **name** is not a fact and is never checked (new finding N1).

#### B2c. Part of a word or number counts as grounded (hard rule 2): NOT CLOSED

**Original problem, replayed.** Source `Languages: JavaScript, MySQL, C++, C#, PySpark`, `Strategy: Go-to-market planning`, bullet `Cut report time by 15% for 140 users across 12 teams.` Now not grounded: `Java`, `SQL`, `C`, `Spark`, `Go`, `5%`, `40`, `2 teams`. Still grounded: `C++`, `C#`, `15%`, `140`, `12 teams`.

**Attacks:**

| Source text | Fact tried | Result |
|---|---|---|
| `87.5%` | `5%`, `87` | **grounded** |
| `1,200` | `200` | **grounded** |
| `$1.5M` | `5M` | **grounded** |
| `2.5 years` | `5 years` | **grounded** |
| `78.92%` | `92%` | **grounded** |
| `Python 3.12` | `12`, `Python 3` | **grounded** |
| `Llama-3.1-8B` | `1-8B`, `8B` | **grounded** |
| `ASP.NET` | `.NET`, `NET` | **grounded** |
| `Node.js` | `js` | grounded (note) |
| `R&D` | `R` | grounded (note N3) |
| `scikit-learn`, `T-SQL` | `learn`, `SQL` | grounded (note) |

**Honest input:** `C++`, `C#`, `SQL` (from a real `SQL` item), `Event-Driven Systems`, `React Native`, `Power BI`, `12 teams`, `87.5%`, `1,200`, `2.5 years`, `ASP.NET`, `Node.js` are all grounded, as they should be.

**Why this blocks.** The Lead's B2c says a fact that is only part of a source number must not pass, and lists `5%` from `15%`. `5%` from `87.5%` is the same harm. `5 years` from `2.5 years` and `5M` from `$1.5M` make a claim bigger. The code's own docstring says "A match may not begin or end inside a word or number", and the engineer's design says "the character before must not be a letter or digit". Both are broken:

- `_at_edges` (`backend/jobhunter/resume/parser.py:230-239`) only checks the character before when the fact *starts* with a letter or digit. So `.NET` in `ASP.NET` passes although the character before is a letter.
- A `.` or `,` between two digits is treated as an edge. But `NUMBER_RE` in `schema.py` reads `87.5%` and `1,200` as one number token. So `all_numbers()` does not contain `5%`, while `verify_grounding` says `5%` is grounded. The two guards disagree.

**Fix I expect:** in `_at_edges`, (1) reject a match when the character before it is a letter or digit, whatever the fact starts with; (2) reject when the fact starts with a digit and the text before it is a digit followed by `.` or `,`; (3) reject when the fact ends with a digit and the text after it is `.` or `,` followed by a digit. Add the rows above as tests. Check that the real resume still gives 120 grounded facts.

#### B3. Parser files lines in the wrong place with no warning: NOT CLOSED

**Original problem, replayed (`qc_p.py`).** `Globex – Intern 06/2020 – 08/2020` after a bullet now starts its own entry `exp2` with the right dates. `Page 1 of 2` is dropped with `page number or footer skipped`. `Relevant Coursework: ...` is no longer stored as the degree, and two warnings appear.

**Attacks.** Each made-up resume has one employer `Acme Corp – Analyst Jan 2019 – Dec 2019`, one bullet, then a second employer, then its bullet. Bullets have **no full stop** at the end, which is very common.

| Second employer line | Result |
|---|---|
| `Globex Analytics – Data Intern 06/20 – 08/20` | **glued** into Acme's bullet, Globex's bullet filed under Acme, **0 warnings** |
| `Globex Analytics – Data Intern Jun 20 – Aug 20` | **glued, 0 warnings** |
| `Globex Analytics – Data Intern May'20 – Aug'20` | **glued, 0 warnings** |
| `Globex Analytics – Data Analyst Intern Jun '20 - Aug '20` | **glued, 0 warnings** |
| `Globex Analytics – Data Intern 2020-21` | **glued, 0 warnings** |
| `Globex Analytics – Data Intern (3 months)` | **glued, 0 warnings** |
| Header on one line, dates on the next (`Globex Analytics Pvt Ltd – Data Intern` / `Jun 2020 – Aug 2020`) | company line **glued** into Acme's bullet; the date line becomes an entry with company `Jun` and start `2020`; **0 warnings** |
| Projects: `Stock Forecaster with LSTM Models` (5 words, no date) after a bullet with no full stop | **glued** into the previous project's bullet, **0 warnings** |
| `Globex Analytics – Data Intern, Summer 2020` | not glued, 2 warnings (good) |
| `globex analytics – data intern jun 2020 – aug 2020` (lower case) | own entry `exp2` (good) |
| `Page 1` footer | dropped with a warning (good) |

Control: the same `06/20` and `May'20` lines **with** a full stop on the bullet above give 2 warnings. So the guard depends on the full stop.

**Honest input:** a bullet wrapped over three lines, with a capitalised word inside (`...Power BI and` / `Tableau for 12 teams across 3` / `regions, saving 10 hours a week.`), is joined with 0 warnings. A hyphen wrap (`event-` / `driven pipeline`) is joined. A project with a `Tools:` line and two bullets is right. Education `B.Tech in Computer Engineering CGPA 8.5/10` and a school entry `Class XII (CBSE)` both parse with 0 warnings.

**Why this blocks.** The round 1 harm was "a whole employer is lost and the warnings stay silent". These inputs do exactly that, with realistic Indian resume date forms and the most common bullet style.

**Fix I expect:**

- Treat these as dates in `_DATE_IN_LINE_RE`, so the line is never glued: month with a 2-digit year (`Jun 20`, `May'20`, `Jun '20`), numeric month with a 2-digit year (`06/20`), and a year range with a short end (`2020-21`).
- A capitalised line that holds an entry separator (` – `, ` — `, ` | `, or ` - ` between words) must not be joined to a bullet silently. Either do not join it and warn, or join it and warn.
- A line that is only a date range must not become an entry whose company is a month name. Attach it to the line above as that entry's dates, or warn.
- Add a test for each row marked in bold above. Check that the real resume still gives 0 warnings and the same sha256.

### Small items

| Item | Done? | My evidence |
|---|---|---|
| QC 13: no "port 8000" in the frontend | Done | `client.ts` now says "Cannot reach the backend. Start it with ./jh.ps1 dev or ./jh.ps1 up." `test_frontend_source_never_mentions_busy_ports` passes. |
| QC 14: `.env.example` password matches compose | Done | `.env.example:23` `POSTGRES_PASSWORD=jobhunter_local`, comment on line 21; compose default `jobhunter_local` (lines 11 and 34); README line 28. |
| QC 15: runners read the two port names from `.env` | Done | I ran `Get-PortSetting` from `jh.ps1` on a scratch folder with a made-up `.env` (`JH_BACKEND_PORT=8101`, `JH_FRONTEND_PORT=81a0`, a made-up key line): backend `8101`, frontend `8180` (default, because `81a0` is not digits), shell value `9000` wins. The key line was never read. The Makefile uses two `grep -E '^NAME=[0-9]+'` lines (make itself is not installed). |
| QC 20: reload watches only backend | Done | `jh.ps1:80` and `Makefile:46` have `--reload-dir backend`. |
| QC 21: README beginner steps | Done | README lines 22 to 25 and 49: uv install, `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, `Copy-Item .env.example .env`, `New-Item -ItemType Directory -Force data/resume`, phase labels on `run-pipeline` and `backup`. |
| QC 23: jest-dom not deprecated | Done | `package.json` pins `6.9.1`; the lock file has `6.9.1`. 41 frontend tests pass. |
| QC 6: browser-automation names | Done | `mechanicalsoup`, `nodriver`, `pydoll`, `drissionpage`, `chrome-remote-interface`, `taiko` are in the list, with self-tests. Lock files are clean. |

**The new devops tests can fail.** My script `qc_mut.py` copied the runner files, README, compose, `.env.example`, `frontend/src` and the test file into a scratch tree. With no change: `10 passed`. Then one change at a time:

| Change | Result |
|---|---|
| "port 8000" put back in `client.ts` | `1 failed` |
| `.env.example` password set back to `change_me_local_only` | `1 failed` |
| `jh.ps1` reads a third name (`GROQ_API_KEY`) | `1 failed` |
| `jh.ps1` regex loosened to `=(.*)$` | `1 failed` |
| `--reload-dir backend` removed from `jh.ps1` | `1 failed` |
| the `Set-ExecutionPolicy` line removed from README | `1 failed` |

The scratch tree was then deleted.

### New findings (round 2)

| # | Finding | Where | Fix in phase |
|---|---|---|---|
| N1 | A skill group **name** is not a fact. An invented name ("Kubernetes Certified Administrator") saved through `PUT /api/resume/facts` gives 200 with 0 warnings. Control: an invented bullet gives the warning. ARCHITECTURE line 210 says "every string shown to the owner is grounded". The LaTeX template will print group names. | `schema.py` `iter_facts` (no group name), `SkillGroup.name` | With the round 3 fixes if cheap, and before Phase 3 at the latest. Yield the name as a fact (id `skill.<slug>.name`). |
| N2 | A later bullet that starts with a glyph not in the list is merged into the bullet above with 0 warnings: `➤` (U+27A4), Word's level-2 `o`, and (from the test engineer) `·`, `—`, `→`, `»`, `+`, `>`, `◆`, `▸`. The text stays under the right entry, so nothing is lost. | `parser.py:90-92` | Phase 1. Warn when a joined line starts with a symbol, or with `o ` after a glyph bullet. |
| N3 | Whole words count as grounded, so `R` is grounded from `R&D` and `Spring` from `Spring 2021`. This is by design for literal grounding. But the Phase 3 truth guard must check any skill in a tailored resume against `vocabulary()`, not only against the raw text. | Phase 3 design | Phase 3. Add to the truth-guard tests. |
| N4 | Static limits of the scanner that stay after the B1 fix: `__import__('smtp' + 'lib')`, names built at run time, `eval`. These are deliberate tricks. ADR-006's wrapper (no send method) is the second guard. | `test_no_send.py` | Note only. |
| N5 | ARCHITECTURE section 6 (line 208) still says grounding is "after whitespace normalising". The code now grounds inside one logical unit, at word edges. | `docs/ARCHITECTURE.md:208` | Before sign-off (Lead). |
| N6 | Issue 19 is only partly done. The duplicate-id 422 holds only the id. Other validation errors (for example a wrong type) still copy part of the request body into the 422 `input` field. | FastAPI default handler, `main.py` | Phase 1, as planned for issue 19. |

### Hard rules after round 2

| Rule | Status |
|---|---|
| 1 No sending | Test passes and can fail. The round 1 shapes are caught. **Still misses a resource from a property or helper with a plain name (B1).** |
| 2 No invented resume content | B2a and B2b closed. **Parts of decimal or comma numbers still pass (B2c).** New gap N1 (group names). |
| 3, 4 No scraping, no form filling | Met for Phase 0. Denylist extended (QC 6). |
| 5 Polite crawling | Not applicable in Phase 0; pending marker visible. |
| 6 Privacy | Met. Hard-rule privacy tests ran (not skipped). This report holds no personal data, no resume text and no key values. |
| 7 Human approval | Met for Phase 0; pending marker visible. |

### Round 2 cleanup

No server, process or container was started. No project file was changed except this report. The scratch copy for the mutation check was deleted. `data/resume/master_resume.json` does not exist (it did not exist at the start). The `.env` file was never printed.

### Blocking issues (round 2) in short

1. **B1 rest:** flag every send-verb call in product code (no `.send` exists today), and the string `'send'`. Add the 9 missed shapes as tests.
2. **B2c rest:** in `_at_edges`, a `.` or `,` between digits is inside the number, and the character before a match must never be a letter or digit. Add the number and `.NET` cases as tests.
3. **B3 rest:** know 2-digit-year and `2020-21` dates, never join a capitalised line with an entry separator to a bullet without a warning, and never make a date-only line into an entry named after a month. Add the bold rows as tests.

## Round 1 (FAIL)

### Verdict (round 1)

**FAIL.**

All gate commands pass, and coverage is 99 percent. The Phase 0 "done when" condition works when I run it.
But I verified three blocking issues. Two of them are holes in the guards for hard rules 1 and 2. The third is the parser filing resume lines in the wrong place without saying so.
All three have small, clear fixes. Nothing else blocks.

### What was checked (commands and output tails)

All Python ran as `uv run --no-sync ...` with `UV_LINK_MODE=copy PYTHONUTF8=1`. Pytest ran with `-p no:cacheprovider`.

| Command | Result (tail) |
|---|---|
| `ruff check backend` | `All checks passed!` |
| `ruff format --check backend` | `89 files already formatted` |
| `mypy` | `Success: no issues found in 35 source files` |
| `pytest -q -rs` | `702 passed, 4 skipped, 1 warning`. The 4 skips are the pending markers: rule 2 (phase 3), rule 3 (phase 1), rule 5 (phase 1), rule 7 (phase 4). The warning is a Starlette notice about `httpx` in the test client. |
| `pytest --cov=jobhunter --cov-branch --cov-report=term-missing` | `TOTAL 1718 stmts, 3 missed, 314 branches, 6 partial, 99%`. Lowest files: `cli.py` 94%, `pdf_text.py` 96%, `config.py` 98%, `parser.py` 99%. Everything else 100%. |
| `npm run typecheck` (frontend) | `tsc --noEmit`, exit 0 |
| `npm run build` | `47 modules transformed`, `built in 3.12s`, exit 0 |
| `npm test` | `Test Files 5 passed (5)`, `Tests 41 passed (41)` |
| `docker compose config -q` | exit 0, no output |

Phase 0 "done when", run by me:

- **API flow** on an isolated server (`127.0.0.1:8113`, scratch SQLite and scratch data folder, made-up fixture PDF, DEBUG logs): health ok; status `resume.exists=false`; GET resume before parse 404; parse upload 200, status `parsed`, 0 warnings; an invented edit to `exp1.b1` gave 200 with the warning `Edited text is not found in the PDF (fact id: exp1.b1).`; restoring it gave 0 warnings; confirm 200, status `confirmed`, `master_resume.json` written in the scratch folder only and equal to the facts; a text file upload 400. Server log: 15 lines, 0 matches for the fixture name, email, the invented text or key patterns.
- **Docker:** `docker compose up -d --no-build` -> db, backend and frontend all `healthy`. Through `http://127.0.0.1:8180`: `/api/health` ok, `/`, `/resume`, `/settings`, `/jobs/123` all 200 `text/html`, `/api/resume` 200 (the parsed resume can be viewed). API on 8100 answers. Ports are `127.0.0.1:8100->8000` and `127.0.0.1:8180->80`, the database is not published. Alembic in the container: `0002 (head)`. Then `docker compose down` (volume `jobhunter_pgdata` kept).
- **Privacy search** (my own script, counts only): the email, phone and name line were read from the real resume PDF at run time. 161 committable files: 0 hits. All git history patches: 0 hits.
- **Reproductions of the reviewer findings:** see each issue below. Scratch scripts are outside the project.

### Blocking issues

#### B1. The no-send test misses `.send()` on a stored Gmail resource (hard rule 1)

- **Where:** `backend/tests/hard_rules/test_no_send.py:13` and `:36-74` (`RESOURCE_WORDS` is matched by exact word).
- **Evidence:** I called `scan_source` on these snippets. All returned `[]` (not flagged):
  - a class with `self._drafts = s.users().drafts()` and later `self._drafts.send(userId='me', ...)`
  - `drafts_api = service.users().drafts()` then `drafts_api.send(...)`
  - `gmail_drafts.send(...)`
  - `m = service.users().messages()` then `m.send(...)`
  - `getattr(service.users().drafts(), 'send')(...)`
  - `url = BASE + '/drafts' + '/send'`
  - TypeScript `gmail.users.drafts` with `.send({ id })` on the next line

  The control `drafts = ...; drafts.send(...)` is flagged. ARCHITECTURE section 9 says this test catches "`.send(` on Gmail resources". ADR-006 says the Gmail scope we will use also allows sending, so this scanner is one of only two guards. A wrapper class that keeps the drafts resource in `self._drafts` is the most likely Phase 4 shape, and the test would pass. OWNER_TODO also tells the owner "a test fails the build if anyone adds one".
- **Fix I expect:** count a chain word as a mail resource when it *contains* `draft`, `message`, `gmail`, `smtp` or `mail`, not only when it equals one. Flag `getattr(..., "send")`. Flag a string that contains both `/drafts` or `/messages` and `/send` pieces in the same expression, or simply any string literal `"/send"`. Let the JavaScript pattern cross one line break. Add each missed snippet above to `BAD_SNIPPETS`. Also add (non-blocking part, same round if cheap): `sendgrid`, `mailgun`, `postmark`, `nodemailer`, `Send-MailMessage`, and scan `*.ps1` and `backend/alembic`.

#### B2. The grounding check (the Phase 0 guard for hard rule 2) has two bypasses

The design says an edit that is not in the PDF is saved but flagged. `verify_grounding` is that flag, and Phase 3's truth guard reuses it. Both bypasses let text that is not in the resume pass with no flag.

- **B2a. Text glued across lines counts as grounded.**
  - **Where:** `backend/jobhunter/resume/parser.py:138-148` (`_Source.holds` also compares with all whitespace removed, over the whole text).
  - **Evidence:** source lines `Programming: Python, Java` and `Scripting: Bash, PowerShell`. `verify_grounding` says `JavaScript` is grounded, and `Python, JavaScript` is grounded. The resume never says JavaScript. ARCHITECTURE section 6 says grounding is "after whitespace normalising", which this goes beyond.
  - **Fix I expect:** drop the whole-text squashed comparison. Allow the no-space join only where `_join_wrapped` uses it (a hyphen at a line end followed by a letter), or ground against the parser's logical units. Add the Java/Scripting test.
- **B2b. A duplicate fact id hides an invented fact.**
  - **Where:** `backend/jobhunter/resume/schema.py:160-161` (`all_facts` builds a dict, the last id wins), used by `service.py:124-128` (`save_facts`).
  - **Evidence:** a facts bank with two bullets both called `exp1.b1`, the first one invented ("Led a team of 40 engineers ..."), is accepted by `FactsBank.model_validate` (what `PUT /api/resume/facts` uses). `verify_grounding(all_facts().values(), ...)` returns `[]`. Checking every fact instead returns `['exp1.b1']`. The invented bullet is stored first.
  - **Fix I expect:** a `FactsBank` validator that rejects duplicate fact ids (the API then answers 422). Add a test.

#### B3. The parser files resume lines in the wrong place and gives no warning

- **Where:** `backend/jobhunter/resume/parser.py:327-350` (`_group_lines` glues any unknown line onto the open bullet), `:57` (`_BULLET_RE`), `:407-444` (any line after an education header becomes the degree).
- **Evidence** (made-up text, my script, each with `warnings=0`):
  - A second job header with numeric dates, `Globex – Intern 06/2020 – 08/2020`, is glued into the first job's bullet: `'Built dashboards for 12 teams. Globex – Intern 06/2020 – 08/2020'`. Its own bullet is then filed under the first employer. A whole employer is lost.
  - A page footer `Page 1 of 2` is glued into the bullet before it.
  - `Relevant Coursework: ML, Statistics, DBMS` after an education header is stored as the degree.

  Glued text still passes grounding, so nothing catches it. The owner's real resume parses with 0 warnings and no glued lines (checked by two reviewers, counts only), and the owner checks the result in the UI. But warnings exist so the owner knows where to look, and here they stay silent while an employer disappears.
- **Fix I expect:** treat a line as a wrapped continuation only when it cannot start something new: it must not hold a date or date range, must not look like a page footer, and must not start with a bullet glyph. Otherwise add a warning such as `line N: possible entry header not recognised`. Add `➢ ○ ■ ► ✓ ❖` to `_BULLET_RE`. When the line after an education header has no degree word, store no degree and warn. Add a parser test for each case above.

### Non-blocking issues

I reproduced the items marked (R). Items marked (C) I confirmed by reading the code. The rest I took from the reviewers after reading the code they named.

| # | Issue | Where | Fix in phase |
|---|---|---|---|
| 1 | (R) Cross-site writes and foreign Host headers are accepted. With `Origin: http://evil.example` a multipart upload gave 200 and confirm gave 200. `Host: rebind.attacker.example` GET resume gave 200. A hostile web page could replace or confirm the master resume. | `backend/jobhunter/main.py:35-48` | Phase 1. Must be done before Phase 4 adds approve and draft endpoints (rule 7). Add TrustedHostMiddleware and an Origin check or custom header on non-GET routes, with tests. |
| 2 | (R) uvicorn's own loggers skip the redaction filter. A traceback with a made-up email logged through `uvicorn.error` showed the email (`email visible=True`). No current path is known to log personal data this way. | `backend/jobhunter/logging_setup.py:78-89` | Phase 1 (the pipeline adds many error paths). Attach the filter to `uvicorn`, `uvicorn.error`, `uvicorn.access`, or start uvicorn with a log config. Add a test. |
| 3 | (R/C) `httpcore` follows the app log level. At DEBUG it is DEBUG, and the reviewer showed it logs the full `Authorization` header when a key holds a newline. | `logging_setup.py:89`, `llm/provider.py:106-118` | Phase 1. Pin `httpcore` and `httpx` at WARNING. Reject keys that are not printable ASCII. |
| 4 | (C) No page, text or time cap on PDF parsing. The reviewer measured a 8 KB, 50-page PDF taking 94 s. | `backend/jobhunter/resume/pdf_text.py:37-41` | Phase 1. Reject PDFs over a few pages, cap text size. |
| 5 | (C) Two uploads at once: on Windows one can fail with 500, and `uploaded_resume.pdf` can hold the other upload's bytes. Nothing reads that file today, and each DB row is consistent with its own bytes. | `backend/jobhunter/resume/service.py:98-102`, `:280-294` | Phase 3, before anything reads the copy. Name it by sha256 or write it after the commit; retry `os.replace` on PermissionError. |
| 6 | (C) Browser-automation denylist misses `mechanicalsoup` (made to fill and submit forms), `nodriver`, `pydoll`, `DrissionPage`, `chrome-remote-interface`, `taiko`. The test meets the ARCHITECTURE spec (playwright, selenium, puppeteer). | `backend/tests/hard_rules/test_no_browser_automation.py:15-32` | **Done (round 2): all six names added, with self-tests.** Was: With the B1 fix round, or Phase 1. |
| 7 | Bullet `numbers` and `terms` sent by the client are stored as sent, never recomputed. `all_numbers()` recomputes from text, so the truth guard is not fooled today. | `service.py:124-140` | Phase 2. Recompute on save. |
| 8 | A stale write from a second browser tab silently overwrites the first tab's edit; confirm has no version. | `api/schemas.py:29-32`, `api/resume.py:81-87` | Phase 1. Send `updated_at` from the client and compare it. |
| 9 | On SQLite, timestamps come back without a time zone, so GET returns times with no offset and the "Confirmed on" date can be a day early in India between 00:00 and 05:30. | `db/base.py:34-39`, `api/schemas.py:22-24` | Phase 1. |
| 10 | The daily call limit can be passed inside one call (limit 5 ended at 7). | `llm/router.py:120-128`, `:182-193` | Phase 1. Check before every attempt. |
| 11 | Term and number false matches: `C++` also gives `C`, `Go-to-market` gives `Go`, `8xA100` gives `8xA`. | `parser.py:591`, `schema.py:23-29` | Phase 2 (scoring uses them). |
| 12 | Parser puts the job title in `company` when the title comes first (`Data Analyst – Acme Corp ...`). This cannot be told apart safely, so the owner must fix it in the UI. | `parser.py:457-466` | Phase 1. Optional warning. |
| 13 | (R) The frontend error text says "port 8000". The API is on 8100 and 8000 belongs to another project of the owner. | `frontend/src/api/client.ts:49` | **Done (round 2).** Was: Now (one line). |
| 14 | (C) `.env.example` sets `POSTGRES_PASSWORD=change_me_local_only`, compose defaults to `jobhunter_local`. Creating `.env` after the first Docker start locks the backend out of the database. | `.env.example:23`, `docker-compose.yml:11` | **Done (round 2).** Was: Now. Make them match, add one README line. |
| 15 | (C) `jh.ps1` reads `JH_BACKEND_PORT` and `JH_FRONTEND_PORT` only from the shell, not from `.env`, but README line 47 and `.env.example` say `.env` works. | `jh.ps1:14-15`, `README.md:47` | **Done (round 2): `jh.ps1` and the Makefile read only the two port names.** Was: Phase 1. |
| 16 | `/docs` and `/openapi.json` are served even when `JH_ENV=prod` (my probe: `/docs` 200). | `main.py:39` | Phase 1. |
| 17 | `scrub_contact` misses unusual email and phone forms (`x @ y.com`, `[at]`, double spaces). The real resume is fully scrubbed (reviewer, counts only). | `llm/scrub.py:10-20` | Phase 2. |
| 18 | Docker bootstraps `uv` with no version pin or hash; base images float. App packages are hash-locked. | `Dockerfile.backend:1,17`, `Dockerfile.frontend:1,8` | Phase 5. |
| 19 | 422 errors echo the request input in `detail`. Only the local client sees it; it is not logged. | FastAPI validation on `PUT /api/resume/facts` | **Partly done (round 2): the duplicate-id 422 holds only the id. Rest in Phase 1 (see N6).** Was: Phase 1. |
| 20 | Dev auto-reload watches the whole folder, including `data/`, so a file written there restarts the API mid-request. | `jh.ps1:62-65` | **Done (round 2).** Was: Phase 1. Add `--reload-dir backend`. |
| 21 | README gaps: script permission (`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`), `Copy-Item .env.example .env`, create `data/resume/`, uv install line, mark `run-pipeline` and `backup` as not built yet. | `README.md` | **Done (round 2). Full check still in Phase 5.** Was: Phase 1 (small), full check in Phase 5. |
| 22 | Vite answers only on `[::1]:5173`, not on `127.0.0.1:5173`. `localhost` works. | `frontend/vite.config.ts` | Optional. |
| 23 | `@testing-library/jest-dom@6.10.0` is marked deprecated by npm. | `frontend/package.json` | **Done (round 2): pinned to 6.9.1.** Was: Phase 1. |
| 24 | `complete_json` can end as `all_failed` instead of `bad_json` when the correction retry hits network errors. ARCHITECTURE 5.4 says `bad_json`. | `llm/router.py:197-209` | Phase 1. Document or change. |
| 25 | Test gaps: budget tests use the real clock (can flake at midnight UTC); the parse-race test never reaches the retry path on SQLite. | `tests/llm/test_router.py`, `tests/llm/test_usage.py`, `tests/resume/test_concurrent_parse.py` | Phase 1. |
| 26 | (C) `docs/PROGRESS.md` still lists tasks 0.2 to 0.8 as `todo` and has no open issues, though the work is built. | `docs/PROGRESS.md:49-66` | Before sign-off (Lead). |

### Checklist

Master prompt section 13 and the Phase 0 line of section 12.

| Item | Status | Evidence |
|---|---|---|
| Tests never use live network, real Gmail or paid APIs | Met | `tests/conftest.py` turns off the `.env` file and removes both API keys. Provider tests use mocked transports. 702 tests pass with real keys present in `.env`. |
| Unit and integration tests; core at 80 percent or more | Met | 99 percent with branch coverage. Lowest file 94 percent. |
| Evaluation sets with numbers | Not applicable in Phase 0 | They start in Phases 2, 3, 4 and 6. |
| UI smoke tests for the main flows | Met | 5 vitest files, 41 tests, including `ResumePage.test.tsx`, `App.test.tsx`, `ApiDown.test.tsx`. The run reviewer also checked the pages at 390 and 1280 pixels wide. |
| Lint and type checks clean (ruff, mypy, tsc) | Met | See the gate table. |
| Gate 1: all tests, lint and type checks pass, output shown | Met | See the gate table. |
| Gate 2: "done when" shown working | Met | `docker compose up` gives a healthy API and UI shell on 8180; the resume can be viewed there. Parse, edit, warning, confirm and `master_resume.json` were run on the same code on an isolated server (and by the run reviewer in `./jh.ps1 dev`). |
| Gate 3: every hard rule still has a passing test | Partly met | Every rule has a test or a visible pending marker, and they pass. But the rule 1 and rule 2 tests have verified blind spots (B1, B2). |
| Gate 4: no secrets or personal data in code, logs, fixtures, git history | Met | My search: 161 files and all history, 0 hits. Hard-rule tests for keys and personal data ran (not skipped). Server log of my run: 0 hits. Reviewer: no key in images or image history. |
| Gate 5: errors handled (broken source, bad LLM reply, missing key) | Met for Phase 0 | Parser never raises (`parse_resume` guard, adversarial inputs did not crash). Bad JSON and provider errors are tested in `tests/llm/test_complete_json.py` and `test_router.py`. A missing key shows `configured: false`. Broken job sources arrive in Phase 1. |
| Gate 6: docs current (README, ARCHITECTURE, PROGRESS, OWNER_TODO) | Partly met | ARCHITECTURE matches the code I checked (ports, `source_links`, one-master index). PROGRESS task table is stale (issue 26). README's `.env` port claim is wrong (issue 15). OWNER_TODO's "a test fails the build" claim needs B1. |
| Gate 7: Lead signs off in this file | Pending | See the end of this file. |
| Phase 0 scope: repo, Docker Compose, DB and migrations, config, LLM provider interface with fallback, logging, lint and type checks, resume parsed into the facts bank | Met | All present and run. Migrations at `0002 (head)` in Docker. Tailoring modules and `config/tailoring.yaml` are Phase 3 work (ADR-011) and correctly absent. |

### Hard rules

| Rule | How it is enforced now | Test file | Status |
|---|---|---|---|
| 1 No sending | No mail code exists. Scanner over `backend/jobhunter` and `frontend/src`. | `tests/hard_rules/test_no_send.py` | Test passes and can fail, **but misses likely shapes (B1)** |
| 2 No invented resume content | Parser grounding check drops ungrounded facts; edits are flagged by `verify_grounding`. Truth guard is Phase 3 (pending marker shown). | `tests/resume/test_resume_parser.py`, `tests/resume/test_concurrent_parse.py`, registry skip "pending phase 3" | Phase 0 part passes, **but has two bypasses (B2)** |
| 3 No scraping of login or forbidden sites | No fetcher exists yet. No browser automation dependency. | `tests/hard_rules/test_no_browser_automation.py`, registry skip "pending phase 1" | Met for Phase 0; pending marker visible |
| 4 No auto form filling | No browser automation in `uv.lock`, `package-lock.json` or imports. | `tests/hard_rules/test_no_browser_automation.py` | Met (name list gaps: issue 6) |
| 5 Polite crawling | No crawler yet. | registry skip "pending phase 1" | Not applicable in Phase 0; pending marker visible |
| 6 Privacy | `.gitignore`, `SecretStr`, redacting log filter, contact scrub before LLM calls, no keys in images. | `tests/hard_rules/test_privacy.py`, `test_personal_data_not_in_repo.py`, `test_env_values_not_in_repo.py`, `tests/llm/test_secrets.py`, `tests/llm/test_scrub.py`, `tests/core/test_logging.py` | Met (gaps: issues 2, 3, 17) |
| 7 Human approval | Nothing leaves the machine in Phase 0 except LLM calls, and the resume flow makes none. Confirm is a click. | `tests/hard_rules/test_no_send.py`, registry skip "pending phase 4" | Met for Phase 0 (cross-site confirm: issue 1) |
| Owner rule: resume layout (ADR-011) | Phase 3 work. | none yet | Not applicable in Phase 0 |

### What could not be checked

- Confirm through the Docker stack itself. It would write `master_resume.json` into the owner's real data folder. I ran confirm on the same code on an isolated server instead.
- Real Groq and Gemini calls. Not allowed; tests use mocks only.
- The Vite dev server and a real Ctrl+C in a PowerShell window. Taken from the run reviewer.
- Real two-column or multi-page PDFs from other resume builders. Only text-shaped cases and the made-up fixture were used.
- How much browser "local network access" protection reduces issue 1 in the owner's own browser.

Cleanup: the 8113 server is stopped, `docker compose down` was run (volume kept), nothing listens on 8100, 8180, 5173 or 8113, no `jobhunter` or `jh-qc` container is left, and `data/resume/master_resume.json` does not exist (it did not exist before).

## Lead sign-off

- [x] Read by the Lead (2026-12-16). Decision: **Phase 0 accepted.**
- The Lead re-ran every gate on the Linux device after the last fix, and again after the line endings were changed from Windows (CRLF) to Linux (LF): 1627 passed and 4 skipped (the pending rules 2, 3, 5 and 7), 41 frontend tests passed, ruff, ruff format, mypy and tsc clean, frontend build OK. The real resume matches every baseline line (0 warnings, 128 facts, same sha256).
- The owner approved two extra narrow fixes after the round limit: F1 (an open tool list took in the next project header) and F1-rest (the warning on a project-like line joined to an open tool list).
- ARCHITECTURE section 6 now describes the line-joining rule and the `<group id>.name` facts.
- The non-blocking items (X1, X4, X5, N2, N4, N8, N9, A5, A8, the `Name |` pipe kept in a dated project header, and the earlier lists) go to Phase 1 "Open issues" in `docs/PROGRESS.md`.
