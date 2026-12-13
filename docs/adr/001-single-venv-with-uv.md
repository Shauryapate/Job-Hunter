# ADR-001: One virtual environment managed by uv

Date: 2026-12-13
Status: Accepted

## Context

The owner asked for one virtual environment that holds every dependency. The machine has Python 3.13 globally and Python 3.12 through uv.

## Decision

All Python dependencies live in `.venv` in the project folder, created by `uv sync` from `pyproject.toml` and `uv.lock`. Python is pinned to 3.12. PyTorch is installed from the CPU-only index to avoid a download of more than 2 GB. Docker images install from the same lock file. Only the Lead changes dependencies.

## Consequences

Nothing is installed globally. Anyone can rebuild the same environment with one command. Agents must use `uv run --no-sync`.
