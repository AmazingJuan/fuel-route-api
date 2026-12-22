# Fuel Route API

[![CI](https://github.com/AmazingJuan/spotter-fuel-route/actions/workflows/ci.yml/badge.svg)](https://github.com/AmazingJuan/spotter-fuel-route/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/python-3.14-3776ab)
![Django 6.1](https://img.shields.io/badge/django-6.1-0c4b33)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Coverage 99%](https://img.shields.io/badge/coverage-99%25-brightgreen)

A Django REST Framework API that takes a start and a finish inside the USA and returns
the driving route, the **cheapest places to fuel up** along it, and the **total fuel cost**
for a truck with a 500-mile range that does 10 miles per gallon.

- **One routing call per new trip, zero on repeats.** Geocoding is offline; the route is cached.
- **Fast.** ~30 ms of our own compute for a coast-to-coast trip; ~3 ms when the plan is cached.
  The rest of a first request is the free routing server (1–3 s).
- **Provably cheapest.** The optimizer is checked against an exact linear program on
  hundreds of random routes (Hypothesis).

Built with Django 6.1, DRF 3.18, PostgreSQL, Redis, numpy/scipy and OSRM.

**Documentation:** [Architecture and diagrams](docs/architecture.md) ·
[Decision records (ADRs)](docs/adr/) · [Guide for contributors and AI agents](AGENTS.md) ·
[Changelog](CHANGELOG.md)

---

## Quick start

```bash
git clone https://github.com/AmazingJuan/spotter-fuel-route.git && cd spotter-fuel-route
docker compose up --build
curl -s -X POST localhost:8000/api/v1/routes/fuel-plan/ \
     -H 'Content-Type: application/json' \
     -d '{"start": "Chicago, IL", "finish": "Los Angeles, CA"}'
```

The container runs migrations and imports the price file on start (idempotent).
Then open:

| What | URL |
|------|-----|
| Map of a plan | <http://localhost:8000/api/v1/routes/map/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA> |
| Swagger UI | <http://localhost:8000/api/docs/> |
| Postman collection | [`docs/postman_collection.json`](docs/postman_collection.json) (`baseUrl` = `http://localhost:8000`) |

### Without Docker for the app (development)

```bash
uv sync                                  # Python 3.14, creates .venv from uv.lock
docker compose up -d db redis            # PostgreSQL + Redis only
cp .env.example .env
uv run python manage.py migrate
uv run python manage.py import_fuel_prices
uv run python manage.py runserver
```

---

## API

### `POST /api/v1/routes/fuel-plan/` (also `GET` with query parameters)

| Field | Required | Description |
|-------|----------|-------------|
| `start`, `finish` | yes | `"Chicago, IL"`, `"Chicago, Illinois"`, `"Austin TX"` or `"41.8781,-87.6298"` |
| `corridor_miles` | no | How far off the route a station may be (default `10`, 0.5–50) |
| `initial_fuel_miles` | no | Range already in the tank at the start (default `0`, empty) |

Response (trimmed):

```json
{
  "start":  {"query": "Chicago, IL", "label": "Chicago, IL", "lat": 41.837045, "lng": -87.684939},
  "finish": {"query": "Los Angeles, CA", "label": "Los Angeles, CA", "lat": 34.019394, "lng": -118.410825},
  "distance_miles": 2028.9,
  "duration_hours": 35.61,
  "vehicle": {"range_miles": 500.0, "mpg": 10.0, "tank_gallons": 50.0},
  "fuel_stops": [
    {"order": 1, "opis_id": 70180, "name": "Gulf", "address": "SR-83",
     "city": "Bensenville", "state": "IL", "lat": 41.958011, "lng": -87.943825,
     "mile_marker": 14.5, "offset_miles": 6.1, "price_per_gallon": "3.059",
     "gallons": "20.224", "cost": "61.87"},
    "... 9 more stops"
  ],
  "total_gallons": "202.892",
  "total_cost": "615.88",
  "warnings": [],
  "map": {"html_url": "http://localhost:8000/api/v1/routes/map/?start=...",
          "geojson": {"type": "FeatureCollection", "features": ["route, start, finish, stops"]}},
  "meta": {"routing_provider": "osrm", "external_calls": 1, "cache_hit": false, "elapsed_ms": 1985.6}
}
```

Money is returned as decimal strings (never floats). `meta` shows, for every request,
how many routing calls were made and whether the plan came from the cache.

**Errors** use one shape (in the spirit of RFC 9457, `application/problem+json`):

```json
{"type": "location_outside_usa", "title": "Bad Request", "status": 400,
 "detail": "'19.4326,-99.1332' is not inside the United States."}
```

| Status | `type` | When |
|--------|--------|------|
| 400 | `invalid`, `location_not_found`, `location_outside_usa` | Bad input, unknown place, not in the USA |
| 422 | `route_not_found`, `route_not_feasible` | No road route, or a stretch longer than 500 mi without stations |
| 429 | `throttled` | Rate limit (anonymous, 120/min by default) |
| 502 / 504 | `routing_provider_error` / `routing_provider_timeout` | OSRM failed / timed out (after bounded retries) |

### Other endpoints

- `GET /api/v1/routes/map/?start=…&finish=…` renders the same plan with Leaflet and OpenStreetMap.
- `GET /api/v1/stations/?state=TX&ordering=price` lists stations (paginated).
- `GET /api/v1/health/` checks liveness and that the database answers.
- `GET /api/docs/` is the Swagger UI, and `/api/schema/` is the OpenAPI 3 schema.

---

## How it works

The diagrams in [`docs/architecture.md`](docs/architecture.md) cover the system context,
containers, code structure, the request sequence, the data pipeline, the optimizer and
error mapping. In short:

```
"Chicago, IL" ─┐   offline Gazetteer     ┌─ cache hit? ──► plan (≈3 ms)
"Los Angeles" ─┴─► lookup (no network) ──┤
                                         └─ miss ─► OSRM: 1 HTTP call ─► route polyline
                                                                           │
             in-memory KD-tree over the route ◄── resample every 0.5 mi ◄──┘
             (6,618 stations as unit vectors)
                       │ stations within the corridor + their mile markers
                       ▼
             greedy optimizer (O(n log n)) ─► stops, gallons, cost ─► cache ─► JSON + GeoJSON
```

### 1. Data preparation (once, offline)

The price file has **no coordinates**, only highway-exit addresses, so stations are geocoded by
**city + state**:

1. The **US Census Gazetteer (Places)** is a public file with the centroid of every US city/town,
   committed under `data/gazetteer/`. Names are normalized (`St.`→`Saint`, `Ft`→`Fort`, Census
   suffixes such as `city`/`CDP`/`(balance)`, consolidated cities, `Mc Calla`↔`McCalla`).
   It resolves **3,587 of 3,813** cities.
2. The remaining 226 were resolved **once** against OpenStreetMap Nominatim (1 req/s, as its usage
   policy asks); 219 succeeded. The result is committed in `data/geocoded/city_geocodes.csv`, so
   **neither the app nor a reviewer ever needs that call** (`manage.py geocode_station_cities`).
3. `manage.py import_fuel_prices` loads the stations in one transaction (upsert by OPIS ID, safe to
   rerun).

| Price file rows | 8,151 |
|---|---|
| Dropped: outside the USA (Canadian provinces) | 620 |
| Duplicated OPIS IDs, **lowest price kept** | 905 |
| Dropped: city not geocodable | 8 |
| **Stations imported** | **6,618** |

### 2. Request flow

1. **Geocoding without network.** User text is resolved with the same Gazetteer. Coordinates are
   accepted directly and rejected if they fall outside every state's extent.
2. **One routing call.** OSRM (`router.project-osrm.org`, free, no key) returns the full geometry in
   one request. It is behind a `RoutingProvider` interface (`fuel_route/routing/providers/`), so
   OpenRouteService or GraphHopper is one class away. Timeouts (3 s connect / 15 s read), bounded
   retries with exponential backoff, and typed errors mapped to 422/502/504.
3. **Stations near the route.** All stations live in memory as numpy unit vectors (loaded once per
   process and rebuilt when the table changes). The route is resampled every 0.5 mi and put in a
   `scipy.spatial.cKDTree`. One vectorized query returns every station within the corridor, its
   distance from the route and its **mile marker**. On the sphere, chord distance maps exactly to
   great-circle distance.
4. **Optimizer** (`fuel_route/routing/optimizer.py`, pure Python, no Django), the classic
   *gas station problem*:
   - at a station, if a **cheaper** one is within range, buy **just enough** to reach it;
   - otherwise, if the destination is within range, buy just enough to arrive;
   - otherwise **fill up** and go to the cheapest station within range.

   This greedy rule is optimal for a fixed route. The test suite proves it on random instances
   against an exact **linear program** (`scipy.optimize.linprog`) with Hypothesis.
5. **Practical stops.** The exact optimum sometimes says "stop and buy 0.15 gal" to save a cent.
   Purchases smaller than `MIN_STOP_GALLONS` (5) are folded into the previous or next stop when the
   tank allows it. For Chicago→Los Angeles that takes **17 stops down to 10 for $0.19 more
   (+0.03%)**. Property tests check that every consolidated plan is still drivable. Set
   `MIN_STOP_GALLONS=0` for the exact optimum.
6. **Caching** (Django cache framework: Redis in Docker, local memory in development). Routes
   and plans are cached for 24 h, keyed by coordinates rounded to ~11 m plus the parameters and a
   fingerprint of the station data. A different corridor on a known trip reuses the cached route,
   so it needs **0** routing calls.

### Assumptions (all configurable through environment variables)

- **The truck starts empty**, so `total_cost` pays for **every mile of the trip**, which I read as
  the honest meaning of "total money spent". It may drive up to `START_GRACE_MILES` (30) to its
  first station; every candidate first station is tried and the cheapest plan wins. If no station
  is that close, the plan assumes a full tank and says so in `warnings`. Pass
  `initial_fuel_miles` to start with fuel.
- The truck arrives at the destination with an empty tank (nothing is bought that isn't burned).
- Station coordinates are **city centroids** (the file only has exit numbers). `offset_miles` is
  reported per stop. The detour to reach a station is not added to the fuel bill.
- Range: 500 mi, 10 mpg, so a 50 gal tank. Prices are the file's retail prices.

---

## Performance

Measured on a laptop; the first call depends on the public OSRM server.

| Request | Time |
|---------|------|
| Chicago → Los Angeles, first call (1 OSRM call) | ~2–3 s total, of which **~32 ms** is our compute |
| Same trip again (Redis cache) | **~3 ms** in the service, ~30 ms over HTTP (250 KB GeoJSON) |
| New York → Miami, first call | ~0.5–2 s |

Each Gunicorn worker loads the Gazetteer (32k places) and the station index at startup
(`fuel_route/routing/warmup.py`), so no user request pays for that.

---

## Project layout

```
config/                  settings/{base,local,test,production}.py, urls.py, wsgi.py
fuel_route/
  core/                  TimeStampedModel, API exceptions, problem+json handler, health, api_urls
  users/                 custom User model (from day one)
  geocoding/             Gazetteer matching, query parsing, city geocodes, Nominatim (batch only)
  stations/              Station model, CSV reader, import commands, in-memory index, api/
  routing/               geo.py, optimizer.py, providers/, services.py, geojson.py, api/, map template
data/                    raw price file, Census Gazetteer, committed city geocodes
docs/                    Postman collection
```

## Two Scoops of Django practices applied

| Practice (book chapter) | Where |
|---|---|
| Repository root, `config/` and a package of small apps (3, 4) | layout above |
| Split settings, secrets from the environment, fail without `SECRET_KEY` in production (5) | `config/settings/`, `.env.example` |
| Same database engine everywhere (2) | PostgreSQL in dev, tests, CI and Docker |
| Pinned, reproducible dependencies (2, 5) | `uv` + `uv.lock` (the modern form of split requirements files) |
| Abstract `TimeStampedModel`, explicit `Meta`, constraints, `DecimalField` for money (6) | `core/models.py`, `stations/models.py` |
| Custom user model from the start (22) | `users/` |
| Fat models, utility modules, thin views; skeptical of service layers (4.5.1, 8) | pure `optimizer.py`/`geo.py`; a single orchestrating `services.py`; no `selectors.py` |
| API code in `app/api/`, project-wide `api_urls`, URL namespaces and versioning (17) | `*/api/`, `core/api_urls.py`, `/api/v1/` |
| Explicit serializer fields; never expose sequential IDs (17, 28.15, 28.28) | stations expose `opis_id`, never `pk` |
| Rate limiting and documented API (17.6, 17.7) | `AnonRateThrottle`, drf-spectacular |
| Validate all input (28.11) | request serializers, CSV row validation |
| XSS and SRI on external assets (28.9, 28.30) | `json_script`, `textContent`, Leaflet with `integrity` |
| Production security settings and `check --deploy` (28) | `production.py`, CI |
| Logging, one logger per module, no `print` (29) | `LOGGING` in `base.py` |
| Testing and coverage game (24) | pytest-django, factory_boy, Hypothesis, respx; **99 % coverage** |
| Continuous integration (34) | `.github/workflows/ci.yml` |

## Quality

```bash
uv run pytest --cov            # 147 tests, coverage gate at 90 % (currently 99 %)
uv run ruff check . && uv run ruff format --check .
uv run mypy .                  # strict, with django-stubs and djangorestframework-stubs
uv run bandit -r fuel_route config -x '*/tests/*'
```

Tests never touch the network: OSRM and Nominatim are mocked with `respx`. CI runs lint, types,
security audit (bandit, pip-audit), `check --deploy`, the test suite against PostgreSQL, a
migrations check and a Docker build.

## Trade-offs and what I'd do next

- **No PostGIS.** GeoDjango needs GDAL and friends for a problem that ~7k points in a KD-tree
  solve in milliseconds. With hundreds of thousands of stations I would move to PostGIS
  (`ST_DWithin` on a route buffer) or an H3 index.
- **City-level station positions.** Real coordinates per truck stop (e.g. from OPIS) would make
  `offset_miles` exact and allow a detour cost in the optimizer.
- **Public OSRM demo server.** It is free and keyless but rate-limited and best effort. For
  production I would self-host OSRM with US data, which would also make the first call ~50 ms.
- **Payload size.** The route geometry is returned as GeoJSON (~0.25 mi between points). An
  encoded polyline would cut it ~5×. I kept GeoJSON because Postman and any map library read
  it directly.

## Contributing

Issues and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately, as described in
[SECURITY.md](SECURITY.md).

## License

The source code is released under the [MIT License](LICENSE) © Juan Avendaño.

**Data is not covered by that license.** `data/gazetteer/` is the US Census Bureau Gazetteer
(public U.S. government data). `data/raw/fuel-prices-for-be-assessment.csv` is a third-party fuel
price file that came with the take-home assignment this project answers; its terms are not mine to
grant. If you reuse the project, replace it with a price source you have the right to use.
