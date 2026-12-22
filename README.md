# JobHunter

A private app that runs on your own computer and helps you find and apply for data and AI jobs.

- It finds new jobs from company career pages every day.
- It scores each job against your resume.
- It rewrites your resume for each job, using only facts that are already in your resume.
- It writes the application email as a Gmail draft. You click send yourself.
- It keeps track of every application.

Right now (Phase 0) only the base is built: the app starts, and you can load, check and confirm your resume.

## What you need

Pick one way:

1. **Docker Desktop** (easiest). Nothing else to install.
2. **Without Docker:** Python 3.12, [uv](https://docs.astral.sh/uv/) (a Python tool that sets up the packages), and Node.js 22.

## First-time setup

1. Install uv once (Windows, in PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`. Skip this if you use Docker only.
2. If Windows says "running scripts is disabled", run this once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
3. Copy the settings file: `Copy-Item .env.example .env`. It is optional: the app starts without it.
4. Make the resume folder: `New-Item -ItemType Directory -Force data/resume`. Then put your resume PDF at `data/resume/master_resume.pdf`. You can also upload it in the app. The `data` folder stays on your computer only.
5. Add the free API keys (see below) if you want the AI features.

The database password in `.env` (`POSTGRES_PASSWORD`) must be set before the first Docker start. Changing it later locks the app out of its database.

## Start the app

**With Docker (one command):**

```
docker compose up --build -d
```

Then open <http://localhost:8180>. The API health page is <http://localhost:8100/api/health>. To stop it: `docker compose down`.

**Without Docker (Windows):**

```
./jh.ps1 dev
```

Then open <http://localhost:5173>. Press Ctrl+C to stop.
The first run needs the packages installed once (`uv sync` and, inside `frontend`, `npm install`).

Other shortcuts: `./jh.ps1 help` lists them all (`up`, `down`, `dev`, `test`, `lint`, `typecheck`, `migrate`, `run-pipeline` (Phase 1, coming next), `backup` (Phase 5)). On Linux or macOS use `make <task>` instead.

**If a port is already in use:** other programs may use the same port. Set `JH_BACKEND_PORT` (API, default 8100) and `JH_FRONTEND_PORT` (web app in Docker, default 8180) in `.env` to free ports, then start again. Without Docker the web app uses port 5173.

## Add the free API keys

The AI features use two free services. Both are optional.

1. **Groq:** make a key at <https://console.groq.com> and put it in `.env` as `GROQ_API_KEY=...`.
2. **Gemini:** make a key at <https://aistudio.google.com> and put it in `.env` as `GEMINI_API_KEY=...`.

Never share `.env`. It is ignored by git on purpose. If you use Docker, restart after changing it: `docker compose up -d`.

## Finding jobs (Phase 1)

The app looks for jobs at the companies on your watchlist. It reads their public job boards and career pages, and it waits between requests.

Start a run in one of two ways:

- Open the Runs page and press "Run now". Tick "Dry run" to look without saving anything. The run page updates by itself until the run is done.
- In a terminal, run `./jh.ps1 run-pipeline` (or `make run-pipeline` on Linux). Add `--dry-run` to save nothing. Add `--only slug1,slug2` to check only some companies.

The Companies page shows the watchlist. You can pause, resume, remove and restore a company, fix its careers link or hiring system, add a new company, and press "Check now" to read one company at once.

"Needs manual check" means the app could not read that company's jobs by itself, for example because the page needs JavaScript. Open the careers page yourself. You can paste a job you like with "Add a job" on the Jobs page, as a link or as pasted text.

Jobs from LinkedIn, Naukri and Indeed come later, from the alert emails you get from those sites. The app never reads those sites directly.

## Daily use

Coming in Phase 1 (finding jobs) and Phase 2 (scoring). This section will explain the daily routine then.

## Gmail and job alerts

Coming in Phase 4.

## The hard rules

1. The app never sends email. It only makes drafts.
2. It never invents anything in your resume.
3. It never scrapes sites that need a login or forbid robots.
4. It never fills in or submits forms on job sites.
5. It crawls politely: obeys robots.txt and waits between requests.
6. Your personal data stays in `data/` and `.env`. Both are git-ignored.
7. Nothing leaves your computer without your click.

## Slow downloads

Docker downloads Python packages from pypi.org when it builds. If that is very slow where you live, set a nearer mirror in `.env` before building:

```
PYPI_INDEX=https://your-mirror.example/simple
```

Then run `docker compose up --build -d` again. The same setting is a build option: `docker compose build --build-arg PYPI_INDEX=...`.
