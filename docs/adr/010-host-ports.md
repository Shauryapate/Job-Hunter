# ADR-010: Host ports 8100 and 8180

Date: 2026-12-13. Status: accepted.

## Problem

The first plan used port 8000 for the API and 8080 for the web app.
On the laptop of the owner both numbers are already taken by containers of other projects.
`docker compose up` failed with "port is already allocated".
In dev mode the web app could even talk to the API of a different project by mistake.

## Decision

- API on the host: **8100** (variable `JH_BACKEND_PORT`).
- Web app in Docker on the host: **8180** (variable `JH_FRONTEND_PORT`).
- Vite dev server: 5173, as before.
- Inside the containers nothing changes: the API listens on 8000 and nginx on 80.
- Every published port binds to `127.0.0.1` only, so nothing is open to the network.
- We never stop or change containers of other projects.

## Why

Uncommon numbers make a clash unlikely. One variable per port lets the owner change it in `.env`.
Dev mode and Docker use the same API port, so the docs stay simple.
Running both at the same time is not supported, and not needed.

## Cost

Docs and scripts must say 8100 and 8180 everywhere. A test checks that 8000 and 8080 are not
published on the host by the compose file.
