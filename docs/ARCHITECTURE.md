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
| 3 No scraping of login or forbidden sites | `sources/http.py` denylist of domains | Test that the fetcher refuses those domains |
| 4 No auto form filling | No such code exists. No browser automation dependency. | Test scans dependencies and imports for playwright, selenium, puppeteer |
| 5 Polite crawling | `sources/http.py`: robots.txt, user agent, 2 second gap per domain, cache, backoff | Unit tests with a fake clock |
| 6 Privacy | `.gitignore`, `SecretStr`, redacting logger | Tests: `.gitignore` contains `data/` and `.env`; redaction works; no secrets in tracked files |
| 7 Human approval | Drafts only; every outward action needs a click | Covered by rule 1 test and API tests |
| Owner rule: resume layout (ADR-011) | `tailor/latex_template.py` (reader, plan check, preamble and skeleton checks), `tailor/latex_escape.py` (character rules), `tailor/swaps.py` (term swaps only), `tailor/latex_compile.py` (compile safety, cleanup guard, sandbox probe), `tailor/engine_check.py` (fresh check on every run), `tailor/version_sync.py`, `tailor/layout_check.py`, `tailor/page_gate.py` and `tailor/recovery.py`, all plain code | Phase 3, ADR-011 point 7: real-file tests (engine check, identity render, every reorder, one drop per entry, version sync), layout tests with one thing changed at a time, source, reader, gate, character, swap, loader, buzzword, recovery, hand action, version, compile safety, cleanup, leak, no-fallback and DOCX tests. Gate: `./jh.ps1 test-latex` runs the whole suite in the test stage with `JH_REQUIRE_LATEX=1`; pytest exits with code 0; 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed, 0 deselected; passed `latex` tests equal the number `pytest --collect-only -m latex` lists and are at least `backend/tests/latex_expected_count.txt`; every test in `backend/tests/latex_required.txt` passed. |

## 10. Frontend

- Routes: `/` Today, `/jobs`, `/jobs/:id`, `/tracker`, `/companies`, `/analytics`, `/coach`, `/resume`, `/settings`, `/runs`.
- Phase 0 builds the shell (navigation, layout that works on a phone) and the real **Resume** page. Other pages show "Coming in Phase N".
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
