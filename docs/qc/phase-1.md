# Phase 1 quality gate

## Lead note for round 4 (2026-12-21, owner approved a final round)

The owner approved one final fix round after round 3 failed. Bar for round 4 reviewers: an item or a new problem is **blocking** only if (a) it breaks a hard rule in CLAUDE.md or ADR-012, or (b) it is plausible in real job data from real feeds and pages (realistic titles, links, places and run sequences) and causes a wrong merge, a lost or hidden job, a live job closed, a whole board or page failed, or an error page. A case that needs input no real feed or page would send (for example a lone surrogate in a title) is **non-blocking** once the cleaning rule of ADR-012 holds, and goes on the follow-up list. A test that cannot fail for its rule is blocking only for hard-rule tests. The ADR additions of 2026-12-21 (ADR-012: every hop checked first, text cleaned once at the door, feed size; ADR-013: places stay current, level marks inside codes) are part of the contract for this round.

## Verdict (round 4)

**FAIL for Phase 1.**

All gates are green. The product code now holds every hard rule I tested: no request reached Workday, SmartRecruiters, Keka, Darwinbox or a denied portal in any check. Closed in this round: B3 with N3, B4, B5 with N4 and N5, N6, and the real-run fixes (RUN: big boards, feed size, needs-check wording). B1, B2, B6, B7, B9 with N1, and SRC-3 with N2 stay closed.

Four things still block. Two of them are test-only fixes:

- **HOP-T, hard-rule test gap (ADR-012 point 8, "Every hop is checked first"):** the code is right, but no test fails if the not-read check on a redirect hop is removed. The robots.txt step hides it in every test. It does matter in real use: when the robots.txt policy of a Workday origin is already on disk (the owner's cache has such an entry), the mutant requests Workday. Bar part (a): a hard-rule test that cannot fail. Fix: tests only.
- **B10, hard-rule test gap (hard rule 3):** round 3 fix step 3 (redirect and robots.txt-redirect tests onto a brand-only host) was not done. A mutant that skips the brand rule on redirect hops, even with the real empty config, passes every repo test, and then follows a redirect to `www.linkedin.co.uk`. Bar part (a). Fix: tests only.
- **B8-g, a pasted live job is closed (ADR-013 point 3):** after a real board switch, the owner re-pastes a live job from the old board. A run still closes it 2 reads later. With a Lever old board the paste is refused, but the API still answers 201 and the job stays closed. Bar part (b): a realistic sequence during an ATS migration, and a live job is closed or hidden.
- **N7, new (from the round 4 generic-link change in `careers_page`):** a page whose static HTML has only marketing buttons ("Learn more", "Read more", "Explore") to `/careers/...` pages is now a complete read with no error. The company shows `verified` and the run line `ok`, where round 3 said "needs manual check". 11 of the owner's real saved careers pages flip this way. A small company whose site moves its jobs behind JavaScript also has its 1 or 2 stored live jobs closed after 2 runs. Bar part (b): seen on real pages; jobs hidden, and live jobs closed.

Rule used: an item is closed only when both re-checkers said closed and I confirmed it in one short step. When they disagreed, or one reported a new blocking problem, I reproduced it and judged it against the bar in the Lead note. A claim below the bar is on the follow-up list.

## Round 4

Date: 2026-12-22 (Linux device). This was the final round approved by the owner. There were two independent re-checkers per open item (repro and regress) and one still-closed check per closed item. Their scripts are under `<scratch>/fix3/check-<item>-<kind>/`. My own confirm runs are in `<scratch>/fix3/qc4/` or call their scripts directly. `<scratch>` is the session scratchpad. Every run used fake getters, fake transports, fake clocks, scratch SQLite and made-up companies. No network, server, container or `.env` was used. The only `data/` reads were the re-checkers' read-only counts over `data/cache/http` (hash prefixes and counts, no company text). Contract: ARCHITECTURE section 12, ADR-012 and ADR-013 with the additions of 2026-12-21, and the Lead note for round 4. Where 12.2 is older, the ADR wins.

### Gates after the fix round

| Gate | Result | Tail |
|---|---|---|
| `ruff check` | pass | `All checks passed!` (rc 0) |
| `ruff format --check` | pass | `174 files already formatted` (rc 0) |
| `mypy` | pass | `Success: no issues found in 68 source files` (rc 0) |
| `pytest` | pass | `4878 passed, 9 skipped, 2 warnings in 173.07s` (rc 0). The 9 skips are expected: 7 PostgreSQL cases in `test_migration_0003.py` and the 2 pending markers at `test_rules_registry.py:118` (rule 2, phase 3; rule 7, phase 4). |
| coverage | pass | `TOTAL 6124 15 1376 11 99%`. Every file in `sources/` and `pipeline/` is at 100% line and branch. Below 100%, all outside those folders: `api/companies.py`, `api/jobs.py`, `api/schemas_jobs.py`, `cli.py`, `config.py`, `main.py`, `resume/parser.py`, `resume/pdf_text.py`, `resume/service.py`. |
| frontend | pass | typecheck clean; vitest 10 files, 115 tests passed; vite build `53 modules transformed`, `built in 1.07s` (rc 0) |

Gate outputs: `<scratch>/fix3/gates/` (ruff.txt, fmt.txt, mypy.txt, pytest.txt, cov.txt, fe.txt). I read each tail myself.

### Item results

| Item | Repro | Regress | Result |
|---|---|---|---|
| HOP: every hop checked first (hard rule) | closed | open | **open**: hard-rule test gap HOP-T (I reproduced it) |
| B3 and N3: text cleaned at the door | closed | closed | **closed** (confirmed) |
| B4: level marks inside codes | closed | closed | **closed** (confirmed) |
| B5, N4, N5: places stay current | closed | closed | **closed** (confirmed) |
| B8: source switch | open | closed | **open**: B8-g (I reproduced it) |
| N6: featured posting | closed | closed, plus a new problem | **closed** (confirmed). New blocking problem **N7** (I reproduced it). |
| B10: denylist tests | open | closed | **open**: hop tests for the brand rule (I reproduced it) |
| RUN: big boards, feed size, needs-check wording | closed | closed | **closed** (confirmed) |
| B1, B2 | still closed | | **closed** |
| B6, B7 | still closed | | **closed** |
| B9 with N1, SRC-3 with N2 | still closed | | **closed** |

### HOP. Open (hard-rule test gap HOP-T)

The product code is right. `PoliteClient` runs the not-read check (`_allowed_host`) on both spellings of every URL: the first URL, each redirect hop, each robots.txt hop and each cache hit. The repro checker's 27 variants (Visa, Thomson Reuters and Fractal shapes, a robots.txt 301 onto Workday, job links onto smrtr.io, a Keka iframe, a Lever feed 301 onto Workday, a Workday page cached by the old code) never reached a not-read host. The Workday redirect break from the owner's real run is fixed. Bar part (a), the code: met.

The regress checker says the hard-rule tests cannot fail for the redirect-hop check. I reproduced it:

- Mutant M1 (`<scratch>/fix3/check-HOP-regress/mut-m1_hop_not_checked/`) changes only the hop line in `PoliteClient._get` (`http.py:267`), so a hop onto a not-read system is sent on instead of refused.
- `pytest tests/hard_rules/test_polite_crawling.py tests/sources/test_http.py tests/hard_rules/test_no_scraping.py` on that copy: rc 0, no failures. The regress checker saw the same over all of `tests/sources`, `e2e`, `api/test_jobs_api.py` and `pipeline/test_run.py`.
- Why the tests stay green: robots.txt is checked next, and robots.txt of the Workday origin is refused too. Every test starts with an empty robots cache.
- When that robots.txt is already known on disk, the mutant breaks the rule. `checks.py` S1 plants a fresh disk robots entry for `acme.wd5.myworkdayjobs.com`, then `acme.example/careers` answers 302 onto Workday. On M1: `OK 200 https://acme.wd5.myworkdayjobs.com/en-US/External sent=[acme robots.txt, acme/careers, https://acme.wd5.myworkdayjobs.com/en-US/External]`. On the real tree: `NOT_READ workday`, with only the two acme requests. The owner's `data/cache/http/robots/` holds such an entry, written by the round 3 run.

Bar part (a): this is a test for a hard rule that cannot fail. **Blocking.** Fix (tests only): add a hard-rule test that writes a fresh robots.txt cache entry for a not-read origin into the client's `cache_dir`, then redirects onto that origin, and asserts that no request reaches it. M1 must then fail. The other hop mutants (robots hop not checked, cache hit checks only the denylist, `_LeadsOnto` dropped, first URL only) are already killed.

### B3 and N3. Closed

Both re-checkers say closed. Every blocking case from round 3 is gone: the query surrogate, the description surrogate, the cut emoji in one posting, and the invalid A-label that gave a 500. Cleaning sits in `base.clean_text` and `one_line`, the `RawJob` validators, `jsonld`, `domains.canonical_url` and `html_text`. Nine cleaning mutants are killed.

My confirm step: `<scratch>/fix2/check-B3-regress/test_c2_api_surrogate.py` gives `8 passed` (round 3: 4 failed). `fix2/check-B9-regress/test_r3_pipeline.py::test_a_cut_emoji_in_one_posting_costs_only_that_posting` gives `1 passed`. What is left needs input that no real page or feed sends (UTF-7 charsets, a title made only of control characters, a non-UTF-8 byte in an official feed), so it is on the follow-up list.

### B4. Closed

Both re-checkers say closed. `normalise.py` removes a code only when it is purely an id (a marker followed by digits and hyphens, or 5 or more digits alone), and a word with a digit is one whole mark. Round 3 merges such as `(R-12345-Senior)`/`(R-12346-Lead)`, `(2025-IC4)`/`(2025-IC5)`, `[REQ12345-SDE2]`/`[REQ12345-SDE3]` and `L4AB`/`L4AC` now stay apart. A 60,000-pair fuzz and a 25,740-title collision search found 0 wrong merges. The evaluation gives `119 pairs, wrong merges 0, true duplicates found 43/44 = 97.7%`.

My confirm step: `<scratch>/fix2/check-B4-repro/test_b4_pipeline.py` gives `1 failed, 9 passed`. The one failure is `Grade B+`/`Grade B` (B4-c, a sign after the value), which round 3 already listed as non-blocking.

### B5, N4 and N5. Closed

Both re-checkers say closed. `store.refresh_places` is now the only code that writes `Job.cities`, `country` and `location_tier`. `close_source` is the only close path, and it refreshes places, which fixes N4. A source seen again with a city that no longer fits its job moves to a job of its own, which fixes N5. A random 60-sequence check found that every open job's places always equal the union over its open sources.

My confirm step: `<scratch>/fix3/check-B5-repro/test_r4_b5_variants.py` gives `14 passed` (real `run_pipeline`, manual pastes through `api.jobs._store`).

### B8. Open (B8-g)

Fixed: the old rule is gone. Old-source counting now needs `meta.read_for == company`, and it skips a source whose job was seen in this read. It counts a strict subset of what round 3 counted. The round 3 variants (n6 page_first and paste_first, n16) now keep the pasted job open.

The repro checker reports B8-g. I reproduced it with `<scratch>/fix3/check-B8-repro/variants4.py v1` and `v13` on the real tree (real `run_pipeline`, real `api.jobs._store` and `manual.raw_job_from_url`):

```
V1 (before_close): Acme GH -> Lever; owner pastes the still-live old GH job link
  paste https://boards.greenhouse.io/acme/jobs/1: job#1 merged=True kind=greenhouse key=acme
  after paste: 'Data Scientist' open, source ('greenhouse','acme','1', 0, 'open', read_for 1)
  run5 lever: closed=1
  after run6: 'Data Scientist' closed, source ('greenhouse','acme','1', 2, 'closed', 1)
V1 (after_close): the paste reopens it; run5 lever closed=1 again
V13 (Lever old board, pasted after it closed): job#1 merged=False, the job stays 'closed'
```

Cause: `store._seen_again` keeps the existing `read_for` when a paste re-sees a run-read source (`store.py:357`, pinned by `test_store.py`). `companies._is_old_source` then still counts the pasted source. With a Lever old board, the pasted `RawJob` carries a guessed company. `source_id_conflict` refuses it, but the API still answers 201 with a closed job.

Bar part (b): the sequence is realistic. The owner edits the company's board during an ATS migration while the old board still lists a job, then re-adds that live job, which is the only remedy the UI offers. A live job the owner added by hand is then closed, or stays hidden behind a 201. That goes against ADR-013 point 3 ("Jobs added by hand are never closed by a run") and against this item's own claim. **Blocking.** The regress checker treated the kept `read_for` as intended (its C2). I judge it against the ADR text, which wins.

Fix:
1. A manual add that re-sees an existing source drops `read_for`, or sets a "pasted" mark that only a later run read of the same id clears.
2. A manual re-paste of an existing source id is never a `source_id_conflict`.
3. The API answers 201 only when the job is open after the paste.
4. Add V1 (both orders) and V13 as tests.

### N6. Closed, with new problem N7

N6 itself is fixed. `careers_page._fetch` now always runs step 3 (JSON-LD postings) and step 4 (job links). Links covered by a posting are not opened again. `complete` turns False on a failed job page, on more links than the page limit, or on a not-read hop. Both re-checkers' variants (rotating featured posting, timeouts, removed jobs) closed no live link job, and 4 mutants per checker are killed. My confirm step is in the N7 run below: the listing run stores both link jobs, and no featured posting closes them.

**N7 (new blocking, from the round 4 generic-link change; I reproduced it).** Step 4 now opens any own-domain `/careers/...` link whose text is only generic words ("Learn more", "Read more", "Explore", "here"). It uses that page's `h1` as a title and leaves the read complete with no error. Marketing careers pages are full of such buttons pointing to life-at, teams, students, faq and values pages.

My confirm run: `<scratch>/fix3/qc4/test_qc4_n7.py`. Run 1 lists "Data Analyst" and "Data Scientist" as job links. From run 2 the site moves its jobs behind JavaScript, and the static HTML keeps one "Learn more" link to `/careers/life-at-zenith`.

```
real tree:
run1 ok [('ok', None)]  rows: Data Analyst open, Data Scientist open
run2 ok [('ok', None)] closed 0 company verified None
run3 ok [('ok', None)] closed 2 company verified None
rows4: Data Analyst closed, Data Scientist closed
round 3 careers_page (oldmods plugin):
run2..4 ok [('needs_check', 'needs_browser')] closed 0 company needs_manual_check needs_browser
rows4: Data Analyst open, Data Scientist open
```

The regress checker also read the owner's saved careers pages (counts and hash prefixes only). 14 of 120 flip. In a full read, round 3 gave 12 `no_jobs_found` and 1 `needs_browser`, all incomplete. The new code gives 11 with no error and `complete=True`, and 0 role matches. Those 11 companies now show "ok" instead of "needs manual check".

Bar part (b): seen on real pages. The owner is no longer told to check by hand companies whose jobs JobHunter cannot read, so those jobs are hidden. A company with 1 or 2 stored careers-page jobs (below the 3-job redesign guard in `store.complete_for_closing`) has them closed after 2 runs. **Blocking.**

Fix: a generic link counts only when its target page shows that it is a job, through a JobPosting or an `h1` that passes the role filter or names a job. Otherwise it adds nothing to `links_found` and stores nothing, so a page with only such links keeps `needs_browser` or `no_jobs_found`. Also make the code and the docstring agree: the docstring says "all of its texts are generic", but the code opens a link when any text is generic. Add the JS-shell plus "Learn more" case and the apply-page and team-page cases as tests.

### B10. Open (hop tests for the brand rule)

Fixed: every mutant the item names (round1_xor, v11, v12, K1, K2b, K3) is now killed by `test_denylist.py` and `test_no_scraping.py` (31, 632, 632, 14, 1 and 14 failures). Round 3's N1, N2, N4 and N9 are killed too. `denylist.py` is byte-identical to round 3, and the production code refused every portal host on every path tried.

The repro checker reports that round 3 fix step 3 ("add redirect and robots.txt redirect tests to a brand-only host with a non-empty config") was not done. I reproduced it:

- Mutant H9 (`<scratch>/fix3/check-B10-repro/mut-H9_hops_no_brand_any_config/`) checks redirect hops against the built-in domain list only, without the brand rule, for any config including the real empty one.
- `pytest tests/hard_rules/ tests/sources/test_denylist.py tests/sources/test_http.py` on H9 and on the unmutated copy gives the same 11 failures, all copy artifacts (missing `frontend/package.json`, `uv.lock`). Diffed by test id: `SAME`. So H9 survives.
- The checker's probe `test_b10_r4_variants.py -k "v2 or v3"` fails on H9, for example `test_v2_..._refused_and_the_rest_is_read[https://www.linkedin.co.uk/jobs/view/3712345678/-country-brands]`, and passes on the real tree (`24 passed`).
- H2, H3 (robots.txt hop) and H1 (domains added in config) survive the repo suite the same way, by the checker's runs.

Bar part (a): the hard rule 3 tests cannot fail for the brand rule on a redirect hop. **Blocking.** The regress checker's M3 and M4 need code that branches on a non-empty config. I agree that those alone would be below the bar, but H9 needs no config at all. Fix (tests only, in `tests/hard_rules/test_no_scraping.py`):
1. Parametrize the redirect test over targets from `brand_only_hosts()` (for example `www.linkedin.co.uk`, `in.jobs.glassdoor.de`), each with config `[]` and with a non-empty owner list.
2. Do the same for a robots.txt redirect.
3. Add one redirect onto a domain that is only in `extra_denied_domains`.
4. Assert that the target is never requested and never looked up in DNS.

### RUN (real-run fixes). Closed

Both re-checkers say closed. Greenhouse reads the short list, then one call per job whose title passes intake. A 900-job board cost 1 + 315 calls, with gaps of at least 2.0 s. Feeds get a 25 MB limit, and `too_large` is a manual-check kind. The run page shows needs_check with the reason and the link, and old run rows still answer 200. Every listed id goes into the seen set, so closing still works on big boards. 8 mutants are killed.

My confirm step: `<scratch>/fix3/check-RUN-regress/test_run_regress.py` gives `6 passed`. That covers no churn for rows written by the round 3 adapter, a renamed job never closing while it is listed, a per-job 404, and old run rows in the API.

### B1, B2, B6, B7, B9 with N1, SRC-3 with N2. Still closed

- **B1 and B2:** with a fresh data dir, `a04_gap_across_clients.py` gives t = 1000, 1002, 1004, 1006, 1008 and `gap violations: []`. `a02_robots_dot_segments.py` sends only robots.txt. The robots-raw and gap-per-client mutants are killed.
- **B6 and B7:** the round 3 wrapper `repro_r3.py` gives `new` and 2 jobs for P30 to P34. The B7 script keeps Orchid and Banyan apart, and the round 3 variants give `SAME_STATE`. Four round 4 variants give `BAD: []`.
- **B9/N1 and SRC-3/N2:** `c4_matrix.py` and `test_c3_pipeline.py` fail only on the intended rename from `needs_browser` to `not_read_system`. With the new name they pass (`BAD: 0`, `5 passed`). `test_r3_pipeline.py` still shows the same 4 accepted B9-a and B9-b cases.

### New problems

| Id | From | Bar part | Status |
|---|---|---|---|
| HOP-T | round 4 hop fix: hard-rule tests miss removal of the redirect-hop check | (a) hard-rule test that cannot fail | **blocking** |
| B8-g | round 4 B8 fix: a re-paste keeps `read_for`, and the Lever paste is refused | (b) live job closed or hidden | **blocking** |
| N7 | round 4 careers change: generic marketing links make a read complete | (b) real pages: jobs hidden, live jobs closed | **blocking** |
| Manual add 500 on a control-only `<title>` or `og:site_name` | round 4 cleaning (`manual.py:137`, `ValidationError` not caught) | below the bar: no real page sends it | follow-up |

### Follow-up list (non-blocking, each below the bar)

Hops and the four systems:
- HOP-a: bare or corporate vendor hosts (`myworkdayjobs.com`, `keka.com`, `darwinbox.com`, `smartrecruiters.com`, `www.smrtr.io`, `www.workday.com`, `*.myworkdayjobs-impl.com`) are not matched. No real URL uses them. Suggest also matching each suffix itself, `www.smrtr.io` and `myworkdayjobs-impl.com`.
- HOP-b: a Location that httpx cannot parse (a raw soft hyphen, a zero-width space, full-width letters, a tab or a control character) ends as `network` with 2 retries, not `bad_url`. No request reaches the target.
- HOP-c and SRC-3: a readable careers page that links to a vendor home page, an employee login or a privacy script on one of the four hosts stays incomplete on every run, so a job that leaves it never closes (fails safe). Suggest skipping the vendor's own www/apex home in `not_read_link`.
- HOP-d: `companies.detected_url` is not built, so the Companies page shows the system but not the link. Needs a migration.
- A robots.txt redirect onto a denied portal gives `failed` / `robots_unreachable`, while the not-read path gives `needs_check`. Make them agree.
- IDNA 2008-only names (`karriere.faß.de`) become `bad_url` before any request.
- A robots.txt that leads onto a not-read system stops the whole careers read, including the company's own JSON-LD jobs (matches ADR-012; Lead to confirm).

Text cleaning:
- Manual add answers 500 when the page's only title or company text is control characters. Fix: wrap the fallback `RawJob(...)` in `_from_page` and raise `ManualAddError("no_jobs_found")`.
- `FetchResult.text()` is not cleaned for `charset=utf-7` or `unicode_escape`, so a lone surrogate reaches BeautifulSoup (internal or 500). No browser supports UTF-7.
- One non-UTF-8 byte in a feed fails the board as `bad_json`. Suggest `errors="replace"` in `parse_json`.
- Zero-width spaces stay in stored titles (cosmetic; dedupe folds them away).
- Under an ISO-8859-1 label with cp1252 bytes, the en dash and smart quotes are removed. Suggest decoding latin1 labels as windows-1252.
- `canonical_url` now applies NFC, so a raw decomposed link changes its key once (one-time churn).
- The adapters add the raw feed id to the seen set, while `RawJob` stores the cleaned id. Nothing closes today; align them.

Level marks:
- B4-c: a sign after a level value (`Grade B+`/`Grade B`, `L5+`/`L5`).
- Still accepted: glued romans (`SDEII`/`SDEIII`), romans above x, `Grade of B`, decimal sub-levels, `#200`/`#300`, B4-e (the same set of marks in a different order).
- Hyphen-digit tails of a marked code (`R-12345-2`/`R-12345-3`) now give equal marks.
- Recall: `L5A (2025-104871)` and `L5A` stay as 2 rows. `(Pune 12345)` and `R12345` are no longer codes.
- Rows in the preview DB keep their old `norm_title` until their shown source is read again.
- Test gap (not a hard rule): add `level_tokens('Data Scientist L4AB C') == {'l4ab'}`.

Places:
- B5-f: after a split, the old job keeps the moved source's title, link and location text. For a paste-only job this never heals (display only).
- B5-d bridge window: after a multi-city source closes, its open Pune and Bangalore sources stay in one job until one of them is read again.
- With B8's "job seen in this read" guard, a stale multi-city page source stays open after a switch, so a pasted Pune text can join a Bangalore board job (manual paste only).
- Reopening skips the feed-conflict guard, so one job can hold two open ids from the same feed (same cities, nothing hidden). Suggest `_feed_conflict` in `_seen_again`.
- A split gives the moved source a new job with `first_seen_at = now` and outcome `new`. Two sources moving to the same city in one run leave 2 rows.
- A re-paste that moves to a new job still returns `merged=True`.
- Test gap (not a hard rule): mutant M3 (no `refresh_places(old)` after a move) survives. Add the re-checkers' S1/V11 case to `test_store.py`.

Source switch:
- Legacy rows without `read_for` are never counted after a switch (fails safe; a one-time backfill would fix it).
- After leaving a board for a careers page, the old Greenhouse source stays open while the page lists the job, so its link stays shown (display only).
- A Lever or Ashby link pasted before the company adopts that board keeps a guessed company. Later run reads of that id are `skipped_invalid`.
- B8-b to B8-f from round 3 are unchanged.

Careers page (besides N7):
- Per-job "Apply" pages and "Learn more" team pages that pass the role filter are stored as extra open rows ("Apply for Data Analyst", "Data Science at X"). Same root cause as N7, and the N7 fix should cover them.
- Anchors in another spelling than the JSON-LD url (`?src=careers`) are opened again, so a listing with more than 15 jobs is incomplete on every run (fails safe).
- A featured snippet with fewer address fields than the job page, or with a url but no identifier, gives the job a second row during rotation (B9-b class).
- A featured posting with a past `validThrough` covers a link that is still on the page.
- Generic and marketing links share the 15-page budget with relevant links.

Denylist:
- D1 and D3 survive the repo suite. Add realistic owner lists to `config_lists`, for example `[linkedin.de, glassdoor.fr, indeed.co.za, monster.de]` and a list of 5 or more non-built-in portals.
- H4 (robots.txt hops ignore config additions) survives; H7 looks equivalent.
- B10-a: the validator accepts `-lnkd.in`, `lnkd-.in` and `co.za`.
- HR-2: `monster.de`, `monster.fr`, `monster.com.au` and `monster.ie` are not denied with an empty config, though ADR-012 point 6 names Monster. The Lead should decide again under the hard-rule clause.
- The two rule files take about 10 s, above the 5 s target.

Big boards and runs:
- One per-job failure on a big Greenhouse board marks the whole line, the company and (when it is the only company) the run as `failed`, although nothing closes. A per-job 404 shows "Failed: the page was not found."
- A failed per-job call drops that job for the run, so a new job is delayed by one run.
- There is no cap on per-job calls per board. More calls on `greenhouse.io` mean more exposure to its circuit breaker and to a host-wide login block.
- A careers page that embeds a big Greenhouse board uses more of `careers.max_pages_per_run`.
- A `too_large` line for a feed has no link.
- Old run rows still show `Failed (no_jobs_found)`.

### Docs the Lead must update (with the engineers' wording)

- **ADR-013 point 3** and **ARCHITECTURE 12.1/12.2**: the `read_for` rule and the "unless its job was seen in this read" exception for old-source counting (merge engineer's text), plus whatever B8-g's fix decides about re-pastes.
- **ADR-013 point 2**: record the B5-d bridge window and the stale multi-city page source after a switch as accepted costs (merge engineer's proposal).
- **ADR-013 point 3**: the featured-rotation known limit, for job pages without JSON-LD and for a featured posting with a url but no identifier (careers engineer's text).
- **ARCHITECTURE 12.2 steps 3 and 4** and the `complete` sentence (line 704, "complete is True only when step 3 or 4 read the page") now that both steps always run, plus the generic-link rule as fixed for N7 (careers engineer's text).
- **ARCHITECTURE 12.2 step 5** (line 703) and the run-status wording: `not_read_system` for hosted systems, `needs_browser` only for JS shells, and `too_large` as a manual-check kind.
- **ADR-012 point 6**: a decision on Monster country domains (HR-2).

## Verdict (round 3)

**FAIL for Phase 1.**

All gates are green. In this round, B9 and SRC-3 (with N1 and N2) are closed. B1, B2, B6 and B7 stay closed. Five items are still open: B3, B4, B5, B8 and B10. I reproduced four new blocking problems:

- **N3 (from the B9 fix):** one posting with a lone surrogate (for example an emoji cut in half, `"\ud83d"`) in its title, identifier, link or city crashes `jsonld.stable_id`. The whole careers page then fails as `internal`, and every other job on it is lost on every run.
- **N4 (from the B8 fix):** `companies._close_source` closes an old source but does not refresh the job's places. The job keeps the closed source's city, and a posting from another city merges into it.
- **N5 (from the B5 fix):** a source that closes and then comes back can put two cities in one job. A Bangalore posting ends up hidden inside a Pune job.
- **N6 (present since round 1, confirmed now):** a careers page with job links and one JSON-LD posting reads only the JSON-LD posting, but marks the read complete. The live link jobs close after 2 runs.

Rule used: an item is closed only when both re-checkers said closed and I confirmed it myself in one short step. When they disagreed, or one reported a new blocking problem, I reproduced it. A claim I could not reproduce, or one below the bar, is listed as non-blocking.

## Round 3

Date: 2026-12-21 (Linux device). This was the last round. There were two independent re-checkers per open item (repro and regress) and one still-closed check per item closed in round 2. Their scripts are under `<scratch>/fix2/check-<item>-<kind>/`. My own confirm runs are in `<scratch>/fix2/qc3/` or call their scripts directly. `<scratch>` is the session scratchpad. Every run used fake getters, fake transports, fake clocks, scratch SQLite and made-up companies. No network, server, container, `.env` or `data/` was used. Contract: ARCHITECTURE section 12, ADR-012 and ADR-013, with ADR-012 point 8 and ADR-013 points 2 and 3 as changed on 2026-12-20. Where 12.2 still has the older wording, the ADR wins.

### Gates after the fix round

| Gate | Result | Tail |
|---|---|---|
| `ruff check` | pass | `All checks passed!` |
| `ruff format --check` | pass | `173 files already formatted` |
| `mypy` | pass | `Success: no issues found in 68 source files` |
| `pytest -q -rs` | pass | rc 0. Progress reached `[100%]` with no F or E. The summary line was not printed. `--collect-only` gives `4387 tests collected`. 9 skips, all expected: 7 in `test_migration_0003.py` (`JH_TEST_POSTGRES_URL` is not set) and the 2 pending markers at `test_rules_registry.py:118` (rule 2, phase 3; rule 7, phase 4). One `SADeprecationWarning` (`Result.tuples()`, `tests/pipeline/test_run.py:333`). |
| coverage | pass | `TOTAL 5886 15 1326 11 99%`. All 15 files in `sources/` and all 9 in `pipeline/` are at 100% line and branch. Below 100%, all outside those folders: `api/companies.py`, `api/jobs.py`, `api/schemas_jobs.py`, `cli.py`, `config.py`, `main.py`, `resume/parser.py`, `resume/pdf_text.py`, `resume/service.py`. |
| frontend | pass | typecheck clean; vitest `Test Files 10 passed (10)`, `Tests 93 passed (93)`; vite build `53 modules transformed`, `built in 924ms` |

Gate outputs: `<scratch>/fix2/gates/` (ruff.txt, fmt.txt, mypy.txt, pytest.txt, cov.txt, fe.txt).

### Item results

| Item | Repro | Regress | Result |
|---|---|---|---|
| B1 gap per domain | still closed | | **closed** |
| B2 robots on the sent path | still closed | | **closed** |
| B3 bad stored link | open | open | **open**, plus new problem N3 |
| B4 level marks | open | closed | **open** (I reproduced the repro claim) |
| B5 places | open | open | **open**, plus new problems N4 and N5 |
| B6 shared link | still closed | | **closed** |
| B7 shared careers host | still closed | | **closed** |
| B8 source switch | open | closed | **open** (I reproduced the repro claim) |
| B9 and N1 careers-page ids | closed | closed | **closed** (confirmed). N3 comes from this fix. |
| B10 denylist test | open | open | **open** |
| SRC-3 and N2 not-read systems | closed | closed | **closed** (confirmed) |
| N6 featured posting | | | **new blocking** (present since round 1) |

### B1, B2, B6, B7. Still closed

- **B1:** the round 2 script `a04_gap_across_clients.py` still gives requests at t = 1000, 1002, 1004, 1006, 1008 and `gap violations: []`. `test_http.py` and `test_polite_crawling.py`: 135 passed. New variants (redirect onto a second domain, not-read hops, feeds, real `SystemClock` with the real client factories) all kept a 2 s gap and at most 1 request in flight per domain. The "narrowed lock" mutant now fails `test_one_domain_never_has_two_requests_in_flight`, so **B1-a is fixed**.
- **B2:** `sources/http.py` did not change in round 3. `a02_robots_dot_segments.py` still gives `robots_disallowed` with only `/robots.txt` requested. Variants on the new redirect domains, IDNA hosts, manual add and job-page redirects sent no disallowed request. The control with robots allowing all read 7 jobs.
- **B6:** the round 2 script needed a wrapper (`posting_to_raw` now needs `external_id`). With it, P30 to P34 all give `new` and 2 jobs. `test_dedupe.py` and `test_store.py`: 117 passed. A mutant without the place check and with `token_set_ratio` fails 6 tests. 18 new variants passed.
- **B7:** the round 2 script gives job 1 Orchid Data and job 2 Banyan AI after runs 1 to 3, under keys `jobs.sharedhost.example/orchid-data` and `.../banyan-ai`. Nothing flips. Four new variants never merged two companies.

### B3. Open, and new problem N3

Fixed: every bracket, bad port, control character and NFKC shape is now refused per posting or per entry, on the careers page, in manual add and in the Greenhouse, Lever and Ashby adapters. 90 link shapes in the feed link fields never failed a board.

Still open (pre-existing, inside B3): a JSON-LD url with a lone surrogate in its **query** (`https://acme.example/jobs?x=\ud800`, or `/jobs?x=\udc80`) breaks `domains.canonical_url` (`urlencode` raises `UnicodeEncodeError`). It is reached from `posting_id` and from `posting_to_raw -> own_url` (`jsonld.py:278`, before its try).

- On a careers page the whole company becomes `internal`, even when the posting has an identifier.
- In manual add, link mode, `POST /api/jobs/manual` answers **500**, with or without a page title.

My confirm run: `<scratch>/fix2/check-B3-regress/test_c2_api_surrogate.py` gives `4 failed, 4 passed`. The 4 failures are the query cases, each `UnicodeEncodeError` at `urllib/parse.py:917`. JSON allows such an escape, and `json.loads` keeps it.

Also still open (pre-existing, reported by the B10 repro checker as outside B10, and inside B3's "link-mode manual add ... never 500"): a pasted link whose host is an invalid IDNA A-label, such as `https://xn--a-.example/jobs/1`. `_as_sent` accepts it (it is plain ASCII), but httpx raises `idna.IDNAError` while it sends the request. `PoliteClient._request_once` (`sources/http.py:395-406`) catches only httpx errors, so the raw `IDNAError` (a `ValueError`) escapes. My confirm runs: `<scratch>/fix2/qc3/idna/probe.py` prints `RAW IDNAError ... sent []`. `<scratch>/fix2/qc3/idna/test_idna_api.py` (real app, real PoliteClient on a MockTransport) prints `SERVER RAISED IDNAError sent []`, which is a 500. No request is sent. As a careers URL, the same host makes the company `internal` instead of `bad_url`. Fix: in `_request_once` (or `_as_sent`), catch `ValueError` and raise `FetchError("bad_url")`.

**N3 (new blocking, I reproduced it).** `jsonld.stable_id` (`jsonld.py:241`) runs `text.encode("utf-8")`. `CareersPageSource._add_posting` (`careers_page.py:206`) calls `posting_id` before any per-posting guard. A lone surrogate in one posting's title, identifier, link path, host or city therefore fails the whole page.

My confirm runs:

```
posting_id, url .../jobs/\ud800       UnicodeEncodeError  posting_id:256 -> stable_id:241
posting_id, title 'Data Engineer \ud83d'  UnicodeEncodeError  stable_id:241
posting_id, identifier 'R-\ud800'      UnicodeEncodeError  stable_id:241
posting_id, url ...?x=\ud800           UnicodeEncodeError  urlencode -> quote
```

Through the real `run_pipeline` (`<scratch>/fix2/check-B9-regress/test_r3_pipeline.py::test_a_cut_emoji_in_one_posting_costs_only_that_posting`): run 2 lists a new "Data Engineer" next to "Data Scientist \ud83d". Both runs give `companies_failed 1, fetched 0, new 0`, and the log says `careers page fetch failed: UnicodeEncodeError`. "Data Engineer" is never stored. On the round 2 copy the same page gives `skipped_invalid 1, new 1`. So round 3 brought back the whole-page crash that B3 is about, for a new input class. The B3 regress checker also showed that a posting that leaves such a page never closes, because every read fails.

Fix:
1. In `stable_id`, encode with `errors="surrogatepass"` (or `"backslashreplace"`).
2. In `CareersPageSource._add_posting`, compute the id and `posting_to_raw` inside one per-posting guard. Catch `ValueError` (which covers `UnicodeEncodeError`) and count the posting in `skipped_invalid`.
3. In `domains.canonical_url`, catch `ValueError` around `urlencode` and return the stripped text. Move `own_url` inside the try in `posting_to_raw`.
4. Add escaped `\ud800` cases (path, query, host, title, identifier, place, description) to `test_base.BAD_LINKS` or to `test_careers_page`, `test_jsonld`, `test_manual` and `api/test_jobs_api`. None of these files has a surrogate case today, which is why the gates are green.

Non-blocking:
- **B3-b:** a lone surrogate in a posting's description crashes `html_to_text`, so the page is `internal`. This was there in round 2 too. Fix it together with N3.
- **B3-c:** a JSON-LD url over 1000 characters is cut to 1000 (`url[:1000]` in `posting_to_raw` and in `careers_page._job_from_text`) and stored as a different link. Refusing it would be cleaner.
- **B3-d:** `jsonld._url_field` strips outer white space, NEL included, so `.../jobs/\x85` is stored as `.../jobs/`. This is a silent link change, not a crash.
- **B3-e:** manual add, link mode: a posting whose url is refused falls back to `og:title` or `<title>` (201). It answers 422 `no_jobs_found` when there is no title. The Lead should confirm 201 against the 422 named in the task (the engineer flagged this).
- **B3-f:** `FetchResult.parse_json` does not catch `RecursionError`, so a feed reply nested too deep is `internal` rather than `bad_json`. This is a whole-reply problem, outside B3.
- **B3-g:** the comment on `JSON_LD_BAD_LINKS` in `tests/sources/test_base.py` ("urljoin already raises on a bad bracket") is out of date.
- Harmless: `detect` reads `//boards.greenhouse.io:99999/acme` as board `acme` and ignores the bad port. A Greenhouse `absolute_url` with U+2028 is accepted and both the list and the detail answer 200.

### B4. Open

The repro checker said open and the regress checker said closed, so I reproduced it.

Fixed: the round 1 pairs, every round 2 open pair (`(B Grade)`/`(C Grade)`, `Grade 10A`/`10B`, `SWE2`/`3`, `MTS2`/`3`, `T4`/`T5`, `L4A`/`L4B`) and a 60,000-pair fuzz of level values all stay apart. The 109-pair evaluation passes. Six mutants were caught.

Still open: two pre-existing ways for different level marks to merge. ADR-013 point 2 says "every word that contains a digit" and the seniority words are marks, and "when unsure, the jobs stay apart".

1. **The bracketed requisition-code pattern also removes a level mark joined to the code by a hyphen.** The pattern at `pipeline/normalise.py:35` is `[(\[]\s*(?:[a-z]{1,5}[\W_]*)?\d{4,}[a-z\d-]*\s*[)\]]`. Its tail `[a-z\d-]*` takes `-ic4`, `-l4`, `-sde2`, `-sr`, `-lead` and `-ii`. A level mark is not a requisition code, so the ADR's exemption does not cover it.
2. **A word with a digit is cut to a short mark.** `l4ab` and `l4ac` both give the mark `l4`. The ADR says the word is the mark. This is less likely in real titles, but it breaks the rule as written.

My confirm runs:

```
'Data Scientist (2025-IC4)'    -> 'data scientist' []   vs (2025-IC5)    -> 'data scientist' []
'Data Scientist (R-12345-Sr)'  -> 'data scientist' []   vs (R-12346-Lead) -> 'data scientist' []
'Data Scientist L4AB' -> ['l4']   vs 'Data Scientist L4AC' -> ['l4']
'Data Scientist L4'   -> ['l4']   vs 'Data Scientist L5'   -> ['l5']   (control)
```

The pipeline file `<scratch>/fix2/check-B4-repro/test_b4_pipeline.py` gives `7 failed, 3 passed`. Each failure is a wrong merge through the real `run_pipeline` (careers page, then a switch to Greenhouse): `(R-12345-Senior)`/`(R-12346-Lead)`, `(2025-IC4)`/`(2025-IC5)`, `[REQ12345-SDE2]`/`[REQ12345-SDE3]`, `L4AB`/`L4AC`, plus the three non-blocking cases below. For example, the Senior posting ends up hidden behind the Lead posting (`merged=1`, one job).

Fix:
1. Let the bracket tail after the digits take only more digits or one letter, never a hyphen part that holds letters. Or drop only the code token and read marks from the rest of the bracket.
2. Make the mark the whole word that contains a digit, after the separator folding that already gives `L-4 = L4`.
3. Add these pairs to the evaluation set as `different`.

Non-blocking (Lead to decide):
- **B4-b:** a year in brackets is dropped as a code: `Data Science Intern (2026)` vs `(2027)` and `(Batch 2025)` vs `(Batch 2026)` merge at score 100. A year is not a level, but it is not a requisition code either. The engineer offered "5 or more digits" for a bracketed code. This also covers `(1001)`, `R100`/`R200` and `#200`, which follow the fix's code rules today.
- **B4-c:** a sign after a level value is dropped: `Grade B+` vs `Grade B`, `(L5+)` vs `(L5)`, `Band 3+` vs `Band 3` merge. Under "when unsure, the jobs stay apart" I would keep the sign.
- **B4-d:** "Assistant" and "Deputy" are not seniority words. `Assistant Manager - ...` merges with `Manager - ...`. These are common Indian grades. Consider adding assistant, deputy and mid to the list.
- **B4-e (new in round 3, allowed by the ADR):** `Data Analyst 2, Band 3` and `Data Analyst 3, Band 2` give the same set of marks and merge, because the grade value is read before or after the word.
- Outside the ADR's list, as accepted in round 2: roman numerals glued to a word or above x (`SDEII`/`SDEIII`, `XI`/`XII`), `IIA`/`IIB`, a bare letter (`B`/`C`), `Mid-Senior`/`Senior`, `Grade of B`/`Grade of C`, `Band 4.01`/`4.1`, and numerals that are not decimal digits.
- Recall cost, accepted: `Data Scientist II` vs `Data Scientist - Level 2` stays two jobs.

### B5. Open, and new problems N4 and N5

Fixed: a city anywhere in the title is a place. Every round 1 and round 2 shape stays apart (26 title shapes by both rules, 17 more spellings, 36 merge orders with no job ever holding a Pune and a Bangalore source). B5-a holds: `Data Scientist - Pune` in London is still `other` and skipped. Mutants of `title_cities`, `_refresh_places` and `_place_country` are caught.

Still open: the B5-b part of the fix (a job's places are the union over its open sources) is broken on two paths. I reproduced both.

**N4 (new blocking, from the B8 fix).** `companies._close_source` (`pipeline/companies.py:180-188`) sets `closed_at` and may close the job, but it never calls `store._refresh_places`. `store.count_misses` does (`store.py:117`). So after a source switch, a job keeps the city of the old source that just closed.

My confirm run of `<scratch>/fix2/check-B5-regress/test_r3_b5.py::test_old_source_close_refreshes_places`:

```
after old-source close open ['Bangalore', 'Pune'] [('careers_page', ('Pune', 'Bangalore'), False), ('greenhouse', ('Bangalore',), True)]
manual pune job_id=1 reason='similar' merged
```

The only open source is in Bangalore, yet a pasted Pune job merges into it. The B5 repro checker showed the same through the real `run_pipeline` (`<scratch>/fix2/check-B5-repro/test_b5_r3.py::test_n1_...`, which fails; its two controls pass). When the other open sources are manual, no later run ever heals the stale city. The round 2 code gives `new`.

**N5 (new blocking, from the B5 fix).** A source that closes and then comes back can join two cities in one job. My confirm run of `test_r3_b5.py::test_a_source_that_closes_and_comes_back_never_joins_another_city`:

```
after close open [] [('greenhouse', ('Pune',), False), ('careers_page', (), True)]
bangalore job_id=1 reason='similar' merged
pune back job_id=1 reason='same_source_id' reopened
1 open ['Pune', 'Bangalore'] [('greenhouse', ('Pune',), True), ('careers_page', (), True), ('lever', ('Bangalore',), True)]
```

A Pune Greenhouse job and a careers-page job with no city merge. The Greenhouse source closes, so the job's cities become `[]`. A Bangalore Lever posting then merges, because one side has no city. Then the Greenhouse source comes back (rule 1, no place check). The Bangalore posting is now hidden inside a job that also holds an open Pune source. The round 2 code gives the Bangalore posting its own job. ADR-013 point 2 "Places" says two jobs match only when their city sets overlap or one has none, and this result breaks that through merge order.

Fix:
1. Give `store.py` one public close helper that closes the source, refreshes the places and closes the job if no source is open. Use it from `count_misses` and from `companies._close_source`.
2. For N5, either keep the cities of a job's closed sources in its places while the job is open, or check places when a closed source reopens into a job that gained a city it does not share. If they do not overlap, split the reopened source into its own job.
3. Add N4 and N5 as tests in `test_store.py` and `test_run.py`.

Non-blocking:
- **B5-c (new in round 3, follows the ADR wording):** a known city inside a company or team name now counts as a place. Two `Data Scientist - Baroda Fintech` jobs in Mumbai and in Bangalore merge, because both gain Vadodara. Dropping the normalised company name before `title_cities` would close it. The engineer flagged the same risk.
- **B5-d:** a multi-city posting bridges merges while it is open. A Pune job, a `Pune; Bangalore` posting and a Bangalore job all end up in one row. The overlap rule allows this. Record it in ADR-013 as an accepted cost.
- **B5-e:** spellings not in `config/locations.yaml` are not cities. `- पुणे` scores 94.1 and `Puné` 92.8 against the bare title. The contract says "known city", so this is not a breach. NFKD accent folding or more aliases would help.
- **B5-f:** after a source closes, the job still shows that source's title and location text. This is a display issue.
- **B5-g:** a manual paste is identified only by its text. Pasting the same text under a new title rewrites the first paste. This is a manual-add identity issue.
- **B5-h:** the country union shows a job as `other` once a source abroad merges into a job with an unknown country.
- `test_store.py::test_a_source_seen_again_with_another_city_moves_the_job` pins one job with an open Pune and an open Mumbai source. This was there before round 3.

### B8. Open

The repro checker said open and the regress checker said closed, so I reproduced it.

Fixed: the original attack (an owner token on a complete but empty board) closes the old page job at run 3. Every round 2 variant and 14 of 16 new variants behave as ADR-013 point 3 says: wrong tokens, 5xx, timeouts, malformed replies, dry runs, incomplete reads and empty careers pages count nothing. Another company is not touched. Mutants of the empty-board guard, the company filter, the manual exclusion and `_close_source` are caught.

Still open: **a pasted job link that joined a company's job is closed by ordinary runs, with no source switch.** `companies.count_old_source_misses` counts every open, non-manual source of the company's jobs whose (kind, key) is not the one just read. A pasted Greenhouse link is stored as kind `greenhouse` and merges into the company's job, so it gets a miss on every complete careers-page read. ADR-013 point 3 limits this rule to "when a company's current source changes", and says "Jobs added by hand are never closed by a run".

My confirm run (copy of `variants3.py` in `<scratch>/fix2/qc3/b8/`, real `run_pipeline`, the real `api.jobs._store` and `raw_job_from_url`):

```
run3 page without Data Scientist: closed=1
paste https://boards.greenhouse.io/umbgh/jobs/5: job#1 merged=True kind=greenhouse key=umbgh
  'Data Scientist' (1, 'open', ... ('greenhouse', 'umbgh', 0, 'open'))
run5 page (unchanged, company never switched): closed=1
  'Data Scientist' (1, 'closed', ... ('greenhouse', 'umbgh', 2, 'closed'))
  company ats/token/careers: None None https://umbrella.example/careers
BAD  pasted live link keeps the job open (no source switch happened)
```

The owner pasted a live posting, and two runs later it is closed. In the `page_first` case (N6 in the checker's file), the pasted source closes while the page still lists the role. The round 2 tree gives the same result, so this is not new in round 3, but it is inside B8's own rule.

Fix: count only sources under a key the company was really read from before. Keep a small key history on the company, or mark rows that a pipeline read created. Or mark manual-add rows in `job_sources.meta` and skip them in `count_old_source_misses`. Add a pipeline test like N16.

Non-blocking (Lead to decide):
- **B8-b (follows the contract, the engineer flagged it):** a careers page that still lists its own JSON-LD jobs but also links an empty Greenhouse board is handed to that board (12.2 step 2). The empty board now counts, so the page's live jobs close at run 3 and the page is never read again. Suggestion: count an empty board as a switch only when the owner set the token, or when the page itself listed no postings.
- **B8-c (follows the contract):** a complete board whose entries are all unlisted or invalid counts as empty, so the old page jobs close.
- **B8-d (B7-d, worse than recorded in round 2):** companies X and Y share one Lever or Greenhouse token, and X owns the posting. When the owner moves X to its own board, X's posting closes, and Y's reads refuse it every run (rule 1, another company's source id). A live posting is then shown for no company and never reopens. This was the same on the round 2 tree. It conflicts with 12.2 "reopened when a closed source is seen again". Possible fixes: let the reading company take over a closed source whose job belongs to another company, or key ATS sources per company.
- **B8-e (test gap, equivalent mutant):** `current = {key}` in `_count_old_sources` survives every test. It is equivalent today, because every adapter lower-cases its key.
- **B8-f:** not checked against the live service: that a mistyped Ashby token answers 404 and not 200 with `{"jobs": []}`.
- Dry runs print `closed=1` in their summary. That is the "would close" report; nothing is written.

### B9 and N1. Closed

- Both re-checkers: ids depend only on the posting. The round 1 attacks, the round 2 variants, and the N1 R-77 case (Pune, then Pune and Mumbai, then Pune) keep the first row open with `missing_count 0`. No row is rewritten into another title. A 3000-page sibling fuzz gave 0 bad ids. Mutants of each id part and of the listing aliases are caught.
- My confirm step: `<scratch>/fix2/check-B9-regress/test_r3_pipeline.py -k "n1_one_to_two or two_then_one"` gives `6 passed`. The round 2 copy fails the N1 case.
- The surrogate crash from `stable_id` is N3, under B3.
- Non-blocking:
  - **B9-a (accepted by the ADR):** two openings with the same title and city and a constant identifier, or a generic apply url, get one id. The second is counted, not stored. The same happens with fragment-only links (`#job-1`, `#job-2`). Round 2 lost them too, silently. Suggestion: on a job page, put the followed link key in the anchor next to the identifier.
  - **B9-b (trade-off with round 2):** when a redirect onto another domain appears or disappears, absolute links on that domain get new ids. The old rows close after 2 reads and new rows open. The jobs stay visible, but they lose their first-seen date. Round 2 had the same problem for relative links. Suggestion: decide host dropping from the posting alone.
  - **B9-c:** the place part of the id is the folded raw address text, not the normalised cities. Adding `addressRegion`, or an en dash in the title, changes the id. ADR-013 says "normalised location".
  - **B9-d:** related JSON-LD postings with no url on a job page are stored as extra rows with that page's url. A true duplicate is accepted.
  - **B9-e (test gap):** a mutant that marks the read incomplete on a duplicate id survives. It fails safe.
  - Careers jobs stored with round 2 ids get new ids on the first run after the upgrade. Phase 1 is not released, so this is fine.

### B10. Open

Both re-checkers say open. The production code (`sources/denylist.py`, unchanged) is correct: the real PoliteClient refuses every case tried with 0 requests. The round 2 mutants v11 and v12 are now caught (618 failures each). **B10-b is fixed** (the guard tests compute their examples).

Still open: the brand-rule tests cannot fail for these breaks of hard rule 3. Each mutant passes all 845 tests in `test_denylist.py` and `test_no_scraping.py`, and all 1920 tests in the wider set:
- K1: a config entry on a brand domain that is not built in (`linkedin.de`, `glassdoor.fr`) switches that brand off. The real client then fetched `linkedin.co.za` and `www.glassdoor.de`.
- K3: a subdomain entry (`jobs.linkedin.com`, `careers.indeed.com`) switches its brand off.
- K2b: a config list of 2 or more entries removes the built-in domains it names. The real client then fetched `angel.co`, `www.apna.co`, `lnkd.in` and `www.monster.com`.
- The repro checker found the same class with N1, N2, N4 and N9, and N8 (the brand rule skipped on a robots.txt redirect hop with a non-empty config).

My confirm step: `extras_for` (`tests/sources/test_denylist.py:161-171`) tries only `[]`, `['acme-analytics.example']`, the brand's built-in domains, `[host]`, `[registrable_domain(host)]` and all built-ins. The two host entries deny the host through the domain list alone, so they never test the brand rule. `<scratch>/fix2/check-B10-regress/mutants_out.txt` shows `845 passed` for K1, K2b and K3.

Fix (tests only):
1. Add to `extras_for`: a brand domain on another ending that is not built in (for example the brand's other brand-only bases), a subdomain entry (`jobs.<built-in domain>`), two or more own domains, and every brand-only base together.
2. In `test_config_cannot_remove_a_domain_no_brand_covers` (both files), also try `[domain, another non-brand domain]` and `sorted(DENIED_DOMAINS)`.
3. Add redirect and robots.txt redirect tests to a brand-only host with a non-empty config.

Non-blocking:
- **B10-a (still open):** the validator accepts `-lnkd.in` and `lnkd-.in`.
- **HR-2 (outside B10):** `monster` is still not in `DENIED_BRANDS`, though ADR-012 point 6 names Monster.
- `is_denied` is False for a raw host with Unicode dots, but every production caller passes a host normalised by `url_host`. A note in its docstring would help.
- The checker's `idna.IDNAError` finding (an invalid A-label host gives 500 in manual add) is outside B10. I reproduced it and listed it under B3.

### SRC-3 and N2. Closed

- Both re-checkers: Workday, SmartRecruiters, Keka and Darwinbox are never read as the careers URL, a redirect target or a job page, in every spelling tried. Such a page gives `needs_browser` with the system named, and the read is incomplete, so nothing closes. Teamtailor, Workable, Recruitee, Freshteam, Zoho Recruit, iCIMS, SuccessFactors, Taleo, Eightfold and Phenom are read normally. 28 mutants across both checkers were all caught. **SRC-3-a is fixed** (the `no_jobs_found` mutant fails).
- My confirm step: `<scratch>/fix2/check-SRC-3-regress/c4_matrix.py` ends `BAD: 0` (exactly the 7 suffixes of the four systems are refused, the 16 others are read). `test_c3_pipeline.py` gives `5 passed`. `test_careers_page.py -k "do_not_read or other_hosted or workday or keka or smartrecruiters or darwinbox"` gives `41 passed`.
- Non-blocking:
  - **SRC-3-b:** a job link that redirects onto Workday where the Workday hop then fails inside PoliteClient (robots disallow, 4xx, timeout) raises `FetchError` with no URL. The read stays incomplete and nothing closes, but the owner is not told that one job is on Workday.
  - **SRC-3-c (known limit):** a redirect hop through a not-read system costs one GET there plus its robots.txt. The final target on such a system is requested and then not parsed. ADR-012 point 8 says "never reads", which this meets. If the Lead means "never requests", PoliteClient needs a refuse-host check per hop.
  - **SRC-3-d:** on Teamtailor and Workable, a job link to another tenant on the same vendor is followed and stored as this company's job, because step 4 scopes links by registrable domain. Suggestion: scope by the full host on hosted-system suffixes.
  - **SRC-3-e:** `detected_system` stays `workday` after the Workday link is gone. This is cosmetic.
  - **SRC-3-f:** manual add still reads a pasted Workday or Keka link. The Lead should confirm this is wanted.
  - Bare vendor home pages are handled unevenly (`myworkdayjobs.com` read, `www.keka.com` refused). No careers URL is a vendor home page.

### N6. New blocking (present since round 1)

The B9 repro checker reported this for triage. I reproduced it: `<scratch>/fix2/check-B9-repro/mine/test_b9_round3.py::test_v9_a_featured_json_ld_sibling_on_a_links_page_never_closes_the_link_jobs` fails (`1 failed`). Earlier output from the checker: run 2 "Data Analyst" `missing 1`, run 3 `closed`, while the page still links it.

Cause: in `careers_page._fetch` (lines 157-161), when the page has any JSON-LD posting, step 4 (job links) is skipped and the read is marked complete. A careers page that lists its jobs as links and adds one featured JSON-LD posting therefore reads only that posting. Every link job gets a miss and closes after 2 runs while it is still live. ADR-013 point 3 says a partial read never closes anything, and 12.2 lists steps 3 and 4 in order without saying step 4 is skipped. The round 1 attack case 7 showed the same shape, and the round 2 code has the same branch.

Fix: always read the step 4 links, under the same page limit, and merge the results. Or mark the read incomplete when relevant job links were left unread. Add a pipeline test like v9. If the Lead decides instead that a page with JSON-LD is complete on its own, ADR-013 point 3 and 12.2 must say so, and the loss must be accepted in writing.

### Docs the Lead must still update

ARCHITECTURE 12.2 still has the older wording. These were supplied by the engineers (summarised from their reports):

- **Level marks (`level_tokens`, `normalise_title`, line 709):** the ADR-013 point 2 text, including "the value next to grade, band or level, before or after it". Also say exactly which bracket contents count as a requisition code, and that a level mark inside the brackets is kept (after the B4 fix).
- **Places (B5):** `title_cities(title, cfg)`, the `normalise_title` and `parse_location` changes, and "a job's places are the union over its open sources". Add: "every path that closes or reopens a source refreshes the places" (N4, N5). Record the multi-city bridge (B5-d) as an accepted cost in ADR-013.
- **Careers-page ids (12.2 steps 3 and 4):** replace "`external_id` = `identifier.value`, else the canonical URL" with the `posting_id` rule (sha256 of the identifier or own link key, the normalised title and the sorted places; listing aliases count as no link).
- **After a source switch (12.1, 12.2):** the engineer's text says "every open, non-manual source of that company's own jobs gets a miss". That describes the N16 bug. After the fix it should say "sources under a key the company was read from before". Also decide B8-b (an empty board found on the page).
- **Not-read systems (12.2 steps 0, 1 and 4, and the `not_read_system` signature):** the senior engineer's text. In ADR-012 point 8, record the known limit SRC-3-c (a redirect hop or target on such a system is requested but never parsed).
- **Rule 2, shared link (line 714, B6-c):** the dedupe engineer's wording, with the caveat "unless the titles score at least `title_similarity`".
- **ADR-012:** say that the 2-second gap holds within one process (B1-b).
- **Step 3 vs step 4 (N6):** after the fix, say that job links are read even when the page has JSON-LD postings.

### What to fix next

1. N3 and B3: `stable_id` with `surrogatepass`; one per-posting guard around `posting_id` and `posting_to_raw`; `canonical_url` safe on a surrogate query; surrogate cases in the shared bad-link tests. Also B3-b (`html_to_text`) and the `IDNAError` in `sources/http.py`.
2. B4: the bracket-code tail, and the whole word as the mark.
3. N4 and N5 (B5): one store close helper that refreshes places; a place check when a source reopens.
4. B8: count only keys the company was read from before (or skip manual-add rows).
5. N6: read job links even when the page has JSON-LD postings.
6. B10: the extra config shapes in `extras_for` and the redirect tests.

My confirm scripts and outputs: `<scratch>/fix2/qc3/` (B8 copy in `qc3/b8/`). All other runs called the re-checkers' scripts in place, read only.

## Verdict (round 2)

**FAIL for Phase 1.**

All gates are green. The fix round closed 4 of the 11 blocking items: B1, B2, B6 and B7. Seven items are still open: B3, B4, B5, B8, B9, B10 and SRC-3. Two new blocking problems were found, and I reproduced both:

- **N1 (from the B9 fix):** a careers-page posting's id now depends on the other postings on the page. When a sibling with the same identifier is added or removed, the live job gets a new row and the old row is closed.
- **N2 (from the SRC-3 fix):** the careers-page reader now refuses all 15 "name only" systems, not just Workday, SmartRecruiters, Keka and Darwinbox. Companies on Teamtailor, Recruitee, Workable, Freshteam, Zoho Recruit and others lose all their jobs. ADR-012 point 8 says these systems must go through the careers-page reader.

Rule used: an item is closed only when both re-checkers said closed and I confirmed it myself in one short step. A new problem counts only after I reproduced it.

## Round 2

Date: 2026-12-20 (Linux device). Two independent re-checkers per item: one re-ran the original attack plus variants (repro), and one looked for what the fix broke (regress). Their scripts are under `<scratch>/fix1/check-<item>-repro/` and `<scratch>/fix1/check-<item>-regress/`. My own confirm runs are in `<scratch>/fix1/qc2/`. Every run used fake transports, fake getters, fake clocks, scratch SQLite and made-up companies. No network was used.

### Gates after the fix round

| Gate | Result | Tail |
|---|---|---|
| `ruff check` | pass | `All checks passed!` |
| `ruff format --check` | pass | `173 files already formatted` |
| `mypy` | pass | `Success: no issues found in 68 source files` |
| `pytest -rs` | pass | Integration run: `3175 passed, 9 skipped, 0 failed`. In the gate run the progress reached 100% with no failures, but the summary line was not captured. Skips: the 7 PostgreSQL cases (`JH_TEST_POSTGRES_URL` not set) and the two pending markers (rule 2, phase 3; rule 7, phase 4) at `test_rules_registry.py:118`. |
| coverage | pass | `TOTAL 99%` (5805 statements, 15 missed, 1322 branches, 11 partial). Every `sources/*` and `pipeline/*` file is at 100%. Below 100%, all outside those two folders: `api/companies.py` 96%, `api/jobs.py` 96%, `api/schemas_jobs.py` 98%, `cli.py` 97%, `config.py` 98%, `main.py` 99%, `resume/parser.py` 99%, `resume/pdf_text.py` 97%, `resume/service.py` 99%. |
| frontend | pass | typecheck clean; vitest `10 files, 93 tests` passed; vite build succeeded in 1.52 s |

The integration step also fixed two small link bugs found while closing coverage gaps: a careers-page href with a control character or bad port made the whole company fail, and a pasted link with a control character was fetched before it was refused. Both are now refused before any request, with tests.

### Item results

| Item | Repro | Regress | Result |
|---|---|---|---|
| B1 gap per domain | closed | closed | **closed** (confirmed) |
| B2 robots on the sent path | closed | closed | **closed** (confirmed) |
| B3 bad stored link | open | open | **open** |
| B4 level codes | open | closed | **open** |
| B5 city in the title | open | closed | **open** |
| B6 shared link | closed | closed | **closed** (confirmed) |
| B7 shared careers host | closed | closed | **closed** (confirmed) |
| B8 source switch | open | open | **open** |
| B9 careers-page ids | open | open | **open**, plus new problem N1 |
| B10 denylist test | open | closed | **open** |
| SRC-3 Workday and others | open | closed | **open**, plus new problem N2 |

### B1. Closed

- The fix: one process-wide `DomainGate` in `sources/http.py`. It holds a lock per registrable domain, the end time of the last request and the largest crawl delay. Every PoliteClient uses it.
- Both re-checkers: the original attacks now keep a 2 s gap everywhere. This held for 9 variants too (retries, errors, redirects, crawl delay, 5 threads, the three real factories). Mutants that bring back one gate per client or per thread are caught.
- My confirm step: `<scratch>/fix1/qc2/b1/a04_gap_across_clients.py` (the round-1 attack) gives requests at t = 1000, 1002, 1004, 1006, 1008 and `gap violations: []`. Before the fix the gap was 0.
- Non-blocking:
  - **B1-a (fix in the next round):** no test can fail if the lock is narrowed so the request is sent outside it. The fake site answers at once, so the threads never overlap. A "race" mutant passes all 133 tests but gives 0.001 s gaps on a real clock. Fix: make the fake handler sleep about 20 ms and assert that at most one request per domain is in flight (`<scratch>/fix1/check-B1-regress/test_overlap_probe.py` does this).
  - **B1-b:** the gate holds within one process. A CLI `run-pipeline` and a manual add in the server at the same time do not share it. Say so in ADR-012, or add a lock shared across processes later.
  - **B1-c:** a clock that is not a `SystemClock` resets a domain's timeline. Only tests do this today.

### B2. Closed

- The fix: `_admit` returns one sent spelling (`_as_sent`: httpx's form, with unreserved escapes decoded and dot segments removed). That one value is used for the host check, robots, the cache key and the request, on every hop.
- Both re-checkers: all round-1 attacks give `robots_disallowed` with no request. 38 path spellings, 12 redirect forms and a 20,000-path fuzz found 0 requests to a disallowed path. Mutants are caught.
- My confirm step: `<scratch>/fix1/qc2/b1/a02_robots_dot_segments.py` gives `robots_disallowed` for `/jobs/1`, `/./jobs/2`, `/x/../jobs/3` and `/jobs/./4`. The server received only `/robots.txt`.
- Non-blocking: **B2-a:** a backslash path (`/x\..\jobs`) or `..%2f` is sent as checked. Only a server outside RFC 3986 (IIS style) would read it as `/jobs`. Suggested later: refuse a raw backslash as `bad_url`.

### B3. Open

The original attack is fixed: pasted text with a bracket link answers 422, nothing is stored, and the Jobs list and detail answer 200 even with bad links stored directly in the table. But the same "urlsplit cannot read the link" class still breaks the contract in three places. These were there before the fix, but they are inside B3's own evidence ("a JSON-LD url of that shape"):

- **Careers page:** one JSON-LD posting with url `http://[::1` or `https://jobs.example.test]/x` makes the whole company `internal`, with 0 jobs and `skipped_invalid=0`. The good posting on the same page is lost on every run. Cause: `jsonld._absolute_url` calls `urljoin` with no guard.
- **Manual add, link mode:** a pasted page whose JSON-LD url has that shape answers **500**. Contract 12.5 says 422.
- **Ashby:** an entry with no id and such a `jobUrl` makes the whole board `internal`. Cause: `_AshbyJob.external_id()` calls `urlparse` outside the try (`ashby.py:202`).

Fix: catch `ValueError` in `jsonld._absolute_url` (keep the raw url, so RawJob refuses it and it is counted) and in Ashby `external_id()`. Add the bracket links to the JSON-LD and link-mode tests.

Non-blocking, added by the fix: **B3-a:** Lever and Ashby `_http_or_none` still use the old regex. An apply link that passes it but fails `is_http_url` (trailing newline, bad port, bracket) now drops the whole job. The code comment says a bad apply link "must not cost the whole job". One-line fix: use `is_http_url` there.

### B4. Open

The original pairs (L4/L5, IC3/IC4, E5/E6, Grade B/C) now stay apart, and many spellings work (L-4, (IC3), Band B1/B2, SDE-II/III, full-width digits). Same-level spellings still merge. But these different-level pairs still merge (both rules, score 93.8 to 96.3):

- `Data Scientist (B Grade)` vs `(C Grade)`, and `Grade 10A` vs `Grade 10B`. Both are in the grade family B4 names.
- `L4A`/`L4B`, `SWE2`/`SWE3`, `MTS2`/`MTS3`, `T4`/`T5`.

ADR-013 says "Never merge different levels" with a target of 0 wrong merges. The level rule is still a closed list. The regress checker found no new wrong merge from the fix itself.

Fix: also read `<value> grade|band|level`, accept two digits plus a letter as a grade value, and accept `[a-z]{1,4}\d{1,2}[a-z]?` as a ladder code. Or, sturdier: never merge when the two titles differ in a word that contains a digit. Update the `level_tokens` bullet in ARCHITECTURE 12.2 (line 709) with the final rule.

Non-blocking: **B4-a:** `L.4`, `L/4` and `L–4` are stored as `l 4`. The level is still read right, but the score against `L4` is 91.4, so a true duplicate is missed.

### B5. Open

The original attack is fixed: a city at the end of the title (`- Bangalore`, `(Hyderabad)`) is now used as the place, is stored on the job, and keeps two cities apart. Recall is fine. But 7 variants still merge a Pune job into a Bangalore job:

- A city at the start: `Pune | ...`, `Pune - ...`, `Pune: ...`, `(Pune) ...`.
- A city after `@` or with no separator: `Principal Data Platform Engineer @ Pune`.
- **A defect inside the fix:** a city followed by a requisition code, `... - Pune - JR12345` or `... - Pune | REQ-20391`. `_drop_codes` removes the code but leaves the separator, so the city ending is never split off.

These need a long enough title to score at least 92. Short titles are safe.

Fix: strip a dangling trailing separator after `_drop_codes`; when no city is found yet, also read a leading `<city> -|:|` prefix (or parse the whole title). Add these cases to `dedupe_cases.yaml` as `different`.

Non-blocking:
- **B5-a:** a title city now overrides a foreign `location_raw`. `Data Scientist - Pune` with location `London, United Kingdom` was skipped before and is now kept as India. Document it, or use the title city only when the country is not `other`.
- **B5-b (not new):** merge order can still get around it. A job with no city merges in, becomes the shown source and writes `cities = []`, and then a Pune job merges too. Suggested later: keep the union of cities over open sources.

### B6. Closed

- The fix: `_url_scores` now uses `token_sort_ratio`, trims the company name and page phrases from both ends, and applies `_places_match`.
- Both re-checkers: P30, P31 and P35 now stay apart. So did 18 variants. Mutants (back to `token_set_ratio`, no place check, no trimming) are caught. The evaluation has 0 wrong merges and 29/30 true duplicates found.
- My confirm step: the round-1 script `<scratch>/qc1/verify-intake-QC1-IN-3-repro/repro.py` gives `new` and 2 stored jobs for P30, P31, P33 and the P32 and P34 controls.
- Non-blocking:
  - **B6-a:** `Senior Software Engineer` vs `Senior Software Engineer, iOS` still merges (92.3). That is the global threshold, and rule 3 does the same on different links. The proposed 12.2 sentence "never merges a general title with a more specific one" must add "unless the titles score at least `title_similarity`".
  - **B6-b:** lost recall on one posting link: titles with `(Remote)`, `- <Company> India` or `Private Limited`, and Gurgaon vs New Delhi, now stay two jobs. The evaluation set has no such pair.
  - **B6-c:** ARCHITECTURE 12.2 rule 2 (line 714) and ADR-013 point 2 are not updated yet.

### B7. Closed

- The fix: the careers-page source key is now host plus company slug. Rule 1 and `upsert_job` refuse a stored row of another company (`source_id_conflict`) and count it as `skipped_invalid`.
- Both re-checkers: the round-1 attack gives 2 stable jobs. Variants (shared Greenhouse token, same id and url and title, three companies, a pasted job first, a renamed company) never merge two companies, and closing still works. All 6 mutants are caught.
- My confirm step: `<scratch>/qc1/verify-intake-QC1-IN-5-repro/repro.py` after run 3 shows job 1 Orchid Data / Data Scientist and job 2 Banyan AI / Data Engineer. Their keys are `jobs.sharedhost.example/orchid-data` and `.../banyan-ai`. Nothing flips.
- Non-blocking:
  - **B7-a:** manual add `_store` can return `merged=True` while pointing at another job.
  - **B7-b:** a `skipped_invalid` upsert is also counted in `kept`.
  - **B7-c:** the asked-for shared-host test through `run_pipeline` was not added. The store and adapter tests do catch the mutants.
  - **B7-d:** on a shared ATS token, the company that runs first owns the job.

### B8. Open

The main path is fixed: when the page later embeds a board that lists jobs, or the owner moves Lever to Greenhouse, the old sources close after 2 complete reads. A failed or incomplete read closes nothing.

Still broken, and it is the original attack's Scenario B: the owner sets a token and the new board is complete but **empty**. The old careers-page jobs never close (5 runs with `closed=0`). A variant is worse: the board's own job closes on those empty reads, but the old careers-page job stays open. Cause: `_count_old_sources` in `run.py` starts with `if not result.jobs: return 0`. A test (`...closes_nothing[empty]`) pins this, against 12.1 and ADR-013 point 3. A wrong token gives 404 (`board_not_found`), not an empty feed, so the guard does not protect against that.

Fix: on an empty complete read of an ATS feed, still count old sources. Keep the careers-page empty guard for a new careers-page read. Flip the `[empty]` test and add the two variants. Or the Lead writes the exception into 12.1 and ADR-013.

Non-blocking, added by the fix: **B8-a:** a job pasted through a Greenhouse link, stored with no company, can be closed after the company moves boards, while its posting is still live (the role is one intake skips, so it is never seen on the new feed). Fix: in `_count_old_sources`, count only jobs with this `company_id`.

### B9. Open, and new problem N1

The original attacks are fixed: postings with no id, a shared `/careers` url or a constant identifier now get distinct ids while two or more share a value on one page.

Still open:
- When the page drops to one posting, that posting's id moves to the shared value (a constant identifier, or a generic `/careers/apply` url). In the next run another posting with that value rewrites the stored job into a different title. That is the B9 symptom ("later one job turns into another").
- The "posting url equals the listing" check compares only with the final page URL in one spelling. A posting url that is the careers URL before a redirect, or the listing without `www`, or with a query, is still used as the id, and a later posting rewrites the row.

**N1 (new blocking, I reproduced it).** Because a shared id is demoted only while a sibling shares it, an id now depends on the other postings. A realistic case is one requisition, R-77, listed in Pune and Mumbai. My run of `<scratch>/fix1/check-B9-regress/test_b9_regress.py`:

```
run1 new 1   [(1,'Data Analyst','open',[('R-77',0,False)])]
run2 new 2   [(1,...,'open',[('R-77',1,False)]), (2,...,'open',[('595b7e...',0)]), (3,...,'open',[('05da27...',0)])]
run3 closed 1 [(1,'Data Analyst','closed',[('R-77',2,True)]), (2,...,'open'), (3,...,'open')]
FAILED test_a_second_city_added_to_one_requisition - live Pune job closed
```

The live Pune job gets a second row, then its first row (with its first-seen date and any owner state) is closed. The reverse also happens: two cities then one gives a new R-77 row, and both old rows close. Before the fix this requisition stayed one stable job. The B9 tests cannot catch this: they go from 3 postings to 2, so the two left still share the value. The `posting_id` docstring ("the same posting on the same page always gets the same id") is false.

Fix: make the id independent of other postings, for example identifier or url plus a hash of title and location. Or keep the plain id and have the store refuse a `same_source_id` match whose title or place is clearly another job. Treat the careers URL, the pre-redirect URL and host aliases as listing URLs. Add tests for 2 postings to 1 and 1 to 2 that check the job keeps its id and row.

### B10. Open

The domain-list half is fixed. Both tests now try the 10 built-in domains no brand covers, and check `is_denied(d, [d])` for all 45. The round-1 mutant (`|` to `^`) now fails 30 tests. The production code was not changed and is correct.

Still open: the brand-rule half has the same flaw B10 described. No test tries a host that only the brand rule protects (linkedin.co.uk, in.indeed.co.za, www.glassdoor.de) with a non-empty config list. Two mutants survive every test in the suite:
- v11: a config entry of a brand's domain removes that brand. The real client then fetched `linkedin.co.uk`.
- v12: any non-empty config list turns the brand rule off. The real client then fetched all three hosts.

The repro checker showed this end to end with the real PoliteClient. Fix (tests only): try brand-only hosts with extras `[]`, `['acme-analytics.example']`, the brand's own domain and the host itself, and assert `denied_domain` with 0 requests and 0 DNS lookups.

Non-blocking:
- **B10-a:** the config validator accepts `-lnkd.in`. Refuse a label that starts with `-`.
- **B10-b:** two guard tests hard-code `monster.com`. They will fail falsely when HR-2 adds `monster` to the brands. Whoever fixes HR-2 must update them.

### SRC-3. Open, and new problem N2

The original attack is fixed: a careers URL on Workday or SmartRecruiters (and Keka and Darwinbox) gives `needs_browser` with the right `detected` system and 0 requests, in every spelling tried. A redirect onto such a system stops after the first page. Look-alike hosts are still read.

Still open: a job link on the company's own domain that redirects onto Workday or Keka is fetched and read as HTML. The job is stored, the company is marked verified, and no `needs manual check` is given (real PoliteClient run: page requests `careers/`, `jobs/1`, then the Workday page). ADR-012 point 8 says Workday is not used. Fix: in `_read_job_page`, check `name_only_system(page.url)` after the fetch, do not read that page, set `detected`, and mark the read incomplete.

Minor: a host written with a Unicode dot (`。`) passes the pre-request check and costs one request before the post-fetch check stops it. `wd5.myworkday.com` is not in the list.

**N2 (new blocking, I reproduced it).** The pre-request refusal uses `name_only_system`, which covers all 15 name-only systems. My run of `<scratch>/fix1/check-SRC-3-regress/check2_widened.py` on the current code:

```
https://kestrel.teamtailor.com/jobs   requests=0 jobs=[] error=needs_browser detected=teamtailor
https://kestrel.recruitee.com/        requests=0 jobs=[] error=needs_browser detected=recruitee
https://apply.workable.com/kestrel/   requests=0 jobs=[] error=needs_browser detected=workable
https://kestrel.freshteam.com/jobs    requests=0 jobs=[] error=needs_browser detected=freshteam
https://kestrel.zohorecruit.in/...    requests=0 jobs=[] error=needs_browser detected=zohorecruit
```

The regress checker showed the pre-fix code read the JSON-LD job on each of these. ADR-012 point 8 rules out only SmartRecruiters and Workday, and says "Everything else goes through the careers-page reader". The Lead added Keka and Darwinbox. The owner is told (`needs_manual_check`), so the loss is not silent, but every company on those systems loses all its jobs. Fix, either one:
- (a) Use a separate "not read" set (workday, smartrecruiters, keka, darwinbox) for the refusal and the redirect check, keep `name_only_system` for naming. Add a test that a Teamtailor or Workable careers URL is still read.
- (b) The Lead amends ADR-012 point 8 and 12.2 step 0 to say none of the 15 are read.

Non-blocking: **SRC-3-a:** a mutant that changes `needs_browser` to `no_jobs_found` survives, because both are manual-check kinds.

### Docs still to update (Lead or doc owner)

The fix engineers supplied wording, but these are not applied yet: the `level_tokens` bullet (ARCHITECTURE line 709, B4), 12.2 rule 2 and ADR-013 point 2 (B6, with the B6-a caveat), the B5 title-city rule (with B5-a), and 12.2 step 0 or ADR-012 point 8 (N2). Also B8's empty-read case, if the Lead keeps the current code.

### What to fix in round 3

1. B3: guard `jsonld._absolute_url` and Ashby `external_id()`; use `is_http_url` in Lever and Ashby `_http_or_none`.
2. B4: the remaining grade and ladder forms (or the "digit word differs" rule).
3. B5: the dangling separator after a code, and a leading city.
4. B8: count old sources after an empty complete ATS read.
5. B9 and N1: an id that does not depend on other postings, plus the listing-URL aliases.
6. B10: brand-only hosts with a non-empty config list.
7. SRC-3 and N2: the redirect check on job pages, and a not-read set of only the four named systems (or an ADR change).
8. B1-a: the overlap test, so a narrowed lock can be caught.

The round 1 report follows below, unchanged except that its verdict heading now says "round 1".

---

Reviewer: qc-reviewer (independent). Seven area reviews, then three independent skeptics for every blocking finding (one tried to refute it, one reproduced it, one judged the severity). Final gates and this report: 2026-12-19 (Linux device).

Scope: the job finder (Phase 1), which is the uncommitted working tree on top of the Phase 0 commit. Contract: ARCHITECTURE section 12, ADR-012, ADR-013 and the hard rules in CLAUDE.md.

Evidence folder: every scratch script named below is in the session scratch folder, written here as `<scratch>/qc1/...`. All scripts use made-up companies and people (Acme Analytics, Zentrix Labs, Orchid Data, Banyan AI, Umbrella Insights, Kestrel Labs, Asha Mehta and similar). No script used the real network, the `data/` folder, a container or a real job site. No project file was changed except this report.

## Verdict (round 1)

**FAIL for Phase 1.**

All gates are green. Every area was reviewed. But 10 blocking findings were confirmed by the skeptics and re-checked by me. They fall into four groups:

- Hard rule 5 is broken in two ways: the 2-second gap is kept per client, not per domain for the whole app (B1), and robots.txt is checked on a different path than the one sent (B2).
- One bad link makes the Jobs list answer 500 for good (B3).
- Jobs are merged, lost or never closed in five ways (B4 to B9).
- One hard-rule test cannot fail for the rule it names (B10).

Most fixes are small and local. The list of what to fix is under "Blocking issues".

## Gates

All commands from the project root with the required PATH and `PYTHONPATH=backend`, Python through `uv run --no-sync`.

| Gate | Result | Tail |
|---|---|---|
| `ruff check backend` | pass | `All checks passed!` |
| `ruff format --check backend` | pass | `172 files already formatted` |
| `mypy` | pass | `Success: no issues found in 68 source files` |
| `pytest -q -p no:cacheprovider -rs` | pass | `2832 passed, 9 skipped, 2 warnings in 72.32s (0:01:12)` |
| `pytest ... --cov=jobhunter --cov-branch` | pass | `TOTAL 5622 36 1274 27 99%` |
| `npm run typecheck` (frontend) | pass | `tsc --noEmit`, no output |
| `npm run build` (frontend) | pass | `dist/assets/index-Cz5oaxw-.js 227.73 kB │ gzip: 71.17 kB` / `✓ built in 1.22s` |
| `npm test` (frontend) | pass | `Test Files 10 passed (10)` / `Tests 93 passed (93)` |
| `docker --context default compose config -q` | pass | no output, exit 0 |

**Skips.** Exactly the 9 expected ones, and no xfail or xpass:

```
SKIPPED [1] backend/tests/core/test_migration_0003.py:132: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:170: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:175: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:186: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:201: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:212: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/core/test_migration_0003.py:272: JH_TEST_POSTGRES_URL is not set
SKIPPED [1] backend/tests/hard_rules/test_rules_registry.py:118: pending phase 3: rule 2 truth guard with adversarial tests
SKIPPED [1] backend/tests/hard_rules/test_rules_registry.py:118: pending phase 4: rule 7 every outward action needs a click, covered by API tests
```

The 7 PostgreSQL cases were run by the engineer on a real container. QC did not repeat that run.

**Warnings.** Two deprecation warnings: starlette's TestClient on httpx, and `Result.tuples()` in `tests/pipeline/test_run.py:324`. Neither affects behaviour.

**Coverage of the two new packages** (statements, missed, branches, partial, cover):

```
pipeline/companies.py      72   0   20   0  100%
pipeline/config.py        213   0   28   0  100%
pipeline/dedupe.py         91   0   30   0  100%
pipeline/intake.py         32   0   12   0  100%
pipeline/normalise.py     159   0   60   0  100%
pipeline/run.py           437   8  108  11   97%
pipeline/scheduler.py      36   0    6   0  100%
pipeline/store.py         132   0   40   0  100%
sources/ashby.py          142   0   32   1   99%
sources/base.py           126   6   10   2   93%
sources/careers_page.py   181   3   50   2   98%
sources/denylist.py        14   0    4   0  100%
sources/detect.py         118   0   58   0  100%
sources/domains.py         95   0   32   0  100%
sources/greenhouse.py     111   0   24   0  100%
sources/html_text.py       37   0   14   0  100%
sources/http.py           344   0   96   0  100%
sources/jsonld.py         111   0   42   0  100%
sources/lever.py          133   0   28   0  100%
sources/manual.py         102   2   26   0   98%
sources/registry.py        13   0    0   0  100%
sources/robots.py          43   0   12   0  100%
TOTAL                    5622  36 1274  27   99%
```

High coverage does not mean the tests are strong. Mutation runs (below) found several rules that no test protects.

## What was checked

### Hard rules 3 and 5 (denylist, polite client)

The reviewer read denylist.py, domains.py, robots.py, http.py and every place that builds a PoliteClient. 12 attack scripts and a mutation harness ran 34 mutants against the 6 rule test files: 28 were caught. Two of the survivors behave the same as the original code (M28, M30). The other four are real test gaps (HR-6, HR-8 and HR-3 below).

Correct: every built-in domain and its subdomains are refused before DNS and before any request, in every odd spelling tried (case, trailing dots, port, full-width and soft-hyphen, userinfo, backslash-@). Every redirect hop is checked again. SSRF targets (loopback in all its spellings, private ranges, link-local, metadata IP, single-label names, private DNS answers) are refused with zero requests. robots.txt answers follow ADR-012. A 300-scenario fuzz with 12,345 requests on one client found no gap below 2 s. Crawl-delay, User-Agent, no cookies, no auth header, back-off, Retry-After, the login block and the circuit breaker all behave as specified. Only `sources/http.py` imports httpx in sources/ and pipeline/. Config can only add domains, and `min_gap_seconds` below 2 is refused.

Not correct: B1, B2, B10 and the non-blocking items HR-1 to HR-8.

### Request safety, secrets, privacy, logging

Correct: the TrustedHost check, the `X-JobHunter` header rule, the Origin rule and preflight. Docs pages are off in prod. The 422 handler shows field paths and messages only (two small exceptions, SAF-3). Stale-write checks. PDF caps. LLM budget per attempt. API key checks. Log redaction on uvicorn's loggers, and httpx and httpcore kept at WARNING. Hard rule 6 in the new code: logs and run rows hold host names, counts and error codes only. Hard rule 1: the no-send scan covers all new code and config, and finds nothing. No real personal data or key in any new file or fixture. The frontend never uses `dangerouslySetInnerHTML`, and outside links allow http and https only. Each guard except the new stale-write check has a test that fails when the guard is removed.

Not correct: B3 and the non-blocking items SAF-1 to SAF-3.

### Intake, duplicates, closing

Correct: the order of the match rules, best score wins, and different watchlist companies never merge under rules 2 and 3. Level words (Senior, I/II, SDE-2/3), places, closing only after two complete misses, reopening, the careers-page empty-page guard and per-company miss counting are correct. Role family and location intake work. The evaluation set can fail: turning off any single guard makes `test_evaluation_set` fail.

Not correct: B4, B5, B6, B7 and the non-blocking items IN-1 to IN-7.

### Database and migration

Correct: every column, null rule, default, length and index in 12.3. `user_id` on every new table. The partial unique index for one running run per user, in the model, in the migration and on both databases. Portable types only. `UTCDateTime` on every time column. Upgrade, downgrade with 30,000 made-up rows, and upgrade again on a scratch SQLite file, with `compare_metadata` empty each time. The PostgreSQL SQL was rendered offline and read. Index use was checked with EXPLAIN.

Not correct: nothing blocking. Non-blocking DB-1 and DB-2.

### Run, scheduler, API, CLI

The reviewer started uvicorn on 127.0.0.1:8100 four times with scratch data and config only, then stopped it. Correct: response shapes match 12.5 and times are ISO with Z. Two runs at once give 202 and 409. Validation of `only`, 404s, denied links at manual add, the companies API, a run where every company fails, a dry run, abandoning a stale row at startup, startup with broken config files, the scheduler trigger and catch-up, the run time limit and page cap, the worker thread, CLI options and exit codes. Hard rule 7: no LLM call in pipeline/ or sources/, nothing calls out at startup, and manual add and Check now are clicks.

Not correct: B1 (found here too), B8 and the non-blocking items RUN-1 and RUN-2.

### Adapters, careers pages, manual add

Correct: only the documented Greenhouse, Lever and Ashby feeds are requested. The `fetch()` method never raised in more than 60 hostile inputs. Wrong shapes give `schema`. One bad entry is counted and does not lose the others. Lever paging and the page cap work. Descriptions are cut. Script, style and similar tags are dropped from HTML. JSON-LD edge cases are handled. Link limits and the same-site link rule hold. 15 denied-link spellings at manual add give `denied_domain` with zero requests. The placeholder link of pasted text is never fetched or shown. Fixtures are made up.

Not correct: B9 and the non-blocking items SRC-1 to SRC-10.

### Frontend

Correct: `X-JobHunter: 1` on every call, with one fetch helper only. Response types match the backend field by field. `expected_updated_at` is sent and a 409 is handled. Outside links are safe. There is no raw HTML. Loading, empty and error states are present and tested. The layout works at phone width. IST times are shown. Polling on run detail works. Companies and Runs actions are tested through their API calls. tsc, the build and 93 tests pass.

Not correct: nothing blocking. Non-blocking FE-1 to FE-13.

### Test quality and contract cover

Every line of the 12.9 test plan was matched to a real test. 61 mutants ran against the matching test files in a copy: 55 were killed. Correct: the network guard (it fails through `pytest.fail` and is proven in a subprocess). No test calls `get()` on a PoliteClient without a fake resolver. The rule registry's only pending markers are rule 2 (phase 3) and rule 7 (phase 4). The evaluation set has at least 40 cases with at least 15 of each label. The pipeline tests cover the listed behaviours. There is no xfail and no hidden order dependence.

Not correct: B10 and the non-blocking items T-1 to T-6.

### What could not be checked

- `jh.ps1` was not run, because there is no PowerShell on this Linux device. Its text was read.
- The 7 PostgreSQL migration cases were not run by QC (no `JH_TEST_POSTGRES_URL`). The PostgreSQL SQL was rendered offline and read.
- DNS rebinding (HR-4) was judged from the code only. A mock cannot show the second DNS lookup.
- No real job site, feed or DNS was used, as the rules require. Fake transports and fake resolvers only.
- The Docker stack was not started. Only `compose config` was checked.

## Blocking issues

Each item below was confirmed real and blocking by the skeptics. I re-checked each one myself in one short step (`<scratch>/qc1/report/recheck.py` and `recheck2.py`, or by reading the cited lines).

### B1. The 2-second gap per domain is kept per client, not for the whole app (hard rule 5)

Reported twice: HR35-1 (hard-rules review) and QC1-1 (run review). Votes: 6 of 6 real and blocking.

- **Where:** `backend/jobhunter/sources/http.py:124` (`self._last_request` is per instance), `http.py:348-355` (`_wait_turn` reads only that instance's map), `backend/jobhunter/api/jobs.py:82-89` (`get_client_factory` builds a new `PoliteClient` for every manual add), `backend/jobhunter/main.py:63-65` (each run builds its own client).
- **Evidence:** The class docstring says "One client per run and per thread: the state is not locked." Nothing is shared between clients. With fake clocks, MockTransport and fake DNS, using the real `get_client_factory()`:
  - two manual adds in a row on one careers site: `+0.000s /robots.txt`, `+2.001s /jobs/1`, `+2.034s /jobs/2` (gap 0.033 s);
  - three manual adds at once from three threads: gaps of 0.001 s;
  - a run client on `boards-api.greenhouse.io` and a manual-add client on the same registrable domain: gaps `[0.0, 0.0, 2.0, 0.0, 2.0, 2.0]`;
  - real clock and two real threads: smallest gap 0.501 s.
  `add_manual` is a sync route, so it runs in FastAPI's thread pool while a run works in the runner thread. Back-to-back runs also start with an empty gap map. Scripts: `<scratch>/qc1/hardrules/a04_gap_across_clients.py`, `<scratch>/qc1/run/gap_manual.py`, `<scratch>/qc1/verify-run-QC1-1-repro/test_gap_repro.py`, `<scratch>/qc1/verify-hardrules-HR35-1-severity/gap_check.py`.
- **Contract:** CLAUDE.md hard rule 5 ("at most one request every 2 seconds per domain"), ADR-012 point 3 and ARCHITECTURE 12.2 have no "per run" limit on the gap. "Per run" is written only for robots reads, the login block and the circuit breaker.
- **Fix:** Keep the last-request times and crawl delays per registrable domain in one process-wide gate with a `threading.Lock`, shared by every PoliteClient (run, CLI and manual add). Add a hard-rule test with two PoliteClients built through `get_client_factory` and the run factory on one fake clock, and assert every gap is at least 2 s.

### B2. robots.txt is checked on the raw URL, but httpx sends the path with dot segments removed (hard rule 5)

HR35-2. Votes: 3 of 3 real and blocking.

- **Where:** `backend/jobhunter/sources/http.py:210` (`policy.allows(url)` on the raw string) against `http.py:316` (httpx sends the normalised path). Reached from `careers_page.py:217` and `:242`, from redirects at `http.py:182`, and from `manual.py:96`.
- **Evidence:** My re-check, with robots `User-agent: *` / `Disallow: /jobs`:
  ```
  allows https://a.example/jobs/1 False
  allows https://a.example/./jobs/2 True
  allows https://a.example/x/../jobs/3 True
  httpx raw_path of /./jobs/2: b'/jobs/2'
  urljoin keeps: https://a.example/./jobs/1
  ```
  End to end through the real PoliteClient, the fake server received `/jobs/2` and `/jobs/3`. A 302 from an allowed page to `/./jobs/secret` also got through. `urljoin` keeps dot segments in absolute and protocol-relative hrefs, so one ordinary careers-page anchor is enough. Scripts: `<scratch>/qc1/hardrules/a01_parser_diff.py`, `a02_robots_dot_segments.py`, `a03_careers_dot_segment.py`, `<scratch>/qc1/verify-hardrules-HR35-2-severity/v2.py`.
- **Contract:** ARCHITECTURE 12.2: "A disallowed path raises `robots_disallowed` before any request to it." Hard rule 5: "Obey robots.txt".
- **Fix:** Normalise each hop once with the parser that sends it (`httpx.URL(current)`), and use that one value for the robots check, the cache key and the request. Add tests for `/./jobs`, `/x/../jobs` and `/%2e%2e/jobs` in `tests/hard_rules/test_polite_crawling.py`.

### B3. A stored job link that `urlsplit` cannot read makes the Jobs list answer 500 for good

Safety review QC1-S1. Votes: 3 of 3 real and blocking.

- **Where:** `backend/jobhunter/sources/base.py:172` (`_http_url` checks only `^https?://[^\s/]+`), `backend/jobhunter/sources/domains.py:75-79` (`canonical_url` hides the error and returns the text), `backend/jobhunter/api/jobs.py:100` (`shown_url` calls `urlsplit(url).hostname` with no guard).
- **Evidence:** My re-check:
  ```
  RawJob http://[::1 True | urlsplit ValueError: Invalid IPv6 URL
  RawJob https://jobs.example.com]/x True | urlsplit ValueError: Invalid IPv6 URL
  ```
  Through the API: POST `/api/jobs/manual` in text mode with `url: "https://jobs.example.com]/x"` answers 500, but the row is already committed. After that, `GET /api/jobs` answers 500 every time, which hides the good jobs too, and `GET /api/jobs/{bad id}` answers 500. There is no delete route, so the owner cannot fix it from the app. A Greenhouse `absolute_url` or a JSON-LD `url` of that shape is also accepted and not counted in `skipped_invalid`. Scripts: `<scratch>/qc1/safety/test_qc_ipv6b.py`, `<scratch>/qc1/verify-safety-QC1-S1-repro/test_repro_s1.py`, `<scratch>/qc1/verify-safety-QC1-S1-severity/test_v_s1.py`.
- **Contract:** 12.5: `GET /api/jobs` returns a `JobPage`. Manual add answers "422 with a plain message per error kind". 12.2: "A single bad entry is counted in `skipped_invalid`."
- **Fix:** In `RawJob._http_url` (and the apply URL check), run `urlsplit(value)` and read `.hostname` and `.port` inside a try. Raise `ValueError` on failure or an empty host, so manual add gives `bad_url` (422) and feeds count the entry as `skipped_invalid`. Also make `shown_url` catch `ValueError`. Add one API test and one adapter test.

### B4. Level codes such as L4/L5, IC3/IC4, E5/E6 and Grade B/C are not seen as levels, so different levels are merged

IN-1. Votes: 3 of 3 real and blocking.

- **Where:** `backend/jobhunter/pipeline/normalise.py:212-222` (`level_tokens` knows only level words, roman numerals and plain digits), `backend/jobhunter/pipeline/dedupe.py:148` (the level guard).
- **Evidence:** My re-check: `level_tokens("Data Scientist L4")` and `level_tokens("Data Scientist L5")` are both `frozenset()`, while I and II give `{'1'}` and `{'2'}`. The title scores are 94.1 (L4/L5), 96.6 (IC3/IC4), 93.8 (E5/E6) and 95.5 (Grade B/C), all above `title_similarity: 92`. End to end: a Greenhouse "Data Scientist L4" followed by a careers-page or pasted "Data Scientist L5" for the same company gives `similar` and `merged`, and only the L4 job is stored. Scripts: `<scratch>/qc1/intake/attack.py` (P1 to P4), `<scratch>/qc1/intake/manual_city.py`, `<scratch>/qc1/verify-intake-QC1-IN-1-repro/repro.py`.
- **Contract:** ADR-013 point 2 and 12.2: "Never merge different levels." The closed word list in the 12.2 `level_tokens` bullet does not name these codes. Update that bullet together with the fix.
- **Fix:** Treat a letter-plus-digit code (`l\d`, `ic\d`, `e\d`, `p\d`, `m\d`, `sde\d`) and `grade/band/level <x>` as level tokens. Add these pairs to `dedupe_cases.yaml` as `different`, with `b` from another source kind.

### B5. A city written only in the title is removed and never used as a place, so one title in two cities is merged

IN-2. Votes: 3 of 3 real and blocking.

- **Where:** `backend/jobhunter/pipeline/normalise.py:180-189` (`normalise_title` drops a trailing city) and `:343-352` (`normalise_job` reads places only from `location_raw`), `backend/jobhunter/pipeline/dedupe.py:194-199` (`_places_match` returns True when one side has no city).
- **Evidence:** My re-check with the real locations config: `normalise_title("Data Scientist - Bangalore", ...)` gives `data scientist`, and `parse_location("", ...)` gives `cities []`. End to end: a feed "Data Scientist" in Pune, then a pasted "Data Scientist - Bangalore" with the optional location left empty, gives `similar` and `merged`. One job is left, shown in Pune. The reverse order merges silently inside a run. A careers-page link job "Data Analyst (Hyderabad)" (no `location_raw` is ever set, `careers_page.py:258-268`) merges into a Pune job. As a control, filling in "Bangalore" keeps two jobs. Scripts: `<scratch>/qc1/intake/manual_city.py`, `<scratch>/qc1/verify-intake-QC1-IN-2-severity/check.py`.
- **Contract:** ADR-013 point 2 ("places that can match") and "Target: 0 wrong merges". The ADR wins over the 12.2 wording "one of them has no city".
- **Fix:** In `normalise_job`, when `location_raw` gives no city, parse the trailing city that `normalise_title` removed (or the whole title) and add it to the cities. Add the pair as a `different` case.

### B6. A shared link merges a general title with a more specific one, and ignores the city

IN-3. Votes: 2 of 3 real and blocking. One skeptic refuted it: 12.2 rule 2 merges on `canonical_url` with no title or place check, so the code is stricter than the contract text. The other two judged it a wrong merge that also happens in the automated run. I count it as blocking, with that caveat.

- **Where:** `backend/jobhunter/pipeline/dedupe.py:171-188` (`_url_scores` uses `token_set_ratio` and has no place check).
- **Evidence:** `token_set_ratio` is 100 whenever one title's words are all in the other. P31: a stored "Data Engineer" in Pune and a manual "Data Engineer, Streaming Platform" in Bangalore on the same careers link give `same_url`, `merged`, one job shown in Pune. P35, in a run with no manual add: a careers-page "Data Engineer" in Pune on `https://acme.example/careers`, then a Lever "Data Engineer, Streaming Platform" in Hyderabad whose apply URL is that page, give `same_url`, `merged`. On different links, rule 3 keeps them apart. The code's own docstring says "two different postings behind one shared link do not" merge, and `dedupe_cases.yaml` labels this title pair `different`, but only with different URLs. Scripts: `<scratch>/qc1/intake/shared_url.py`, `<scratch>/qc1/verify-intake-QC1-IN-3-repro/repro.py`.
- **Contract:** ADR-013 target of 0 wrong merges, and the module's own promise. Write the chosen rule into 12.2 rule 2.
- **Fix:** For `same_url`, require `token_sort_ratio` at or above the threshold (keep `token_set_ratio` only when the extra words are the company name or page-title boilerplate), and apply `_places_match`. Add P30, P31 and P35 to the evaluation set.

### B7. Rule 1 (same source id) has no company check: two companies on one careers host with the same JSON-LD id become one job

IN-5. Votes: 3 of 3 real and blocking.

- **Where:** `backend/jobhunter/pipeline/dedupe.py:83-92` (`_same_source` matches only on user, kind, source key and external id), `backend/jobhunter/pipeline/store.py:51-53` and `:147-156` (`_source_by_key`, then `_seen_again` overwrites the content), `backend/jobhunter/sources/careers_page.py:103` (source key is the bare host).
- **Evidence:** Through the real `run_pipeline` with a FakeGetter: Orchid Data at `https://jobs.sharedhost.example/orchid` and Banyan AI at `https://jobs.sharedhost.example/banyan`, each with a JobPosting whose identifier is `1`. After run 1 there is one job: `company_id` of Orchid, `company_name 'Banyan AI'`, title 'Data Engineer'. Orchid's Data Scientist is gone, and every run flips the row between the two companies. The unique constraint on `job_sources` means the second posting cannot even get its own row. `count_misses` already handles this shared-host case (`store.py:99`), but matching does not. Scripts: `<scratch>/qc1/verify-intake-QC1-IN-5-refute/test_shared_host.py`, `<scratch>/qc1/verify-intake-QC1-IN-5-repro/repro.py`.
- **Contract:** 12.2 and ADR-013 point 2: "Two different companies are never merged."
- **Fix:** For careers pages, make the source key the host plus the company slug (or the host plus the path prefix). Also refuse, in `_same_source` and `_source_by_key`, a row whose job has a different non-null `company_id`. Add a shared-host pipeline test.

### B8. When a company moves from its careers page to a board feed, the old sources stay open for good, so those jobs never close

RUN review QC1-2. Votes: 3 of 3 real and blocking. IN-7 (a move from Lever to Greenhouse) has the same cause, and one fix should cover both.

- **Where:** `backend/jobhunter/pipeline/companies.py:131-134` (`record_check` saves the found board, so later runs use only the adapter), `backend/jobhunter/pipeline/run.py:443-459` (`_closing_key` counts misses only for the feed just read), `backend/jobhunter/api/companies.py:151-153` (PATCH sets `ats` and `ats_token` with no clean-up).
- **Evidence:** Real `run_pipeline`, FakeGetter, fake clock. Run 1 stores a careers-page JSON-LD job. In run 2 the page embeds the Greenhouse board, the board job merges in, and the company gets `ats=greenhouse`. In runs 3 to 6 the board no longer lists the job. After run 4 the Greenhouse source is closed (`missing_count 2`), but the careers-page source is still open (`missing 0`) and the job is `open`. It is still open after run 6. When the owner sets a token through PATCH, every careers-page job stored before stays open the same way. There is no close action in the app. Scripts: `<scratch>/qc1/run/orphan_source.py`, `<scratch>/qc1/verify-run-QC1-2-repro/repro_qc1_2.py`, `<scratch>/qc1/intake/attack.py` (P25).
- **Contract:** 12.1 ("count misses for open sources of this company that were not seen; close after 2") and ADR-013 point 3.
- **Fix:** After a complete read of a company, also count misses for that company's open non-manual sources whose (kind, key) is no longer the company's current source, or retire them when the board, token or careers URL changes. Add pipeline tests for both paths (board found later, owner sets the token).

### B9. Careers-page postings without a unique id share one id: jobs are dropped silently, and later one job turns into another

Adapters review QC1-S1. Votes: 3 of 3 real and blocking. IN-9 (intake review) is the same issue. The original report gave wrong jsonld.py line numbers. The real lines are below.

- **Where:** `backend/jobhunter/sources/jsonld.py:165` and `:172` (`url = posting url or page_url`, `external_id = identifier or canonical_url(url)`), `backend/jobhunter/sources/careers_page.py:187-192` (`_add_job` drops a later job with the same id and does not count it).
- **Evidence:** Three job pages whose JSON-LD has `"url":"/careers"` and no identifier give `jobs: [('Data Analyst', 'https://www.acme-qc.test/careers')] complete: True invalid: 0`. A listing with three postings and no url or identifier keeps only the first. In run 2, after the first leaves the page, the second takes the same id. `upsert_job` then rewrites the stored Data Analyst row into 'Data Scientist', keeping its old first-seen date. A constant identifier such as `{"value":"Acme"}` does the same. Scripts: `<scratch>/qc1/sources/attack_careers.py` (case 8), `<scratch>/qc1/sources/attack_careers2.py`, `<scratch>/qc1/intake/jsonld_ids.py`, `<scratch>/qc1/verify-sources-QC1-S1-severity/check.py`.
- **Contract:** 12.2 step 3: "each [JobPosting] becomes a RawJob". ADR-013: only the same job is merged.
- **Fix:** Pick the id in this order: an identifier that is unique on the page; a posting url that differs from the page or listing URL; the job-page URL in step 4; otherwise a hash of page URL, normalised title and location. If two different postings still share an id, count both as `skipped_invalid` and mark the read incomplete. Make the eval case use the ids the reader really makes. Add tests for no id, a shared generic url and a constant identifier.

### B10. The hard-rule test "config cannot remove a built-in domain" cannot fail for that rule (hard rule 3)

T-1 (originally QC1-T1). Votes: 3 of 3 real and blocking. The production code is correct today. The test is not.

- **Where:** `backend/tests/hard_rules/test_no_scraping.py:166-174`, and its twin `backend/tests/sources/test_denylist.py:100-104`.
- **Evidence:** The test only tries `extra = [], ['acme-analytics.example'], ['linkedin.com'], ['linkedin.com','naukri.com']`. linkedin and naukri are also in `DENIED_BRANDS` (my re-check lists the brands), so they stay denied even when the domain list loses them. In a copy, `denylist.py:103` changed from `DENIED_DOMAINS | {...}` to `DENIED_DOMAINS ^ {...}` (config now removes a domain) still gives `159 passed` on the two files. Domains that only the domain list protects (angel.co, lnkd.in, apna.co, shine.com, monster.com, naukrigulf.com and others) are never tried. A test that tries them passes on the real code and fails 5 of 5 on the mutant: `<scratch>/qc1/tests/missing/test_missing_rule_tests.py::test_config_cannot_remove_a_non_brand_domain`, `<scratch>/qc1/verify-tests-QC1-T1-repro/kill/test_kill.py`.
- **Contract:** ARCHITECTURE 12.9 (line 848) names this test as the proof that "config can add domains but not remove them". ADR-012 point 6.
- **Fix:** Parametrise both tests over domains that no brand covers. Also assert `is_denied(d, extra=[d])` is True for every entry of `DENIED_DOMAINS`.

## Non-blocking issues

Suggested phase: "1-fix" means fix it in the same round as the blocking items, because it is small or touches the same code. A later number means it can wait for that phase.

| Id | Issue | Where | Suggested phase |
|---|---|---|---|
| HR-1 (HR35-3) | `test_environment_credentials_are_not_used` passes with `trust_env=True`, because every test passes an explicit transport and httpx then never mounts environment proxies. In production (no transport), `trust_env=True` would route through `HTTPS_PROXY`. Code is correct today. | `backend/tests/sources/test_http.py:87-95`, `sources/http.py:121` | 1-fix |
| HR-2 (HR35-4) | Monster country domains (monster.de, .fr, .com.au, .ie, .nl, .se, .at) are not denied. A redirect to monster.de was fetched. ADR-012 point 6 names Monster. licdn.com is not denied either. | `sources/denylist.py:50-53, 75-92` | 1-fix |
| HR-3 (HR35-5) | A robots group written as `User-agent: JobHunterBot/0.1` (our exact UA prefix) is ignored, so its `Disallow: /` is not obeyed. | `sources/robots.py:51` | 1-fix |
| HR-4 (HR35-7) | SSRF: the DNS check and the connect resolve separately (DNS rebinding). NAT64 `64:ff9b::/96` counts as public. From reading the code. Impact limited to a single-owner local app. | `sources/domains.py:149, 174`, `sources/http.py:117-123, 193` | 2 |
| HR-5 (HR35-6) | The "one network door" scanner misses `import urllib` + `urllib.request.urlopen`, `asyncio.open_connection`, and `importlib.import_module(NAME)` with a variable (mutants M33, M34 survive). | `tests/hard_rules/test_no_scraping.py:202-247` | 1-fix |
| HR-6 (HR35-8) | No test pins that the crawl delay per domain keeps the largest value (mutant M12 survives). | `tests/hard_rules/test_polite_crawling.py:146` | 1-fix |
| HR-7 (HR35-9) | Timeout and network-error retries wait the back-off and then the full gap again. More polite than needed, but not what ADR-012 point 5 describes. | `sources/http.py:291-302` | 2 |
| HR-8 (QC1-T2) | No test checks the 2 s gap after a timeout or network error. The code is correct (the `finally` at `http.py:301`), but a mutant that drops it survives 911 tests. | `sources/http.py:301`, `tests/hard_rules/test_polite_crawling.py:125` | 1-fix |
| SAF-1 (QC1-S2 safety) | No test fails when the new `expected_updated_at` check is removed. The existing 409 tests hit the older compare-and-set instead. | `resume/service.py:311-318`, `tests/api/test_resume_consistency.py:113-165` | 1-fix |
| SAF-2 (QC1-S3 safety) | The CLI never calls `setup_logging`. `run-pipeline` warnings go out without redaction or JSON, and the per-company INFO lines are lost. No real leak found today. | `cli.py:191` | 1-fix |
| SAF-3 (QC1-S4 safety) | Two 422 answers repeat input: an unknown body key appears in `loc`, and an unknown slug in POST `/api/runs` is echoed. Low risk. | `api/runs.py:112`, `main.py:159` | 2 |
| IN-1 (QC1-IN-4) | Two pasted jobs with the same link: the second overwrites the first. This follows the contract (the link is the identity), but a generic careers link loses the first paste. Needs an owner or architect decision. | `sources/manual.py:172-173`, `pipeline/store.py:51-53` | 2 |
| IN-2 (QC1-IN-6) | A job added through a Greenhouse, Lever or Ashby link is stored as a feed source with no company, and a run of that board can close it. The owner cannot see it was added by hand. | `sources/manual.py:83-92`, `pipeline/store.py:99-100` | 1-fix |
| IN-3 (QC1-IN-7) | After a company moves to another board, the old board's sources stay open. Same cause as B8, and the B8 fix should cover it. | `pipeline/store.py:66-113`, `pipeline/run.py:501-506` | 1-fix (with B8) |
| IN-4 (QC1-IN-8) | A year in brackets ("Intern (2026)") is removed as a requisition code, so intern batches of different years merge. | `pipeline/normalise.py:28` | 1-fix |
| IN-5 (QC1-IN-9) | JSON-LD postings with no identifier and no url all get the page URL as id. Same issue as B9. | `sources/jsonld.py:165-172`, `sources/careers_page.py:188-191` | 1-fix (with B9) |
| IN-6 (QC1-IN-10) | Most `different` level and place cases in the evaluation use one feed, so the feed-conflict guard stops them and the level and place rules are not really tested. | `tests/pipeline/dedupe_cases.yaml:157-215` | 1-fix |
| IN-7 (QC1-IN-11) | Role filter: the word "sales" drops data roles ("Sales Data Analyst"). "Head - Data Science" is kept. Common ML titles ("Software Engineer - ML", "Research Scientist") are skipped. 14 of 50 made-up titles were not as expected. | `config/roles.yaml:142-169` | 2 |
| IN-8 (QC1-IN-12) | Locations: US places with a state code ("Bellevue, WA") count as unknown and are kept. "Lahore, Punjab, Pakistan", "Hyderabad, Sindh, Pakistan" and "Kochi, Japan" count as India. | `config/locations.yaml:113-245` | 2 |
| DB-1 | Normalised values can be longer than their columns (`norm_title` up to 699 for a 300-character title, `canonical_url` up to 8674). SQLite ignores this. PostgreSQL (Docker) would fail the whole company on every run. | `pipeline/normalise.py:346-350` against `db/models/job.py:91-92, 101, 127` | 1-fix |
| DB-2 | `jobs.company_id` has no index. The dedupe candidate query scans the table: 6 ms against 1.2 ms per query at 30,000 jobs. 0003 is not committed yet, so it can still be changed. | `db/models/job.py:86-88`, `alembic/versions/0003_job_finder.py:104-105` | 1-fix |
| RUN-1 (QC1-3) | The heartbeat is written only between companies. One slow company lets a second run abandon a live run and start in parallel. The first run then overwrites "abandoned". | `pipeline/run.py:227, 566, 591` | 2 |
| RUN-2 (QC1-4) | `make run-pipeline` turns every CLI failure into exit code 2, so "failed" (1) cannot be told from "run in progress" (2). | `Makefile:67` | 2 |
| SRC-1 (QC1-S2 sources) | Deeply nested JSON-LD raises `RecursionError`: the whole careers page becomes `internal`, and manual add answers 500. | `sources/jsonld.py:220-223`, `careers_page.py:90-92`, `manual.py:70-79` | 1-fix |
| SRC-2 (QC1-S3 sources) | `html_to_text` takes quadratic time on deeply nested HTML: 100,000 nested divs (1.1 MB) take 181 s, and the run time limit is checked only between companies. | `sources/html_text.py:325-329` | 1-fix |
| SRC-3 (QC1-S4 sources) | Workday and SmartRecruiters hosts are fetched, and their links followed, when the careers link is on them. ADR-012 point 8 says they get "needs manual check". | `sources/careers_page.py:99-116, 207-236` | 1-fix |
| SRC-4 (QC1-S5 sources) | Adapters drop real jobs whose title is over 300 characters or whose joined locations are over 500 (about 20 Indian cities), instead of cutting them. | `sources/greenhouse.py:165-176`, `lever.py:270-273, 391-405`, `ashby.py:91-94, 221-237`, `base.py:184-201` | 1-fix |
| SRC-5 (QC1-S6 sources) | One JSON-LD posting on a careers page stops the link reader and marks the read complete, so jobs found as links before are closed after two runs. | `sources/careers_page.py:112-115` | 1-fix |
| SRC-6 (QC1-S7 sources) | Any Greenhouse, Lever or Ashby link on a careers page is taken as the company's own board, and `record_check` saves it. A partner's board link would import another company's jobs. | `sources/careers_page.py:106-109`, `detect.py:135-150` | 1-fix |
| SRC-7 (QC1-S8 sources) | HTML that arrives entity-escaped stays as literal tags in descriptions. It is shown as text, so there is no XSS. | `sources/jsonld.py:354-355`, `greenhouse.py:70` | 2 |
| SRC-8 (QC1-S9 sources) | Manual add passes the placeholder link `https://jobhunter.invalid/...` to the HTTP client (a DNS lookup) instead of refusing it. | `sources/manual.py:48-58, 68-77` | 2 |
| SRC-9 (QC1-S10 sources) | Wrong-typed fields slip through: Ashby `isListed: "false"` is kept as listed, and a Greenhouse id of `true` becomes "1" and overwrites job 1. | `sources/ashby.py:60, 196`, `greenhouse.py:45` | 2 |
| SRC-10 (QC1-S11 sources) | The same-site link rule follows other tenants on shared hosting (`*.github.io`, `*.myworkdayjobs.com`, `vercel.app`). robots.txt is still obeyed. | `sources/careers_page.py:209, 234` | 2 |
| FE-1 | The README tells Linux users to run `make run-pipeline --dry-run`. make takes that as its own `-n`, prints the command, runs nothing and exits 0. `--only` gives a make error. | `README.md:69` | 1-fix |
| FE-2 | The README still says Phase 1 is not built. | `README.md:11, 49, 79` | 1-fix |
| FE-3 | The IST time tests cannot fail on this machine, because the system time zone is IST and the tests do not pin `TZ`. | `RunsPage.test.tsx:194`, `RunDetailPage.test.tsx:120`, `CompaniesPage.test.tsx:196` | 1-fix |
| FE-4 | The edit form shows "None" as the hiring system for workday, oracle or unknown, and still sends that value back. | `CompaniesPage.tsx:40-45` | 2 |
| FE-5 | A failed company edit closes the form, loses the typed values and shows the error at the top of the page. | `CompaniesPage.tsx:152-155` | 2 |
| FE-6 | Run detail keeps showing a poll error after polling recovers. | `RunDetailPage.tsx:136-139` | 2 |
| FE-7 | The Runs list does not refresh while a run is running. 12.7 asks for a refresh every 3 s on `/runs`. | `RunsPage.tsx:24-33` | 1-fix |
| FE-8 | Duplicate React keys when a job has two sources with the same kind and key (for example two manual sources). | `JobDetailPage.tsx:78` | 2 |
| FE-9 | A non-http `apply_url` hides a valid posting url from the Apply row. | `JobDetailPage.tsx:65-66` | 2 |
| FE-10 | On wide screens the Jobs list is a grid of cards with no column headers. 12.7 asks for a table. | `JobsPage.tsx:13, 229-233` | 2 |
| FE-11 | A failed `/api/meta` load is silent: the filters offer only "Any" and show no message. | `JobsPage.tsx:149-151` | 2 |
| FE-12 | No test covers the empty url of pasted-text jobs (correct today). | `JobDetailPage.test.tsx:50-66` | 2 |
| FE-13 | "Backend not reachable" gives only Windows commands (`./jh.ps1`). The Linux owner uses make. | `api/client.ts:69` | 2 |
| T-2 (QC1-T3) | No pipeline test checks that ids of invalid feed entries count as seen. A regression would wrongly close jobs (mutant survives). | `pipeline/run.py:502` | 1-fix |
| T-3 (QC1-T4) | The "logs never hold page text" test does not cover the exception path of a company. | `pipeline/run.py:544`, `tests/pipeline/test_run.py:770` | 1-fix |
| T-4 (QC1-T5) | The network guard misses DNS, UDP, C-level sockets, subprocesses and session fixtures. No current test uses these paths. | `tests/conftest.py:142-143` | 2 |
| T-5 (QC1-T6) | No test checks the company check status when a source raises. | `pipeline/run.py:427` | 1-fix |
| T-6 (QC1-T7) | The hard-rule-3 manual-add test uses `importorskip`, so a broken import would show as a skip, not a failure. | `tests/hard_rules/test_no_scraping.py:186` | 1-fix |
| G-1 | Two deprecation warnings in the test run (starlette TestClient on httpx, `Result.tuples()`). | `tests/pipeline/test_run.py:324` | 2 |

## Reported and refuted

- **HR35-3 as blocking** (trust_env test): refuted as blocking, 2 of 3. The test does fail when `.netrc` credentials are sent as an auth header. Environment proxies are not named in ADR-012 or 12.2. Kept as non-blocking HR-1.
- **QC1-IN-4 as a defect** (two pastes with one link): refuted as blocking, 3 of 3. One skeptic refuted it as a defect, because ARCHITECTURE 12 line 705 and ADR-013 rule 2 make the link the job's identity. Kept as non-blocking design note IN-1.
- **QC1-T2 as blocking** (gap after a network error): refuted as blocking, 3 of 3. The code keeps the gap today, and the retry test can fail on the 5xx path. Kept as non-blocking HR-8. The cited line 408 does not exist; the test is at line 125.
- **QC1-IN-3** (shared link): one of three skeptics refuted it, saying the contract allows it. The other two confirmed it, so it stays blocking as B6, with that caveat.
- **HR35-2, `%2e%2e` variant**: weaker than reported. httpx sends it as-is, so robots and the server see the same bytes. The literal dot-segment cases are enough for B2.
- **Mutants M28 and M30** (IPv4-mapped unwrap, robots-cache origin check): they behave the same as the original code. Not findings.
- **Adapters QC1-S1 line numbers**: jsonld.py has 183 lines. The real lines are 165 and 172 (used in B9).

## Lead sign-off

- [x] Read by the Lead. Decision: **PASS for Phase 1 (2026-12-22)**, after the owner-approved short fix pass and the job-word removal.

### Short fix pass after round 4 (2026-12-22, build-verify runs in `.claude/runs/`)

- **N7 closed.** The round 4 generic-link code is removed: "Learn more", "Apply" and similar links are never opened or counted. A page with only such links keeps `no_jobs_found` or `needs_browser` and closes nothing. N6 is kept.
- **Job-word rule removed** (owner choice, 2026-12-22). A link naming a job outside the owner's roles no longer makes a read complete. The fix-pass verifier had shown it closing 2 live jobs after a JS-shell redesign. Trade-off: a page listing only other roles now needs a manual check.
- **B8-g closed.** A paste drops `read_for`, so a re-pasted live job of an old board stays open; a pasted hiring-system link always reopens its job.
- **HOP-T and B10 step 3 closed.** New hard-rule tests kill mutants M1, M2, H9 and the robots and extra-denied variants.
- Checks (Lead re-run): ruff and format clean, mypy clean (68 files), pytest 4950 passed and 9 expected skips, sources/ and pipeline/ at 100% line and branch coverage, frontend typecheck, 115 vitest tests and build pass. Fresh verifier and judge passed both runs with 0 fix loops.
- Known limits carried into Phase 2: B4-c ("Grade B+" vs "Grade B", accepted); a non-job link whose text contains a role phrase (for example "Data Science at Zenith" to a team page) is opened and stored as a job, and can make a read complete (behaviour since round 1, test in `scratchpad/jobword/verify1`); `merged=false` can be shown on a re-paste that reopened a job; some extra redirect mutants survive the tests although the code refuses them.
