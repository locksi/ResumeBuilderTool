# ATS engine

Deterministic analysis. The number it produces is an **internal estimate**, not any employer's score.

## Scoring (version 2026.1; vacancy analysis 2027.1)

Requirement lines that name nothing in the skill list are kept word for word and count as met when most of their
words appear in the document.

| Category | Weight |
|---|---|
| Parsing and layout | 20 |
| Required keywords | 25 |
| Preferred keywords | 10 |
| Similarity to responsibilities (lexical) | 20 |
| Experience | 15 |
| Education | 10 |

A category the advertisement says nothing about is left out and the rest re-weighted, not awarded free points.
`score()` accepts other weights; there is no settings screen for them.

## Optimisation
Adds evidenced skills the job asks for, spells out acronyms, reorders skills and bullets, adds an evidenced summary
sentence and a labelled target-role headline, then an optional AI wording pass. A change is rejected if it fails the
integrity check, lowers the score, worsens parsing or adds keyword stuffing. Missing qualifications are reported,
never added. Hidden text is detected as a defect and never produced.

## Independent evaluation
See [ATS_EVALUATION.md](ATS_EVALUATION.md). It supersedes the synthetic benchmark below as a measure of accuracy.

## Synthetic benchmark (regression check)
`scripts/benchmark_ats.py` over 32 synthetic resumes and 36 synthetic job ads (`fixtures/ats_corpus`).

| Measure | Precision | Recall |
|---|---|---|
| Requirement extraction | 1.000 | 1.000 |
| Requirement level (mandatory/preferred) accuracy | 1.000 | |
| Skill matching, 1,152 resume-job pairs | 0.985 | 1.000 |

Resume parsing of rendered PDF/DOCX: name, email, employers, titles and start dates 1.000; skills 0.989.
Layout defects: column, hidden-text, tiny-text and image-only cases were each flagged (tiny text is also reported as
columns). 0 of 8 clean documents were flagged.

**Read these as regression checks, not accuracy claims.** Labels come from the generator, not independent annotators;
the phrasing variety is small; the documents are our own renderings. The first run measured extraction precision
0.961 and matching precision 0.951 because negated skills ("X is not required") were counted; that was fixed and
re-measured on the same corpus, so the numbers above are not held-out results. Accuracy on real resumes and
advertisements has not been measured.
