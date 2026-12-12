# Contributing

1. **Open an issue first** (templates in `.github/ISSUE_TEMPLATE/`) describing the problem
   and the acceptance criteria.
2. Branch from `main`, set up with the commands in [`AGENTS.md`](AGENTS.md#commands).
3. Write the failing test first, then the change. Keep the invariants in
   [`AGENTS.md`](AGENTS.md#invariants-do-not-break-these).
4. Run `uv run ruff check . && uv run ruff format . && uv run mypy . && uv run pytest`.
   Optionally install the hooks with `uv run pre-commit install`.
5. Use [Conventional Commits](https://www.conventionalcommits.org/) and reference the issue
   (`Closes #N`). Open a pull request using the template.
6. If the change alters a recorded trade-off, add an ADR in `docs/adr/` (see the template).
