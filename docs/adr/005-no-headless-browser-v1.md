# ADR-005: No headless browser in version 1

Date: 2026-12-13
Status: Accepted

## Context

Some career pages need JavaScript. A headless browser is a large dependency, is slow, and makes it easier to break hard rules 3 and 4 by accident.

## Decision

Version 1 reads career pages in this order: detect a known hiring system and use its public feed; else read JobPosting structured data (JSON-LD); else collect job links from static HTML. A page that cannot be read is marked `needs_manual_check`. No Playwright, Selenium or Puppeteer dependency. A test fails if one is added.

## Consequences

Some companies will not be covered automatically. The owner can add their jobs by hand (source E). We can revisit after Phase 5.
