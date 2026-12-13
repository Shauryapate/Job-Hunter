# ADR-007: Run-time LLM models and what personal data they may see

Date: 2026-12-13
Status: Accepted

## Context

Research on 2026-12-13 (`docs/research/groq-free-tier.md`, `docs/research/gemini-free-tier.md`): Groq production models with strict JSON schema support are `openai/gpt-oss-20b` and `openai/gpt-oss-120b`. Older Llama models are past their shutdown date. Gemini free tier offers flash-lite models, but its terms say free-tier content may be used to improve Google products, may be read by human reviewers, and should not contain personal information. Exact free limits could not be confirmed for either provider.

## Decision

Groq is primary: `openai/gpt-oss-20b` for the `extract` task and `openai/gpt-oss-120b` for the `write` task. Gemini is fallback with `gemini-2.5-flash-lite`. All names live in `config/llm.yaml`. Every request carries a `personal` flag. Requests with resume content are `personal=True`. Each provider has `allow_personal` in config: Groq true, Gemini false by default. A personal request skips providers that do not allow personal data. Phone number and email address are removed from any text before it goes to any LLM. Daily call limits per provider are set in config, conservatively.

## Consequences

Job description work has two providers. Resume work has one provider by default; if Groq is down, tailoring waits or falls back to the original bullets, which is safe. The owner can allow Gemini for personal data in Settings after reading the warning.
