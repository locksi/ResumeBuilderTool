# AI providers

Parsing, the ATS estimate, eligibility and matching are deterministic and never call a model.

## Providers

| Provider | Needs | Where data goes | Status |
|---|---|---|---|
| `mock` (default) | nothing | nowhere: **no model runs**, and the interface says "Simulated" | VERIFIED_IN_LOCAL_ENVIRONMENT |
| `ollama` | Ollama server and a pulled model | stays on your machine or network | VERIFIED_IN_LOCAL_ENVIRONMENT: real inference, [AI_EVALUATION.md](AI_EVALUATION.md) |
| `anthropic` | `ANTHROPIC_API_KEY` | external | TESTED_WITH_MOCKS; no live call |
| `openai` | `OPENAI_API_KEY`, a model | external | TESTED_WITH_MOCKS; no live call |
| `gemini` | `GEMINI_API_KEY`, a model (OpenAI-compatible endpoint) | external | TESTED_WITH_MOCKS (shared adapter); no live call |
| `compatible` | base URL, a model | depends on the address | TESTED_WITH_MOCKS (shared adapter) |

## Running without paid APIs (Ollama)

Install Ollama, then:

```bash
ollama pull qwen2.5:1.5b
```

```bash
ollama pull all-minilm
```

Open **Settings → AI Providers** as a server operator, press *Test connection* on Ollama, then route the tasks you
want to it (and the embeddings task to use neural similarity). With Docker Compose:
`docker compose --profile ollama up -d`, then `docker compose exec ollama ollama pull qwen2.5:1.5b`.
A 1.5B model answers on a CPU but its wording is basic; a larger model needs more memory and time.

## Configuration

Settings saved in the interface override environment variables. Per task you choose a provider, a model and one
fallback; without a route, `AI_PROVIDER`, `AI_MODEL` and `AI_FALLBACK_PROVIDER` apply. API keys saved in the
interface are encrypted, never shown again, and dropped if the base URL changes. An account becomes an operator
with Django's `is_staff` flag (`manage.py createsuperuser`).

## Limits and safeguards

- External providers require the candidate's `external_ai` consent; e-mail, phone, name and profile links are
  replaced with placeholders. A host counts as local only if it is loopback, private or a Compose service name.
- Daily, monthly and per-candidate daily budgets, and a per-provider request rate limit. Costs are estimates from
  token counts and the prices entered; an unpriced external model is counted high. Local models cost nothing.
- Identical requests are cached, retryable errors retried once, and the fallback tried next. Output must match a schema.
- Suggestions are checked before use: added figures, skills, names, claims of results or leadership, and (for
  bullets and letters) removed "helped"/"assisted" wording cause rejection. The check cannot judge meaning, so
  review accepted wording.

Uses: bullet rewording, professional summary, cover letter polishing, extra interview questions, embeddings.
Local Ollama was measured with one small model only. Embeddings are available through the gateway but matching and
ATS scoring still use lexical similarity.
