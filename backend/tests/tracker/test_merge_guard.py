"""A decision is stored against job_id, so it follows its job only while no code deletes a job
row or moves a source to another job (plan today-swipe-backend.md sections 2, 7 and 10, and
Lead decision A of 2026-12-21).

An AST scan of every .py file under backend/jobhunter. It reports "file:line: what" for:

1. Every delete: a call to a plain name delete(...) (the SQLAlchemy construct), every
   .delete(...) method call, and every string that matches "delete from" (any case). One
   exception is built in: a .delete(...) call that is a decorator on a function and whose
   object is an APIRouter name (the route @router.delete(...)), because it deletes nothing.
2. Every write to a job link: an assignment (=, +=, annotated, or any other store) to an
   attribute named job_id or job; a JobSource(...) call with a job= or job_id= keyword; an
   update(JobSource) call; a .values(...) call with a job_id= or job= keyword. One exception is
   built in: the job= keyword of the JobSource(...) call inside pipeline/store.py::_add_source,
   which links a new source to its job.

ALLOWLIST holds every other place, each with its file, function, kind and reason. Each entry
must match exactly one finding: a second match is still reported, and an entry that matches
nothing is stale and fails the test. New entries are added in review only.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
PACKAGE = BACKEND / "jobhunter"
FAIL_MESSAGE = (
    "A job row may be deleted or a source moved. Follow section 7 of "
    ".hallmark/plan/today-swipe-backend.md and add one allowlist entry in review."
)

LINK_ATTRIBUTES = frozenset({"job_id", "job"})
DELETE_SQL = re.compile(r"\bdelete\s+from\b", re.IGNORECASE)
SOURCE_LINK_PLACE = ("jobhunter/pipeline/store.py", "_add_source")


@dataclass(frozen=True)
class Finding:
    """One flagged place. `function` is the innermost enclosing function, "" at module level."""

    path: str
    line: int
    function: str
    kind: str
    what: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.what} (in {self.function or '<module>'})"


@dataclass(frozen=True)
class Allowed:
    """One allowed place: file, function and kind must all match."""

    path: str
    function: str
    kind: str
    reason: str


ALLOWLIST: tuple[Allowed, ...] = (
    Allowed(
        "jobhunter/tracker/decisions.py",
        "undo",
        "delete-method",
        "db.delete(entry) deletes a TrackerEntry (undo), never a job.",
    ),
    Allowed(
        "jobhunter/pipeline/store.py",
        "_move_to_new_job",
        "link-assign",
        "source.job = target gives a source that no longer fits its job a new job of its own "
        "(a split, not a merge). The old job keeps its row, its other open sources and its "
        "decision; the new job is a new listing, undecided. No two stored jobs are merged.",
    ),
)


class _Scanner(ast.NodeVisitor):
    def __init__(self, path: str, tree: ast.Module) -> None:
        self.path = path
        self.functions: list[str] = []
        self.findings: list[Finding] = []
        self.routers = _router_names(tree)
        self.route_decorators: set[int] = set()

    # -- context

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            if self._is_route_delete(decorator):
                self.route_decorators.add(id(decorator))
        self.functions.append(node.name)
        self.generic_visit(node)
        self.functions.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def _is_route_delete(self, node: ast.expr) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "delete"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in self.routers
        )

    def _flag(self, node: ast.AST, kind: str, what: str) -> None:
        function = self.functions[-1] if self.functions else ""
        line = getattr(node, "lineno", 0)
        self.findings.append(Finding(self.path, line, function, kind, what))

    # -- checks

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name) and func.id == "delete":
            self._flag(node, "delete-call", "delete(...) construct")
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "delete"
            and id(node) not in self.route_decorators
        ):
            self._flag(node, "delete-method", ".delete(...) call")
        if _name_of(func) == "JobSource":
            self._source_keywords(node)
        if _name_of(func) == "update" and node.args and _name_of(node.args[0]) == "JobSource":
            self._flag(node, "link-update", "update(JobSource)")
        if isinstance(func, ast.Attribute) and func.attr == "values":
            for keyword in node.keywords:
                if keyword.arg in LINK_ATTRIBUTES:
                    self._flag(node, "link-values", f".values({keyword.arg}=...)")
        self.generic_visit(node)

    def _source_keywords(self, node: ast.Call) -> None:
        place = (self.path, self.functions[-1] if self.functions else "")
        for keyword in node.keywords:
            if keyword.arg not in LINK_ATTRIBUTES:
                continue
            if keyword.arg == "job" and place == SOURCE_LINK_PLACE:
                continue
            self._flag(node, "link-keyword", f"JobSource({keyword.arg}=...)")

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Store) and node.attr in LINK_ATTRIBUTES:
            self._flag(node, "link-assign", f"assignment to .{node.attr}")
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and DELETE_SQL.search(node.value):
            self._flag(node, "delete-sql", "DELETE FROM in a string")


def _name_of(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _router_names(tree: ast.Module) -> frozenset[str]:
    """Names bound to an APIRouter(...) call anywhere in the module."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if isinstance(value, ast.Call) and _name_of(value.func) == "APIRouter":
            names.update(t.id for t in targets if isinstance(t, ast.Name))
    return frozenset(names)


def scan_source(source: str, path: str) -> list[Finding]:
    """Every finding in one file, before the allowlist."""
    tree = ast.parse(source, filename=path)
    scanner = _Scanner(path, tree)
    scanner.visit(tree)
    return sorted(scanner.findings, key=lambda f: (f.line, f.kind))


def apply_allowlist(
    findings: list[Finding], allowlist: tuple[Allowed, ...] = ALLOWLIST
) -> tuple[list[Finding], list[Allowed]]:
    """(findings left, stale entries). Each entry takes away at most one finding."""
    left = list(findings)
    stale: list[Allowed] = []
    for entry in allowlist:
        match = next(
            (
                f
                for f in left
                if (f.path, f.function, f.kind) == (entry.path, entry.function, entry.kind)
            ),
            None,
        )
        if match is None:
            stale.append(entry)
        else:
            left.remove(match)
    return left, stale


def scan_tree() -> list[Finding]:
    """Every finding under backend/jobhunter, before the allowlist."""
    found: list[Finding] = []
    for file in sorted(PACKAGE.rglob("*.py")):
        relative = file.relative_to(BACKEND).as_posix()
        found.extend(scan_source(file.read_text(encoding="utf-8"), relative))
    return found


def _flagged(source: str, path: str = "jobhunter/pipeline/x.py") -> list[str]:
    left, _stale = apply_allowlist(scan_source(source, path), ALLOWLIST)
    return [f.kind for f in left]


# ---------------------------------------------------------------- the real tree


def test_the_real_tree_has_no_finding() -> None:
    left, _stale = apply_allowlist(scan_tree())
    assert left == [], FAIL_MESSAGE + "\n" + "\n".join(str(f) for f in left)


def test_every_allowlist_entry_is_still_needed() -> None:
    _left, stale = apply_allowlist(scan_tree())
    assert stale == [], f"stale allowlist entries: {stale}"


def test_the_scan_reads_the_whole_package() -> None:
    files = {f.relative_to(BACKEND).as_posix() for f in PACKAGE.rglob("*.py")}
    assert {"jobhunter/pipeline/store.py", "jobhunter/tracker/decisions.py"} <= files
    kinds = {(f.path, f.kind) for f in scan_tree()}
    assert ("jobhunter/tracker/decisions.py", "delete-method") in kinds


def test_every_allowlist_entry_has_a_reason() -> None:
    for entry in ALLOWLIST:
        assert entry.path.startswith("jobhunter/") and entry.path.endswith(".py")
        assert entry.function and entry.kind and len(entry.reason) > 20


# ---------------------------------------------------------------- planted samples

FLAGGED = [
    pytest.param("def f(session, job):\n    session.delete(job)\n", "delete-method", id="session"),
    pytest.param("def f():\n    return delete(Job)\n", "delete-call", id="delete-construct"),
    pytest.param("def f(source):\n    source.job_id = 3\n", "link-assign", id="job-id-assign"),
    pytest.param("def f(source, a):\n    source.job = a\n", "link-assign", id="job-assign"),
    pytest.param("def f(s):\n    s.job_id += 1\n", "link-assign", id="augmented"),
    pytest.param("def f(s):\n    s.job_id: int = 3\n", "link-assign", id="annotated"),
    pytest.param("def f(other):\n    JobSource(job=other)\n", "link-keyword", id="source-job"),
    pytest.param("def f():\n    JobSource(job_id=1)\n", "link-keyword", id="source-job-id"),
    pytest.param("def f():\n    update(JobSource)\n", "link-update", id="update"),
    pytest.param("def f():\n    sa.update(JobSource)\n", "link-update", id="sa-update"),
    pytest.param("def f(q):\n    q.values(job_id=2)\n", "link-values", id="values"),
    pytest.param('Q = "DELETE FROM jobs"\n', "delete-sql", id="sql"),
    pytest.param('Q = "delete   from job_sources"\n', "delete-sql", id="sql-lower"),
    pytest.param(
        "router = APIRouter()\ndef f(x):\n    router.delete(x)\n",
        "delete-method",
        id="router-delete-in-a-body",
    ),
    pytest.param(
        "@session.delete('/x')\ndef f():\n    pass\n",
        "delete-method",
        id="decorator-not-a-router",
    ),
]


@pytest.mark.parametrize(("source", "kind"), FLAGGED)
def test_a_planted_bad_sample_is_flagged(source: str, kind: str) -> None:
    assert _flagged(source) == [kind]


def test_a_route_decorator_is_not_flagged() -> None:
    source = (
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "@router.delete('/x')\n"
        "def remove():\n"
        "    return None\n"
    )
    assert _flagged(source, "jobhunter/api/x.py") == []


def test_an_annotated_router_decorator_is_not_flagged() -> None:
    source = (
        "router: APIRouter = APIRouter(prefix='/x')\n@router.delete('/y')\nasync def g(): ...\n"
    )
    assert _flagged(source, "jobhunter/api/x.py") == []


def test_the_undo_delete_is_allowed_only_inside_undo() -> None:
    path = "jobhunter/tracker/decisions.py"
    assert _flagged("def undo(db, entry):\n    db.delete(entry)\n", path) == []
    assert _flagged("def decide(db, entry):\n    db.delete(entry)\n", path) == ["delete-method"]
    assert _flagged("def undo(db, entry):\n    db.delete(entry)\n") == ["delete-method"]


def test_the_allowlist_takes_away_one_finding_only() -> None:
    source = "def undo(db, a, b):\n    db.delete(a)\n    db.delete(b)\n"
    assert _flagged(source, "jobhunter/tracker/decisions.py") == ["delete-method"]


def test_the_source_link_is_allowed_only_in_add_source() -> None:
    store = "jobhunter/pipeline/store.py"
    assert _flagged("def _add_source(target):\n    JobSource(job=target)\n", store) == []
    assert _flagged("def _new_job(target):\n    JobSource(job=target)\n", store) == ["link-keyword"]
    assert _flagged("def _add_source(t):\n    JobSource(job_id=t)\n", store) == ["link-keyword"]
    assert _flagged("def _add_source(target):\n    JobSource(job=target)\n") == ["link-keyword"]


def test_harmless_code_is_not_flagged() -> None:
    source = (
        "def f(d, q, job):\n"
        "    d.pop('job')\n"
        "    x = job.job_id\n"
        "    q.values(user_id=1)\n"
        "    JobSource(user_id=1)\n"
        "    update(Job)\n"
        "    return 'remove the row'\n"
    )
    assert _flagged(source) == []


def test_a_stale_allowlist_entry_is_reported() -> None:
    made_up = Allowed("jobhunter/pipeline/x.py", "gone", "delete-method", "a removed helper")
    left, stale = apply_allowlist(scan_source("def f():\n    pass\n", "x.py"), (made_up,))
    assert (left, stale) == ([], [made_up])


def test_a_finding_names_the_file_and_line() -> None:
    [finding] = scan_source("\n\ndef f(s):\n    s.delete(1)\n", "jobhunter/pipeline/x.py")
    assert str(finding) == "jobhunter/pipeline/x.py:4: .delete(...) call (in f)"
    [top] = scan_source("x.job = 1\n", "jobhunter/pipeline/x.py")
    assert str(top) == "jobhunter/pipeline/x.py:1: assignment to .job (in <module>)"
