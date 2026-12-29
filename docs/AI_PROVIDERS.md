# AI providers

Set `AI_PROVIDER`, optionally `AI_MODEL` and `AI_FALLBACK_PROVIDER`.

| Provider | Key / URL | Status |
|---|---|---|
| `mock` (default) | none | VERIFIED_IN_LOCAL_ENVIRONMENT. Tidies wording only |
| `anthropic` | `ANTHROPIC_API_KEY` | TESTED_WITH_MOCKS. No live call has been made |
| `openai` | `OPENAI_API_KEY`, `AI_MODEL` | TESTED_WITH_MOCKS |
| `gemini` | `GEMINI_API_KEY`, `AI_MODEL` (OpenAI-compatible endpoint) | IMPLEMENTED_UNTESTED (shares the tested adapter) |
| `ollama`, `compatible` | base URL, `AI_MODEL` | IMPLEMENTED_UNTESTED (shares the tested adapter) |

Uses: bullet rewording and cover-letter polishing. Everything else is deterministic.

The gateway requires the candidate's `external_ai` consent before any external provider, redacts e-mail addresses and
phone numbers, enforces daily and monthly budgets, caches identical requests, retries once, falls back if configured,
validates output against a schema, records tokens and estimated cost (set `AI_PRICE_PER_MTOK`), and the caller then
checks the result against the profile. Anthropic requests enable the provider's server-side refusal fallback.
There is no provider health screen and no local embedding model.
