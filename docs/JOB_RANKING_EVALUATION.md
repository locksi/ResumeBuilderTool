# Job ranking evaluation

Reproduce with `python scripts/evaluate_ranking.py --split dev` (or `--split test --write`, results in
`fixtures/ats_eval/ranking.json`). Models come from `scripts/fetch_models.py`.

## What is measured

The hand-written set in `fixtures/ats_eval/`: for each resume, all vacancies of its split are ordered. A vacancy counts as
relevant when it was written for the same occupation as the resume (five per resume). The same author wrote the resumes,
the vacancies and the labels, so these numbers compare methods with each other; they do not predict accuracy on real
vacancies. Precision@10 cannot exceed 0.5 here.

## Results

| Method | P@5 dev / test | R@10 dev / test | MRR dev / test | NDCG@10 dev / test |
|---|---|---|---|---|
| Lexical similarity (earlier baseline) | 0.393 / 0.393 | 0.531 / 0.491 | 0.832 / 0.784 | 0.541 / 0.508 |
| Evidence match score | 0.385 / 0.378 | 0.455 / 0.447 | 0.921 / 0.898 | 0.521 / 0.510 |
| BM25 | 0.513 / 0.462 | 0.636 / 0.636 | 1.000 / 0.985 | 0.685 / 0.661 |
| Sentence embeddings (MiniLM) | 0.585 / 0.644 | 0.738 / 0.778 | 0.968 / 0.991 | 0.755 / 0.799 |
| **Fusion of BM25 and embeddings** | 0.600 / 0.611 | 0.749 / 0.775 | 0.991 / 0.988 | 0.773 / 0.781 |
| Fusion including the evidence score | 0.567 / 0.560 | 0.705 / 0.709 | 0.991 / 0.977 | 0.731 / 0.731 |
| Cross-encoder reranking of the fusion | 0.458 / 0.480 | 0.644 / 0.680 | 0.927 / 0.957 | 0.649 / 0.687 |

## Decisions

- "Closest to the profile's wording" on the Recommended screen uses BM25 and embeddings fused by reciprocal rank. It was
  chosen on the development split. Embeddings alone did slightly better on the test split (0.644 against 0.611 at P@5);
  the choice was not changed after seeing that.
- The cross-encoder is not used: it was worse than the list it reordered and took about 0.5 s per candidate on two threads.
  It was trained for web search questions, which may be why.
- The evidence match score is a weaker ordering but answers a different question (which requirements are shown by the
  profile). It stays a separate column, and eligibility stays separate from both. None is a probability of being hired.
