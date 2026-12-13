# ADR-009: Source D: job search APIs (decision deferred to Phase 1)

Date: 2026-12-13
Status: Accepted

## Context

Research (`docs/research/job-search-apis.md`): the Adzuna terms explicitly allow personal job search and the key is free, but India support (`/jobs/in/`) could not be confirmed without a key. Jooble likely covers India but has no clear API storage terms. Remotive, RemoteOK and Himalayas allow personal display with a link back but have little India value. JSearch re-serves data from LinkedIn and Indeed, which conflicts with the spirit of hard rule 3.

## Decision

Provisional: add Adzuna only, in Phase 1, behind the same source interface, switched off until the owner adds a key and a live call confirms India coverage. Show the Adzuna credit where its jobs appear. Reject JSearch. Do not add Jooble unless its terms are confirmed in writing. Final decision is recorded here at the end of Phase 1.

## Consequences

Source D is optional. The app does not depend on it.
