# JobHunter frontend

1. Install once: `npm install` (inside `frontend/`).
2. Start the UI: `npm run dev`, then open http://localhost:5173 (it proxies `/api` to http://localhost:8100; set `VITE_API_TARGET` to change that).
3. Checks: `npm run typecheck` and `npm test`.
4. Production build: `npm run build` (output in `dist/`, serve it from nginx at `/` and proxy `/api` to the backend).
5. Only `src/api/client.ts` calls the network, and only the local `/api`; there are no CDNs, fonts or analytics.
