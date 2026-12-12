# 0003. In-memory KD-tree instead of PostGIS

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- We need every station within *k* miles of a route with ~20k vertices, plus each station's
  position (mile marker) along the route, on every cache-miss request.
- There are ~6.6k stations: a few hundred kilobytes of numbers.

## Decision
- Keep all stations in process memory as numpy arrays, including **3D unit vectors**
  (`stations/index.py`). The index is built lazily, guarded by a lock, and rebuilt when a
  fingerprint of the table changes (row count + latest `modified`, re-checked every 30 s).
  Workers warm it up at start.
- Per request: resample the route every 0.5 mi, build a `scipy.spatial.cKDTree` over the
  samples, and run **one** vectorized nearest-neighbour query for all stations with
  `distance_upper_bound` set to the chord length of the corridor (`routing/geo.py`).
- Plain PostgreSQL, **no GeoDjango/PostGIS**.

## Consequences
- The corridor search takes milliseconds and needs no database round trip per request.
- No GDAL/GEOS/PROJ system dependencies, so the Docker image stays slim and the setup is
  simple.
- Mile markers are accurate to about half the sample spacing (±0.25 mi).
- Memory per worker grows with the station count. That is fine up to hundreds of
  thousands of stations.
- Across processes the index is only eventually consistent (up to 30 s). Plans are
  keyed by the data version, so stale plans are not served after the change is seen.

## Alternatives considered
- **PostGIS** (`ST_DWithin` against the route line, `ST_LineLocatePoint` for mile markers):
  the right tool at much larger scale or with frequent writes. Here it costs system
  dependencies and a heavy query per request, and buys nothing.
- **Tree over stations, query per route sample** (`query_ball_point`): thousands of
  queries instead of one, with duplicate hits to merge.
- **Bounding-box SQL prefilter**: a long diagonal route has a huge bounding box, so the
  filter barely removes anything.
