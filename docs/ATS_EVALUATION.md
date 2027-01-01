# Independent ATS evaluation

Run with `scripts/evaluate_ats.py`; raw numbers in [results.json](../fixtures/ats_eval/results.json). Fetch the public data first:

```bash
uv run python scripts/fetch_eval_data.py
uv run python scripts/evaluate_ats.py --embeddings all-minilm
```

## What is and is not independent

- **SkillSpan and GREEN** are annotated by third parties (CC BY 4.0). They measure skill spans in advert sentences only.
- **The hand-written set** (110 resumes, 110 vacancies, 22 occupations) has labels that come from neither the generator
  nor the skill list, but its author also wrote the engine. It is not third-party validation.
- Resume layouts are produced by a renderer separate from the application's templates. Both splits use the same ten
  layouts, so layout results on test do not show how unseen layouts behave.
- "Before" is commit `e71e482`, measured before any change. Changes used dev failures; test was run once afterwards.
- Nothing here measures, or claims anything about, any employer's or vendor's screening system.

## Results (precision / recall / F1 unless stated)

| Measure | Dev before | Dev after | Test before | Test after |
|---|---|---|---|---|
| Resume field accuracy | 0.792 | 0.973 | 0.844 | **0.976** |
| Skills list extraction | 0.95 / 0.70 / 0.81 | 0.94 / 0.86 / 0.90 | 0.94 / 0.68 / 0.79 | **0.95 / 0.81 / 0.87** |
| Overlapping or reversed dates | 1.00 / 0.25 / 0.40 | 1.00 / 1.00 / 1.00 | 1.00 / 0.33 / 0.50 | **1.00 / 1.00 / 1.00** |
| Vacancy requirement extraction | 0.94 / 0.40 / 0.56 | 0.94 / 0.87 / 0.91 | 0.95 / 0.32 / 0.48 | **0.97 / 0.82 / 0.89** |
| Required vs preferred accuracy | 0.919 | 0.953 | 0.713 | **0.883** |
| Missing required credential | 1.00 / 0.59 / 0.74 | 0.80 / 0.96 / 0.87 | 1.00 / 0.20 / 0.34 | **0.86 / 0.86 / 0.86** |
| Relevant resumes in top 5: ATS estimate | 0.36 | 0.476 | 0.302 | **0.389** |
| Relevant resumes in top 5: lexical similarity | 0.349 | 0.433 | 0.269 | **0.349** |
| Relevant resumes in top 5: all-minilm embeddings | 0.618 | 0.618 | 0.655 | **0.655** |
| Unsupported claim caught (resume check) | 1.00 / 0.38 / 0.55 | 0.98 / 0.73 / 0.83 | 0.94 / 0.27 / 0.42 | **0.97 / 0.64 / 0.77** |
| Unsupported claim caught (AI rewrite check) | 0.67 / 0.96 / 0.79 | 0.67 / 0.96 / 0.79 | 0.76 / 0.85 / 0.80 | **0.76 / 0.85 / 0.80** |
| Optimiser: reports improved / mean change | 16 of 55 / +4.61 | 21 of 55 / +3.24 | 11 of 55 / +1.15 | **14 of 55 / +0.99** |
| Optimiser: reports adding an unsupported claim (integrity check) | 0 | 0 | 0 | **0** |

A parser fix made during M19 (wrapped skill lists) was rerun afterwards: development skill F1 moved from 0.898 to
0.905, and no test-split figure changed (`results.json`, `after-m19-parser-fixes`).

Random ranking would put 0.09 relevant resumes in each top five.

## Public human-annotated sentences (test splits, after)

| Dataset | Precision | Recall | F1 | Gold spans |
|---|---|---|---|---|
| skillspan | 0.645 | 0.185 | 0.287 | 2265 |
| green | 0.63 | 0.126 | 0.21 | 698 |

## Reading these numbers

- **On text it has not been shaped to, skill recall is low (0.13 to 0.19).** The engine knows a curated skill list plus
  phrases in lines marked as requirements; free sentences outside such sections are not picked up. The hand-written
  recall figure is much higher because those adverts use requirement headings. Treat "missing skills" as a partial list.
- Two-column resumes remain the weakest layout (0.76 field accuracy on test).
- Keeping unrecognised phrases raised recall but lowered missing-credential precision: some credentials the person
  holds under different wording are reported as missing.
- The resume claim check still misses many inventions that use ordinary words. Users must review their documents.
- The AI rewrite check trades precision for recall on purpose: it also rejects some harmless rewording.
- Embeddings rank occupations far better than the lexical measure, but job matching does not use them yet.
- The optimiser changed scores little (+0.99 on test). In 7 of 55 outputs it wrote a canonical skill name the profile
  spelled differently (for example "Microsoft Excel" for "Excel").
- The older [synthetic benchmark](ATS_ENGINE.md) uses generator-derived labels and overstates accuracy.
