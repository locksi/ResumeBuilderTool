# Contributing

1. Branch from the default branch.
2. Add tests with each change. Use synthetic data only; never commit real resumes, addresses or credentials.
3. Run `uv run ruff check . && uv run ruff format --check . && uv run mypy apps config && uv run pytest`.
4. Commit messages use `feat:`, `fix:`, `test:`, `docs:`, `infra:` or `chore:`.
5. Install hooks with `uv run pre-commit install`.

New job sources or submission adapters need evidence that the platform permits the access, and must update
[docs/JOB_SOURCES.md](docs/JOB_SOURCES.md) or [docs/APPLICATION_ADAPTERS.md](docs/APPLICATION_ADAPTERS.md).

Dependencies are pinned in `uv.lock`. Check the licence of a new one: PyMuPDF was rejected for its AGPL terms.
