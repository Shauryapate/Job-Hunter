"""Typed view of config/today.yaml (the Today queue limits).

It lives here, not in pipeline/config.py (the Lead's file). It uses the same loader, so a broken
file gives the same PipelineConfigError, and pipeline.run.load_today turns that into
RunConfigError("today") for the API.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from jobhunter.pipeline.config import _load, _Strict


class TodayConfig(_Strict):
    """How many jobs one queue answer holds and how long a card snippet may be."""

    batch_size: int = Field(ge=1, le=200)  # jobs in one answer when the page gives no limit
    max_batch: int = Field(ge=1, le=200)  # a larger limit is cut down to this
    snippet_chars: int = Field(ge=40, le=2000)  # the ellipsis included

    @model_validator(mode="after")
    def _batch_fits(self) -> TodayConfig:
        if self.batch_size > self.max_batch:
            raise ValueError("batch_size must not be more than max_batch")
        return self


def load_today_config() -> TodayConfig:
    """Read and validate config/today.yaml."""
    result: TodayConfig = _load("today", TodayConfig)
    return result
