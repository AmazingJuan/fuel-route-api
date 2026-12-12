# 0002. One routing call per trip, behind a provider interface

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- The brief asks for a free routing API, ideally **one** call per request (two or three
  acceptable), and responses "the quicker the better".
- Free routing services are best-effort: they time out, rate-limit and change.

## Decision
- **OSRM** (`router.project-osrm.org`): free, no API key, and returns the **full geometry** in a
  single request (`overview=full&geometries=geojson`).
- Hide it behind `RoutingProvider` (`routing/providers/base.py`); the backend is chosen in
  settings (`ROUTING_PROVIDER["BACKEND"]`).
- httpx with explicit connect/read timeouts (3 s / 15 s), **at most two retries** with
  exponential backoff on timeouts, 429 and 5xx, and typed errors mapped to 422/502/504.
- **Two-level cache** (Django cache framework, Redis in production): the route by rounded
  coordinates, and the computed plan by every input that affects it plus the station data
  version. TTL 24 h.
- Every response reports `meta.external_calls` and `meta.cache_hit`.

## Consequences
- A new trip makes exactly 1 routing call; a repeat makes 0 (~3 ms). A new corridor or
  starting fuel on a known trip also makes 0.
- Cold latency is dominated by the public OSRM server (1–3 s for a coast-to-coast route);
  our own compute is ~32 ms.
- Swapping in OpenRouteService or GraphHopper means one new class; no other code changes.
- The public OSRM demo server is not meant for production traffic. See "next steps" in the
  README: self-host OSRM with US data.

## Alternatives considered
- **OpenRouteService / GraphHopper free tiers**: need API keys, which make setup harder for
  reviewers, and have daily quotas.
- **Polyline encoding** (`polyline6`): the payload is ~5× smaller, but measured end-to-end
  savings were only ~150 ms, because the server's compute time dominates. Kept GeoJSON
  for simplicity.
