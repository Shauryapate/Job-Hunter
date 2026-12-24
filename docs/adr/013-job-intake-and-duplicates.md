# ADR-013: Which openings we store, and when two openings are the same job

Date: 2026-12-13. Status: accepted.

## Problem

A large company board can list hundreds of openings: sales, finance, senior engineering, offices abroad. The master prompt puts the strict filters (experience, freshness, scoring) in Phase 2. But storing every opening of 150 companies would fill the database with jobs the owner can never use, and would make duplicates harder to see. The same job can also arrive from two places (a hiring-system feed and a career page), or be posted twice.

## Decision

1. **Intake filter (Phase 1).** An opening is stored only when:
   - its title belongs to one of the owner's role families in `config/roles.yaml` (Data Scientist, AI/ML Engineer, GenAI/LLM Engineer, Data Analyst, Data Engineer and related titles), and no excluded word is in it (for example director, vice president, head of, principal, sales);
   - and its location is not clearly outside India. India, remote within India, and unknown locations are kept. Phase 2 decides the rest.
   Skipped openings are counted in the run log, not stored. Jobs the owner adds by hand skip this filter.
2. **Same job.** In this order: the same id in the same source (and the same company); the same posting or apply link (after removing tracking parts), with the same title words and places that can match; or the same company, almost the same title (similarity 92 of 100 or more), the same level marks, and places that can match. Two different companies are never merged. A merged job keeps the list of all its sources.
   - **Level marks (changed 2026-12-20, after QC round 2).** The level marks of a title are: the seniority words (intern, trainee, junior, jr, associate, senior, sr, lead, staff, principal, manager, director, head); every word that contains a digit (`2`, `l4`, `ic3`, `swe2`, `10a`, `t5`); every roman numeral from i to x that stands as its own word; and the value written next to "grade", "band" or "level", before or after it ("grade b", "b grade", "band 3"). A requisition code that title normalising removes is not a level mark. Two titles are merged only when their sets of level marks are equal. This is a general rule, not a list of known ladders: when unsure, the jobs stay apart. "Data Scientist I" and "Data Scientist II" stay two jobs.
   - **Places (changed 2026-12-20).** The places of a job are the cities found in its location text plus every known city named anywhere in its title (start, end, after "@", before a requisition code). Two jobs can match only when their city sets overlap or one of them has no city at all. A title city never changes the country decided from the location text.
   - **Places stay current (added 2026-12-21, after QC round 3).** A job's cities, country and tier are always the union over its OPEN sources, recomputed by one function after every change to its sources: a source added, merged, closed, reopened or re-read. No other code writes those fields. A job with no open source keeps the places it had when its last source closed.
   - **Level marks inside codes (added 2026-12-21).** A bracketed or trailing code is removed only when it is purely an id: a marker (#, JR, REQ, R-, Req ID) followed by digits and hyphens, or digits only with 5 or more digits. Anything else in brackets stays in the title, so its level marks count. A word with a digit is one whole mark (`l4ab` and `l4ac` are different marks).
   - **Cost of both rules:** a few true duplicates stay as two rows. That is accepted: a wrong merge hides a job from the owner, an extra row does not.
3. **Closed jobs.** A job is closed only after two complete reads in a row of its source without it. A failed or partial read never closes anything. A job that comes back is opened again. Jobs added by hand are never closed by a run.
   - **After a source switch (added 2026-12-20).** When a company's current source changes (a board found on its careers page, or the owner edits it), the open sources of that company under any older key count a miss after each complete read of the current source. For a hiring-system feed whose rules say an empty answer is proof (Greenhouse, Lever and Ashby, where a wrong token gives "board not found"), an empty complete read counts too; for any other feed, and for a careers page, an empty read never counts. A feed whose rules say its reads may not close (Pinpoint, Teamtailor and Workable today) closes nothing, neither its own jobs nor old sources. Only jobs that belong to this company are counted.
   - **Pasted jobs after a source switch (added 2026-12-22).** Only a run read marks a source as read for a company. A paste never sets that mark and removes it from the source it touches, so a job the owner pasted is never closed as an old source. The next run read of that source sets the mark again. A pasted hiring-system link always reopens its job.
   - **Careers-page ids (added 2026-12-20).** The id of a posting read from a careers page is made from that posting alone: its identifier or own link (if any), its normalised title and its normalised location. It never depends on the other postings on the page. Two postings with the same id are the same posting; the extra one is counted, not stored.
4. **Measured, not guessed.** The duplicate rules are tested on at least 40 labelled pairs. The target is 0 wrong merges and at least 90 percent of true duplicates found.

## Rejected

- **Store everything, filter in Phase 2.** Too much data, slower screens, and duplicates hidden among hundreds of unrelated jobs.
- **Use an LLM to decide duplicates.** Plain rules are cheaper, faster, and can be tested exactly.
- **Close a job the first time it is missing.** One bad read would close good jobs.

## Cost

A title that does not use a known phrase is missed. The role list lives in config, so the owner can add phrases, and the run log shows how many openings were skipped.
