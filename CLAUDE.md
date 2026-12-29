# CareerPilot AI: notes for working in this repository

## Commands
- `uv run pytest` (needs PostgreSQL+pgvector and Redis on localhost; browser tests need Chromium)
- `uv run ruff check . && uv run ruff format --check . && uv run mypy apps config`
- `scripts/build_css.sh` after changing Tailwind classes in templates (`static/css/app.css` is committed)
- `uv run python scripts/benchmark_ats.py --write` after changing the ATS engine

## Rules that must hold
- Never invent candidate facts. Resume, cover letter and screening text must pass `ats_engine/integrity.py`.
- All candidate access goes through `Candidate.objects.for_user(user, write=...)`.
- Application state changes only through `applications/states.transition()`.
- A submission with an unknown outcome is `SUBMISSION_UNCERTAIN` and is never retried.
- No CAPTCHA solving, stealth or access-control bypass. No real submissions or real email in tests.
- Browser requests go through `GenericFormAdapter._guard_network`: it stops Chromium resending a POST.
- The CSP forbids inline scripts; put JavaScript in `static/js/app.js`.
- Do not report a feature as working unless a test or a recorded run shows it.
