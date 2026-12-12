## What and why

<!-- One or two sentences. Link the issue: "Closes #N". -->

Closes #

## How it was verified

- [ ] `uv run pytest` passes (new behaviour has a test that failed first)
- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `uv run mypy .`
- [ ] Manually exercised (request + response pasted below, if relevant)

## Checklist

- [ ] No new network calls at request time (or the external-call budget is documented)
- [ ] Pure modules still import no Django
- [ ] Money stays `Decimal` in the API
- [ ] Docs updated (README / `docs/architecture.md` / new ADR if a trade-off changed)
