# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository. Read this first;
[`docs/architecture.md`](docs/architecture.md) and [`docs/adr/`](docs/adr/) have the details.

## What this is

A Django 6.1 + DRF API. Given a start and a finish inside the USA, it returns the driving
route, the cheapest fuel stops (500 mi range, 10 mpg) and the total fuel cost. It makes
**one** routing call per new trip (OSRM) and **zero** on cache hits. Geocoding is offline.

## Commands

Python 3.14, dependencies managed with [uv](https://docs.astral.sh/uv/) (`uv.lock` is the
source of truth). PostgreSQL is used in every environment, including tests.

```bash
uv sync                                   # install (creates .venv)
docker compose up -d db redis             # PostgreSQL + Redis for local work and tests
uv run python manage.py migrate
uv run python manage.py import_fuel_prices
uv run python manage.py runserver

uv run pytest                             # all tests (no network; OSRM/Nominatim mocked)
uv run pytest --cov                       # coverage gate: 90 % (currently 99 %)
uv run pytest fuel_route/routing -k optimizer   # one area
uv run ruff check . && uv run ruff format .     # lint + format
uv run mypy .                             # strict, django-stubs + drf-stubs
uv run bandit -q -r fuel_route config -x '*/tests/*'

docker compose up --build                 # full stack on :8000 (migrates + imports on start)
```

Run `ruff check`, `ruff format`, `mypy` and `pytest` before declaring a change done. CI
(`.github/workflows/ci.yml`) runs all of them plus pip-audit, `check --deploy`, a migrations
check and a Docker build.

## Map of the code

```
config/settings/{base,local,test,production}.py   environment-driven settings
fuel_route/core/        TimeStampedModel, HTTP exceptions, problem+json handler, health, api_urls
fuel_route/geocoding/   Gazetteer matching, query parsing, city geocodes, resolve_location
fuel_route/stations/    Station model, CSV reader, import/geocode commands, StationIndex, api/
fuel_route/routing/     geo.py, optimizer.py, providers/, services.py, geojson.py, api/, map template
data/                   committed inputs: OPIS CSV, Census Gazetteer, city_geocodes.csv
docs/                   architecture.md, adr/, postman_collection.json
```

A request flows view → `routing/services.py::plan_fuel_route` → (`geocoding/services.py`,
`stations/index.py`, `routing/providers/`, `routing/geo.py`, `routing/optimizer.py`).

## Invariants: do not break these

1. **External-call budget.** Serving a request makes at most **one** routing call and **no**
   geocoding calls. Never call Nominatim or any geocoder at request time. `meta.external_calls`
   must stay truthful.
2. **Pure modules stay pure.** `routing/geo.py`, `routing/optimizer.py`,
   `geocoding/gazetteer.py`, `geocoding/locations.py`, `geocoding/city_geocodes.py` and
   `stations/fuel_prices.py` import no Django (no settings, ORM or HTTP). Pass configuration
   in as arguments.
3. **Money is `Decimal`.** Prices are stored as `DecimalField`; costs are quantized with
   `ROUND_HALF_UP` and serialized as strings. The optimizer may use floats internally,
   but nothing that leaves the API as money may be a float.
4. **Optimizer correctness is proven, not assumed.** Any change to `optimizer.py` must keep
   `test_greedy_matches_linear_programming_optimum` and the consolidation property tests
   green. Do not weaken them, and add a property when you add behaviour.
5. **HTTP status codes are decided in one place.** Pure modules raise domain exceptions;
   `routing/services.py` maps them to `core/exceptions.py`; the DRF handler renders
   problem+json. Don't return error `Response`s from views ad hoc.
6. **Never expose sequential primary keys.** Stations are identified by `opis_id`.
7. **Tests never touch the network.** Mock HTTP with `respx`. Tests that need stations use
   `StationFactory` and `routing/tests/helpers.py` (a straight fake OSRM route plus stations
   placed on it).
8. **Cache keys include everything that changes the answer**, including the station data
   version. If you add a planning parameter, add it to the plan key in `services.py`.

## Conventions

- **Layout and style follow *Two Scoops of Django*:** small single-purpose apps, API code
  in `<app>/api/`, project-wide routes in `core/api_urls.py` under the `api` namespace and
  `/api/v1/`, explicit serializer `fields`, one logger per module (`logger =
  logging.getLogger(__name__)`, no `print`), and settings only from the environment.
- **Typing:** mypy `strict`. New code is fully annotated; avoid `Any` outside DRF glue.
- **Tests:** pytest-django, inside each app's `tests/` package. Unit tests for pure modules,
  API tests through `APIClient`, Hypothesis for algorithmic code. Write the failing test
  first.
- **Commits:** [Conventional Commits](https://www.conventionalcommits.org/) (`feat(routing): …`,
  `fix(map): …`, `docs: …`), one logical change per commit, and reference the issue
  (`Closes #N`).
- **Decisions:** a change that alters a trade-off in `docs/adr/` gets a new ADR that
  supersedes the old one.

## Common tasks

**Add a routing provider** (e.g. OpenRouteService)
1. Subclass `RoutingProvider` in `fuel_route/routing/providers/<name>.py`. Implement
   `route(origin, destination) -> Route` with one HTTP call, and raise `NoRouteError`,
   `RoutingTimeoutError` or `RoutingError`.
2. Accept the constructor kwargs used by `providers/__init__.py::get_routing_provider`.
3. Point `ROUTING_PROVIDER["BACKEND"]` at it and add respx-mocked tests mirroring
   `tests/test_osrm.py`.

**Add a request parameter to the fuel plan**
Add it to `FuelPlanRequestSerializer` and `REQUEST_FIELDS`, pass it through
`plan_fuel_route` → `_compute_plan`, include it in the plan cache key, return it in
`FuelPlanSerializer` if it's relevant, and extend `routing/tests/test_api.py`.

**Refresh fuel prices**
Replace `data/raw/fuel-prices-for-be-assessment.csv`, run
`manage.py geocode_station_cities` (add `--nominatim` only if new cities appear; it is a
network batch, so commit its output), then `manage.py import_fuel_prices`. Plans cached
with the old data are bypassed automatically through the data version.

## Gotchas

- `data/raw/*.csv` is external input: parse it with `csv` only and never `eval` its contents.
- The map page sets `Referrer-Policy: strict-origin-when-cross-origin`; OpenStreetMap
  rejects tile requests without a referer (see issue #10).
- `/api/v1/health/` is exempt from the HTTPS redirect so the container healthcheck works.
- The station index is per process and refreshes within 30 s of a data change
  (`stations/index.py`).
- The Gazetteer only knows US places; `parse_location_query` requires a state for city names.
