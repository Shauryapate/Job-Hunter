"""Import every model here so Base.metadata knows all tables."""

from jobhunter.db.models.app_setting import AppSetting
from jobhunter.db.models.llm import LlmCache, LlmCall
from jobhunter.db.models.resume import Resume
from jobhunter.db.models.user import User

__all__ = ["AppSetting", "LlmCache", "LlmCall", "Resume", "User"]
