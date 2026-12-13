# ADR-006: Gmail scopes and how no-send is enforced

Date: 2026-12-13
Status: Accepted

## Context

Research (`docs/research/gmail-scopes.md`) shows no Gmail permission allows creating drafts without also allowing send. `gmail.compose` is the narrowest scope for drafts and it also permits send. `gmail.readonly` is needed to read alerts and threads.

## Decision

Request exactly `gmail.readonly` and `gmail.compose`. Never request `gmail.send`, `gmail.modify` or full mail access. All Gmail access goes through one wrapper class that exposes only: list messages, get message, get thread, list drafts, get draft, create draft, update draft, delete draft. The wrapper has no send method and does not expose the raw Google client. A hard-rule test scans the whole codebase for send calls and SMTP use and fails the build if any appear. The Google project stays in Testing mode with the owner as the only test user.

## Consequences

Google cannot enforce draft-only for us, so our code and tests do. In Testing mode the owner must sign in again every 7 days. This is acceptable for one user and is explained in the README.
