"""The daily run inside the API process (ARCHITECTURE 12.2 "Scheduler").

One APScheduler cron job at schedule.daily_time in schedule.timezone. The job only starts a run
(start callback); the run itself executes in the app's worker thread. If the computer was off
at run time, catch_up_due says whether to start one run soon after the app starts.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from jobhunter.pipeline.config import ScheduleConfig
from jobhunter.pipeline.run import Trigger

DAILY_JOB_ID: Final = "daily-run"
CATCH_UP_JOB_ID: Final = "catch-up-run"
MISFIRE_GRACE_SECONDS: Final = 3600


def daily_trigger(cfg: ScheduleConfig) -> CronTrigger:
    """The cron trigger at daily_time in the configured time zone."""
    at = cfg.run_time()
    return CronTrigger(hour=at.hour, minute=at.minute, timezone=ZoneInfo(cfg.timezone))


def build_scheduler(cfg: ScheduleConfig, start: Callable[[Trigger], None]) -> BackgroundScheduler:
    """A scheduler (not started) with the daily job: one instance at a time, missed runs merged
    into one, and a run that is up to an hour late still starts."""
    scheduler = BackgroundScheduler(timezone=ZoneInfo(cfg.timezone), daemon=True)
    scheduler.add_job(
        start,
        daily_trigger(cfg),
        args=["schedule"],
        id=DAILY_JOB_ID,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        replace_existing=True,
    )
    return scheduler


def todays_run_time(now: datetime, cfg: ScheduleConfig) -> datetime:
    """Today's scheduled time (today in the configured zone), timezone-aware."""
    zone = ZoneInfo(cfg.timezone)
    local = now.astimezone(zone)
    return datetime.combine(local.date(), cfg.run_time(), tzinfo=zone)


def catch_up_due(last_started: datetime | None, now: datetime, cfg: ScheduleConfig) -> bool:
    """True when catch-up is on, today's run time has passed and no run started since then."""
    if not cfg.catch_up_on_start:
        return False
    scheduled = todays_run_time(now, cfg)
    if now < scheduled:
        return False
    return last_started is None or last_started < scheduled


def add_catch_up(
    scheduler: BackgroundScheduler,
    cfg: ScheduleConfig,
    start: Callable[[Trigger], None],
    last_started: datetime | None,
    now: datetime,
) -> bool:
    """Add one run startup_delay_seconds from now when catch_up_due. True when added."""
    if not catch_up_due(last_started, now, cfg):
        return False
    scheduler.add_job(
        start,
        DateTrigger(run_date=now + timedelta(seconds=cfg.startup_delay_seconds)),
        args=["schedule"],
        id=CATCH_UP_JOB_ID,
        max_instances=1,
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
        replace_existing=True,
    )
    return True
