"""Import every model here so Base.metadata knows all tables."""

from jobhunter.db.models.app_setting import AppSetting
from jobhunter.db.models.company import Company
from jobhunter.db.models.job import Job, JobSource
from jobhunter.db.models.llm import LlmCache, LlmCall
from jobhunter.db.models.pipeline_run import PipelineRun
from jobhunter.db.models.resume import Resume
from jobhunter.db.models.tracker import TrackerEntry
from jobhunter.db.models.user import User

__all__ = [
    "AppSetting",
    "Company",
    "Job",
    "JobSource",
    "LlmCache",
    "LlmCall",
    "PipelineRun",
    "Resume",
    "TrackerEntry",
    "User",
]
