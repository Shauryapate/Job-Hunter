"""Gemini provider: generateContent over httpx. The key goes in a header, never the URL."""

from __future__ import annotations

from typing import Any

from jobhunter.llm.provider import HttpProvider, as_int, empty_reply
from jobhunter.llm.types import LLMRequest, LLMResponse

_ROLES = {"user": "user", "assistant": "model"}
# Finish reasons that mean the answer was withheld, even if some text came back.
_BLOCKED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "OTHER"}


def _contents(request: LLMRequest) -> list[dict[str, Any]]:
    return [
        {"role": _ROLES[m.role], "parts": [{"text": m.content}]}
        for m in request.messages
        if m.role != "system"
    ]


def _system_text(request: LLMRequest) -> str:
    return "\n\n".join(m.content for m in request.messages if m.role == "system")


def _reply_text(payload: dict[str, Any]) -> str:
    """Joined text parts of the first candidate; "" when missing or blocked."""
    feedback = payload.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        return ""
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return ""
    candidate = candidates[0]
    if candidate.get("finishReason") in _BLOCKED:
        return ""
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        return ""
    texts = [
        p["text"]
        for p in parts
        if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")
    ]
    return "".join(texts)


class GeminiProvider(HttpProvider):
    """POST {base_url}/models/{model}:generateContent with x-goog-api-key."""

    name = "gemini"

    def build_body(self, request: LLMRequest) -> dict[str, Any]:
        """The JSON body for one request."""
        generation: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if request.json_mode:
            generation["responseMimeType"] = "application/json"
        body: dict[str, Any] = {"contents": _contents(request), "generationConfig": generation}
        system = _system_text(request)
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Send the request and return the reply text with token counts."""
        headers = {"x-goog-api-key": self._require_key()}
        model = self.model_for(request)
        url = f"{self._config.base_url}/models/{model}:generateContent"
        payload = self._post(url, headers, self.build_body(request))
        text = _reply_text(payload)
        if not text.strip():
            raise empty_reply(self.name)
        usage = payload.get("usageMetadata")
        usage = usage if isinstance(usage, dict) else {}
        return LLMResponse(
            text=text,
            provider=self.name,
            model=model,
            prompt_tokens=as_int(usage.get("promptTokenCount")),
            completion_tokens=as_int(usage.get("candidatesTokenCount")),
        )
