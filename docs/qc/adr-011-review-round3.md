# ADR-011 revision 3: open review findings

Date: 2026-12-13. Status: **open, work stopped after three review rounds** (project rule: three failed QC rounds on the same issue, stop and explain to the owner).

Two independent reviewers read revision 3. The findings below are still open. They are Phase 3 work (resume tailoring). Phases 0 to 2 do not depend on them.

Lead recommendation for the start of Phase 3:

1. Turn term swaps off by default (`reword.enabled: false`). Tailoring then only selects and reorders the owner's own bullets. This closes every swap finding, and still meets the owner's request ("reword at most lightly").
2. Replace the JUnit report with a conftest hook that writes `gate.json` (outcome and markers of every test, and the deselected count). Run the gate in two parts: the whole suite on the host with an exact allow-list of skips, and the `latex` tests in Docker.
3. Define `apply_hand_edits` as: load the stored plan, check versions, apply the edits, never rebuild the plan.

All examples in the findings use made-up text.

## Reviewer: Fresh loophole hunt on ADR-011 revision 3 (term swaps D1, hand edits D2, gate counting D3,

### [blocking] Word edges count a full stop as an edge, so a swap can break a tool name such as 'Node.js'

- Where: ADR point 8 step 2 (word edges); ARCHITECTURE 6.1 swaps.find_swaps; point 7 swap tests
- Evidence: ADR point 8: "A term is matched only at word edges (the character before and after it is not a letter or a digit)". Matching also "ignores upper and lower case". The start list has "JS / JavaScript". The only word-edge test is "\"ML\" is not found inside \"HTML\"".
- Suggested fix: Define a word edge as the start or end of the text, a space, or one of , ; : ( ) that is itself followed by a space or the end. A '.', '-', '/', '+', '#' or apostrophe directly next to a letter or digit is not an edge. Add swap tests for 'Node.js', 'Vue.js', 'ML.NET', 'C#' and 'scikit-learn' next to a term. Made-up scenario: Asha Mehta's bullet says 'Built a dashboard in Node.js'. A job ad lists 'Node, React, JavaScript' and never writes 'js'. The rule finds 'js' at a word edge (a full stop before it, the end after it), and the job holds 'JavaScript' but not 'JS'. So the swap gives 'Node.JavaScript'. check_swapped accepts it, because one listed span was replaced by a term of the same group. The truth guard accepts it, because "the terms of one synonym group count as one term". Read-back matches the plan. The owner gets a tool name that does not exist.

### [blocking] An abbreviation with two meanings lets a swap add a tool the owner never used

- Where: ADR point 8 step 2 and step 4 (truth guard); Rejected options; OWNER_TODO swap line
- Evidence: Rejected options: "A term swap from a fixed list cannot change the meaning." Point 8 step 4: "The terms of one synonym group count as one term." Start list: "GCP / Google Cloud", "LLM / large language model", "ML / machine learning".
- Suggested fix: Allow a swap only when a term of that group already appears in the owner's own Skills section or in the tools line of that entry. Those lines are the owner's own statement of the tool, read from the template. Otherwise there is no swap. Add a 'context' test for each start group. Also change the Rejected options sentence to say that a swap keeps the meaning only for terms that have one meaning in the owner's resume. Made-up scenario: Rohan Iyer did data work in a clinical trial. His bullet says 'Checked 40 trial sites for GCP compliance' (GCP here means Good Clinical Practice). A job ad says 'Google Cloud' and not 'GCP'. The swap gives 'Checked 40 trial sites for Google Cloud compliance'. Every swap rule passes. The truth guard counts the group as one term, so it does not see a new tool. The page gate passes. The resume now claims cloud work that never happened. Hard rule 2 is broken while every check passes. The same happens with 'LLM' (a law degree) and 'ML' (millilitre).

### [blocking] The Phase 3 gate never requires the swap, loader, recovery, hand-action, reader or version tests, and the builder sets the count floor

- Where: ADR point 7 'How they run' (gate line); PROGRESS to-do lines 47 and 52; ARCHITECTURE 6.1 Rules 'Tests and the Phase 3 gate'
- Evidence: PROGRESS: "`backend/tests/latex_required.txt` (the engine check test on the real files and the four real-file tests of ADR-011 point 7, by test name)". ADR gate: "the number of passed `latex` tests equals the number that `pytest --collect-only -m latex` lists, and is at least the number in `backend/tests/latex_expected_count.txt`; and every test named in `backend/tests/latex_required.txt` passed."
- Suggested fix: Replace latex_required.txt with one required list for the whole of point 7. It names at least one test per bullet of point 7, and one test per made-up pair of the swap tests, whether or not the test needs the engine. The gate checks that every named test passed. Write the minimum counts (latex tests and all tests) into the Phase 3 plan, signed by the Lead. The QC report then checks `git log -p` of both files, so a count that went down or a name that was removed fails the gate. Made-up scenario: the builder writes the 5 required real-file tests and some fixture layout tests, and sets latex_expected_count.txt to the number it has. The swap tests (the only proof of D1), the loader tests, the recovery tests (a) to (f) with the fake compiler and the hand-action tests do not need the engine, so they carry no `latex` marker. Nothing in the gate counts them or names them. They are never written, and the gate line still reads all green.

### [blocking] apply_hand_edits cannot keep the owner's edits as written, and it skips the version check

- Where: ADR point 8 'Hand actions' (Function line); ARCHITECTURE 6.1 service.apply_hand_edits, plan.build_plan, types.TailorPlan
- Evidence: ARCHITECTURE: "Marks them in owner_actions, then the same path as tailor_resume after the ranking, ensure_engine included." The path of tailor_resume is "ensure_engine, check_versions, ranking (...), build_plan, check_plan, ...", and `def build_plan(doc: TemplateDoc, ranking: Ranking, job_text: str, cfg: TailoringConfig) -> TailorPlan` has no input for an earlier plan or for edits. ADR point 8: "It runs the same path as a tailoring run after the ranking, the fresh engine check included."
- Suggested fix: Define apply_hand_edits fully. Load the stored plan. Run check_versions. Refuse if the SHA-256 of main.tex or the facts-bank hash differs from the values stored with the tailored row (store both). Apply the edits to the stored plan. Never call build_plan. Treat rejected swap ids as a deny list that find_swaps never adds back. Then check_plan, render, the source checks, compile, the gate and recovery. Add tests: a rejected swap never comes back; an owner move survives; a changed main.tex refuses the hand edit. Made-up scenario 1: Asha rejects the swap 'ML to machine learning' and moves bullet 3 to the top. The path 'after the ranking' runs build_plan, which builds the order and the swaps again from the ranking and the job text. Her move is lost, and the rejected swap is in the PDF again. The rule 'recovery never takes back an owner action' still holds on paper, because build_plan is not recovery. Made-up scenario 2: Asha changes a bullet on Overleaf and saves the new main.tex and PDF, but she does not press Parse. Then she opens yesterday's tailored resume and moves a bullet. The fresh engine check passes, because the new tex matches the new PDF. check_versions is before the ranking, so it does not run. The stored Swap(start, end) offsets now point into different text.

### [non_blocking] check_swapped does not check that the replaced span held a term of the group

- Where: ADR point 8 step 2 (check_swapped); ARCHITECTURE 6.1 swaps.check_swapped; point 7 swap tests
- Evidence: ADR: "`check_swapped` proves that the new text equals the original with exactly the listed spans replaced, each by a term of the same group." Test: "`check_swapped` refuses any change outside the listed spans."
- Suggested fix: Say it exactly: for each span, original[start:end] matches a term of group g (ignoring case), the span sits at word edges, it is outside any command and on one source line, spans do not overlap, and new_term is a different term of the same g. Add tests: a span over a number or a tool name with a valid new_term is refused, and overlapping spans are refused. Made-up scenario: a stale plan, a bug, or a stored plan holds Swap(start=24, end=26, group=0, new_term='machine learning') over '12' in 'cut cost by 12 percent'. The text outside the span is unchanged and the new term is in group 0, so check_swapped as written accepts it. A number is lost.

### [non_blocking] The sandbox probe can pass without testing anything

- Where: ADR point 3 'Engine check' (sandbox probe); ARCHITECTURE 6.1 latex_compile.sandbox_probe; point 7 compile safety tests
- Evidence: ADR: "The probe tries to read a file outside its folder, to write a file outside its folder, and to run a program with `\write18`. All three must fail." Flags: "`-halt-on-error` (stop at the first error)". The research note says reading `/etc/passwd` is blocked under openin_any=p, which is an error stop.
- Suggested fix: Run three separate probe compiles, one per attempt. Each one writes a marker line to the log just before its attempt, and the probe asserts that the marker is there. The read target must be a sentinel file that the probe itself creates next to the work folder, with a known random content, so a missing file can never count as 'blocked'. The write target is a path the probe checks afterwards. \write18 tries to create a marker file. Add a positive control: the same read inside the work folder must succeed. sandbox_probe must build its environment with the same function as compile_pdf. Made-up scenario: the read attempt causes an error, halt-on-error stops the run, and the write and \write18 lines never run. All three 'failed', so the probe passes. On MiKTeX, where openin_any may do nothing, a probe that reads a file that does not exist also 'fails' for the wrong reason, and the owner is told the engine is safe.

### [non_blocking] A JUnit XML report cannot show xpassed or deselected tests, so those two zeros are always zero

- Where: ADR point 7 'How they run'; PROGRESS line 46 and 52
- Evidence: ADR: "pytest writes a JUnit XML report into `/app/data/tmp`. A small check in the same container reads the report and prints one line of counts." Gate: "0 xfailed, 0 xpassed and 0 deselected". My probe run (-k plus --junitxml) printed "1 passed, 1 deselected, 1 xpassed" in the terminal, but the XML said tests="2" skipped="0": the xpassed test was a plain pass and the deselected test was not there at all.
- Suggested fix: Get the counts from pytest itself: a small conftest hook (pytest_terminal_summary) writes terminalreporter.stats counts (passed, failed, error, skipped, xfailed, xpassed, deselected) and the exit status to a JSON file in /app/data/tmp. The printed line must include pytest's own exit code, not the exit code of the checker script. Also compare the total collected count with the number in the Phase 3 plan, because a conftest hook that removes items by itself is not counted as 'deselected' by pytest either. Made-up scenario: pyproject addopts gets `-k "not slow"` during a fix round. Non-latex tests are dropped from both runs. The JUnit check prints '0 deselected', and the gate passes.

### [non_blocking] Real-file tests can pass without testing, and 'every reorder' conflicts with the ADR's own rules

- Where: ADR point 7 'Real-file tests'
- Evidence: "**Every reorder.** A plan that makes every allowed reorder (every bullet list reversed, the project blocks reversed, every splittable skill line reversed) is rendered, compiled and passes the full page gate". "**Version sync.** The slots of `main.tex` match the facts bank: the counts are equal". Only the engine check test has "at least one pass was really compiled".
- Suggested fix: Each real-file test asserts a floor. The reader found more than 0 bullets, projects and splittable skill lines, and it prints the counts. The every-reorder render differs from the template bytes. The every-reorder plan keeps follow_words pairs together, so it is not a plain reversal. Skill reorders that break an item over two lines are expected to be taken back, and the test checks that recovery took them back, instead of asserting that every reversed line passes. Scenario (counts only): the real Skills section has a wrapped line. Reversing its items can move a two-word item across the line break, so the 'whole on one line' check fails, and the required test cannot pass unless someone weakens it. A reader bug that finds 0 skill lines makes the same test pass trivially. For version sync, 0 equals 0.

### [non_blocking] The real-file version sync test has no facts bank to read inside test-latex

- Where: ADR point 7 'Real-file tests' (Version sync) and 'How they run'; ARCHITECTURE section 1 (database)
- Evidence: ARCHITECTURE: "PostgreSQL 16 in Docker Compose. SQLite file (`data/jobhunter.db`) when run from the venv without Docker, and in-memory SQLite in tests." test-latex runs one container "with `./data` read-only at `/app/data`", with no database service.
- Suggested fix: Say where the facts bank comes from in this test. The simplest way: parse master_resume.pdf fresh with the Phase 0 parser, in memory, and compare it with main.tex. State that the app's check_versions covers the stored bank. If a SQLite file is used instead, open it with `mode=ro&immutable=1`, because a read-only mount can block SQLite. Made-up scenario: the owner runs the app in Docker, so the facts bank is in PostgreSQL and data/jobhunter.db is old or missing. The test either fails for no real reason or checks an old bank.

### [non_blocking] The minimum-bullets rule as written fails every plan, because degrees are entries with no bullets

- Where: ADR point 9 step 3; ADR 'Words used here' (Entry); ARCHITECTURE 6.1 latex_template.check_plan
- Evidence: "Entry: one job, one project or one degree in the resume." Point 9: "Every entry keeps at least `overflow.min_bullets_per_entry` bullets (start value 1; the loader rejects less than 1)." check_plan: "min_bullets_per_entry kept". Counts from the masked structure: 2 education entries with 0 bullets.
- Suggested fix: Write: every entry that has bullets in the template keeps at least min(min_bullets_per_entry, its bullet count). Entries with no bullets are not checked. Add a fixture entry with no bullets to the check_plan tests. Scenario: a literal check_plan raises PlanError for both degrees on every run, so tailoring never works, or the builder quietly removes the check and it no longer protects the entries that do have bullets.

### [non_blocking] Overlapping or nested terms, and terms that end in a hyphen or apostrophe, are not handled

- Where: ADR point 8 step 2 (loader rejects); point 2 character rules
- Evidence: The loader rejects "a term that is in two groups", and "Two or more hyphens in a row and two apostrophes in a row are rejected". Both checks look inside one term only. Overlap between spans is not mentioned.
- Suggested fix: The loader also rejects a term that contains a term of another group at word edges, and a term that does not start and end with a letter or digit. find_swaps takes the longest match and never makes overlapping spans. Test both cases. Made-up scenario: the owner adds [AI, artificial intelligence]. In 'generative AI tools', both 'generative AI' (to GenAI) and 'AI' (to artificial intelligence) match, which is two swaps over one span. apply_swaps then gives garbled text. A term ending in '-' placed before a source '-' makes '--', which prints as an en dash.

### [non_blocking] A swap writes the config spelling, so sentence starts and 'a/an' come out wrong

- Where: ADR point 8 step 2 ('written exactly as it is listed in config')
- Evidence: "Matching ignores upper and lower case." "The new term is written exactly as it is listed in config, escaped by our code."
- Suggested fix: Keep a capital first letter when the matched text started with one, at a bullet start or after '. '. Skip a swap when the word before it is 'a' or 'an' and the new term needs the other article, or let the loader store the article for each term. Add tests. Made-up scenario: 'ML pipeline for churn' becomes 'machine learning pipeline for churn' with a small first letter, and 'built an ML model' becomes 'built an machine learning model'. Every rule passes, and the owner's resume has a grammar mistake.

### [non_blocking] Leak paths: pytest assert details, chained exceptions and the Ranking model

- Where: ADR point 11 (exceptions, hide_input_in_errors, real-file tests compare hashes); point 7 leak tests; ARCHITECTURE 5 step 4 and 6.1 types
- Evidence: "Real-file tests compare hashes and print counts and check names only." "Leak tests. Every tailoring exception, raised while resume text is at hand, holds no text in its message." "Every Pydantic model that holds resume text sets `hide_input_in_errors=True`". Ranking holds ids only, so the rule does not cover it.
- Suggested fix: Three rules. (1) Real-file tests compute hashes into variables before the assert, or the modules set PYTEST_DONT_REWRITE, and test-latex runs with --tb=short and no -l. (2) Exceptions raised while text is at hand use `raise ... from None`, and the leak test checks the whole traceback.format_exception output, causes included, not only the message. (3) Ranking, and every model that parses an LLM reply in tailoring, also sets hide_input_in_errors=True, because the model can echo bullet text in place of an id. Made-up scenario: `assert sha(render(doc, plan)) == sha(template_bytes)` fails. pytest's assert rewriting prints `where 'ab12' = sha(b'...Asha built ...')`, the full .tex text, to the terminal, and the QC reviewer pastes it into docs/qc/phase-3.md. In another case, a KeyError(bullet_text) chained under PlanError is printed by logger.exception.

### [non_blocking] The leak test does not look at the skeleton, skill items or short bullets

- Where: ADR point 11 (word group); backend/tests/hard_rules/test_personal_data_not_in_repo.py
- Evidence: "A word group is any 8 words in a row from a slot text of the real template. Skeleton text is not counted." The Phase 0 test checks only "Name (first line), emails and phone digits". Each skill item is its own slot.
- Suggested fix: Also count the words of the skeleton lines that are not commands (entry titles, employer, university, project titles, tools lines, skill labels), but leave out the four section headings. Check each skill line as one text, and check every bullet with fewer than 8 words as a whole. Made-up scenario: a builder writes the fixture 'from scratch' but uses the owner's real project titles, employer, dates and the full skills list. No skill item has 8 words, and the skeleton is not counted, so no test fails.

### [non_blocking] 'No free-text field' is true only on paper: id fields take any string

- Where: ARCHITECTURE 6.1 HandEdits, Ranking, TailorPlan; ADR point 7 hand action tests
- Evidence: "removed: list[str]; restored: list[str] ... accepted_swaps: list[str]; rejected_swaps: list[str]   # no free-text field exists". "The API refuses any request that carries free text." Exceptions may carry ids: "carry codes and ids only".
- Suggested fix: Give every id a strict pattern in Pydantic (for example `^[a-z]{1,3}[0-9]{1,3}(-[a-z][0-9]{1,3})?(:[0-9]{1,4})?$`, with a maximum length), for HandEdits, Ranking and TailorPlan. An error never echoes an id that does not match the pattern. Made-up scenario: a frontend bug sends bullet text as the 'id' in removed. check_plan raises PlanError('unknown_id', id), and that 'id' (resume text) goes to the log and the API answer, while the leak rule 'codes and ids only' still holds on paper.

### [non_blocking] Synonym groups weaken the truth guard, and nothing stops an agent from adding a broad group

- Where: ADR point 8 step 2 and step 4; ARCHITECTURE 6.1 config block
- Evidence: "A group never pairs a broader and a narrower term (never \"Python\" / \"programming\"). The builder may add plain aliases only." "The terms of one synonym group count as one term." The loader checks claim words, negations, digits, number words, length, duplicates and characters, but not what a term means.
- Suggested fix: Add a test that pins the committed `reword.synonyms` list (a sorted list or its hash in the test file), so any change by an agent fails and needs Lead sign-off. Show the owner's own changes to the list on the review screen. Made-up scenario: a builder adds [PyTorch, TensorFlow] 'as aliases'. It passes the loader. A bullet with PyTorch becomes TensorFlow when a job ad asks for TensorFlow, and the truth guard sees one term.

### [note] A follow_words bullet that is first in its entry has no rule

- Where: ADR point 2 move 1
- Evidence: "A bullet whose first word is in `reorder.follow_words` (start list: also, this, these, it, then) stays directly after the bullet above it"
- Suggested fix: Say that a follow_words bullet at the top of an entry stays first. Add one source test for it.

### [note] The plain-text reader names only \textbf and escapes; other commands in a slot have no rule

- Where: ADR point 4 'The one normaliser' (slot side); point 2 'Shapes the reader refuses'
- Evidence: "escapes resolved (`\%` read as `%`, `\&` as `&`), `--` read as an en dash, `~` read as a space, `\textbf{x}` read as `x`, and `|` read as a long dash (OT1)."
- Suggested fix: Add a refused shape: any command in a slot other than \textbf, \textit, \emph and the five escapes, with the line number. Define `---` (em dash) before `--`. Then read-back and version sync never guess.

### [note] The DOCX is never checked for one A4 page

- Where: ADR point 10
- Evidence: "a plain one-column A4 DOCX is built from the same plan as the PDF that passed the page gate". The owner asked: "Output is A4 and exactly one page."
- Suggested fix: The screen text for DOCX should also say that its page count is not checked (Word decides the line breaks). Or keep the DOCX limited to the plan of the passed PDF, as now, and say so in OWNER_TODO.

### [note] The app tmpfs has no size limit

- Where: ADR point 11; ARCHITECTURE 6.1 Toolchain (compose tmpfs)
- Evidence: Compose: "`uid=1000,gid=1000,mode=0700`". test-latex: "`--tmpfs /app/data/tmp:uid=1000,gid=1000,mode=0700,size=64m`".
- Suggested fix: Give the compose tmpfs a size too (for example 64m), so a runaway compile cannot fill the memory of the host.

## Reviewer: Closure (read-only): is every one of the 52 findings on ADR-011 revision 2 (K1-K13, B1-B21

### [blocking] The Phase 3 gate cannot pass as written. The whole suite runs in the test image, and that image lacks files the existing tests need. Some existing tests are skipped on purpose.

- Where: ADR-011 point 7 'How they run' (whole suite, JH_REQUIRE_LATEX=1, 0 skipped); ARCHITECTURE 6.1 rule 'Tests and the Phase 3 gate' and section 9 row; PROGRESS gate line; MASTERPLAN Phase 3 row. Conflicts with backend/tests/hard_rules/test_rules_registry.py, test_env_values_not_in_repo.py, test_privacy.py, test_personal_data_not_in_repo.py, devops/test_task_runners.py, .dockerignore and Dockerfile.backend
- Evidence: ADR: 'Inside that container it runs the **whole** test suite (not only `-m latex`) with `JH_REQUIRE_LATEX=1`. With it, a test that would be skipped **fails** instead.' and '0 failed, 0 errors, 0 skipped'. Existing tests: test_rules_registry.py says 'Parts that are not testable yet show up as skipped tests in every run, so the gap stays visible' and has `Rule(7, ... ((4, "every outward action needs a click, covered by API tests"),))`. Rule 7 is pending until Phase 4, so it is still skipped at the Phase 3 gate. test_env_values_not_in_repo.py has `pytest.skip(".env is absent")` and `pytest.skip("git is not available here")`. test_privacy.py and test_personal_data_not_in_repo.py also skip without git. .dockerignore excludes 'docs', '*.md', '.git' and '.env'. Dockerfile.backend copies only 'COPY backend ./backend' and 'COPY config ./config'. devops/test_task_runners.py does `(ROOT / name).read_text(encoding="utf-8")` on files that are not in the image, such as jh.ps1 and the Makefile. So inside test-latex some tests skip and some fail, and '0 skipped, 0 failed' can never be met. The quick ways out each weaken the gate. One makes JH_REQUIRE_LATEX turn only latex skips into failures. Another deletes the pending registry entries. A third deselects host-only tests. B15 deferred only the leak test, not this.
- Suggested fix: Lead decision needed. Option A: the gate has two runs. (1) `./jh.ps1 test` on the host runs the whole suite. The only skips allowed are those listed by exact id in `backend/tests/allowed_skips.txt`. That list may hold only rule-registry pending ids for later phases and latex tests. (2) `./jh.ps1 test-latex` runs `-m latex` plus the leak test, with all the D3 counts. Option B: the test stage gets the whole repo through a read-only bind mount of the repo, plus git. The checker then accepts only the skips in allowed_skips.txt, and never a skip of a latex test. Either way, write the same words into ADR point 7, ARCHITECTURE 6.1, the section 9 row, PROGRESS and MASTERPLAN.

### [blocking] L2 is only partly closed. The JUnit XML report cannot show deselected or xpassed tests, or which tests are latex tests.

- Where: ADR-011 point 7 'How they run' (last two bullets); ARCHITECTURE 6.1 'Tests and the Phase 3 gate'; PROGRESS test-latex and gate lines
- Evidence: ADR: 'pytest writes a JUnit XML report into `/app/data/tmp`. A small check in the same container reads the report and prints one line of counts.' and 'the report shows 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed and 0 deselected; the number of passed `latex` tests equals the number that `pytest --collect-only -m latex` lists'. I measured it (scratch adr011v3/junit_probe, made-up tests). The terminal said '1 passed, 1 deselected, 1 xpassed'. The XML said `tests="2" skipped="0"`, with two plain `<testcase>` elements: no deselected count, no xpassed mark and no marker names. Scenario: a conftest `pytest_collection_modifyitems` hook, or an addopts `--deselect`, removes the latex test where one swap adds a line. `--collect-only -m latex` runs the same hooks, so the 'equals' check still holds. The count file can have slack. The test is not on latex_required.txt, which holds only the five real-file tests. The checker reads '0 deselected' from a report that cannot show it. The gate passes, but that test never ran.
- Suggested fix: ADR point 7: 'A hook in conftest writes `/app/data/tmp/gate.json`. For every collected node id it records the outcome (passed, failed, error, skipped, xfailed, xpassed) and whether it carries `latex`. It also records the number deselected (from `pytest_deselected`). The checker reads gate.json, not the JUnit file. A name in latex_required.txt that is missing from gate.json counts as not passed. Changes to latex_expected_count.txt and latex_required.txt need Lead sign-off in the QC report.' Copy the same words to ARCHITECTURE 6.1, PROGRESS and MASTERPLAN.

### [blocking] L1 is only partly closed. Because of the word-edge rule, a term swap can break a longer product name.

- Where: ADR-011 point 8 step 2 (word edges, case, start list); ARCHITECTURE 6.1 swaps.find_swaps comment and 'Term swaps' rule; point 7 swap tests
- Evidence: ADR: 'A term is matched only at word edges (the character before and after it is not a letter or a digit)' and 'Matching ignores upper and lower case.' The start list has 'GCP / Google Cloud' and 'JS / JavaScript'. Scenario 1: a made-up bullet says 'built OCR with Google Cloud Vision API', and the job ad says 'GCP'. 'Google Cloud' meets the word-edge rule, so it becomes 'built OCR with GCP Vision API'. That product name does not exist. The same happens to 'Google Cloud Storage' and 'Google Cloud Platform' ('GCP Platform'). Scenario 2: 'Node.js' with a job ad that says 'JavaScript'. The '.' is not a letter, and matching ignores case, so 'js' becomes 'Node.JavaScript'. The truth guard passes, because 'The terms of one synonym group count as one term', and so do check_swapped and the page gate. Only the owner's review can catch it. Under the severity rule, this is a changed fact (a tool name) that meets every written rule. A second, smaller gap: 'The builder may add plain aliases only' has no check. A group such as [contributed to, built] has no claim word, so the loader accepts it.
- Suggested fix: Point 8 step 2 and the swaps.py comment: 'A term is not swapped when the character next to it is one of . - / + # @ or an apostrophe, or when the word right before or after it starts with a capital letter or a digit (it may be part of a longer name, such as Node.js or Google Cloud Vision). In the bullet, a term matches only in its listed form or with its first letter capitalised.' Add swap tests for 'Google Cloud Vision', 'Google Cloud Platform', 'Node.js' and '5 ml'. Add a test that pins the committed synonym groups to the reviewed list, so a new group needs a QC sign-off.

### [non_blocking] K4 and B5 are only partly closed. The sandbox probe can pass without proving anything.

- Where: ADR-011 point 3 'Engine check', third bullet; ARCHITECTURE 6.1 latex_compile.sandbox_probe; point 7 'Compile safety tests'
- Evidence: ADR: 'The probe tries to read a file outside its folder, to write a file outside its folder, and to run a program with `\write18`. All three must fail.' With openin_any=p, a refused `\openin` looks exactly like 'file not found'. Scenario: the builder makes the probe read /etc/passwd. On Windows with MiKTeX that file does not exist, so the read 'fails' and the engine is accepted. MiKTeX may still read ../../.env. That is the MiKTeX gap that K4 and B5 were about. The text also does not say how the app sees that a write or \write18 failed. The engine's own log is not proof.
- Suggested fix: Point 3: 'Before the probe, the app writes a marker file with a random token one folder above the work folder, and a second one at an absolute path. The probe passes only if (a) a control read of a file inside the work folder works, (b) neither token appears in any probe output, (c) no file exists afterwards at the write targets, and (d) the file that the \write18 command would create does not exist. The app checks (c) and (d) on disk itself.' Add each case to the compile safety tests.

### [non_blocking] L11 is only partly closed. The engine environment must be an allow-list, because in Docker the API keys come from 'environment:', not from a .env file.

- Where: ADR-011 point 3 'Compile safety', third bullet; ARCHITECTURE 6.1 compile_pdf comment; docker-compose.yml backend environment
- Evidence: ADR: 'The engine gets no variable from `.env` (so no API key) ... The Phase 3 plan lists the exact variables that are passed.' docker-compose.yml passes 'GROQ_API_KEY: ${GROQ_API_KEY:-}' and 'GEMINI_API_KEY: ${GEMINI_API_KEY:-}' under 'environment:', and the image has no .env file. Scenario: a builder removes the keys named in a .env file from os.environ. In the container there is no such file, so nothing is removed, and pdflatex runs with both API keys in its environment. That meets the rule on paper.
- Suggested fix: Point 3: 'The engine environment is built from an allow-list, never by copying the app environment: PATH, HOME set to the work folder, the TeX settings of this point, SOURCE_DATE_EPOCH and the locale. A test asserts that no variable whose name ends in _KEY, _TOKEN or _SECRET, and no JH_ variable, reaches the engine.' The exact list can stay deferred.

### [non_blocking] L15 is only partly closed. Under the 'comment inside a slot' refusal, the reader would either refuse the real template or let it through for the wrong reason.

- Where: ADR-011 point 2 'Where a slot starts and ends' (Project block) and 'Shapes the reader refuses'; point 7 fixture shape list; ARCHITECTURE 6.1 read_template comment
- Evidence: ADR: under the heading 'Where a slot starts and ends' it says '**Project block:** the lines from the header line of the project to its `\end{itemize}`, both included.' Under 'Shapes the reader refuses' it says 'A `%` comment inside a slot (`\%` is an escape, not a comment).' The fixture list has 'a project header line ending in `\\%`'. The masked structure shows the real file has one such header line. That is a line break followed by a real comment. Read strictly, a project block is a slot, so the reader refuses the real template, and the identity render test and the whole gate can never pass. Read loosely, a check for '%' not after a backslash treats the comment sign as the escape `\%` and lets it through for the wrong reason.
- Suggested fix: Point 2: 'Comments are refused only inside a bullet text or a skill item. Comments in the skeleton, and in the header, tools and spacing lines of a project block, are kept byte for byte. A % sign is an escape only when an odd number of backslashes comes right before it, so `\\%` is a line break followed by a comment.' Add a reader test for this shape, and say the same in the ARCHITECTURE read_template comment.

### [non_blocking] The 'every reorder' real-file test and the 'whole skill item' gate rule may not be possible on the real file

- Where: ADR-011 point 7 'Every reorder'; point 2 move 1 (follow_words); point 6 Skills row; ARCHITECTURE 6.1 check_pdf comment
- Evidence: ADR: 'A plan that makes every allowed reorder (every bullet list reversed, the project blocks reversed, every splittable skill line reversed) is rendered, compiled and passes the full page gate'. Two rules get in the way. First, 'A bullet whose first word is in `reorder.follow_words` ... stays directly after the bullet above it'. If any real bullet starts with such a word, a fully reversed list is refused by check_plan. Second, the Skills row says 'every skill item appears whole on one line', and the context says 'One skill group wraps onto two lines.' If reversing that line moves the line break inside a skill of two or more words, the required test fails. If the original PDF already breaks an item across its two lines, every tailored PDF fails the gate, even with no reorder at all. Either way, a builder is pushed to weaken a required test.
- Suggested fix: Point 7: 'reversed, keeping follow_words pairs together'. Add: 'If the reversed line breaks an item, the test runs recovery and asserts that only that skill reorder was taken back.' Point 6 Skills row: 'In every reordered skill line, every item appears whole on one line. A line that was not reordered must break exactly as in the original.'

### [non_blocking] Hand actions have no stored plan to start from, and an accepted swap id is not checked

- Where: ADR-011 point 8 'Hand actions' (last bullet); ARCHITECTURE 6.1 service.apply_hand_edits comment and the HandEdits type
- Evidence: ARCHITECTURE: 'Marks them in owner_actions, then the same path as tailor_resume after the ranking, ensure_engine included.' That path is listed as 'ranking (...), build_plan, check_plan, ...'. Read as written, apply_hand_edits calls build_plan again. That rebuilds the order from the ranking and proposes swaps again, so the owner's moves and rejected swaps are lost. No document says that the plan (ids only) is stored with the tailored row, yet hand actions and the DOCX ('built from the same plan') both need it. `accepted_swaps: list[str]` can name a swap id that find_swaps never proposed. HandEdits does not say it forbids extra fields, so a request with an extra text field would be ignored rather than refused, while point 7 says 'The API refuses any request that carries free text.'
- Suggested fix: ADR point 8 and ARCHITECTURE: 'The plan (ids only) is stored with the tailored row. apply_hand_edits loads it, applies the edits, then runs check_plan onward. It never calls build_plan again. An accepted or rejected swap id must be one that find_swaps proposed for this tailored row. HandEdits sets extra="forbid".'

### [non_blocking] The real-file version sync test does not say where it reads the facts bank in test-latex

- Where: ADR-011 point 7 'Version sync' real-file test and 'How they run'; docker-compose.yml backend JH_DATABASE_URL
- Evidence: ADR: '**Version sync.** The slots of `main.tex` match the facts bank'. test-latex is a plain 'docker run' with './data' read-only and no database container. In Docker the app keeps the facts bank in Postgres ('JH_DATABASE_URL: postgresql+psycopg://...@db:5432/'). The data/jobhunter.db file belongs only to the dev path, and it may be old or missing. So this required test either fails, or checks a different facts bank than the app uses.
- Suggested fix: Point 7: 'The real-file version test reads the facts bank from data/resume/master_resume.json. The app rewrites that file on every confirm and every edit. If the file is missing, the test fails; it is never skipped.' Add the rewrite rule to ARCHITECTURE section 6.

### [non_blocking] B15 is only partly closed. The deferred leak test can pass while checking nothing.

- Where: ADR-011 point 11 (local-only leak test); PROGRESS 'Phase 3 plan: decide how the leak test ...'
- Evidence: ADR: 'A local-only leak test checks that no **word group** of the real template is in any tracked file.' PROGRESS: '(the image has no `docs/` and no `.git`). It must never skip.' Scenario: inside the image the test cannot list git-tracked files, so it walks /app. That folder holds only backend/ and config/, so it finds 0 hits and passes. docs/qc/ is never checked, and the QC reports are the files most likely to quote output. 'Never skip' does not stop this vacuous pass.
- Suggested fix: Point 11: 'The leak test fails if it reads fewer files than `git ls-files` lists on the host, or if no file under docs/ is among them. It prints the number of files read.' This links to the first blocking finding: decide where the test runs.

### [non_blocking] K7 is only partly closed. ARCHITECTURE 6.1 still leaves out the attachment name rule.

- Where: ARCHITECTURE 6.1 'Privacy' rule; ADR-011 point 11 last bullets and point 12
- Evidence: ADR: 'its Role and Company parts are cut down to letters, digits and hyphens, at most 40 characters each.' ARCHITECTURE 6.1 Privacy rule: 'Tailored files are named by job id and a short hash. The cleanup guard deletes only this run's folder. Leak test and word group: see ADR point 11.' The '40' limit and the attachment name are not in 6.1, and the only 'see ADR point 11' covers just the leak test. D8 asks for every rule, or a pointer to it. A Phase 4 builder who reads only 6.1 would take Role and Company from an untrusted job ad without cutting them.
- Suggested fix: Add to the 6.1 Privacy rule: 'The Phase 4 attachment name keeps the pattern Firstname_Lastname_Role_Company. Role and Company are cut to [A-Za-z0-9-], at most 40 characters each (ADR points 11 and 12).'

### [note] L17 is only partly closed. Dropping the bullet above a follow_words bullet breaks the pair.

- Where: ADR-011 point 2 move 1; point 9 step 3; point 8 hand actions (remove a bullet)
- Evidence: ADR: 'A bullet whose first word is in `reorder.follow_words` ... stays directly after the bullet above it, so the pair moves together.' Step 3 is 'drop the least relevant bullet that the owner did not touch'. If that bullet is the first of a pair, the 'This ...' bullet now follows a different bullet, which is the problem L17 described. The owner's 'remove' action can do the same.
- Suggested fix: Point 2: 'A pair is also dropped together. Recovery never drops the first bullet of a pair without its follower. When the owner removes the first bullet of a pair, the screen warns.'

### [note] Matching on the job side is not defined

- Where: ADR-011 point 8 step 1 (job-named skill items first) and step 2 (job holds the term); ARCHITECTURE 6.1 plan.job_terms
- Evidence: ADR: 'plain code moves the items that the job text names to the front' and 'A swap happens only when the job text holds the new term and does not hold the old one.' ARCHITECTURE: 'synonym terms the job text holds'. Neither says whether the job text is matched at word edges, through normalise_text, or as a plain substring. With substring matching, 'ML' is found inside 'HTML', and that changes which swaps happen.
- Suggested fix: Point 8: 'The job text is matched with the same word-edge rule as bullets, after normalise_text.'

### [note] A hyphen that TeX adds at a line end in a later PDF will stop version sync

- Where: ADR-011 point 4 'The one normaliser' and third check bullet; backend/jobhunter/resume/parser.py _join_wrapped
- Evidence: ADR: 'A hyphen at the end of a PDF line is accepted both ways' and 'After the normaliser both texts must be equal, character for character.' The facts bank is already joined by the Phase 0 parser. Its _join_wrapped docstring says 'a word split by a hyphen ("Event-" + "Driven") gets no space', so it keeps the hyphen. The 'both ways' rule does not reach the bank side. Today's PDF has no hyphen added by TeX, as the revision 2 review counted. A later Overleaf PDF with one would stop tailoring with a 'file out of date' message. This fails safe.
- Suggested fix: Point 4: 'On the facts-bank side, a hyphen that joins two parts of one word is also accepted both ways.'

### [note] B19 is only partly closed. A few technical words are still not explained.

- Where: ADR-011 'Words used here' and points 2, 4, 7 and 11
- Evidence: These words are still unexplained: 'Unicode NFKC form.', 'LF line ends', 'exit code', 'deselected', 'uid=1000,gid=1000,mode=0700' and 'brace depth 0'.
- Suggested fix: Add one line for each to 'Words used here'. For example: 'NFKC: a standard way to write each character in one form.', 'LF: the Linux line ending.', 'Exit code: the number a program returns; 0 means success.', 'Deselected: a test that was found but left out of the run.'

### [note] Small wording differences between the documents

- Where: OWNER_TODO line 34; ADR-011 Cost and point 11; ARCHITECTURE 6.1 Toolchain
- Evidence: (1) OWNER_TODO says 'Your bullets are kept, word for word', and the next line says 'The only change to your words is a term swap.' (2) The ADR Cost section says 'Every tailoring run spends about 1 second', and OWNER_TODO says '(about one second)'. But outside Docker a pass takes 'up to 8 seconds on the OneDrive folder', so a run on the dev path can take more than 10 seconds. (3) The compose tmpfs is given as 'uid=1000,gid=1000,mode=0700' with no size, while test-latex uses 'size=64m'.
- Suggested fix: (1) 'Your bullets keep your words, except for the term swaps below.' (2) 'about 1 second in Docker; up to about 20 seconds without Docker'. (3) Add 'size=64m' to the compose tmpfs in the ADR, ARCHITECTURE and PROGRESS, or say why it has no size.
