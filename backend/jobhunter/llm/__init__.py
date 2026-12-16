"""Run-time LLM layer: Groq first, Gemini second, behind one router (ARCHITECTURE section 5)."""

from jobhunter.llm.config import LLMConfig, LLMConfigError, load_llm_config
from jobhunter.llm.gemini import GeminiProvider
from jobhunter.llm.groq import GroqProvider
from jobhunter.llm.provider import LLMProvider
from jobhunter.llm.router import LLMRouter, get_llm_router
from jobhunter.llm.scrub import scrub_contact
from jobhunter.llm.types import LLMError, LLMMessage, LLMRequest, LLMResponse
from jobhunter.llm.usage import count_calls_today

__all__ = [
    "GeminiProvider",
    "GroqProvider",
    "LLMConfig",
    "LLMConfigError",
    "LLMError",
    "LLMMessage",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "LLMRouter",
    "count_calls_today",
    "get_llm_router",
    "load_llm_config",
    "scrub_contact",
]
