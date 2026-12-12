# 0001. Geocode offline with the US Census Gazetteer

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- The price file has no coordinates. Addresses are highway exits (`I-44, EXIT 283 & US-69`),
  so only **city + state** is reliable: 3,813 distinct US pairs.
- User input (`"Chicago, IL"`) must also become coordinates.
- The brief asks for few external calls ("one is ideal") and fast responses. A geocoding call
  per request would spend the budget before routing even starts.

## Decision
- Use the **US Census Gazetteer (Places)**, a public file with the internal point of every US
  incorporated place and census-designated place. It is committed under `data/gazetteer/` and
  matched by normalized `(name, state)`: abbreviations, Census suffixes, consolidated cities,
  spacing variants (`geocoding/gazetteer.py`).
- Resolve the cities the Gazetteer does not know **once** with Nominatim (1 req/s, generic
  User-Agent, answers validated to lie inside the US), and **commit** the result
  (`data/geocoded/city_geocodes.csv`, built by `manage.py geocode_station_cities --nominatim`).
- Resolve user queries with the same Gazetteer, then with the committed table. Coordinates are
  accepted directly and checked against per-state extents.

## Consequences
- Zero geocoding calls at runtime; resolution costs microseconds after a one-time load
  (~32k places) at worker start.
- 3,806 of 3,813 cities are covered (99.8 %); 8 stations are skipped and logged.
- Station positions are **city centroids**, accurate to a few miles. This is acceptable for a
  10-mile corridor, and each stop reports its `offset_miles`.
- Only US places are known. Free-form addresses and ZIP codes are out of scope; users can
  send `lat,lng` for anything else inside the US.
- The point-in-USA check uses per-state extents. It rejects other countries and the oceans,
  but is coarse right at the border (e.g. parts of southern Ontario fall inside New York's
  box). Routing and the US-only station set limit the impact.

## Alternatives considered
- **Geocoding API per request** (Nominatim, Mapbox, Google): network latency on every
  request, rate limits and keys, and it spends the external-call budget.
- **Geocoding each station address**: exit-style addresses geocode poorly, and it means
  thousands of calls for little extra accuracy.
- **GeoNames or OSM extracts**: larger and noisier; the Gazetteer is official, small and
  matches the US place names used in the price file.
