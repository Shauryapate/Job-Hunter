# Gemini API free tier (AI Studio key)

Checked on 2026-12-13

Note: ai.google.dev/gemini-api/docs/* now 301-redirects to aistudio.google.com/docs/*. Facts below come from WebFetch summaries of the official pages; WebFetch uses a small model, so re-check exact numbers in the browser.

## 1. Free-tier model ids (pricing page, "Free of charge" in Standard tab)
Source: https://aistudio.google.com/docs/pricing
- Text/LLM: gemini-4-hydrogen, gemini-3.8-flash, gemini-3.6-flash, gemini-3.5-flash-lite, gemini-3.1-flash-lite, gemini-3-flash-preview, gemini-2.5-flash-lite
- Other: gemini-decision-1, gemini-transcribe-1, gemini-transcribe-live-1, gemini-3.5-transcribe, live/TTS variants, gemini-embedding-001, gemini-embedding-2, Gemma 4 (free, no paid tier), gemini-robotics-er-2-preview
- The first 100,000 chars of the page were read, then the rest; the listing was truncated in places, so more may exist.

## 2. Free-tier rate limits
Source: https://aistudio.google.com/docs/rate-limits
The page lists limits ONLY for these (RPM / TPM / RPD):
- gemini-transcribe-1: 30 / 100,000 / 300
- gemini-transcribe-live-1: not set / 50,000 / not set
- gemini-4-live: not set / 65,000 / not set
- gemini-4-live-translate: not set / 20,000 / not set
- gemini-decision-1: 200 / 50,000 / 10,000
No RPM/TPM/RPD numbers were returned for the text models (gemini-4-hydrogen, *-flash, *-flash-lite). Page says limits are per project, not guaranteed, and to see your real limits at https://aistudio.google.com/rate-limit?timeRange=last-28-days.

## 3. JSON output with schema
- Classic endpoint still listed: POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent (https://aistudio.google.com/api-reference/generate-content). Header: x-goog-api-key.
- generationConfig.responseMimeType = "application/json" (also text/plain, text/x.enum). Same page.
- generationConfig.responseJsonSchema is listed; the responseSchema field was not documented in the fetched excerpt (unconfirmed whether it is still accepted).
- The newer structured-output page (https://aistudio.google.com/docs/structured-output) instead uses a NEW endpoint POST https://generativelanguage.googleapis.com/v1beta/interactions with headers x-goog-api-key and Api-Revision: 2026-05-20, body {"model","input","response_format":{"type":"text","mime_type":"application/json","schema":{...JSON Schema}}}.

## 4. Privacy
Source: https://aistudio.google.com/docs/terms and pricing page.
- Unpaid services: Google uses submitted content and responses "to provide, improve, and develop Google products and services and machine learning technologies."
- Human reviewers "may read, annotate, and process your API input and output" (disconnected from account/key/project first).
- Terms literally say: "Do not submit sensitive, confidential, or personal information to the Unpaid Services."
- Paid tier: content not used to improve products (pricing page).
- Implication: resumes are personal data; free tier is a poor fit unless redacted/anonymised.

## 5. India
Source: https://aistudio.google.com/docs/available-regions : India is listed as supported; page does not separate free vs paid availability. (Only EEA/CH/UK are restricted to paid services, per the terms.)

## 6. Recommendation
Fallback for JSON extraction: gemini-2.5-flash-lite (or gemini-3.1-flash-lite) on the free tier, via generateContent with responseMimeType=application/json plus a schema; validate output in Python (pydantic) regardless. Prefer gemini-3.5-flash-lite if you want newest lite model. Pick final choice after checking your own limits in AI Studio.

## Sources
- https://aistudio.google.com/docs/pricing
- https://aistudio.google.com/docs/rate-limits
- https://aistudio.google.com/docs/structured-output
- https://aistudio.google.com/api-reference/generate-content
- https://aistudio.google.com/docs/terms
- https://aistudio.google.com/docs/available-regions

## Unverified
- Free RPM/TPM/RPD for any text model.
- Whether responseSchema is still accepted on generateContent.
- Whether models listed are deprecated/shutdown dates.
- Whether a free-tier opt-out of data use exists.

Checked on 2026-12-13
