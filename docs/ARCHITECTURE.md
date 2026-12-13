# Architecture

The Lead owns this file. Builders follow it exactly. If something here is wrong or missing, stop and tell the Lead.

## 1. Big picture

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 (sync sessions), Alembic, Pydantic v2, httpx, APScheduler.
- **Database:** PostgreSQL 16 in Docker Compose. SQLite file (`data/jobhunter.db`) when run from the venv without Docker, and in-memory SQLite in tests. Only portable column types (see section 4).
- **Frontend:** React 18, TypeScript, Vite, Tailwind. Talks to the backend only through `/api/*`.
- **Run-time AI:** Groq first, Gemini second, behind one interface. Local sentence-transformer embeddings on CPU.
- **Everything personal lives in `data/`** (git-ignored): resume, database file, generated PDFs, caches, Gmail token.

## 2. Folder layout

```
.
├── backend/
│   ├── jobhunter/
│   │   ├── __init__.py
│   │   ├── config.py          # Settings (.env) + YAML config loaders
│   │   ├── logging_setup.py   # JSON logs + PII redaction filter
│   │   ├── main.py            # FastAPI app factory: create_app()
│   │   ├── cli.py             # python -m jobhunter.cli <command>
│   │   ├── db/
│   │   │   ├── base.py        # Base, UserOwnedMixin, TimestampMixin
│   │   │   ├── session.py     # engine, SessionLocal, get_db()
│   │   │   └── models/        # one file per table group
│   │   ├── api/               # FastAPI routers, one file per screen/resource
│   │   ├── llm/               # provider interface, groq, gemini, router, cache, json tools
│   │   ├── embeddings/        # Embedder protocol, sentence-transformer impl, fake impl
│   │   ├── resume/            # pdf text, facts bank schema, parser
│   │   ├── sources/           # Phase 1: greenhouse, lever, ashby, careers_page, manual
│   │   ├── pipeline/          # Phase 1-2: normalise, dedupe, extract, flags, filters, scoring, run
│   │   ├── tailor/            # Phase 3: engine, truth_guard, keywords, render_pdf, render_docx, ats_check
│   │   ├── mail/              # Phase 4: gmail_client (NO SEND), alert parsers, drafts, templates
│   │   ├── tracker/           # Phase 4
│   │   ├── insights/          # Phase 5
│   │   └── coach/             # Phase 6
│   ├── alembic/               # migrations
│   ├── alembic.ini
│   └── tests/                 # mirrors the package; fixtures in tests/fixtures/
├── frontend/                  # Vite app
├── config/                    # companies.yaml, scoring.yaml, roles.yaml, locations.yaml, llm.yaml
├── data/                      # git-ignored. Personal data only.
├── docs/
├── docker-compose.yml
├── Dockerfile.backend
├── Dockerfile.frontend
├── Makefile                   # Linux / Docker
├── jh.ps1                     # same commands on Windows
├── pyproject.toml / uv.lock   # the Lead owns these
└── .env.example
```

## 3. Configuration

### 3.1 `jobhunter/config.py`

```python
class Settings(BaseSettings):            # reads .env, prefix JH_
    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///data/jobhunter.db"
    data_dir: Path = Path("data")
    config_dir: Path = Path("config")
    groq_api_key: SecretStr | None = None       # env: GROQ_API_KEY (no prefix)
    gemini_api_key: SecretStr | None = None     # env: GEMINI_API_KEY (no prefix)
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]
    default_user_id: int = 1

def get_settings() -> Settings: ...      # lru_cached; tests override via dependency or env
def load_yaml_config(name: str) -> dict[str, Any]: ...   # reads config/<name>.yaml
```

- Secrets are `SecretStr`. Never print them. Never put them in logs or error messages.
- Model names, weights, limits and schedules live in `config/*.yaml`, never in code.

### 3.2 `config/llm.yaml`

The real file is in `config/llm.yaml` (the Lead owns it). Shape:

```yaml
providers:
  groq:   { base_url, models: {extract, write}, allow_personal: true,  daily_call_limit, timeout_seconds }
  gemini: { base_url, models: {extract, write}, allow_personal: false, daily_call_limit, timeout_seconds }
order: [groq, gemini]
retries: 2
backoff_seconds: 2
cache: { enabled: true }
```

`extract` and `write` are **task names**. Code asks for a task, config maps it to a model.
`allow_personal` says whether a provider may receive resume content (ADR-007).

## 4. Database rules

- Every table has `id` (integer primary key), `user_id` (integer, indexed, not null, foreign key to `users.id`), `created_at`, `updated_at`. Use `UserOwnedMixin` and `TimestampMixin`. The only table without `user_id` is `users` itself and `llm_cache` (content-addressed, no personal ownership).
- Portable types only: `Integer`, `String`, `Text`, `Boolean`, `DateTime(timezone=True)`, `Float`, `JSON`. No `JSONB`, no arrays, no Postgres-only features. Store times in UTC.
- Every schema change is an Alembic migration. Migrations must run on both SQLite and PostgreSQL (use `render_as_batch=True`).
- There is no login yet. Every request acts as `settings.default_user_id`. A dependency `get_current_user_id()` returns it, so adding login later changes one function.

### 4.1 Phase 0 tables

| Table | Columns (besides the standard ones) |
|---|---|
| `users` | `email` (nullable), `display_name` |
| `resumes` | `user_id`, `source_filename`, `source_sha256`, `raw_text` (Text), `facts` (JSON: the facts bank), `parse_warnings` (JSON list), `status` (`parsed` / `confirmed`), `confirmed_at` (nullable), `is_master` (bool) |
| `llm_cache` | `cache_key` (sha256 hex, unique), `provider`, `model`, `response_text` (Text), `created_at` |
| `llm_calls` | `user_id`, `provider`, `model`, `task`, `purpose` (short label), `prompt_tokens`, `completion_tokens`, `latency_ms`, `status` (`ok` / `error` / `cache_hit`), `error_kind` (nullable short code, never the raw message with data) |
| `app_settings` | `user_id`, `key`, `value` (JSON). Unique on (`user_id`, `key`) |

Later phases add: `companies`, `jobs`, `job_sources`, `job_scores`, `pipeline_runs`, `tailored_resumes`, `applications`, `application_events`, `email_drafts`, `coach_*`.

## 5. LLM layer (`jobhunter/llm/`)

```python
# types.py
class LLMMessage(BaseModel): role: Literal["system","user","assistant"]; content: str
class LLMRequest(BaseModel):
    task: Literal["extract","write"]
    messages: list[LLMMessage]
    json_mode: bool = True
    temperature: float = 0.0
    max_tokens: int = 2000
    purpose: str = ""                 # short label for the usage log, no personal data
    personal: bool = False            # True when the prompt contains resume content (ADR-007)
class LLMResponse(BaseModel):
    text: str; provider: str; model: str
    prompt_tokens: int = 0; completion_tokens: int = 0
    latency_ms: int = 0; cached: bool = False

class LLMError(Exception): kind: str   # "no_key" | "rate_limit" | "timeout" | "http" | "bad_json" | "budget" | "all_failed"

# provider.py
class LLMProvider(Protocol):
    name: str
    def is_configured(self) -> bool: ...
    def complete(self, request: LLMRequest) -> LLMResponse: ...

# router.py
class LLMRouter:
    def __init__(self, providers: list[LLMProvider], config: LLMConfig, session_factory, user_id: int): ...
    def complete(self, request: LLMRequest) -> LLMResponse: ...
    def complete_json(self, request: LLMRequest, schema: type[T]) -> T: ...   # T is a Pydantic model
def get_llm_router() -> LLMRouter: ...
```

Behaviour of the router:

1. Build the cache key: sha256 of (task, model-independent prompt text, temperature, json_mode). A cache hit returns at once and is logged as `cache_hit`.
2. Try providers in config order. Skip a provider with no key, over its daily call limit, or (when `request.personal` is true) with `allow_personal: false`.
3. On rate limit, timeout or server error: retry with backoff up to `retries`, then move to the next provider.
4. `complete_json`: parse the text. If it is not valid JSON, run JSON repair. If it still fails the Pydantic schema, ask once more with the validation error added, then fall to the next provider. If all fail raise `LLMError("bad_json")`.
5. Every attempt writes one `llm_calls` row. Prompts and responses are **not** written to logs.
6. If no provider is configured raise `LLMError("no_key")`. Callers must handle this and keep working in "no LLM" mode where possible.

Providers use `httpx` directly (no vendor SDKs). Tests use `respx` mocks. No test touches the network.

- Groq: `POST {base_url}/chat/completions` (OpenAI-compatible), header `Authorization: Bearer <key>`, JSON mode through `response_format`.
- Gemini: `POST {base_url}/models/{model}:generateContent`, header `x-goog-api-key: <key>`, JSON mode through `generationConfig.responseMimeType = "application/json"`.
- `llm/scrub.py` has `scrub_contact(text) -> str`, which removes email addresses and phone numbers. The router applies it to every message before any provider call. Details from provider docs are in `docs/research/`.

## 6. Resume facts bank (`jobhunter/resume/`)

The facts bank is the single source of truth for hard rule 2. Everything the tailoring engine may say must trace back to a fact id here.

```python
# schema.py
class Fact(BaseModel):
    id: str                 # stable, human-readable: "exp1.b2", "proj3.b1", "skill.genai.4", "edu1"
    kind: Literal["contact","education","experience","project","bullet","skill","language","link"]
    text: str               # exact text from the resume
class Bullet(Fact):
    numbers: list[str]      # every number token in the text, e.g. ["87%", "12s", "1.5s"]
    terms: list[str]        # tools / skills named in the text (matched against the skill list + tools lists)
class Education(BaseModel): id; institution; degree; field; start; end; cgpa; location
class Experience(BaseModel): id; company; title; start; end; bullets: list[Bullet]
class Project(BaseModel): id; name; subtitle; date; tools: list[Fact]; bullets: list[Bullet]
class SkillGroup(BaseModel): id; name; items: list[Fact]
class Contact(BaseModel): name; email; phone; location; links: list[Fact]; languages: list[Fact]
class FactsBank(BaseModel):
    version: int = 1
    contact: Contact
    education: list[Education]
    experience: list[Experience]
    projects: list[Project]
    skills: list[SkillGroup]
    def all_facts(self) -> dict[str, Fact]: ...       # id -> fact
    def vocabulary(self) -> set[str]: ...             # every skill/tool term, lower-cased
    def all_numbers(self) -> set[str]: ...

# pdf_text.py
def extract_pdf_text(path: Path) -> str: ...          # pypdf, joins wrapped lines sensibly
def extract_pdf_links(path: Path) -> list[str]: ...

# parser.py
class ParseResult(BaseModel): facts: FactsBank; warnings: list[str]
def parse_resume(text: str, links: list[str]) -> ParseResult: ...   # rule-based, no LLM, deterministic
```

Rules for the parser:

- Rule-based and deterministic. It must work with no API key.
- **Grounding check:** every `Fact.text` must appear in the PDF text (after whitespace normalising). Anything that fails is dropped and reported in `warnings`. Nothing is ever invented.
- Ids are stable for the same input.
- The parsed result is saved in `resumes.facts`, also written to `data/resume/master_resume.json`, and the owner confirms or edits it in the UI. Edited values are re-validated against the schema. The status becomes `confirmed`.

## 7. API (Phase 0)

All routes are under `/api`. JSON in and out. Errors use `{"detail": "..."}` with no personal data.

| Method | Path | What it does |
|---|---|---|
| GET | `/api/health` | `{"status":"ok","db":"ok","version":"..."}` |
| GET | `/api/status` | Which providers have keys, whether a master resume exists and is confirmed, LLM calls today |
| POST | `/api/resume/parse` | Parse `data/resume/master_resume.pdf` (or an uploaded PDF file). Saves a `resumes` row with status `parsed`. Returns the row. |
| GET | `/api/resume` | The current master resume row (facts, warnings, status) or 404 |
| PUT | `/api/resume/facts` | Owner's edited facts bank. Validated. Saved. |
| POST | `/api/resume/confirm` | Marks it confirmed and writes `master_resume.json` |

### 7.1 JSON shapes

```
ResumeOut  = { id: int, source_filename: str, status: "parsed" | "confirmed", is_master: bool,
               confirmed_at: str | null, created_at: str, updated_at: str,
               facts: FactsBank, parse_warnings: [str] }

FactsBank  = { version: 1,
               contact:    { name, email, phone, location, links: [Fact], languages: [Fact] },
               education:  [ { id, institution, degree, field, start, end, cgpa, location } ],
               experience: [ { id, company, title, start, end, bullets: [Bullet] } ],
               projects:   [ { id, name, subtitle, date, tools: [Fact], bullets: [Bullet] } ],
               skills:     [ { id, name, items: [Fact] } ] }
Fact       = { id: str, kind: str, text: str }
Bullet     = Fact + { numbers: [str], terms: [str] }

StatusOut  = { providers: { groq: { configured: bool, calls_today: int, daily_call_limit: int },
                            gemini: { ...same } },
               resume: { exists: bool, confirmed: bool },
               version: str }
```

All fields of `education`, `experience` and `projects` items other than `id` and the lists are strings and may be empty (`""`).
`PUT /api/resume/facts` takes `{ "facts": FactsBank }` and returns `ResumeOut`. It sets status back to `parsed`.
`POST /api/resume/parse` takes either no body (parse the file on disk) or a multipart upload with field `file`.

## 8. Logging

- JSON lines to stdout. One logger setup function: `setup_logging(level)`.
- A `RedactingFilter` masks email addresses and phone numbers in every message and in `args`. A test proves it.
- Never log: resume text, email bodies, job-alert email content, prompts, LLM responses, tokens, keys.

## 9. Hard rules and where each is enforced

| Rule | Enforced by | Test |
|---|---|---|
| 1 No sending | `mail/gmail_client.py` has no send function. | `tests/hard_rules/test_no_send.py` scans all source files for send calls (`.send(` on Gmail resources, `drafts().send`, `messages().send`, `smtplib`, `sendmail`). |
| 2 No invented resume content | `tailor/truth_guard.py` (plain code) | Adversarial tests in Phase 3. Parser grounding test in Phase 0. |
| 3 No scraping of login or forbidden sites | `sources/http.py` denylist of domains | Test that the fetcher refuses those domains |
| 4 No auto form filling | No such code exists. No browser automation dependency. | Test scans dependencies and imports for playwright, selenium, puppeteer |
| 5 Polite crawling | `sources/http.py`: robots.txt, user agent, 2 second gap per domain, cache, backoff | Unit tests with a fake clock |
| 6 Privacy | `.gitignore`, `SecretStr`, redacting logger | Tests: `.gitignore` contains `data/` and `.env`; redaction works; no secrets in tracked files |
| 7 Human approval | Drafts only; every outward action needs a click | Covered by rule 1 test and API tests |

## 10. Frontend

- Routes: `/` Today, `/jobs`, `/jobs/:id`, `/tracker`, `/companies`, `/analytics`, `/coach`, `/resume`, `/settings`, `/runs`.
- Phase 0 builds the shell (navigation, layout that works on a phone) and the real **Resume** page. Other pages show "Coming in Phase N".
- `src/api/client.ts` is the only place that calls `fetch`. Types for API responses live in `src/api/types.ts`.
- Vite dev server proxies `/api` to `http://localhost:8000`.
- Checks: `npm run typecheck` (tsc), `npm run build`, `npm test` (vitest).

## 11. Running it

| Way | Command | Database |
|---|---|---|
| Docker (official) | `docker compose up` | PostgreSQL container |
| Venv, no Docker | `./jh.ps1 dev` (starts API on 8000 and UI on 5173) | SQLite file in `data/` |
| Tests | `./jh.ps1 test` | In-memory SQLite |
