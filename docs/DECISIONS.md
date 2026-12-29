# Decisions

| # | Decision | Reason | Cost accepted |
|---|---|---|---|
| 1 | Django templates + HTMX, no Alpine or SPA | server rendering; CSP with no inline scripts | fewer rich interactions |
| 2 | pdfplumber + pypdfium2, not PyMuPDF | PyMuPDF is AGPL | slower text extraction |
| 3 | Lexical hashed-stem vectors for "semantic" similarity | offline, deterministic, no model download | misses paraphrases; not a neural embedding |
| 4 | Deterministic mock AI provider is the default | core features and tests need no paid API | AI wording quality is untested by default |
| 5 | Integrity check by term, number, title and date matching | explainable and testable | can reject honest rewording; cannot judge every claim |
| 6 | One generic HTML-form adapter, allow-list only | no platform submission terms have been verified | real platforms are manual |
| 7 | Browser requests are re-issued with `route.fetch(max_retries=0)` | Chromium resends a POST after a dropped connection, which would duplicate an application | upload bytes must be restored into the captured body |
| 8 | Uncertain submissions are terminal until a person resolves them | duplicate applications harm the candidate | manual follow-up |
| 9 | Built CSS and vendored JS are committed | running needs no Node toolchain | rebuild step after template changes |
| 10 | Filesystem storage behind a small interface | enough for one host | S3 backend not written |
