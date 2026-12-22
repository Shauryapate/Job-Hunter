# Task shortcuts for Linux / macOS / Docker. Same task names as jh.ps1 on Windows.
# Python always runs through uv in the project .venv.

# Port order: the shell, then .env (only lines "NAME=digits"), then the default.
ENV_BACKEND_PORT := $(shell grep -E '^JH_BACKEND_PORT=[0-9]+[[:space:]]*$$' .env 2>/dev/null | head -n 1 | cut -d= -f2 | tr -d '[:space:]')
ENV_FRONTEND_PORT := $(shell grep -E '^JH_FRONTEND_PORT=[0-9]+[[:space:]]*$$' .env 2>/dev/null | head -n 1 | cut -d= -f2 | tr -d '[:space:]')
BACKEND_PORT := $(or $(JH_BACKEND_PORT),$(ENV_BACKEND_PORT),8100)
FRONTEND_PORT := $(or $(JH_FRONTEND_PORT),$(ENV_FRONTEND_PORT),8180)
UV := PYTHONPATH=backend UV_LINK_MODE=copy PYTHONUTF8=1 uv run --no-sync
NOT_BUILT_PATTERN := No module named .jobhunter.cli|invalid choice|No such command|unknown command|Unrecognized|unrecognized

# Run a CLI command ($(1)) and say clearly when it is not built yet (phase $(2)).
define RUN_CLI
@out=$$($(UV) python -m jobhunter.cli $(1) 2>&1); code=$$?; \
if [ $$code -ne 0 ] && echo "$$out" | grep -Eq "$(NOT_BUILT_PATTERN)"; then \
  echo "'$(1)' is not built yet (Phase $(2))."; exit 0; \
fi; \
echo "$$out"; exit $$code
endef

.PHONY: help up down dev test lint typecheck migrate run-pipeline backup

help:
	@echo "Tasks:"
	@echo "  make up            Start everything in Docker (web app on http://localhost:8180)"
	@echo "  make down          Stop the Docker containers"
	@echo "  make dev           Run without Docker: API on 8100, web app on http://localhost:5173"
	@echo "  make test          Run backend tests, then frontend tests"
	@echo "  make lint          ruff check and ruff format --check"
	@echo "  make typecheck     mypy, then the frontend type check"
	@echo "  make migrate       Update the database to the latest version"
	@echo "  make run-pipeline  Fetch jobs now (options: ARGS=\"--dry-run --only slug1,slug2\")"
	@echo "  make backup        Back up the data folder (Phase 5)"
	@echo "  make help          Show this list"

up:
	docker compose up --build -d
	@echo "Web app: http://localhost:$(FRONTEND_PORT)"
	@echo "API:     http://localhost:$(BACKEND_PORT)/api/health"

down:
	docker compose down

dev:
	$(UV) python -m jobhunter.cli migrate
	@$(UV) uvicorn jobhunter.main:create_app --factory --reload --reload-dir backend --app-dir backend --port $(BACKEND_PORT) & \
	api=$$!; trap 'kill $$api 2>/dev/null' EXIT INT TERM; \
	cd frontend && VITE_API_TARGET=http://localhost:$(BACKEND_PORT) npm run dev

test:
	$(UV) pytest
	cd frontend && npm test

lint:
	$(UV) ruff check backend
	$(UV) ruff format --check backend

typecheck:
	$(UV) mypy
	cd frontend && npm run typecheck

migrate:
	$(UV) python -m jobhunter.cli migrate

# Extra options go in ARGS, for example: make run-pipeline ARGS="--dry-run --only acme"
run-pipeline:
	$(UV) python -m jobhunter.cli run-pipeline $(ARGS)

backup:
	$(call RUN_CLI,backup,5)
