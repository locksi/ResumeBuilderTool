# External skill extraction and ATS benchmark (Phase 3)

Settings were chosen on development splits only. Each test split was run once, after the settings were fixed, and
nothing was changed afterwards. Raw figures: `fixtures/ats_eval/extraction.json` and `fixtures/ats_eval/results.json`
(label `phase3`).

## Why the earlier recall was 13-19%

The engine knew only a curated list of named technologies. The annotated datasets mark what people actually write:
"communicate with stakeholders", "knowledge of tax law", "forklift licence". A list of names cannot find those.
Adding the O*NET and ESCO vocabularies (tens of thousands of names) did not help either: recall stayed at 16-21%,
because advertisements rarely use a taxonomy's wording.

## What is used now

1. The curated list and the O*NET/ESCO vocabulary: give found mentions a normal name and catch certifications.
2. A small token classifier (encoder `all-MiniLM-L12-v2`, fine-tuned on the SkillSpan and GREEN **training** splits),
   exported to 8-bit ONNX (34 MB). It decides what is a skill mention.
3. Wording rules: negation, required or preferred, how strongly a person claims a skill.
4. Optional, off by default: a local language model can be asked for requirements that were missed. Only phrases
   copied from the advertisement are shown, and nothing is scored from them.

Evaluated and not used: SkillNER (needs spaCy and a fixed taxonomy, so it has the vocabulary's limit); adding every
vocabulary hit to the tagger's output (cost about 5 points of precision on development data for 1 of recall).

## Skill spans on third-party annotations (CC BY 4.0)

P / R / F1. "Partial" counts a found span that overlaps a labelled one; "exact" needs both ends to match.

| Test set | Method | Partial | Exact |
|---|---|---|---|
| SkillSpan, 3569 sentences, 2265 spans | Curated list (before) | 0.64 / 0.18 / 0.29 | 0.41 / 0.12 / 0.18 |
| SkillSpan | Application (now) | **0.84 / 0.85 / 0.84** | 0.44 / 0.55 / 0.49 |
| GREEN, 335 sentences, 698 spans | Curated list (before) | 0.63 / 0.13 / 0.21 | 0.27 / 0.06 / 0.10 |
| GREEN | Application (now) | **0.95 / 0.75 / 0.83** | 0.42 / 0.44 / 0.43 |

Targets were precision and recall of at least 0.80. With partial matching SkillSpan meets both; **GREEN meets
precision and misses recall (0.75)**. With exact matching the target is not met on either set: the model often marks a
shorter or longer phrase than the annotator did. The development GREEN recall (0.81) did not carry over to its test split.

By document type (SkillSpan's two sources, partial): technology advertisements 0.86 / 0.86, in-house postings
0.81 / 0.84. Neither dataset labels occupations, so occupation is measured below on hand-written advertisements.

Cost on 4 CPU threads: 8 ms a sentence one at a time, 2.6 ms batched, about 300 MB peak memory, no GPU.

## Hand-written evaluation set

55 resumes and 55 advertisements per split in `fixtures/ats_eval`. **Written by the developer of this project, not by
independent annotators**, so treat these figures as regression checks more than as evidence of real-world accuracy.

| Measure (test split) | Before Phase 3 | Now | Target |
|---|---|---|---|
| Resume field accuracy | 0.976 | 0.998 | 0.98, met |
| Unsupported claim recall (free text) | 0.64 | 0.945 (3 of 55 missed) | 0.95, **just missed** |
| Unsupported claim precision | 0.97 | 0.98 | |
| Requirement extraction precision / recall | 0.97 / 0.82 | 0.97 / 0.88 | |
| Required versus preferred accuracy | 0.88 | 0.84, **worse** | |

The last line is a regression: more requirements are found now, and the extra ones are more often given the wrong
level. Rewrites proposed by a model are checked separately (recall 0.86, precision 0.76 on the test split, unchanged).

### Requirement extraction by occupation

| Split | Occupation | Advertisements | Precision | Recall | Level accuracy |
|---|---|---|---|---|---|
| dev | it_support | 5 | 0.92 | 1.00 | 1.00 |
| dev | ward_nursing | 5 | 0.88 | 0.81 | 0.88 |
| dev | warehouse | 5 | 0.96 | 0.90 | 0.94 |
| dev | bookkeeping | 5 | 1.00 | 1.00 | 0.95 |
| dev | software_backend | 5 | 0.97 | 1.00 | 1.00 |
| dev | primary_teaching | 5 | 0.88 | 1.00 | 1.00 |
| dev | hotel_front_office | 5 | 1.00 | 0.91 | 0.80 |
| dev | security | 5 | 0.96 | 1.00 | 1.00 |
| dev | electrical | 5 | 1.00 | 0.84 | 0.94 |
| dev | digital_marketing | 5 | 0.93 | 0.96 | 0.83 |
| dev | customer_service | 5 | 1.00 | 0.91 | 0.80 |
| test | devops | 5 | 0.94 | 0.90 | 0.63 |
| test | pharmacy | 5 | 0.94 | 0.76 | 0.88 |
| test | procurement | 5 | 0.95 | 0.82 | 0.67 |
| test | human_resources | 5 | 0.96 | 0.95 | 0.90 |
| test | data_analysis | 5 | 0.96 | 1.00 | 0.87 |
| test | kitchen | 5 | 1.00 | 0.68 | 1.00 |
| test | construction | 5 | 0.95 | 0.86 | 1.00 |
| test | social_work | 5 | 1.00 | 0.78 | 0.94 |
| test | design | 5 | 0.96 | 0.96 | 0.86 |
| test | sales | 5 | 1.00 | 0.96 | 0.91 |
| test | transport | 5 | 1.00 | 0.95 | 0.72 |

The weakest groups are kitchen, pharmacy and social work, whose wording is furthest from the technology-heavy
training data.

## Remaining failure categories

- Span boundaries: "manage a team of five engineers" against a label of "manage a team".
- Duties written as ordinary sentences in GREEN that the model leaves unmarked (most of its missed recall).
- Vocabulary from trades, care and hospitality.
- English only. Nothing here was tried on another language.

## Reproducing

```bash
uv run python scripts/fetch_eval_data.py
```

```bash
uv run python scripts/benchmark_extraction.py --split test
```

```bash
uv run python scripts/evaluate_ats.py
```

Retraining needs `torch` and `transformers`, which the application does not; see `scripts/train_skill_tagger.py`.
