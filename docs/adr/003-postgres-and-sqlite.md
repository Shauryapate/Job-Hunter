# ADR-003: PostgreSQL in Docker, SQLite outside Docker and in tests

Date: 2026-12-13
Status: Accepted

## Context

The prompt suggests PostgreSQL. The owner is a student on a laptop, and Docker Desktop is heavy. Tests must be fast and need no services.

## Decision

The app reads `JH_DATABASE_URL`. Docker Compose sets it to the PostgreSQL container. Without Docker it defaults to a SQLite file in `data/`. Tests use in-memory SQLite. We only use column types both databases support (JSON, not JSONB; no arrays). Migrations run in batch mode so they work on both.

## Consequences

Two ways to run with one codebase. We give up PostgreSQL-only features, which this app does not need. The QC gate runs migrations on both databases.
