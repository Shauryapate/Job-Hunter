"""The import rule of the adapter modules (design 2026-12-23 section 2.2 D, AC 3).

An adapter module imports only base, urls, html_text, pipeline.config, the standard library,
pydantic and lxml; never detect, http, registry, careers_page or adapters. So
http -> detect -> adapters -> {adapter modules} -> pipeline.config -> base has no loop. The
modules are found from ADAPTERS, so a new adapter is checked without editing this file.
"""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from jobhunter.sources.adapters import ADAPTERS

FORBIDDEN = frozenset(
    f"jobhunter.sources.{name}"
    for name in ("detect", "http", "registry", "careers_page", "adapters")
)
ALLOWED_OWN = frozenset(
    {
        "jobhunter.sources",  # the package itself, as in "from jobhunter.sources import base"
        "jobhunter.sources.base",
        "jobhunter.sources.urls",
        "jobhunter.sources.html_text",
        "jobhunter.pipeline.config",
    }
)
ALLOWED_THIRD_PARTY = frozenset({"pydantic", "lxml"})
# urls.py and html_text.py sit inside the chain too: they never import a forbidden module.
HELPERS = ("jobhunter.sources.urls", "jobhunter.sources.html_text")
ADAPTER_MODULES = sorted({info.make.__module__ for info in ADAPTERS})


def is_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:  # x.y.z where x.y is a module, not a package
        return False


def imported(path: Path) -> set[str]:
    """Every module an import statement of the file loads: "from x import y" gives x, and also
    x.y when y is a module (so "from jobhunter.sources import detect" is caught)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(
                full for alias in node.names if is_module(full := f"{node.module}.{alias.name}")
            )
    return names


def module_file(name: str) -> Path:
    return Path(sys.modules[name].__file__ or "")


def test_every_adapter_module_is_found() -> None:
    assert [name.rsplit(".", 1)[1] for name in ADAPTER_MODULES] == sorted(
        ["greenhouse", "lever", "ashby", "pinpoint", "teamtailor", "workable"]
    )


@pytest.mark.parametrize("name", HELPERS)
def test_the_shared_helpers_never_import_the_modules_that_use_them(name: str) -> None:
    __import__(name)
    assert not imported(module_file(name)) & FORBIDDEN


@pytest.mark.parametrize("name", ADAPTER_MODULES)
def test_an_adapter_module_imports_only_what_the_rule_allows(name: str) -> None:
    names = imported(module_file(name))
    assert not names & FORBIDDEN
    assert {item for item in names if item.split(".")[0] == "jobhunter"} <= ALLOWED_OWN
    third = {item.split(".")[0] for item in names} - {"jobhunter", "__future__"}
    assert {item for item in third if item not in sys.stdlib_module_names} <= ALLOWED_THIRD_PARTY


@pytest.mark.parametrize(
    "name", [*ADAPTER_MODULES, "jobhunter.sources.detect", "jobhunter.sources.http"]
)
def test_each_module_imports_first_in_a_fresh_interpreter(name: str) -> None:
    """No import cycle: any of them can be the first module a process loads."""
    backend = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-c", f"import {name}"],
        cwd=backend,
        capture_output=True,
        text=True,
        check=False,
        env={"PYTHONPATH": str(backend), "PATH": ""},
    )
    assert done.returncode == 0, done.stderr[-500:]
