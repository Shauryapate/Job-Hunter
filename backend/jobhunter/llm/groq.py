"""Groq provider: OpenAI-compatible chat completions over httpx."""

from __future__ import annotations

from typing import Any

from jobhunter.llm.provider import HttpProvider, as_int, empty_reply
from jobhunter.llm.types import LLMRequest, LLMResponse

# JSON object mode needs the word "json" somewhere in the prompt.
_JSON_HINT = "Reply with a single JSON object."


def _messages(request: LLMRequest) -> list[dict[str, str]]:
    messages = [{"role": m.role, "content": m.content} for m in request.messages]
    mentions_json = any("json" in m.content.lower() for m in request.messages)
    if request.json_mode and not mentions_json:
        messages.insert(0, {"role": "system", "content": _JSON_HINT})
    return messages


def _reply_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else ""


class GroqProvider(HttpProvider):
    """POST {base_url}/chat/completions with a Bearer key."""

    name = "groq"

    def build_body(self, request: LLMRequest) -> dict[str, Any]:
        """The JSON body for one request."""
        body: dict[str, Any] = {
            "model": self.model_for(request),
            "messages": _messages(request),
            "temperature": request.temperature,
            "max_completion_tokens": request.max_tokens,
        }
        if request.json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Send the request and return the reply text with token counts."""
        headers = {"Authorization": f"Bearer {self._require_key()}"}
        payload = self._post(
            f"{self._config.base_url}/chat/completions", headers, self.build_body(request)
        )
        text = _reply_text(payload)
        if not text.strip():
            raise empty_reply(self.name)
        usage = payload.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model_for(request),
            prompt_tokens=as_int(usage.get("prompt_tokens")),
            completion_tokens=as_int(usage.get("completion_tokens")),
        )
