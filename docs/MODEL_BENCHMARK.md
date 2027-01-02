# Local model benchmark (Phase 3)

Run with `scripts/benchmark_models.py` on 4 CPU cores, 15 GB memory, no GPU, through Ollama. Raw figures:
`fixtures/ats_eval/models.json`. No paid or hosted provider was called.

**These are small test sets written by the developer** (20 bullets, 15 advertisements, 5 cover letters, 12 questions,
20 claims), one run each at temperature 0. They are enough to rule a model out for a task, not to rank close ones.

| Task | Built-in rules | qwen2.5:0.5b (0.4 GB) | qwen2.5:1.5b (1.0 GB) |
|---|---|---|---|
| Resume bullet rewrites that pass the fact check | not applicable | 8 / 20 | 18 / 20 |
| Requirement extraction, precision / recall | 0.73 / 0.87 | 0.93 / 0.89 | 0.84 / 0.68 |
| Cover letters with no unsupported claim | templates add none | 0 / 5 | 0 / 5 |
| Screening questions classified | not measured here | 9 / 12 | 8 / 12 |
| Unsupported claims caught (of 10) | 10 | 5 | 10 |
| Supported claims accepted (of 10) | 8 | 10 | 4 |
| Seconds per call | under 0.1 | 0.8 | 5.5 |
| Output tokens per second | | 38 | 6 |
| Failed calls | | 0 / 52 | 3 / 52 |

## What follows from this

- **Claim checking stays with the rules.** They caught every unsupported claim and rejected 2 of 10 true ones. The
  small model passed half of the false ones; the larger one rejected most of the true ones.
- **Cover letters from either model are not usable as written:** every one of them added something that was not in the
  facts. The application keeps the draft it built from the profile unless a model's version passes the check.
- **Bullet rewriting:** use 1.5b if any. The check discards what fails.
- **Requirement suggestions:** 0.5b did better than expected, and its phrases are only ever shown as suggestions.
  Its lead over the rules on this set is not evidence that it is better in general: the rules are measured on the
  external sets in [EXTERNAL_ATS_BENCHMARK.md](EXTERNAL_ATS_BENCHMARK.md) and the models were not.
- **Screening questions stay with the rules:** a wrong classification of a sensitive question has consequences.

## Choosing and routing a model

Settings → AI providers lists the downloaded Ollama models with their size and estimated memory need, tests the
connection, routes each task to a provider and model with a fallback, and shows calls, failures, tokens, average time
and estimated cost. Nothing needs a GPU. Paid providers stay unused until an operator adds a key and a candidate
consents.

## Not done

- Larger models (3B and up) were not benchmarked; on this CPU they would take tens of seconds per call.
- Hosted providers were not run: no authorisation and no keys.
