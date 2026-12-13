# ADR-001: One virtual environment managed by uv

Date: 2026-12-13
Status: Accepted

## Context

The owner asked for one virtual environment that holds every dependency. The machine has Python 3.13 globally and Python 3.12 through uv.

## Decision

All Python dependencies live in `.venv` in the project folder, created by `uv sync` from `pyproject.toml` and `uv.lock`. Python is pinned to 3.12. Docker images install from the same lock file. The project is not built as a package (`package = false`); the code is found through `backend/` on the Python path. Only the Lead changes dependencies.

## Consequences

Nothing is installed globally. Anyone can rebuild the same environment with one command. Agents must use `uv run --no-sync`.

## Note on slow networks (2026-12-13)

On the owner's network the official PyPI file server was very slow (about 40 KB per second) while other sites were fast. We installed from a public mirror with strict hash checking:

```
uv export --frozen --no-emit-project --format requirements-txt -o req.txt
uv pip install --python .venv/Scripts/python.exe --require-hashes -r req.txt --default-index https://pypi.tuna.tsinghua.edu.cn/simple
```

The hashes in `uv.lock` come from the official PyPI. A file from the mirror is accepted only if it is byte-for-byte the same as the official one. On a normal network plain `uv sync` is enough.
