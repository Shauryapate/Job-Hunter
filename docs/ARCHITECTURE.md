# Architecture

The Lead owns this file. Builders follow it exactly. If something here is wrong or missing, stop and tell the Lead.

## 1. Big picture

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 (sync sessions), Alembic, Pydantic v2, httpx, APScheduler, protego (robots.txt).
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
│   │   ├── sources/           # Phase 1: base, http, robots, denylist, domains, html_text, greenhouse, lever,
│   │   │                      #   ashby, detect, jsonld, careers_page, manual, registry. See 12
│   │   ├── pipeline/          # Phase 1: config, normalise, intake, dedupe, store, companies, run, scheduler.
│   │   │                      #   Phase 2 adds extract, flags, filters, scoring
│   │   ├── tailor/            # Phase 3: config, types, normalise, latex_template, latex_escape, plan, swaps, latex_compile, engine_check, version_sync, layout_check, page_gate, recovery, service, truth_guard, keywords, ats_check, render_docx (optional, off). See 6.1
│   │   ├── mail/              # Phase 4: gmail_client (NO SEND), alert parsers, drafts, templates
│   │   ├── tracker/           # Phase 4
│   │   ├── insights/          # Phase 5
│   │   └── coach/             # Phase 6
│   ├── alembic/               # migrations
│   ├── alembic.ini
│   └── tests/                 # mirrors the package; fixtures in tests/fixtures/
├── frontend/                  # Vite app
├── config/                    # companies.yaml, scoring.yaml, roles.yaml, locations.yaml, llm.yaml, tailoring.yaml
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
max_wait_seconds: 30      # longest single wait between retries, also caps Retry-After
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
| `resumes` | `user_id`, `source_filename`, `source_sha256`, `raw_text` (Text), `source_links` (JSON list: link targets found in the PDF, never edited), `facts` (JSON: the facts bank), `parse_warnings` (JSON list), `status` (`parsed` / `confirmed`), `confirmed_at` (nullable), `is_master` (bool) |
| `llm_cache` | `cache_key` (sha256 hex, unique), `provider`, `model`, `response_text` (Text), `created_at` |
| `llm_calls` | `user_id`, `provider`, `model`, `task`, `purpose` (short label), `prompt_tokens`, `completion_tokens`, `latency_ms`, `status` (`ok` / `error` / `cache_hit`), `error_kind` (nullable short code, never the raw message with data) |
| `app_settings` | `user_id`, `key`, `value` (JSON). Unique on (`user_id`, `key`) |

At most one row per user has `is_master` true. A partial unique index (`uq_resumes_one_master_per_user` on `user_id` where `is_master` is true) enforces it on both SQLite and PostgreSQL. Older rows are kept with `is_master` false, never deleted.

Phase 1 adds `companies`, `jobs`, `job_sources` and `pipeline_runs` (section 12.3). Later phases add: `job_scores`, `tailored_resumes`, `applications`, `application_events`, `email_drafts`, `coach_*`.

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
    # LLMError(kind, message="", *, status_code=None, retry_after=None, retryable=None). The message never holds keys or prompt text.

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
3. On rate limit, timeout or server error: retry with backoff up to `retries`, then move to the next provider. Backoff doubles each time and a `Retry-After` header is honoured; both are capped by `max_wait_seconds` from config. Other 4xx errors and blocked or empty replies are not retried on the same provider.
4. `complete_json`: parse the text. If it is not valid JSON, run JSON repair. If it still fails the Pydantic schema, ask once more with the validation error added, then fall to the next provider. If no provider gives a valid reply and any of them answered with JSON that failed the schema, raise `LLMError("bad_json")`, even when later attempts failed on the network or the daily limit.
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
def extract_pdf_text(path: Path) -> str: ...          # pypdf, one physical line per line; the parser joins wrapped lines
def extract_pdf_links(path: Path) -> list[str]: ...

# parser.py
class ParseResult(BaseModel): facts: FactsBank; warnings: list[str]
def parse_resume(text: str, links: list[str]) -> ParseResult: ...   # rule-based, no LLM, deterministic
```

Rules for the parser:

- Rule-based and deterministic. It must work with no API key.
- **Grounding check:** every `Fact.text` must appear inside one logical unit of the PDF text (one line, or one bullet, tool list or skill group with its wrapped lines joined the way the parser joins them), at word and number edges: a match never starts or ends inside a word or a number (`Java` is not found in `JavaScript`, `5%` is not found in `87.5%`). Fact ids are unique (a repeated id gives 422). Anything that fails is dropped and reported in `warnings`. Nothing is ever invented.
- Ids are stable for the same input.
- `all_facts()` also lists the single fields of each entry as facts with ids `<entry id>.<field>` (for example `edu1.cgpa`, `exp1.start`, `proj2.name`), and each skill group name as a fact with id `<group id>.name` (for example `sk3.name`), so every string shown to the owner is grounded and traceable.
- **Line joining (never drop a line).** Inside Experience and Projects the parser reads line by line, in this order:
  1. A line with a date-like token or an entry separator (` – `, ` — `, ` | `, or ` - ` between words) that comes after a bullet starts a **new entry**. The name is the text before the separator. If no dates are found, the dates stay empty with the warning "dates not recognised".
  2. In Projects, a short line (at most 8 words) that starts with a capital letter, has no full stop at the end and is followed by a bullet or a tools line starts a **new project**, with the warning "project header guessed".
  3. An open tool list (its line ends with a comma, or a `[` list has no `]` yet) takes the next line only if that line has no date-like token and no entry separator. In Projects, a line that could be a project header (rule 2) joins the tool list only if it holds a comma or the closing `]`, and then it gets the warning "line joined to the bullet above; please check".
  4. A line that starts with an unknown symbol is a new bullet, with the warning "unknown bullet mark".
  5. Any other line is **joined** to the open bullet. If it starts with a capital letter or a digit and the bullet before it does not end open (comma, hyphen, connector word), it also gets the warning "line joined to the bullet above; please check".
  6. No line is ever dropped, except page footers and lines before the first entry header. Both get a warning.
  The grounding units use exactly these joins, so a re-typed full joined bullet is grounded. A join or guess with a warning is accepted; a silent misfile or a dropped line is a bug (Phase 0 QC, `docs/qc/phase-0.md`).
- `verify_grounding(facts, text, links) -> list[str]` returns the ids that are not grounded. The API uses it on every edit (against `raw_text` and `source_links`), and the truth guard reuses it in Phase 3.
- The parsed result is saved in `resumes.facts`, also written to `data/resume/master_resume.json`, and the owner confirms or edits it in the UI. Edited values are re-validated against the schema. The status becomes `confirmed`.

### 6.1 Tailored resume output (Phase 3 contract, ADR-011 revision 3)

The owner's LaTeX file is the only template. Read ADR-011 before touching `tailor/`. If this section and the ADR disagree, the ADR wins.

Files (all git-ignored, in `data/`):

- `data/resume/template/main.tex`: the template. One file. Never edited by the app.
- `data/resume/master_resume.pdf`: the original PDF from Overleaf. It is the layout reference.
- `data/resume/uploaded_resume.pdf`: a resume uploaded on the Resume page. Version sync uses it only to name the cause of a mismatch (ADR point 4).
- `data/resume/engine_check.json`: the last result of the engine check, shown on screen. Hashes and numbers only. Never read to skip the check.
- `data/resume/tailored/<job id>/`: the tailored `.tex` and `.pdf` (and `.docx` when on), named `<job id>-<short hash>`, never by job title or company. Their hashes and the `SOURCE_DATE_EPOCH` value are stored in the database.
- `data/tmp/latex/jh-<32 hex>/`: compile work folder of one run, deleted after the run by the cleanup guard. In Docker `data/tmp` is a memory-only folder.

Toolchain (chosen by the trial run, `docs/research/latex-toolchain.md`):

- `Dockerfile.backend` starts `FROM python:3.12-slim-trixie`. An early build step installs four pinned Debian packages: `texlive-latex-base`, `texlive-latex-recommended`, `texlive-latex-extra`, `cm-super`. The build argument `DEBIAN_MIRROR` picks a faster Debian mirror.
- Two named stages share that TeX step: the app stage, and a `test` stage that adds the dev dependency group on top of it.
- `docker-compose.yml`: the backend `build` sets `target` to the app stage, so the test stage never changes what `docker compose up --build` builds. It passes `DEBIAN_MIRROR` from `.env` (empty default; listed in `.env.example` and in the README note on slow downloads). It mounts a tmpfs at `/app/data/tmp` with `uid=1000,gid=1000,mode=0700`. `./jh.ps1 up` creates `data/tmp` on the host first.
- `./jh.ps1 test-latex`: creates `data/tmp` on the host if it is missing, builds `--target test`, and runs it with `./data` read-only at `/app/data` and `--tmpfs /app/data/tmp:uid=1000,gid=1000,mode=0700,size=64m`. Tests never write to the read-only part. Gate rule: see Rules below.
- Python libraries: `pdfminer.six` reads the position of every letter. `pypdf` reads page count, page size, rotation and font kind.

Modules in `jobhunter/tailor/`. All are plain code with no LLM call, except `service.py`.

```python
# types.py  (ids, offsets, numbers and hashes only; slot text lives only in TemplateDoc, in memory)
class TemplateDoc: ...         # preamble bytes, skeleton pieces, entries, slots (source text and plain text), skill lines
class BulletSlot: ...          # one bullet: id, entry id, source text, plain text, has_command, source line span
class Ranking(BaseModel):      # the only LLM output in tailoring: every id exactly once, most relevant first
    bullet_ids: list[str]
    project_ids: list[str]
class Swap(BaseModel):         # swap id = f"{bullet_id}:{start}"
    bullet_id: str; start: int; end: int; group: int; new_term: str
class TailorPlan(BaseModel):
    relevance: list[str]                # every bullet id, most relevant first
    bullet_order: dict[str, list[str]]  # entry id -> kept bullet ids, in order
    dropped: dict[str, list[str]]       # entry id -> dropped bullet ids
    project_order: list[str]
    skill_order: dict[str, list[int]]   # skill line id -> item indexes; splittable lines only
    swaps: list[Swap]
    owner_actions: set[str]             # bullet ids and swap ids the owner acted on
class HandEdits(BaseModel):
    removed: list[str]; restored: list[str]
    bullet_order: dict[str, list[str]]; project_order: list[str] | None
    accepted_swaps: list[str]; rejected_swaps: list[str]   # no free-text field exists
# Also here: LayoutFingerprint, CompileResult, WarningCounts, ProbeResult, GateResult, EngineStatus,
# TailoringConfig and its parts. They hold numbers, ids, hashes and check names only.
# Exceptions (TextRejected, StaleResume, PlanError, LayoutError, ...) carry codes and ids only, never text.
# Every Pydantic model that holds resume text sets hide_input_in_errors=True.

# config.py
def load_tailoring_config(path: Path) -> TailoringConfig: ...
# Pydantic. Loader limits: position_tolerance_pt <= 0.2, page_size_tolerance_pt <= 0.5,
# 5 <= pass_timeout_seconds <= 120, max_passes <= 3, max_drops <= 6, max_bullets <= 5,
# max_swaps_per_bullet <= 2, min_bullets_per_entry >= 1.
# Synonym groups: rejects a group with a claim word, a negation, a digit, a number word,
# a term of more than 4 words, a term that is in two groups, a term that fails escape_text,
# or fewer than 2 terms (ADR point 8).

# normalise.py
def normalise_text(text: str) -> str: ...
# The one normaliser (ADR point 4): NFKC (ligatures expanded), dashes and quotes unified,
# white space collapsed. Used by version_sync, page_gate read-back and keywords.
def line_end_hyphen_variants(lines: Sequence[str]) -> list[str]: ...
# A hyphen at a PDF line end is accepted both joined and kept.

# latex_template.py
def read_template(path: Path) -> TemplateDoc: ...
# Preamble, skeleton, entries and slots (ADR point 2). A bullet slot runs from its \item to the end of
# its text. The slot side plain text: escapes resolved, \textbf{x} read as x (ADR point 4).
# Refuses, with the line number and no text: a command that reads a file or runs a program, anywhere
# in the file (ADR point 1); a nested list in a slot; \item[...]; a % comment in a slot; an empty bullet.
# Skill lines are split only at commas at brace depth 0; any other shape is "not splittable".
def identity_plan(doc: TemplateDoc) -> TailorPlan: ...
def render(doc: TemplateDoc, plan: TailorPlan) -> bytes: ...
# LF line ends. Preamble and skeleton byte for byte. Swaps through swaps.apply_swaps.
# A drop removes the \item, its text and the white space from the end of the item before it.
# render(doc, identity_plan(doc)) == the template bytes.
def check_plan(doc: TemplateDoc, plan: TailorPlan, cfg: TailoringConfig) -> None: ...
# Every bullet id exactly once as kept or dropped, every project id and skill item exactly once,
# follow_words pairs together, min_bullets_per_entry kept, swap limits. Else PlanError.
def check_preamble(doc: TemplateDoc, output: bytes) -> None: ...   # SHA-256 equal, else LayoutError
def check_skeleton(doc: TemplateDoc, plan: TailorPlan, output: bytes, cfg: TailoringConfig) -> None: ...
# Only the five moves. A missing bullet only if it is in plan.dropped, removed exactly as above.
# Every changed slot passes swaps.check_swapped. Else LayoutError.

# latex_escape.py
def escape_text(term: str) -> str: ...
# Allow-list of characters (ADR point 2). Raises TextRejected. Never replaces a character.

# plan.py
def job_terms(job_text: str, cfg: RewordConfig) -> frozenset[str]: ...   # synonym terms the job text holds
def build_plan(doc: TemplateDoc, ranking: Ranking, job_text: str, cfg: TailoringConfig) -> TailorPlan: ...
# Bullet and project order from the ranking (follow_words pairs kept together). In each splittable skill
# line, items named in the job text move to the front, in original order. Swaps from find_swaps for the
# most relevant bullets, at most cfg.reword.max_bullets bullets. The ranking never drops a bullet.

# swaps.py
def find_swaps(bullet: BulletSlot, job_terms: frozenset[str], cfg: RewordConfig) -> list[Swap]: ...
# A swap only when the job holds the new term and not the old one. Word edges, outside any LaTeX
# command, on one source line. No swap in a bullet that holds a LaTeX command (a backslash followed by
# letters; \& \% \$ \# \_ are not commands). At most cfg.max_swaps_per_bullet.
def apply_swaps(slot_source: str, swaps: Sequence[Swap]) -> str: ...
def check_swapped(original: str, new: str, swaps: Sequence[Swap], cfg: RewordConfig) -> list[str]: ...
# [] means allowed: new equals original with exactly the listed spans replaced, each by a term of
# the same synonym group. Returns codes, never text.

# latex_compile.py
ENGINE_FLAGS: Final = ("-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error")
def find_engine() -> Path | None: ...            # pdflatex only, never another engine
def engine_banner(engine: Path) -> str: ...      # first line of `pdflatex --version`
def work_folder(work_root: Path) -> ContextManager[Path]: ...
# Creates an empty work_root/jh-<32 hex>/. On exit deletes only that folder: the name matches the
# pattern, the resolved path is inside work_root, and it is not a link. A locked file: one more try.
def compile_pdf(engine: Path, tex: bytes, workdir: Path, source_date_epoch: int, cfg: LatexConfig) -> CompileResult: ...
# Environment: openin_any=p, openout_any=p, SOURCE_DATE_EPOCH, max_print_line=10000. Nothing from .env,
# no TEXINPUTS, TEXMFOUTPUT or TEXMFHOME. Runs again while the log says "Rerun to get", at most
# cfg.max_passes. Deletes any PDF before each pass. Time limit per pass; on time-out the whole
# process tree is stopped. CompileResult holds numbers and the PDF path inside workdir, which is
# valid only inside work_folder.
def sandbox_probe(engine: Path, work_root: Path, cfg: LatexConfig) -> ProbeResult: ...
# Compiles a tiny probe in an empty work folder: read outside, write outside, \write18. All three must fail.

# layout_check.py
def fingerprint(pdf: Path) -> LayoutFingerprint: ...
# Strict open. Page count, size, rotation, fonts and their kind, lines, letter boxes.
def compare_exact(original: LayoutFingerprint, rebuilt: LayoutFingerprint, cfg: LayoutConfig) -> list[LayoutDiff]: ...
# For the engine check: same text and every letter at the same place.
def compare_tailored(original: LayoutFingerprint, tailored: LayoutFingerprint, cfg: LayoutConfig) -> list[LayoutDiff]: ...
# The layout rows of the ADR point 6 table: page, fonts, left edge, top, right edge, bottom,
# section headings, bullets, line distance, gaps in the structure, Skills line count and label x.
# LayoutDiff holds a check name, line numbers and positions. Never text.

# engine_check.py
def ensure_engine(cfg: TailoringConfig, template: Path, original_pdf: Path, state_file: Path, work_root: Path) -> EngineStatus: ...
# Every tailoring run: compiles the untouched template fresh, runs compare_exact against the original
# PDF, then sandbox_probe. Writes the result to state_file for the screen; never reads it to skip.
# EngineStatus: ok, code, passes compiled (>= 1 when it ran), the original fingerprint and the
# warning baseline of this fresh compile.

# version_sync.py
def check_versions(doc: TemplateDoc, facts: FactsBank, source_sha256: str, original_pdf: Path, uploaded_pdf: Path) -> None: ...
# Raises StaleResume (code and ids only) and names the file that is out of date (ADR point 4).
# If source_sha256 is the hash of uploaded_pdf, the code names the upload cause.
# Slots and facts bank equal one to one after normalise_text. No fuzzy match.

# page_gate.py
def check_pdf(result: CompileResult, doc: TemplateDoc, plan: TailorPlan, original: LayoutFingerprint, baseline: WarningCounts, cfg: TailoringConfig) -> GateResult: ...
# ADR point 5: strict open, 1 page, not rotated, A4 and equal size, compare_tailored == [],
# bullet count, every skill item whole on one line, warnings <= baseline, exact read-back.
# GateResult: passed, failing check names, PDF and .tex hashes. A PDF that fails is never shown,
# saved as final or attached.

# recovery.py
def next_plan(plan: TailorPlan, gate: GateResult, cfg: TailoringConfig) -> TailorPlan | None: ...
# ADR point 9. Never undoes plan.owner_actions. 1: take back the app's swaps, one bullet at a time,
# least relevant first. 2: take back the app's skill reorders. 3: only on overflow, drop the least
# relevant bullet the owner did not touch (max_drops, min_bullets_per_entry). None means stop.

# service.py  (the only module here that calls the LLM, through llm/router with personal=True)
def tailor_resume(job_id: int, session: Session, cfg: TailoringConfig) -> TailoredResume: ...
# ensure_engine, check_versions, ranking (Ranking schema, two tries, then template order), build_plan,
# check_plan, truth guard, render, check_preamble, check_skeleton, work_folder + compile_pdf, check_pdf,
# next_plan loop. Inside the work folder the passed PDF and .tex are copied to
# data/resume/tailored/<job id>/ with their hashes and SOURCE_DATE_EPOCH. Then DOCX if on.
def apply_hand_edits(tailored_id: int, edits: HandEdits, session: Session, cfg: TailoringConfig) -> TailoredResume: ...
# Only the five hand actions (ADR point 8). Marks them in owner_actions, then the same path as
# tailor_resume after the ranking, ensure_engine included. Refuses removing the last bullet of an entry.
```

Also in the folder: `truth_guard.py` (terms of one synonym group count as one term), `keywords.py` (uses `normalise_text`), `ats_check.py` and `render_docx.py`: `render_docx(doc: TemplateDoc, plan: TailorPlan, pdf_sha256: str, out_dir: Path) -> Path`. It is optional, off by default, and the only file that may import `docx`.

Rules:

- **The only five moves:** reorder bullets inside their own entry (a `follow_words` bullet stays after the bullet above it), reorder project blocks, reorder items inside one splittable skill line, drop a bullet (only the owner or recovery step 3), swap a term. Nothing else. (ADR point 2)
- **Never changed:** header, section order, order of education and experience entries, order of the skill groups, title, company, date and tools lines. A bullet never moves to another entry. No section or entry is added or removed. Only commands already at that place are used. (ADR point 2)
- **Slots:** a bullet slot runs from its `\item` to the end of its text; slot text is never empty; a drop removes exactly the `\item`, its text and the white space before it. Skill lines split only at commas at brace depth 0. The reader refuses nested lists, `\item[...]` and `%` comments in a slot, with the line number and no text. (ADR point 2)
- **The plan** lists every bullet id exactly once, as kept or dropped. A missing or repeated id is an error, never a silent drop. The ranking never drops. (ADR point 2)
- **Template refusal list** of file-reading and program commands, anywhere in the file: see ADR point 1.
- Kept bullets are copied from the template source byte for byte. The preamble check and the skeleton check run before every compile. (ADR point 2)
- **The LLM only ranks** bullet ids and project ids, validated by the `Ranking` schema. It never returns LaTeX or resume text. Two bad replies: template order. (ADR point 8)
- **Term swaps:** only between terms of one synonym group in `reword.synonyms`; only when the job text holds the new term and not the old one; at word edges, outside commands, on one source line; never in a bullet with a LaTeX command; at most `max_bullets` bullets and `max_swaps_per_bullet` swaps each; `check_swapped` proves nothing else changed; every swap is shown and can be rejected. (ADR point 8)
- **Character rules** for synonym terms: the allow-list, no double hyphen or double apostrophe, ASCII only, single spaces. Output written as LF bytes. (ADR point 2)
- **Buzzword guard** on the final slot texts. Truth guard on every output bullet. (ADR point 8)
- **Hand actions:** remove or restore a bullet, move a bullet inside its entry, move a project block, accept or reject a swap. No free text. Each goes through the source checks, truth guard and page gate. The last bullet of an entry cannot be removed. (ADR point 8)
- **Engine check on every tailoring run**, fresh, with the sandbox probe, for every engine. `engine_check.json` is never read to skip it. Tailoring is refused until it and the version check pass. (ADR point 3)
- **Compile safety:** flags as one constant, file limits set by the code, no `.env` variables for the engine, `max_print_line=10000`, time limit and process-tree stop, rerun rule, PDF deleted before each pass, `SOURCE_DATE_EPOCH` stored with the tailored row, missing package or font named in the message. (ADR point 3)
- **One normaliser** for version sync, read-back and keyword report. Version sync is exact after it, and the upload cause is named. (ADR point 4)
- **Every generated PDF must pass the page gate:** strict open, 1 page, not rotated, A4 and equal to the original size, `compare_tailored(...) == []`, bullet count, every skill item whole on one line, no more engine warnings than the fresh untouched compile, and exact read-back: each kept bullet text exactly once in the planned order, no dropped bullet text, each skill line as planned. (ADR points 5 and 6; tolerances and the line distance and gap definitions: ADR point 6)
- The hash of the passed PDF is stored with the hash of its `.tex` (and of the DOCX). Saving, showing and attaching check it again. (ADR point 5)
- **Recovery** never undoes an owner action: (1) take back the app's swaps, least relevant bullet first; (2) take back the app's skill reorders; (3) only on overflow, drop the least relevant bullet the owner did not touch, at most `overflow.max_drops`, keeping `overflow.min_bullets_per_entry`. Never touch fonts, margins or spacing. If it still fails: show the failing check and keep the last PDF that passed (or offer the original PDF). (ADR point 9)
- No engine, no template or no original PDF: clear error, no PDF. There is no other renderer in the code. (ADR point 1)
- **DOCX:** built from the same plan as the passed PDF, only after it passed; its hash is stored with the pair; never converted to PDF; never attached without its own click. `python-docx` stays a normal dependency; only `render_docx.py` imports it, and only when `docx.enabled` is true. (ADR point 10)
- **Privacy:** the engine output, its log and the work folder may hold resume text. They stay in `data/` and never reach the app log, an error message or an API answer. API errors of tailoring are fixed short codes. Exceptions carry codes and ids only. Tailored files are named by job id and a short hash. The cleanup guard deletes only this run's folder. Leak test and word group: see ADR point 11.
- **Tests and the Phase 3 gate:** every test that needs the engine or the real files carries the marker `latex`; the skip helper fails a test without that marker; `xfail` is not allowed on `latex` tests (a conftest check). `./jh.ps1 test-latex` runs the whole suite in the test stage with `JH_REQUIRE_LATEX=1` and writes a JUnit XML report into `/app/data/tmp`. The gate passes only if pytest exits with code 0; 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 deselected; the number of passed `latex` tests equals the number `pytest --collect-only -m latex` lists and is at least the number in `backend/tests/latex_expected_count.txt`; and every test named in `backend/tests/latex_required.txt` passed. The full test list: ADR point 7.

`config/tailoring.yaml` (start values, the Phase 3 plan may tune them within the loader limits):

```yaml
template:
  tex_path: data/resume/template/main.tex
  original_pdf: data/resume/master_resume.pdf
  uploaded_pdf: data/resume/uploaded_resume.pdf
  engine_state: data/resume/engine_check.json
  work_root: data/tmp/latex
latex:
  pass_timeout_seconds: 60    # loader: 5 to 120. Trial: about 0.2 s per pass in memory, up to 8 s on the OneDrive folder, up to 21 s for the very first pass in a fresh container
  max_passes: 3               # loader: at most 3
layout:
  position_tolerance_pt: 0.05 # loader: at most 0.2. The trial run measured at most 0.01
  page_size_tolerance_pt: 0.1 # loader: at most 0.5
reorder:
  follow_words: [also, this, these, it, then]   # such a bullet stays after the bullet above it
reword:
  enabled: true
  max_bullets: 3              # loader: at most 5
  max_swaps_per_bullet: 2     # loader: at most 2
  synonyms:                   # the owner can edit this. Terms that mean exactly the same. Plain aliases only.
    - [ML, machine learning]
    - [NLP, natural language processing]
    - [LLM, large language model]
    - [GenAI, generative AI]
    - [Postgres, PostgreSQL]
    - [JS, JavaScript]
    - [k8s, Kubernetes]
    - [sklearn, scikit-learn]
    - [GCP, Google Cloud]
    - [AWS, Amazon Web Services]
  # The next three lists are used only by the loader check on synonym groups. Full lists in the file.
  claim_words: [lead, leads, leading, led, manage, managed, managing, own, owned, architected, mentored, production, deployed, spearheaded, drove, headed, directed, supervised, shipped, launched, founded, sole, end-to-end]
  negations: [not, no, without, never, nor, none, cannot, "n't"]
  number_words: [one, two, three, ten, twenty, hundred, thousand, million, dozen, double, twice, half]
  buzzwords: [passionate, results-driven, synergy, cutting-edge]   # guard on the final slot texts; full list in the file
overflow:
  max_drops: 4                # loader: at most 6
  min_bullets_per_entry: 1    # loader: at least 1
docx:
  enabled: false              # optional, off by default
```

The engine name is not in the config. It is always pdfLaTeX.

## 7. API (Phase 0)

Phase 1 routes, the request-safety rules and the changed resume bodies are in section 12.5.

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

Status codes of the resume routes:

| Code | When |
|---|---|
| 400 | Bad upload: not a PDF, empty file, or bigger than 5 MB |
| 404 | No resume row yet, or no PDF file on disk |
| 409 | The resume changed while this request was saving, or two parses collided. The UI reloads and the owner tries again. |
| 422 | The PDF cannot be read, or the facts do not fit the schema |
| 500 | A file in `data/` could not be written, or a config file is broken |

No error message holds resume text, a key or a full folder path.

Writes are safe against races: a parse retires the old master and inserts the new one in one transaction (one retry if the unique index is hit). `save_facts` and `confirm` only write when the row is unchanged since it was read (`updated_at` is compared); otherwise they raise `ResumeConflict` (409). Links are grounded only against `resumes.source_links`. There is no fallback to stored facts: migration 0002 copied the link facts of old rows into `source_links` once.

## 8. Logging

- JSON lines to stdout. One logger setup function: `setup_logging(level)`.
- A `RedactingFilter` masks email addresses and phone numbers in every message and in `args`. A test proves it.
- Never log: resume text, email bodies, job-alert email content, prompts, LLM responses, tokens, keys.

## 9. Hard rules and where each is enforced

| Rule | Enforced by | Test |
|---|---|---|
| 1 No sending | `mail/gmail_client.py` has no send function. | `tests/hard_rules/test_no_send.py` scans all source files for send calls (`.send(` on Gmail resources, `drafts().send`, `messages().send`, `smtplib`, `sendmail`). |
| 2 No invented resume content | `tailor/truth_guard.py` (plain code) | Adversarial tests in Phase 3. Parser grounding test in Phase 0. |
| 3 No scraping of login or forbidden sites | `sources/denylist.py` (built-in list, config can only add) used by `sources/http.py` on every request and redirect hop; `sources/manual.py` refuses such links (ADR-012) | `tests/hard_rules/test_no_scraping.py`: refused domains and subdomains, redirects, config cannot remove, manual add makes no request, only `sources/http.py` imports `httpx` |
| 4 No auto form filling | No such code exists. No browser automation dependency. | Test scans dependencies and imports for playwright, selenium, puppeteer |
| 5 Polite crawling | `sources/http.py` and `sources/robots.py`: robots.txt (RFC 9309, protego), user agent, 2 second gap per registrable domain, cache, back-off, circuit breaker (ADR-012) | `tests/hard_rules/test_polite_crawling.py` with a fake clock and `respx` (section 12.9) |
| 6 Privacy | `.gitignore`, `SecretStr`, redacting logger | Tests: `.gitignore` contains `data/` and `.env`; redaction works; no secrets in tracked files |
| 7 Human approval | Drafts only; every outward action needs a click | Covered by rule 1 test and API tests |
| Owner rule: resume layout (ADR-011) | `tailor/latex_template.py` (reader, plan check, preamble and skeleton checks), `tailor/latex_escape.py` (character rules), `tailor/swaps.py` (term swaps only), `tailor/latex_compile.py` (compile safety, cleanup guard, sandbox probe), `tailor/engine_check.py` (fresh check on every run), `tailor/version_sync.py`, `tailor/layout_check.py`, `tailor/page_gate.py` and `tailor/recovery.py`, all plain code | Phase 3, ADR-011 point 7: real-file tests (engine check, identity render, every reorder, one drop per entry, version sync), layout tests with one thing changed at a time, source, reader, gate, character, swap, loader, buzzword, recovery, hand action, version, compile safety, cleanup, leak, no-fallback and DOCX tests. Gate: `./jh.ps1 test-latex` runs the whole suite in the test stage with `JH_REQUIRE_LATEX=1`; pytest exits with code 0; 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 deselected; passed `latex` tests equal the number `pytest --collect-only -m latex` lists and are at least `backend/tests/latex_expected_count.txt`; every test in `backend/tests/latex_required.txt` passed. |

## 10. Frontend

- Routes: `/` Today, `/saved`, `/jobs`, `/jobs/:id`, `/tracker`, `/companies`, `/analytics`, `/coach`, `/resume`, `/settings`, `/runs`, `/runs/:id`.
- **Design system (2026-12-23):** Hallmark theme Cobalt, described in `frontend/DESIGN.md`. Every colour and font is a token in `src/tokens.css` (light and derived dark); `src/base.css` and the shared recipes in `src/index.css` come next; each screen has its own stylesheet beside the page. Fonts are bundled files in `src/assets/fonts/` (no CDN). Icons are inline SVG in `src/components/icons.tsx`. The screen plans are in `.hallmark/plan/`.
- **Today and Saved (2026-12-23):** `/` shows one job card at a time from `GET /api/today/queue` with Keep, Skip and Undo (buttons, keys K S U O and the arrow keys, touch swipe); `/saved` lists kept jobs. The shared decision parts are in `src/components/decisions.tsx` (also the Decision filter on Jobs and the restore control on Job detail). Calls for one job run one at a time, so Undo waits for the decision before it. Contract: section 13.
- The Hallmark screenshot checker needs `puppeteer-core`. It is NOT a project dependency (hard rule 4's test forbids it in `frontend/package.json`): it lives in the git-ignored `.tools/hallmark-render/`; run Hallmark scripts with `HALLMARK_PUPPETEER` pointing there.
- Phase 0 builds the shell (navigation, layout that works on a phone) and the real **Resume** page. Phase 1 adds **Jobs**, **Job detail**, **Companies** and **Runs** (section 12.7). Other pages show "Coming in Phase N".
- `src/api/client.ts` is the only place that calls `fetch`. Types for API responses live in `src/api/types.ts`.
- Vite dev server proxies `/api` to `http://localhost:8100` (override with `VITE_API_TARGET`).
- Checks: `npm run typecheck` (tsc), `npm run build`, `npm test` (vitest).

## 11. Running it

| Way | Command | Database |
|---|---|---|
| Docker (official) | `docker compose up` (web app on 8180, API on 8100) | PostgreSQL container |
| Venv, no Docker | `./jh.ps1 dev` (starts API on 8100 and UI on 5173) | SQLite file in `data/` |
| Tests | `./jh.ps1 test` | In-memory SQLite |

Host ports (ADR-010): API `8100` (`JH_BACKEND_PORT`), web app in Docker `8180` (`JH_FRONTEND_PORT`), Vite dev server `5173`. Inside containers the API still listens on 8000 and nginx on 80. All published ports bind to `127.0.0.1` only.

## 12. Job finder (Phase 1)

Sources A (hiring-system feeds), B (company career pages) and E (manual add), plus normalising, duplicates, storage, the daily run and the Jobs, Companies and Runs screens. ADR-012 holds the crawling rules, ADR-013 the intake and duplicate rules. If this section and an ADR disagree, the ADR wins.

### 12.1 Flow of one run

```
config/companies.yaml --seed sync--> companies table (new slugs only)
for each active company, one at a time:
    pick the source: ats one of ATS_KINDS with a token -> that adapter; else careers_url -> careers_page; else skip
    source.fetch(spec, polite_client) -> SourceResult        (never raises)
    for each RawJob: normalise -> intake (keep or skip) -> dedupe (find the same job) -> store
    if result.complete: count misses for open sources of this company that were not seen; close after 2
    update the company check status; commit; write a heartbeat on the run row
finish the run row: status, counts, errors, time
```

One failing company never stops the run: every company is inside its own `try`, and a source never raises anyway.

### 12.2 Modules and contracts

Shared types are already written by the Lead: `sources/base.py` (`SourceKind`, `ErrorKind`, `FetchError`, `FetchResult`, `HttpGetter`, `Clock`, `SystemClock`, `CompanySpec`, `RawJob`, `DetectedBoard`, `SourceResult`, `Source`, and since 2026-12-23 `OffFeedRedirect`, `ProbeStatus`, `FeedProbe`, `FeedAdapter`, `UrlParts`, `AdapterInfo`) and `pipeline/config.py` (models and loaders for the config files, with `FeedRule` and `FinderConfig`). Do not change them. If one needs a change, stop and tell the Lead.

Hiring systems we read (2026-12-23): Greenhouse, Lever, Ashby, Pinpoint, Teamtailor (RSS) and Workable. `ATS_KINDS` lists them in this order (the "registry order"), and `SOURCE_KINDS == (*ATS_KINDS, "careers_page", "manual")`.

```python
# sources/denylist.py   (hard rule 3)
DENIED_DOMAINS: Final[frozenset[str]]          # built in, config can only add
def is_denied(host: str, extra: Iterable[str] = ()) -> bool: ...   # host equal to, or a subdomain of, a listed domain

# sources/domains.py
def registrable_domain(host: str) -> str: ...  # "boards-api.greenhouse.io" -> "greenhouse.io"; "x.co.in" rules below
def canonical_url(url: str) -> str: ...        # for duplicate checks: lower-case scheme and host, no fragment,
                                               # no tracking parameters, sorted query, no trailing slash
def check_public_url(url: str, resolve: Callable[[str], list[str]] = ...) -> str: ...
    # returns the host; raises FetchError("bad_url") or FetchError("not_public_host")

# sources/robots.py   (hard rule 5)
class RobotsPolicy:                            # parsed with protego (RFC 9309)
    def allows(self, url: str) -> bool: ...
    def crawl_delay(self) -> float | None: ...
def policy_from_response(status: int | None, body: bytes) -> RobotsPolicy: ...
    # 2xx -> parse (first 500 KiB); 4xx except 429 -> allow all; 429, 5xx, None (no answer) -> deny all

# sources/http.py   (hard rules 3 and 5; the ONLY module in sources/ that imports httpx)
class PoliteClient:                            # implements HttpGetter
    def __init__(self, cfg: HttpConfig, cache_dir: Path, clock: Clock,
                 transport: httpx.BaseTransport | None = None,
                 resolve: Callable[[str], list[str]] | None = None) -> None: ...
    def get(self, url: str, *, accept: str = "*/*") -> FetchResult: ...   # raises FetchError
    def stats(self) -> Mapping[str, int]: ...  # requests, cache_hits, retries, by error kind
    def close(self) -> None: ...

# sources/html_text.py
def html_to_text(html: str, max_chars: int) -> str: ...   # bs4 + lxml; drops script, style, nav, header,
                                                          # footer, form; blocks become lines; "• " for li
def main_text(html: str, max_chars: int) -> str: ...      # the <main> or <article> element, else the body

# sources/base.py   (contract types for the adapters, Lead owns the file)
class HttpGetter(Protocol):
    def get(self, url: str, *, accept: str = "*/*",
            stay: Callable[[str], bool] | None = None) -> FetchResult: ...
    # stay: "may this URL be requested as part of this feed read?", asked once per hop (the first
    # URL too) after the denylist and not-read checks, before DNS, robots.txt and the request (and
    # on the final URL of a cached answer). A no raises OffFeedRedirect and the hop is never sent.
class OffFeedRedirect(FetchError): host: str   # kind "board_not_found"; host of the refused hop only
ProbeStatus = Literal["found", "empty", "not_found", "unsure"]
class FeedProbe(_Frozen):                      # what one probe learned; short values, never page text
    system: AtsKind; token: str; region: Region = "global"; status: ProbeStatus
    job_count: int | None; more: bool          # more: job_count is only a lower bound (one page read)
    board_name: str | None                     # the board's own name when the feed gives one (200 chars)
    sample_titles: list[str]                   # at most 3, each cut to 120 characters
    board_url: str | None                      # the public board page, for the owner to open by hand
    error_kind: ErrorKind | None
class FeedAdapter(Source, Protocol):           # a Source that can also read one job and probe a token
    def fetch_one(self, token: str, job_id: str, client: HttpGetter, *,
                  region: Region = "global", company_name: str | None = None) -> RawJob | None: ...
    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe: ...
UrlParts = tuple[str, list[str], dict[str, list[str]]]   # host, path segments, query
@dataclass(frozen=True)
class AdapterInfo:                             # everything the rest of the code knows about one adapter
    kind: AtsKind; label: str                  # "pinpoint", "Pinpoint"
    make: Callable[[SourcesConfig, Callable[[str], bool]], FeedAdapter]
    board_from_url: Callable[[UrlParts], DetectedBoard | None]          # a board page or API link
    job_from_url: Callable[[UrlParts], tuple[str, str, Region] | None]  # (token, job id, region)
    is_feed_url: Callable[[str, str], bool]                             # (host, path) -> feed size limit
    board_page_url: Callable[[str, Region], str]                        # human board link
    candidates: Callable[[str], list[str]]                              # slug -> tokens to probe, best first

# sources/urls.py   (pure URL helpers, moved out of detect.py so adapters need not import it)
def split_url(url: str) -> UrlParts | None: ...
def ascii_host(host: str) -> str: ...
def first_segment(segments: list[str]) -> str | None: ...
TOKEN_RE; JOB_ID_RE; RESERVED_FIRST_SEGMENTS

# sources/greenhouse.py, lever.py, ashby.py, pinpoint.py, teamtailor.py, workable.py   (one class per hiring system)
class GreenhouseSource:                        # implements FeedAdapter; kind = "greenhouse"
    def __init__(self, cfg: SourcesConfig) -> None: ...
    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult: ...
    def fetch_one(self, token: str, job_id: str, client: HttpGetter, *,
                  region: Region = "global", company_name: str | None = None) -> RawJob | None: ...   # for manual links
    def probe(self, token: str, client: HttpGetter, *, region: Region = "global") -> FeedProbe: ...   # the feed check
INFO: Final = AdapterInfo(...)                 # each module ends with its one INFO; its host rules live next to its reader
# LeverSource, AshbySource, PinpointSource, TeamtailorSource and WorkableSource have the same members.
# Import rule (no loops): an adapter module imports only base, urls, html_text, pipeline.config, the
# standard library, pydantic and lxml. Never detect, http, registry, careers_page or adapters (a test checks it).

# sources/adapters.py   (the one list of hiring systems)
ADAPTERS: Final[tuple[AdapterInfo, ...]] = (greenhouse.INFO, lever.INFO, ashby.INFO,
                                            pinpoint.INFO, teamtailor.INFO, workable.INFO)
BY_KIND: Final[dict[AtsKind, AdapterInfo]]   # kind -> INFO, in registry order (the feed routes use it)
def is_feed_url(url: str) -> bool: ...         # any INFO.is_feed_url says yes
# detect, http (the feed size limit) and the registry read ADAPTERS when they run, not at import.
# {i.kind for i in ADAPTERS} == set(ATS_KINDS) (a test checks it). Adding a system: one module with its
# INFO, its tests and fixtures, one word in each Literal of base.py, one line here, one word in
# source_priority and one line in the feeds section of config/sources.yaml (new kinds start false, false).

# sources/registry.py
def build_sources(cfg: SourcesConfig, title_matches: Callable[[str], bool]) -> dict[SourceKind, Source]: ...
    # one adapter per ADAPTERS entry (info.make) + careers_page; the pipeline passes pipeline.intake.role_family(...) is not None
def feed_adapters(sources: Mapping[SourceKind, Source]) -> dict[AtsKind, FeedAdapter]: ...
    # the adapters of build_sources, in registry order (for manual add)

# sources/detect.py
def detect_board(page_url: str, html: str) -> DetectedBoard | None: ...   # loops over ADAPTERS
def board_from_job_url(url: str) -> tuple[AtsKind, str, str, Region] | None: ...   # (kind, token, job id, region)
JS_ONLY: Final = frozenset({"phenom", "oraclecloud", "eightfold", "turbohire"})
    # job lists loaded by JavaScript (ADR-005). Named, not added to the not-read list: the careers page is still read.

# sources/jsonld.py
def job_postings(html: str, page_url: str) -> list[dict[str, Any]]: ...   # every JobPosting object, also in
                                                                          # @graph and lists; bad JSON skipped

# sources/careers_page.py
class CareersPageSource:                       # implements Source; kind = "careers_page"
    def __init__(self, cfg: SourcesConfig, adapters: Mapping[AtsKind, FeedAdapter],
                 title_matches: Callable[[str], bool]) -> None: ...   # sources/ never imports pipeline/
    def fetch(self, spec: CompanySpec, client: HttpGetter) -> SourceResult: ...

# sources/manual.py   (source E: fetch and read only; storing is done by pipeline/store.py)
def raw_job_from_url(url: str, client: HttpGetter, cfg: SourcesConfig,
                     adapters: Mapping[AtsKind, FeedAdapter]) -> RawJob: ...   # raises ManualAddError(kind)
def raw_job_from_text(title: str, company: str, text: str, location: str, url: str | None,
                      cfg: SourcesConfig) -> RawJob: ...
class ManualAddError(Exception): kind: ErrorKind

# pipeline/normalise.py   (plain functions, no database)
def normalise_title(title: str) -> str: ...
def normalise_company(name: str) -> str: ...
def level_tokens(title: str) -> frozenset[str]: ...
def parse_location(raw: str, hint: Workplace, cfg: LocationsConfig) -> LocationInfo: ...
class LocationInfo(BaseModel): cities: list[str]; country: Literal["IN", "other", "unknown"]
                               workplace: Workplace; tier: Literal[1, 2, 3] | None
def content_hash(job: RawJob) -> str: ...      # sha256 of title, location_raw, apply_url, description_text

# pipeline/intake.py
def role_family(title: str, cfg: RolesConfig) -> str | None: ...
def intake_decision(job: RawJob, loc: LocationInfo, cfg: RolesConfig) -> Literal["keep", "skip_role", "skip_location"]: ...

# pipeline/dedupe.py   (senior-engineer)
class Match(BaseModel): job_id: int | None; reason: Literal["same_source_id", "same_url", "similar", "new"]
def find_match(session: Session, user_id: int, job: RawJob, norm: NormalisedJob, cfg: DedupeConfig) -> Match: ...

# pipeline/store.py   (senior-engineer)
def upsert_job(session: Session, user_id: int, job: RawJob, norm: NormalisedJob, match: Match,
               company_id: int | None, cfg: SourcesConfig, now: datetime) -> UpsertOutcome: ...
    # UpsertOutcome = "new" | "updated" | "unchanged" | "merged" | "reopened"
def count_misses(session: Session, user_id: int, kind: SourceKind, source_key: str,
                 seen_ids: set[str], cfg: JobsConfig, now: datetime) -> int: ...   # returns jobs closed
# NormalisedJob = title, company, family, location (LocationInfo), canonical_url, content_hash

# pipeline/companies.py
def sync_seeds(session: Session, user_id: int, seeds: CompaniesFile) -> int: ...   # new slugs only
def company_spec(company: Company) -> CompanySpec: ...
def record_check(company: Company, result: SourceResult, now: datetime) -> None: ...

# pipeline/run.py
class RunInProgress(Exception): ...
def start_run(session: Session, user_id: int, trigger: Trigger, dry_run: bool,
              only: Sequence[str] | None, now: datetime) -> PipelineRun: ...   # raises RunInProgress
def execute_run(run_id: int, session_factory: Callable[[], Session], cfg: PipelineConfig,
                client: HttpGetter, clock: Clock) -> RunSummary: ...      # never raises; finishes the row
def run_pipeline(...) -> RunSummary: ...       # start_run + execute_run, for the CLI
def finish_lock_run(session: Session, run: PipelineRun, now: datetime,
                    status: LockStatus = "ok") -> None: ...
    # finishes a dry run row that start_run took only as the run lock (feed check, confirm, seed-fixes --apply)

# pipeline/feed_finder.py   (the one "try a slug on the official feeds" service; the Company Finder reuses it)
def find_feeds(slug: str, infos: Sequence[AdapterInfo], adapters: Mapping[AtsKind, FeedAdapter],
               client: CountingGetter, cfg: FinderConfig, *, clock: Clock,
               hint: str | None = None, skip: Collection[tuple[str, str]] = ()) -> list[FinderProbe]: ...
    # never raises, stores nothing; stops at the first "found"; at most finder.max_probes (12) probes
def confirm_feed(session: Session, company: Company, probe: FeedProbe,
                 feeds: Mapping[AtsKind, FeedRule]) -> ConfirmResult: ...   # raises FeedNotConfirmable
def feed_hint(ats: str | None, detected_system: str | None) -> AtsKind | None: ...
def finder_http_config(cfg: SourcesConfig) -> HttpConfig: ...   # http with finder.max_redirects, max_retries, request_timeout_seconds
def confirm_http_config(cfg: SourcesConfig) -> HttpConfig: ...  # the same with cache_ttl_minutes 0 (the confirm's fresh probe)
class FinderProbe(FeedProbe): note: str | None   # "moved to {host}", "request limit" or "time limit"
@dataclass(frozen=True)
class ConfirmResult: old_open_jobs: int; may_close: bool

# pipeline/seed_fixes.py   (compare-and-set fixes to seed rows; no network)
def load_seed_fixes() -> SeedFixesFile: ...    # config/seed_fixes.yaml; errors name the file, never its content
def plan(session: Session, user_id: int, fixes: Sequence[SeedFix]) -> list[PlannedFix]: ...   # writes nothing
def apply(session: Session, planned: Sequence[PlannedFix]) -> int: ...   # flushes; the caller commits
# FixStatus = "apply" | "done" | "owner_changed" | "removed" | "missing"

# pipeline/scheduler.py
def build_scheduler(cfg: ScheduleConfig, start: Callable[[Trigger], None]) -> BackgroundScheduler: ...
def catch_up_due(last_started: datetime | None, now: datetime, cfg: ScheduleConfig) -> bool: ...
```

Rules for the modules:

- **One network door.** Only `sources/http.py` may import `httpx` inside `sources/` and `pipeline/`. Adapters, the careers reader and manual add take an `HttpGetter`. A test scans the imports.
- **Adapters read only the official, documented feeds** (ADR-012):
  - Greenhouse: `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`. The `content` field is HTML with escaped entities: unescape, then `html_to_text`. One job: `/v1/boards/{token}/jobs/{id}?content=true`. 404 means `board_not_found`.
  - Lever: `GET https://api.lever.co/v0/postings/{site}?mode=json&skip={n}&limit={lever_page_size}` (`api.eu.lever.co` when `ats_region` is `eu`). Page until a page has fewer than `limit` items. More than `max_list_pages` pages: `complete=False`. One job: `/v0/postings/{site}/{id}?mode=json`. Text = `descriptionPlain` + each list (`text` and its `content` as text) + `additionalPlain`. `workplaceType` gives the workplace hint. `createdAt` is milliseconds since 1970.
  - Ashby: `GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=false`. Keep only `isListed` true. `isRemote` and `workplaceType` give the hint. Location = `location` plus each `secondaryLocations[].location`. One job: read the board and pick the id.
  - Pinpoint (2026-12-23): `GET https://{token}.pinpointhq.com/postings.json`. The token is the subdomain (`^[a-z0-9][a-z0-9-]{0,62}$`; `www`, `app`, `api`, `developers`, `help`, `support`, `status` are never tokens). `external_id` is the posting `id`. No posted date. A `deadline_at` in the past is skipped and counted in `skipped_expired`. One job: read the feed once and pick the posting whose `path` or `url` ends with `/postings/{uuid}`. Detection: `{sub}.pinpointhq.com` with any path is a board; a link to a reserved host such as `www.pinpointhq.com` only names the system `pinpoint`, with no token, like the Teamtailor and Workable vendor hosts (2026-12-24).
  - Teamtailor (2026-12-23): `GET https://{host}/jobs.rss?per_page={teamtailor_page_size}&offset={n}`. The token is the careers host (`acme.teamtailor.com`, or a custom domain such as `jobs.acme.com` set by hand). Never the REST API. The XML is refused (`schema`) before any parsing when the raw bytes hold a `<!DOCTYPE` or `<!ENTITY` anywhere, a NUL byte, or a declared encoding that is not ASCII-compatible (such an encoding could hide a DOCTYPE); then lxml with entities, DTDs and network off. `external_id` is the numeric job id from `guid` or `link` (`/jobs/{digits}-`), never the raw guid. Paging stops at a short page, at `max_list_pages`, or at the first page that repeats an id. The read is `complete` only when the whole list came in one page; two or more pages store their jobs but are not complete. Items under `/jobs/internal/` are skipped. The final URL must also keep exactly the paging query asked for (`per_page` and `offset`, each once, nothing else, 2026-12-24); a same-host redirect to any other query (such as `?per_page=1`) is refused like another address. Custom domains are not detected; the owner sets them in Edit.
  - Workable (2026-12-23): `GET https://www.workable.com/api/accounts/{token}?details=true`, the documented public endpoint. Its redirect is followed only to the exact path `apply.workable.com/api/v1/widget/accounts/{token}` (same token) and only when that host's robots.txt allows it; we never build that URL ourselves. `external_id` is `shortcode` (`^[A-Za-z0-9]{4,32}$`). `posted_at` is `published_on`, else `created_at`. Detection: `apply.workable.com/{account}/...` and `www.workable.com/api/accounts/{account}`; the old `{account}.workable.com` pattern is not used. The job link (2026-12-24) is `url`, else `shortlink`, only when it is https on `apply.workable.com` (no port, no user); a link on any other host is never stored and the job gets `https://apply.workable.com/j/{shortcode}`, the form of the real feed; `application_url` on another host is dropped.
  - Rules for Pinpoint, Teamtailor and Workable: every request passes the adapter's `stay` (exact host and path of this token's feed), so a redirect off the feed is never sent and gives `board_not_found`, `complete=False`, nothing stored. Then the final URL must be exactly this token's feed address, else the same result. A redirect to Workday, SmartRecruiters, Keka or Darwinbox gives `not_read_system` with the system named. An entry whose id cannot be read, or two entries with one id, make the read incomplete. Never build an apply link; never request `RawJob.url`.
  - **Feed rules** (`feeds` in `config/sources.yaml`, one `FeedRule` per hiring system): `empty_is_proof: false` means an empty, well-formed answer never counts a miss for an old source; with no open source under that key the company gets `needs_manual_check` (`no_jobs_found`), and a delegated empty read saves no board; and a read with 0 jobs while 3 or more are open under the key is not complete for closing. `may_close: false` means a read of that kind closes nothing at all (neither its own key nor old sources); `run._may_count_misses` checks it before `store.complete_for_closing`. Greenhouse, Lever and Ashby are (true, true); Pinpoint, Teamtailor and Workable are (false, false) until the Lead reads the owner-approved samples. Their jobs are still found, stored and scored.
  - Vendor JSON is validated with Pydantic models of the documented fields (unknown fields ignored). A wrong top-level shape gives `schema` and `complete=False`. A single bad entry is counted in `skipped_invalid`, and its id (if readable) still goes into `seen_external_ids`.
  - `posted_at` only when the feed states a publish or create time (Greenhouse `first_published` if present, Lever `createdAt`, Ashby `publishedAt`, Teamtailor `pubDate`, Workable `published_on` else `created_at`; Pinpoint has none). Never use an update time as the posted date.
  - `external_id` is the id from the feed as a string. `source_key` is the token, site or board name, lower-cased.
- **Careers page reader** (source B, ADR-005: no browser), in this order:
  1. GET the careers URL (`accept: text/html`).
  2. `detect_board` on the final URL and the HTML (links, iframes, scripts). A board of a system we read (any `ADAPTERS` kind) found: call that adapter with the token and return its result, with `detected` set. One board per page (2026-12-23): only a page whose board links name exactly one distinct (system, token, region) delegates; tokens are compared without case, so one board in two spellings is one board. When the page links two or more different boards, `detect_board` returns the first system with no token, so nothing is delegated or saved and the page is read as a page. A board with a token is delegated before the not-read link check. The pipeline saves the board on the company, so later runs use the adapter directly. Another system found (workday, smartrecruiters, ...): put it in `detected` and go on.
  3. JSON-LD `JobPosting` objects on the page: each becomes a `RawJob` (`external_id` = `identifier.value`, else the canonical URL). A `validThrough` date in the past is skipped and counted in `skipped_expired`.
  4. Job links on the page: same registrable domain, path matches `careers_page.job_link_patterns`, and one of the link's texts passes `title_matches` (that text is the title). Links already covered by a posting of step 3 are skipped. Open at most `max_job_pages_per_company` of them; more makes the read incomplete. Each page: JSON-LD if present, else title = link text and text = `main_text`. Steps 3 and 4 both always run (N6).
     Any other link is never opened and never counted: buttons such as "Apply", "Learn more" or "Read more" (N7, changed 2026-12-22) and links naming a job outside the owner's roles (job-word rule removed 2026-12-22). Only role links and postings can make a read complete, so a page with neither keeps a manual-check kind and closes nothing.
  5. Nothing found: `needs_browser` if the visible text is shorter than `min_text_chars`, or if `detected` names a `JS_ONLY` system (Phenom, Oracle Cloud, Eightfold, TurboHire; 2026-12-23) whatever the text length; else `no_jobs_found`. A `JS_ONLY` page keeps the system in `detected` (saved as `detected_system`), is `complete=False` and closes nothing; with no job links found, the careers page is its only request (robots.txt aside). A not-read link on the same page still wins (`not_read_system`). A careers URL, redirect hop, final page or job page on a system we do not read (Workday, SmartRecruiters, Keka, Darwinbox) gives `not_read_system` with the system and link, and is never complete.
  - `complete` is True only when steps 3 and 4 both finished without error and within the page limit. If the result has 0 jobs while this company had 3 or more open careers-page jobs, the pipeline treats it as incomplete (a page redesign must not close everything).
- **Manual add** (source E): `raw_job_from_url` refuses denied domains (`denied_domain`, the API tells the owner to paste the text instead). A job URL of any system we read (`board_from_job_url`: Greenhouse, Lever, Ashby, Pinpoint `{sub}.pinpointhq.com/[locale/]postings/{uuid}`, Teamtailor `{sub}.teamtailor.com/jobs/{digits}-{slug}`, Workable `apply.workable.com/{account}/j/{shortcode}`) is read through that adapter's `fetch_one`. Any other page: JSON-LD `JobPosting`, else `og:title` or `<title>` plus `main_text`. If no title can be found: `no_jobs_found`. `raw_job_from_text` needs a title, a company and at least 200 characters of text. Its `external_id` is the sha256 of the URL if given, else of the text. Manual jobs skip the intake filter (the owner chose them) and are never closed by a run.
- **Normalising:**
  - `normalise_title`: NFKC, lower case, `&` to `and`, punctuation to spaces, drop requisition codes (`(R-12345)`, `[JR123]`, `#123`), drop a trailing `- <known city>` or `(<known city>)`, collapse spaces.
  - `normalise_company`: NFKC, lower case, drop legal suffixes at the end only (`private limited`, `pvt ltd`, `pvt`, `ltd`, `limited`, `inc`, `llc`, `llp`, `plc`, `gmbh`, `corp`, `corporation`, `co`), drop punctuation, collapse spaces. Never drop real words such as `technologies`, `labs` or `india`.
  - `level_tokens`: the words `intern`, `trainee`, `junior`, `jr`, `associate`, `senior`, `sr`, `lead`, `staff`, `principal`, `manager`, `director`, `head`, and roman or plain numbers (`i`, `ii`, `iii`, `iv`, `1`, `2`, `3`, ...) found in the title.
  - `parse_location`: split on `;`, `|`, `/`, ` or `, `•` and new lines. Find cities by their aliases (whole words), India markers, foreign markers, remote and hybrid words. `country` is `IN` if any Indian city or India marker is found, else `other` if a foreign marker is found, else `unknown`. `workplace`: the feed hint if it is not `unknown`, else hybrid word, else remote word, else `onsite` if a city was found, else `unknown`. `tier`: 1 if any tier-1 city; else 2 if any tier-2 city, or remote with country `IN`; else 3 if country `IN`; else None.
- **Intake** (ADR-013): keep a job only if `role_family` finds a family (an include phrase as whole words in the normalised title, no exclude phrase of that family, no `exclude_titles` word) AND the location is not clearly outside India (`skip_location` only when country is `other`). Skipped jobs are counted, not stored, but their ids still count as seen.
- **Duplicates** (ADR-013), `find_match` in this order:
  1. a `job_sources` row with the same (user, kind, source key, external id): `same_source_id`;
  2. an open job, or one closed in the last `posted_window_days`, with the same `canonical_url` as the posting URL or the apply URL: `same_url`;
  3. a job with the same company (same `company_id` when both have one, else equal `normalise_company`), `token_sort_ratio` of the normalised titles at least `dedupe.title_similarity`, equal `level_tokens`, compatible locations (city sets overlap, or one of them has no city), and posted dates (when both are known) within `posted_window_days`: `similar`. Best score wins; a tie goes to the lowest job id.
  4. otherwise `new`.
  - Never merge two different companies. Never merge different levels ("Data Scientist I" and "Data Scientist II" stay two jobs).
- **Storing and closing:**
  - A job shows the text of its highest-priority open source (`jobs.source_priority`); a tie goes to the most recently seen.
  - `updated` when the content hash of the chosen source changes. `reopened` when a closed source is seen again.
  - `count_misses` runs only when `result.complete` is True. Each open source of that (kind, source key) not in `seen_ids` gets `missing_count + 1`. At `jobs.close_after_misses` it is closed. A seen source gets `missing_count = 0`. A job is open while any of its sources is open. Manual sources are never counted.
  - A failed or incomplete read never closes anything.
  - **Old sources after a switch** (ADR-013 point 3): a source read by a run keeps `meta.read_for` = the company id it was read for. After each complete read of the company's current source, its open sources under an older key with that mark count a miss. A paste (manual add, no company id) never sets the mark and drops it from a source it touches, so a job the owner pasted again is never closed as an old source; the next run read sets the mark again. A pasted link of a system we read always reopens its job (no `source_id_conflict` for a paste). Changed 2026-12-22 (B8-g).
- **Feed check** ("find this company's feed", ADR-012 point 8, 2026-12-23). For one company, `find_feeds` tries its slug on each official feed and shows the owner what each answered. Order: the system the row hints at (`ats` or `detected_system` equal to a feed kind), then registry order. Tokens per system: `INFO.candidates(slug)`, the slug and then the slug without hyphens (Teamtailor: `{slug}.teamtailor.com`), at most `finder.candidates_per_system`. Each probe is the cheapest official call of that system, through the polite client. Status: `found` (in shape, at least one job), `empty` (in shape, no jobs; never confirmable), `not_found` (a 404 only, on the feed's own host), `unsure` (anything else: robots.txt, 403, 429, 5xx, time-out, `schema`; a redirect off the feed, which is never requested, gives `board_not_found` with the note "moved to {host}"; the request limit and the time limit give the note "request limit" or "time limit" and no error kind). The note is `FinderProbe.note`, in `pipeline/feed_finder.py`. It stops at the first `found`; "Look further" repeats the check with `skip`. Limits per press: at most `finder.max_probes` (12) probes, at most `finder.max_requests` requests (robots.txt and redirects included), and no hop starts after `finder.max_seconds`; the finder's client has `finder.max_redirects`, no retries and its own time-out `finder.request_timeout_seconds`. The request cap and the deadline are checked before every hop, not once per probe: the finder hands the client a guarded `stay`. Greenhouse, Lever and Ashby pass no `stay` of their own, so inside the finder (2026-12-24) that guard lets their probe hop only on the host it asked for and only to an address their `is_feed_url` names: any other hop is refused unsent (no request, no robots.txt read, so no body of another host is read) and the probe is `unsure` with `board_not_found` and "moved to {host}"; and any probe whose answer came from another host than the one asked is `unsure` "moved to {host}", never `found` or `empty`, unless the adapter's own `stay` allowed the hop onto another of its system's feed addresses (Workable's hop to `apply.workable.com`). Runs are unchanged. One hop can cost at most `(max_redirects + 2) * (max_retries + 1)` = 4 requests, because a robots.txt read can itself be redirected. When `used + 4 > finder.max_requests` (`used` is the client's `stats()["requests"]` since the press began) the hop is refused, nothing is sent for it, and the probe is `unsure` with "request limit"; the probes not started yet are listed the same way. The deadline (2026-12-24) uses the same per-hop check: once `finder.max_seconds` have passed, no hop starts; the probe is `unsure` with "time limit" and every later probe is "time limit" with no request. So a press ends within `max_seconds` plus the time of the one hop that was going. One hop is at most 4 requests, each after the domain's gap (at most `max(http.min_gap_seconds, http.max_crawl_delay_seconds)`) and each at most 8 times `finder.request_timeout_seconds` (connection, TLS, send, first answer bytes, and the body cut after 3 time-outs plus one read) while the server answers each step within the time-out: with the shipped config one hop is at most 4 x (30 + 80) = 440 s, a press at most 500 s; a usual hop takes a few seconds. Not bounded by config: the DNS look-up, and a server that sends its header lines byte by byte. A normal press is 12 probes and about 24 requests. A hit is only a suggestion: a token is just a name. Nothing is saved until the owner presses "Use this board". Letter case (2026-12-24): Pinpoint, Teamtailor and Workable lower-case the token (their names are not case sensitive), and the finder compares a probe's token with the planned one, and `skip` with the plan, without letter case; a probe keeps the adapter's form, so a board posted as "KestrelLabs" is found, confirmed and stored as "kestrellabs".
- **Confirm a feed**: the confirm route probes again exactly the posted (system, token) (it never trusts the browser's copy); a token the adapter's rule refuses gives `bad_url` and no request. That probe reads the board as it is now (2026-12-24): its client is the finder's with `cache_ttl_minutes: 0` (`confirm_http_config`), so no page comes from the page cache (a request that the cache can make conditional may get a 304, the server's own word that the board did not change). robots.txt, its cache, the 2-second gap, the request cap and the lock apply as for every read; with robots.txt cached by the find press a confirm makes 1 or 2 requests (2 for Greenhouse and Workable). A Teamtailor board is taken only in the form the finder probes, `{name}.teamtailor.com` in any letter case; any other host is 422 "This board name is not valid for this hiring system." with no request (a custom Teamtailor host comes only through careers-page detection or Edit). `confirm_feed` refuses (`FeedNotConfirmable`) unless the status is `found` with at least one job, so an empty, not found or unsure probe is refused alike (an empty wrong board would close real careers-page jobs), then writes only `ats`, `ats_token`, `ats_region`, `check_status = unverified` and `last_error_kind = None`. It never touches jobs or job sources and closes nothing. After a switch to Greenhouse, Lever or Ashby, old careers-page sources close by the old-sources rule above, after 2 complete reads of the new feed in which their job is not seen. After a switch to Pinpoint, Teamtailor or Workable nothing closes while that kind's `may_close` is false.
- **Run lock**: the feed check, its confirm and `seed-fixes --apply` each take the run lock with `start_run(..., dry_run=True, ..., stale_minutes=run.stale_minutes)` before their first request or write, and end the row with `finish_lock_run` in `finally`; an unexpected error ends it `failed` (the routes and the CLI `find-feeds` alike, 2026-12-24). Every lock taker passes `run.stale_minutes` from config; `start_run` has no age in code (left out, it reads `run.stale_minutes` from `config/sources.yaml`). In the routes a failure to finish the lock row never changes the answer: it is logged by exception type, and the row is abandoned after `run.stale_minutes`. The app routes use trigger `manual` with `only` = the slug; the CLI uses trigger `cli`. So no run and no second press fetches at the same time, and each press leaves one finished dry run row.
- **Seed fixes** (`config/seed_fixes.yaml`, no migration). Seed sync never changes a row, so a fixed seed link needs its own path. Each fix names `slug`, `field` (`careers_url`, `ats` or `ats_token`), `was`, `now` and `why`. `plan` gives each fix a status: `apply` (an `origin = seed` row whose field still equals `was`), `done` (already `now`), `owner_changed` (any other value: never touched), `removed` (the company is removed: never touched), `missing` (no such row). `apply` writes only `apply` rows and checks the value again at write time. It resets `check_status`, `last_error_kind` and `detected_system` only for a link or token change, or an `ats` change where the old or new value is a system we read; a note-only `ats` rename (oracle -> oraclecloud) keeps `detected_system`. Never touches jobs or job sources. `config/companies.yaml` holds the `now` values too, so a fresh install is right.
- **Company check status** after each fetch (never in a dry run): complete read: `verified`. Error kind in `MANUAL_CHECK_KINDS`: `needs_manual_check`. Other errors: `failed`. `last_checked_at` and `last_error_kind` are set every time. `unverified` only before the first check.
- **Runs:**
  - `start_run` refuses a second run while a row with status `running` has a heartbeat newer than `run.stale_minutes` (`RunInProgress`, API 409). Older running rows become `abandoned`. A partial unique index allows at most one `running` row per user.
  - `execute_run` writes a heartbeat after each company and stops starting new companies after `run.max_minutes`.
  - Dry run: every company is processed inside a savepoint that is rolled back, so only the run row is written. Counts are still real.
  - Status: `ok` (no errors), `partial` (some companies failed), `failed` (no company succeeded, or an error outside the company loop).
  - Log lines: one per company (slug, kind, counts, error kind) and one summary line. Never page text.
- **Scheduler:** APScheduler `BackgroundScheduler` inside the API process, started in the app lifespan when `Settings.scheduler_enabled` (env `JH_SCHEDULER_ENABLED`, default true; tests set it false) and `schedule.enabled`. One cron job at `schedule.daily_time` in `schedule.timezone`, `max_instances=1`, `coalesce=True`, `misfire_grace_time=3600`. Catch-up: at start, if `catch_up_on_start` and no run started since today's run time and the time has passed, start one run after `startup_delay_seconds`. Runs execute in one worker thread owned by the app (`app.state.runner`), never in the request thread.

Polite client rules (ADR-012, all tested with a fake clock and `respx`):

- Only `http` and `https`. The host must be public: no `localhost`, no private, loopback, link-local or reserved address, also after DNS. Checked for every redirect hop.
- Denied domains are refused before any request, also on every redirect hop.
- robots.txt is read once per scheme and host per run (through the same client, rate limit and cache), and kept on disk for `robots_cache_hours`. The `robots_agent` token is matched. A disallowed path raises `robots_disallowed` before any request to it.
- At most one request every `max(min_gap_seconds, crawl delay)` seconds per registrable domain, counting robots.txt fetches, redirects and retries. A crawl delay above `max_crawl_delay_seconds` gives `crawl_delay_too_long`.
- Every request sends the configured `User-Agent`, never cookies (the cookie jar is cleared after each response) and never an auth header.
- Cache under `data/cache/http/`: a URL fetched within `cache_ttl_minutes` is served from the cache with no request. After that, a request with `If-None-Match` / `If-Modified-Since` when the cache has them; 304 serves the cached body.
- 429, 5xx, time-outs and network errors are retried up to `max_retries` times, waiting `Retry-After` (capped at `max_backoff_seconds`) or `backoff_seconds * 2^attempt`. 401 and 403 give `login_required` and the domain is not asked again in this run. After `host_failure_limit` failures in a row, the domain gives `host_circuit_open` for the rest of the run.
- The body is read in chunks and stopped above `max_response_mb` (`too_large`). The official feeds get `max_feed_mb` instead, per hop: when `adapters.is_feed_url(hop)` says yes, or when the read passed a `stay` rule (a plain `feed_read` flag; `stay` is not asked again for this), so a Teamtailor custom domain gets it, but a careers page hop to some site's `/jobs.rss` keeps the page limit. robots.txt never gets the feed limit.
- A caller's `stay` is asked exactly once per hop, hop 0 included, after the denylist and not-read checks and before DNS, robots.txt and the request (a cache hit asks it once more, on the cached final URL). A no raises `OffFeedRedirect`; that hop and its robots.txt are never requested. `stay=None` (careers pages, Greenhouse, Lever, Ashby) keeps the old behaviour.
- Registrable domain: the last two labels of the host, or the last three when the second-last label is one of `co`, `com`, `net`, `org`, `gov`, `ac`, `edu`, `res`, `gen`, `firm`, `ind` and the last label has two letters (so `x.co.in` -> `x.co.in`, `a.b.example.com` -> `example.com`).
- Logs hold the host, status and error kind only. Never a body, never a query string.

### 12.3 Tables (migration `0003_job_finder`)

All tables have `id`, `user_id`, `created_at`, `updated_at` (section 4). Every `DateTime` column, old and new, uses the `UTCDateTime` column type from `db/base.py`: it refuses naive datetimes on write and returns aware UTC datetimes on read, also on SQLite.

| Table | Columns |
|---|---|
| `companies` | `name`, `slug` (unique per user), `careers_url` (nullable), `ats` (nullable), `ats_token` (nullable), `ats_region` (`global`/`eu`), `category` (nullable), `cities` (JSON list), `origin` (`seed`/`owner`), `watch` (`active`/`paused`/`removed`), `check_status` (`unverified`/`verified`/`needs_manual_check`/`failed`), `last_checked_at` (nullable), `last_error_kind` (nullable), `detected_system` (nullable) |
| `jobs` | `company_id` (nullable FK), `title`, `company_name`, `norm_title` (index), `norm_company` (index), `role_family` (nullable), `location_raw`, `cities` (JSON list), `country`, `workplace`, `location_tier` (nullable), `url`, `apply_url` (nullable), `canonical_url` (index), `description_text` (Text), `content_hash`, `posted_at` (nullable), `first_seen_at`, `last_seen_at`, `status` (`open`/`closed`, index), `closed_at` (nullable), `primary_source_kind` |
| `job_sources` | `job_id` (FK, index), `source_kind`, `source_key`, `external_id`, `url`, `canonical_url` (index), `first_seen_at`, `last_seen_at`, `missing_count` (default 0), `closed_at` (nullable), `meta` (JSON: departments, employment type, workplace hint). Unique on (`user_id`, `source_kind`, `source_key`, `external_id`) |
| `pipeline_runs` | `trigger` (`schedule`/`manual`/`cli`), `dry_run`, `status` (`running`/`ok`/`partial`/`failed`/`abandoned`), `started_at`, `heartbeat_at`, `finished_at` (nullable), `duration_ms` (nullable), `only` (JSON list, nullable), `totals` (JSON), `by_source` (JSON), `companies` (JSON list of per-company lines), `errors` (JSON list), `llm_calls`, `cost_inr` (Float, default 0). Partial unique index `uq_pipeline_runs_one_running_per_user` on `user_id` where `status = 'running'` |

String lengths: `url`, `apply_url`, `canonical_url`, `careers_url` 1000; `title`, `norm_title` 300; names 200; codes 40.
Seeds are inserted with `origin = seed` and `check_status = unverified`. A seed is never inserted again once its slug exists (also when the owner removed it), and seed sync never changes an existing row.

### 12.4 Config files

- `config/sources.yaml`: written by the Lead (see the file). The loader rejects `min_gap_seconds` below 2. Added 2026-12-23:
  - `http.max_feed_mb` (25, at most 50): the size limit for the official feeds only (`adapters.is_feed_url`, or a read that passed a `stay`). Pages keep `max_response_mb`.
  - `lists.teamtailor_page_size` (100, at most 100): Teamtailor's documented default.
  - `jobs.source_priority`: `[greenhouse, lever, ashby, pinpoint, teamtailor, workable, careers_page, manual]`, each kind exactly once.
  - `feeds` (required): one `{empty_is_proof, may_close}` rule per hiring system (12.2 "Feed rules"). The loader refuses a missing kind, a repeated kind and an unknown key (a typo such as `teamtalor`). A repeated key anywhere in `sources.yaml` is refused too. A new kind starts with both false.
  - `finder` (required): `candidates_per_system` (2, at most 2), `max_seconds` (60, at most 300), `max_requests` (30, at most 40, robots.txt and redirects included), `max_redirects` (2, at most 2), `max_retries` (0, must be 0: the request cap counts on it), `request_timeout_seconds` (10, 1 to 20: the finder's client, each step of a request; it bounds the time of one hop), `sample_titles` (3, at most 3), `max_probes` (12, at most 12: probes per press), `max_slugs` (10, at most 10: companies per `find-feeds` call). A press never refreshes its lock row's heartbeat, so the loader refuses a file whose longest press (`worst_press_seconds` in `pipeline/config.py`: `finder.max_seconds` plus one hop, 500 s with the shipped values) is not shorter than `run.stale_minutes` (2026-12-24).
- `config/roles.yaml`: `families` (keys `data_scientist`, `ml_engineer`, `genai_engineer`, `data_analyst`, `data_engineer`), each with `label`, `include` phrases and optional `exclude` phrases, plus `exclude_titles` (for example director, vice president, vp, head of, chief, principal, distinguished, sales, recruiter). Include phrases cover the master prompt section 4 roles "and related", for example: data scientist, data science, decision scientist, applied scientist, machine learning, ml engineer, mlops, ai engineer, ai ml, deep learning, computer vision, nlp, genai, generative ai, llm, prompt engineer, data analyst, business analyst, product analyst, analytics, business intelligence, bi developer, data engineer, analytics engineer, etl, big data, data platform. A test holds at least 60 made-up titles with the expected family or skip.
- `config/locations.yaml`: `tier1` (Ahmedabad, Gandhinagar, GIFT City, Pune, Bangalore), `tier2` (Hyderabad), `aliases` (for example Bangalore: bangalore, bengaluru, blr; GIFT City: gift city, gift-city, giftcity; Gurgaon: gurgaon, gurugram; and the other cities used in companies.yaml), `india_markers` (india, the state names), `foreign_markers` (country names and large foreign cities), `remote_words` (remote, work from home, wfh, anywhere), `hybrid_words` (hybrid).
- `config/companies.yaml`: the watchlist seeds (about 150), every one `status: unverified`. The Lead writes it from the seed research. A row with `ats` set to a system we read must have `ats_token` ("ats_token is required for every hiring system we read").
- `config/seed_fixes.yaml` (Lead, 2026-12-23): the list of seed fixes, `{slug, field, was, now, why}` each (12.2 "Seed fixes"). The loader refuses two fixes of the same field of one seed and a fix whose `was` equals `now`. A test checks that every `now` equals the value in `companies.yaml`.

### 12.5 API (Phase 1)

All new routes are under `/api`. Shapes:

```
JobOut        = { id, title, company_name, company_id: int | null, role_family: str | null,
                  location_raw, cities: [str], country: "IN" | "other" | "unknown",
                  workplace: "remote" | "hybrid" | "onsite" | "unknown", location_tier: 1 | 2 | 3 | null,
                  url, apply_url: str | null, posted_at: str | null, first_seen_at, last_seen_at,
                  status: "open" | "closed", closed_at: str | null, source_kinds: [str] }
JobDetailOut  = JobOut + { description_text: str, sources: [SourceOut] }
SourceOut     = { kind, source_key, url, first_seen_at, last_seen_at, closed_at: str | null }
JobPage       = { items: [JobOut], total: int, page: int, page_size: int }
ManualJobIn   = { url: str }  or  { title: str, company: str, text: str, location?: str, url?: str }
ManualJobOut  = JobDetailOut + { merged: bool }
CompanyOut    = { id, name, slug, careers_url: str | null, ats: str | null, ats_token: str | null,
                  ats_region, category: str | null, cities: [str], origin: "seed" | "owner",
                  watch: "active" | "paused" | "removed",
                  check_status: "unverified" | "verified" | "needs_manual_check" | "failed",
                  last_checked_at: str | null, last_error_kind: str | null,
                  detected_system: str | null, open_jobs: int }
CompanyIn     = { name, careers_url?, ats?, ats_token?, ats_region?, category?, cities? }
CompanyPatch  = any fields of CompanyIn, plus watch?
RunCounts     = { companies, companies_ok, companies_needs_check, companies_failed, fetched, kept, skipped_role,
                  skipped_location, skipped_invalid, skipped_expired, new, updated, unchanged,
                  merged, reopened, closed }            (all int)
RunOut        = { id, trigger, dry_run, status, started_at, finished_at: str | null,
                  duration_ms: int | null, only: [str] | null, totals: RunCounts, llm_calls: int,
                  cost_inr: float }
RunDetailOut  = RunOut + { by_source: { <kind>: RunCounts }, companies: [RunCompanyLine], errors: [RunError] }
RunCompanyLine= { slug, kind: str | null, status: "ok" | "needs_check" | "failed" | "skipped", fetched,
                  kept, new, closed, error_kind: str | null, detected: str | null, link: str | null }
RunError      = { slug: str | null, kind: str }      (short codes only, never page text; every code
                  a run writes is listed in pipeline/codes.py, every_kind(), and has plain words
                  in the frontend's reasons.ts: a page never shows a raw code)
RunStartIn    = { dry_run?: bool, only?: [str] }
MetaOut       = { families: [{ key, label }], cities: [str], source_kinds: [str], categories: [str],
                  ats_kinds: [{ key, label, may_close: bool }] }  (ADAPTERS, in registry order;
                  may_close from sources.yaml feeds, the value confirm-feed answers)
FindFeedIn    = { skip?: [{ system, token }] }        (the boards already tried, never a line that hit the
                  request or time limit, for "Look further";
                  default [], at most 50 items, system one of ats_kinds, token 1 to 200 characters)
FeedProbeOut  = { system, token, region, status: "found" | "empty" | "not_found" | "unsure",
                  job_count: int | null, more: bool, board_name: str | null, sample_titles: [str],
                  board_url: str | null, error_kind: str | null, note: str | null }
FindFeedOut   = { probes: [FeedProbeOut] }
ConfirmFeedIn = { system, token, region?: "global" }  (only "global"; the feed check reads no EU host)
                  (both feed bodies refuse extra fields: 422)
ConfirmFeedOut= CompanyOut + { old_open_jobs: int, may_close: bool }
```

| Method | Path | What it does |
|---|---|---|
| GET | `/api/jobs` | Query: `q` (title or company contains, any case), `status` (`open` default, `closed`, `all`), `source`, `city`, `workplace`, `family`, `company_id`, `page` (from 1), `page_size` (1 to 100, default 25). Newest first (`first_seen_at`). Returns `JobPage`. |
| GET | `/api/jobs/{id}` | `JobDetailOut` or 404 |
| POST | `/api/jobs/manual` | `ManualJobIn` -> 201 `ManualJobOut`. 422 with a plain message per error kind (denied domain: "This site cannot be read by the app. Paste the job text instead.") |
| GET | `/api/companies` | Query: `watch` (default all but `removed`), `check_status`, `q`. List of `CompanyOut`, by name. |
| POST | `/api/companies` | `CompanyIn` -> 201 `CompanyOut` (`origin = owner`, slug made from the name, made unique). 422 for a bad or denied URL. |
| PATCH | `/api/companies/{id}` | `CompanyPatch` -> `CompanyOut`. Removing is `watch = removed` (the row is kept). 404, 422. |
| GET | `/api/runs` | The latest 50 `RunOut`, newest first |
| GET | `/api/runs/{id}` | `RunDetailOut` or 404 |
| POST | `/api/runs` | `RunStartIn` -> 202 `RunOut` (runs in the background). 409 "A run is already in progress." 422 for an unknown slug in `only`. |
| POST | `/api/companies/{id}/find-feed` | `FindFeedIn` -> `FindFeedOut` (2026-12-23). Tries the slug on the official feeds (12.2 "Feed check"), with the page cache as a run uses it. Writes nothing to companies, jobs or job sources; its only write is its own finished dry run row (trigger `manual`, `only` = the slug), one per press. Holds the run lock for the whole press: 409 "A run is already in progress." for a busy worker, a running row or a second press. 404 "Company not found." for another user's company, 422 "This company was removed. Add it back first.", 422 for a bad body, 422 "This board name is not valid for this hiring system." for a Teamtailor `skip` token not in the form `{name}.teamtailor.com` (no request). A failure to finish the lock row keeps the answer (200 with the probes). |
| POST | `/api/companies/{id}/confirm-feed` | `ConfirmFeedIn` -> `ConfirmFeedOut` (2026-12-23). Only after the owner pressed "Use this board". Probes again exactly the posted (system, token), with no page from the cache, then `confirm_feed`, then commits; the lock row is finished (`failed` after an unexpected error, which commits nothing). 404 "Company not found.", 422 "This company was removed. Add it back first.", 422 for a bad body (`region` "eu" included), 422 "This board name is not valid for this hiring system." for a token the adapter's rule refuses or a Teamtailor host not in the form `{name}.teamtailor.com` (no request is made), 409 "A run is already in progress." as for find-feed, 409 "This board lists no jobs, so it cannot be confirmed." unless the fresh probe is `found` with jobs (empty, not found and unsure alike). Writes only the 5 fields of 12.2 "Confirm a feed" (and `updated_at`), never job sources. |
| GET | `/api/meta` | `MetaOut`, from the config files; `ats_kinds` from `ADAPTERS`, each with `may_close` from `sources.yaml` `feeds` |

Both feed routes answer 403 "Missing app header." without `X-JobHunter: 1` and 500 "config/<name>.yaml is missing or invalid." for a broken config file (before the lock, no request).

Every time in a response is ISO 8601 with an offset (`Z` or `+00:00`).

Request safety for all routes (from the Phase 0 QC, needed before Phase 1 adds routes that make the app fetch pages):

- `TrustedHostMiddleware` with `Settings.allowed_hosts` (default `localhost`, `127.0.0.1`, `backend`): any other `Host` header gives 400.
- Every request that is not GET, HEAD or OPTIONS must carry the header `X-JobHunter: 1`, else 403 `{"detail": "Missing app header."}`. A custom header makes the browser ask CORS first, and CORS refuses foreign origins.
- A request whose `Origin` header is present and not in `cors_origins` gets 403.
- `frontend/src/api/client.ts` sends `X-JobHunter: 1` on every request.

Resume routes change (Phase 0 QC item 8): `PUT /api/resume/facts` takes `{ facts, expected_updated_at }`, and `POST /api/resume/confirm` takes `{ expected_updated_at }`. A different `updated_at` gives 409. The UI sends the `updated_at` it loaded.

### 12.6 CLI and task runner

- `python -m jobhunter.cli run-pipeline [--dry-run] [--only slug1,slug2]` runs in the foreground and prints counts per source kind and errors by kind, never page text. Exit code 0 for `ok` or `partial`, 1 for `failed`, 2 when a run is already in progress.
- `python -m jobhunter.cli sync-companies` inserts new seeds and prints how many.
- `python -m jobhunter.cli find-feeds --only slug1,slug2` (2026-12-23) tries 1 to `finder.max_slugs` (10) watchlist companies (slugs comma or space separated) on the official feeds of `ADAPTERS` and prints one line per probe (slug, system, token, status, job count with "+" when it is only a lower bound, board name, and the note or error kind when unsure; never titles). No "all". It writes nothing to companies, jobs or job sources: confirming a board is a click in the app only. It takes the run lock first and leaves one finished dry `cli` run row. One finder client serves the whole call, and `find_feeds` runs once per slug, so the request cap holds per company. Before each company it refreshes the heartbeat of its lock row (`refresh_lock_run`, 2026-12-24), so a call with several slow companies never loses the lock to `run.stale_minutes`. Exit 0 when done, 1 for a config error, a wrong number of slugs or an unknown slug (not on the watchlist, or removed), 2 when a run is already in progress (no request sent).
- `python -m jobhunter.cli seed-fixes [--apply]` (2026-12-23) prints the plan of `config/seed_fixes.yaml`, one line per fix (status, slug, field; no values) and the count per status. Without `--apply` it only reads, needs no lock and writes nothing. With `--apply` it takes the run lock (a dry `cli` run row, with `run.stale_minutes` from `config/sources.yaml`), writes the `apply` fixes and prints how many; a failed apply is rolled back and its lock row ends `failed`. No network. Exit 0 when done, 1 for a bad fixes file (or, with `--apply`, a broken `config/sources.yaml`), 2 for `--apply` while a run is going (nothing written).
- `./jh.ps1 run-pipeline` and `make run-pipeline` pass their extra arguments on.

### 12.7 Screens (frontend)

- `/jobs`: search box, filters (status, source, city, workplace, family from `/api/meta`), cards on a phone and a table on a wide screen, paging. "Add a job" panel with two modes: a link, or pasted text (title, company, location, text, optional link). Errors in plain words.
- `/jobs/:id`: title, company, cities, workplace, tier, posted and first-seen dates, status, the list of sources with "Open posting" links, the apply link, and the description as plain text (`white-space: pre-wrap`, never as HTML). Placeholders: "Score (Phase 2)", "Tailored resume (Phase 3)".
- `/companies`: list with badges for check status and watch, filters, search, open job count, last checked. Actions: pause, resume, remove (with a confirm step), restore, edit (careers link, hiring system, token), "Check now" (`POST /api/runs` with `only: [slug]`, then go to that run). An "Add company" form.
- `/runs` and `/runs/:id`: list of runs (status, trigger, start time shown in India time, duration, totals), "Run now" with a "dry run" box, and the run detail (counts per source, per-company table, errors). While a run is running the page asks again every 3 seconds.
- External links are shown only for `http` and `https` URLs, open in a new tab with `rel="noopener noreferrer"`. No `dangerouslySetInnerHTML` anywhere.

### 12.8 Hardening carried over from the Phase 0 QC

Done in Phase 1, each with a test: request safety (12.5); uvicorn's own loggers get the redacting filter and JSON handler; the `httpx` and `httpcore` loggers stay at WARNING whatever the app level; provider keys that are not printable ASCII count as not configured; resume PDFs with more than 5 pages or more than 200 000 characters of text are refused (code constants next to the 5 MB upload limit); `/docs` and `/openapi.json` are off when `JH_ENV=prod`; 422 answers list field paths and messages only, never the input; the stale-write check of the resume routes (12.5); the LLM daily budget is checked before every attempt; `complete_json` ends with `bad_json` when any provider answered with JSON that failed the schema; `UTCDateTime` for every time column; budget tests use a frozen clock.

### 12.9 Tests for Phase 1

- Tests never use the network: an autouse fixture in `tests/conftest.py` makes any socket connection to a non-loopback address fail the test. HTTP is mocked with `respx` or an `httpx.MockTransport`.
- Hard rule 3 (`tests/hard_rules/test_no_scraping.py`): the client refuses every built-in denied domain and its subdomains (for example `www.linkedin.com`, `in.linkedin.com`, `in.indeed.com`, `indeed.co.in`, `www.naukri.com`), also when a redirect leads there; config can add domains but not remove them; manual add of such a link gives 422 and makes no request; only `sources/http.py` imports `httpx` in `sources/` and `pipeline/`.
- Hard rule 5 (`tests/hard_rules/test_polite_crawling.py`, fake clock): two requests to one registrable domain are at least 2 seconds apart (also two subdomains, robots.txt fetches, redirects and retries); a larger crawl delay is honoured; robots.txt rules are obeyed, including wildcards and the longest match; robots.txt 404 allows, 503 and no answer deny; every request carries the user agent; a cached URL makes no request; 304 serves the cache; 429 waits for `Retry-After`; the circuit opens after `host_failure_limit` failures; the loader rejects `min_gap_seconds` below 2.
- The rules registry lists both new files, and the "pending phase 1" markers for rules 3 and 5 are gone.
- Adapters: fixtures of each feed shaped like the official documentation, with made-up companies; a 404 board; a wrong shape; one bad entry; Lever paging; an empty board.
- Careers pages: fixtures with JSON-LD (single, list, `@graph`, broken JSON), with job links, with an embedded Greenhouse board, a JavaScript-only page, an expired posting.
- Duplicates: an evaluation set `tests/pipeline/dedupe_cases.yaml` with at least 40 labelled pairs (same or different: levels, cities, company suffixes, re-posts, two sources). Target: 0 wrong merges and at least 90 percent of true duplicates found. The test prints both numbers.
- Pipeline: one failing company does not stop the others; an incomplete read never closes; a job closes after two complete reads without it and reopens when it comes back; a dry run writes nothing but the run row; a second run gives `RunInProgress`; seed sync never brings back a removed company; a run with three hiring systems, one careers page and one manual job stores no duplicates.

### 12.10 Done when (master prompt section 12)

A manual run (`./jh.ps1 run-pipeline`) with the real `config/companies.yaml` stores real openings from at least three hiring systems and ten watchlist companies, with no duplicates. Checked by: the run summary; a database query that counts open jobs per source kind and per company; a query that finds no two open jobs with the same canonical URL; and the duplicate checker run over all open jobs, with every pair it reports looked at by hand. This run is the only place where Phase 1 uses the real network.

## 13. Today queue and decisions (built 2026-12-23)

Full contract: `.hallmark/plan/today-swipe-backend.md` (sections 3 to 10, plus its Lead decisions). Summary:

- **Table `tracker_entries`** (migration `0004_tracker_entries`): one row per job the owner decided on. `decision` is `keep` or `skip`; `tracker_status` is `saved` after keep (later Phase 4 statuses), null after skip; `decided_at`, `tracker_status_changed_at`. Unique on (`user_id`, `job_id`); foreign key to `jobs` with no cascade, so a job with a decision can never be deleted.
- **Rules** (`backend/jobhunter/tracker/decisions.py`): `decide` is idempotent, flips keep and skip, refuses an entry past Saved (409) and never touches the job row. `undo` deletes only the entry. A decision follows its job through merge, close and reopen.
- **Queue:** the owner's open, undecided jobs, ordered by `coalesce(location_tier, 4)`, then `first_seen_at` newest first, then `id` newest first. Limits in `config/today.yaml` (`batch_size`, `max_batch`, `snippet_chars`), loaded by `tracker/config.py`.
- **API:** `GET /api/today/queue`, `POST` and `DELETE /api/jobs/{id}/decision`, `GET /api/tracker`, and `decision=keep|skip|none` on `GET /api/jobs`. `JobOut` carries `decision`, `tracker_status`, `decided_at`. Nothing is sent; keep only saves.
- **Guard:** `tests/tracker/test_merge_guard.py` fails if any code deletes a job row or moves a source to another job, except the two reviewed places (the undo delete and the split in `store._move_to_new_job`).
