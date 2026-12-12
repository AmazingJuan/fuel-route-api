# 0006. Pure domain modules and one thin service, no full service/selector layer

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- *Two Scoops of Django* (section 4.5.1) describes the `services.py` + `selectors.py` pattern
  but is **skeptical** of it. The authors have seen such projects fail more often, and
  recommend "fat models, utility modules, thin views".
- The heavy logic here (geometry, optimization, parsing) has nothing to do with the ORM.
  It is algorithmic and must be tested exhaustively.

## Decision
- Put the logic in **pure utility modules** with no Django imports: `geo.py`,
  `optimizer.py`, `gazetteer.py`, `locations.py`, `fuel_prices.py`, `city_geocodes.py`.
- Keep **one** orchestration module per use case (`routing/services.py`, plus
  `geocoding/services.py` for resolution). It does I/O (cache, provider, index) and
  translates domain exceptions into HTTP-facing ones in a single place.
- Views stay thin: validate with a serializer, call the service, serialize the result.
- No `selectors.py`: the few queries live on the model or in the index builder.

## Consequences
- The parts that matter most can be tested without a database or Django: property tests
  run thousands of cases in seconds.
- HTTP status codes are decided in one module (`core/exceptions.py` + `routing/services.py`).
- A newcomer finds the flow of a request in a single file of under 300 lines.

## Alternatives considered
- **Full HackSoft-style service/selector layer**: more indirection than this project needs,
  and the book warns against it.
- **Logic in model methods or managers**: the optimizer and geometry don't belong to any
  model, and the ORM would leak into code that should stay pure.
