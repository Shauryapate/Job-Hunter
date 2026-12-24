"""Every short code a run can write as an error kind or a skip reason, in one place.

A page never shows a raw code (owner's rule), so each code needs plain words in
frontend/src/components/reasons.ts. every_kind() is the full list, and
tests/api/test_frontend_reason_words.py checks it against the word tables. A new code goes in
one of the Literals here, or in sources/base.py ErrorKind when a source gives it. run.py writes
its codes with these names, never as a bare string.
"""

from __future__ import annotations

from typing import Final, Literal, get_args

from jobhunter.sources.base import ERROR_KINDS, ErrorKind

# An error of the whole run (RunError with slug null).
RunErrorKind = Literal[
    "abandoned",  # the heartbeat stopped: the process was killed or the computer slept
    "stopped",  # the app was closed during the run
    "worker_busy",  # the worker did not take the run: another one was still ending
    "run_time_limit",  # the run reached run.max_minutes
    "run_page_cap",  # the run reached careers_page.max_pages_per_run
    "internal",  # an error outside the company loop
]
RUN_ERROR_KINDS: Final[tuple[RunErrorKind, ...]] = get_args(RunErrorKind)

# Why a company line is "skipped".
SkipKind = Literal[
    "no_source",  # no careers link and no board
    "run_time_limit",
    "run_page_cap",
]
SKIP_KINDS: Final[tuple[SkipKind, ...]] = get_args(SkipKind)

# What a company line may carry in error_kind.
LineKind = ErrorKind | SkipKind

ABANDONED: Final = "abandoned"
STOPPED: Final = "stopped"
WORKER_BUSY: Final = "worker_busy"
RUN_TIME_LIMIT: Final = "run_time_limit"
RUN_PAGE_CAP: Final = "run_page_cap"
NO_SOURCE: Final = "no_source"
INTERNAL: Final = "internal"
NO_JOBS_FOUND: Final = "no_jobs_found"


def every_kind() -> tuple[str, ...]:
    """Every kind a page may have to put into words, each once."""
    return tuple(dict.fromkeys((*ERROR_KINDS, *RUN_ERROR_KINDS, *SKIP_KINDS)))
