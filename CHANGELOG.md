# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Fuel plan API: `POST`/`GET /api/v1/routes/fuel-plan/` returns the route, the cheapest fuel
  stops, total gallons and cost, GeoJSON and a map link, with per-request `meta`
  (external calls, cache hit, timing) (#7, #9).
- HTML map of a plan with Leaflet and OpenStreetMap (`/api/v1/routes/map/`) (#9).
- Stations list with state filter and price ordering, health endpoint, and OpenAPI with
  Swagger UI (#9).
- Greedy optimal refuelling planner, verified against a linear program with Hypothesis (#4).
- Practical plans: purchases under `MIN_STOP_GALLONS` are folded into neighbouring stops,
  and an empty truck picks the best first station within `START_GRACE_MILES` (#8).
- In-memory station index and KD-tree corridor search (#6).
- OSRM routing provider behind an interface, with timeouts, bounded retries and
  two-level caching (#7).
- Offline geocoding with the US Census Gazetteer, plus committed city geocodes from a
  one-off Nominatim batch (#2, #5).
- Idempotent fuel price import: US-only, lowest price per OPIS ID (#3).
- Docker image (multi-stage, non-root) and docker-compose stack with PostgreSQL and
  Redis (#11).
- CI: lint, types, bandit, pip-audit, deploy checks, tests on PostgreSQL, image build (#12).
- README, Postman collection (#13); AGENTS.md, architecture diagrams, ADRs, issue and PR
  templates, Dependabot, security and contributing guides (#15).

### Fixed
- OpenStreetMap tiles were blocked (403) on the map page because no `Referer` was sent (#10).
- The container healthcheck failed behind the production HTTPS redirect (#14).
