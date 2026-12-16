"""Shared helpers for the hard-rule tests: repo paths and file listings."""

from __future__ import annotations

import codecs
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BACKEND_SRC = ROOT / "backend" / "jobhunter"
FRONTEND_SRC = ROOT / "frontend" / "src"
SKIP_DIRS = frozenset(
    {
        "node_modules",
        "dist",
        ".venv",
        "__pycache__",
        ".git",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "htmlcov",
    }
)


def all_files(base: Path, skip: frozenset[str] = SKIP_DIRS) -> list[Path]:
    """Every file under base, never entering a folder named in skip (build output, caches)."""
    if not base.is_dir():
        return []
    found: list[Path] = []
    for folder, dirs, names in os.walk(base):
        dirs[:] = [name for name in dirs if name not in skip]
        found += [Path(folder) / name for name in names]
    return sorted(found)


def decode_text(data: bytes) -> str | None:
    """Text of a file's bytes: UTF-8 (with or without BOM) or BOM-marked UTF-16.

    None for anything else, and for text with NUL characters (a binary file).
    """
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text


def source_files(base: Path, suffixes: tuple[str, ...]) -> list[Path]:
    """Every file under base with one of the suffixes, skipping build and venv folders."""
    if not base.is_dir():
        return []
    return sorted(
        path
        for path in base.rglob("*")
        if path.is_file()
        and path.suffix in suffixes
        and not SKIP_DIRS.intersection(path.relative_to(base).parts)
    )


def _git_lines(*args: str) -> list[str] | None:
    """Output lines of a git command in the repo root, or None when git cannot answer."""
    if shutil.which("git") is None:
        return None
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            check=True,
            timeout=60,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return [line for line in done.stdout.decode("utf-8", "replace").splitlines() if line]


def tracked_files() -> list[str] | None:
    """Paths (forward slashes) that git tracks, or None when git is unavailable."""
    return _git_lines("ls-files")


def committable_files() -> list[str] | None:
    """Tracked files plus untracked files that are not ignored: what the next commit may hold."""
    return _git_lines("ls-files", "--cached", "--others", "--exclude-standard")


def read_text_or_none(path: Path, max_bytes: int = 2_000_000) -> str | None:
    """File text as UTF-8, or None for missing, huge or binary files."""
    try:
        if not path.is_file() or path.stat().st_size > max_bytes:
            return None
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
