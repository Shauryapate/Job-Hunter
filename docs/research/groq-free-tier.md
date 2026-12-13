# Groq API free tier - research

Checked on 2026-12-13

## 1. Models (https://console.groq.com/docs/models)
| Model ID | Context | Max output | Status |
|---|---|---|---|
| llama-3.1-8b-instant | 131,072 | 131,072 | Production (but see deprecations) |
| llama-3.3-70b-versatile | 131,072 | 32,768 | Production (but see deprecations) |
| openai/gpt-oss-120b | 131,072 | 65,536 | Production |
| openai/gpt-oss-20b | 131,072 | 65,536 | Production |
| openai/gpt-oss-safeguard-20b | 131,072 | 65,536 | Preview |
| meta-models/muse-spark-open | 131,072 | 131,072 | Preview |
| minimaxai/minimax-m2.7 | 196,608 | 131,072 | Preview |
| qwen/qwen3.8-27b | 131,072 | 16,384 | Preview |

### Deprecations (https://console.groq.com/docs/deprecations)
Recent/relevant: llama-3.1-8b-instant shutdown 08/16/26 (replace: openai/gpt-oss-20b); llama-3.3-70b-versatile shutdown 08/16/26 (replace: openai/gpt-oss-120b); qwen/qwen3-32b 07/17/26; llama-4-scout/maverick, kimi-k2 variants already shut down; qwen/qwen3.6-27b 09/14/26 (replace qwen/qwen3.8-27b); groq/compound and compound-mini 09/21/26.
NOTE: those dates are before today (2026-12-13) yet the models page still lists the two Llama models as Production. Contradiction - do not rely on Llama models.

## 2. Rate limits (https://console.groq.com/docs/rate-limits)
The page states the table shown is the base limits for the Developer plan and does not clearly isolate a Free plan table; treat as UNCONFIRMED for free. Check https://console.groq.com/settings/limits for the account's true values.
| Model | RPM | RPD | TPM | TPD |
|---|---|---|---|---|
| openai/gpt-oss-120b | 30 | 1K | 8K | 200K |
| openai/gpt-oss-20b | 30 | 1K | 8K | 200K |
| openai/gpt-oss-safeguard-20b | 3 | 1K | 2K | 200K |
| qwen/qwen3.8-27b | 30 | 1K | 8K | 200K |
| whisper-large-v3 / turbo | 20 | 2K | - | - |
Not listed in the table: llama-3.1-8b-instant, llama-3.3-70b-versatile, muse-spark-open, minimax-m2.7.

## 3. JSON / structured outputs (https://console.groq.com/docs/structured-outputs)
- Strict json_schema (strict: true): openai/gpt-oss-20b, openai/gpt-oss-120b, qwen/qwen3.8-27b, meta-models/muse-spark-open
- Best-effort json_schema: same four plus openai/gpt-oss-safeguard-20b
- All other models: JSON Object Mode only (`response_format: {"type":"json_object"}`), no schema enforcement; prompt must mention JSON.
Syntax: `"response_format": {"type":"json_schema","json_schema":{"name":"...","strict":true,"schema":{...}}}`

## 4. Endpoint
- Base URL: https://api.groq.com/openai/v1 (https://console.groq.com/docs/openai)
- Chat completions: POST https://api.groq.com/openai/v1/chat/completions (https://console.groq.com/docs/api-reference)

## 5. Recommendation
- Job-description JSON extraction: `openai/gpt-oss-20b` - strict json_schema, Production, 30 RPM / 1K RPD / 8K TPM / 200K TPD. Cheaper in reasoning; fits TPM easily. Fallback: openai/gpt-oss-120b.
- Resume bullet rewriting: `openai/gpt-oss-120b` - Production, strongest quality available with the same listed limits (1K RPD, 200K TPD).
Caveat: both share the same 8K TPM / 200K TPD numbers, but budgets are per model, so using two different models gives ~400K tokens/day combined. Keep requests under 8K tokens (prompt + output) per minute. Limits unconfirmed for the free plan specifically.

## Sources
- https://console.groq.com/docs/models
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/structured-outputs
- https://console.groq.com/docs/openai
- https://console.groq.com/docs/api-reference
- https://console.groq.com/docs/deprecations

Checked on 2026-12-13
