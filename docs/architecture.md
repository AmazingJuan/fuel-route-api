# Architecture

This page explains how the Fuel Route API is put together and why. Every diagram is
Mermaid, so GitHub renders it and it lives next to the code it describes. The decisions
behind it are recorded as [ADRs](adr/).

- [1. System context](#1-system-context)
- [2. Runtime containers](#2-runtime-containers)
- [3. Code structure](#3-code-structure)
- [4. Request lifecycle](#4-request-lifecycle)
- [5. Data pipeline](#5-data-pipeline)
- [6. Finding stations along the route](#6-finding-stations-along-the-route)
- [7. The optimizer](#7-the-optimizer)
- [8. Caching](#8-caching)
- [9. Errors](#9-errors)

---

## 1. System context

Who talks to the API, and which external services it depends on. Only **one** external
service is used while serving a request: OSRM, and at most once per new trip.

```mermaid
flowchart LR
    client(["API client<br/>Postman · curl · frontend"])
    browser(["Browser<br/>HTML map page"])

    subgraph system["Fuel Route API"]
        api["Django + DRF"]
    end

    osrm[("OSRM<br/>router.project-osrm.org")]
    tiles[("OpenStreetMap<br/>tile servers")]

    subgraph offline["Offline inputs (committed to the repo)"]
        csv[/"OPIS fuel price CSV"/]
        gaz[/"US Census Gazetteer"/]
        nom[("Nominatim<br/>one-off batch")]
    end

    client -- "JSON over HTTPS" --> api
    browser -- "GET /api/v1/routes/map/" --> api
    api -- "1 call per new trip<br/>0 on cache hits" --> osrm
    browser -. "map tiles<br/>(not counted against the API)" .-> tiles
    csv --> api
    gaz --> api
    nom -. "used once to build<br/>city_geocodes.csv" .-> api
```

| External dependency | When | Budget |
|---|---|---|
| OSRM routing | First request for a start/finish pair | **1 call**, retried at most twice on transient errors |
| OpenStreetMap tiles | Only the HTML map, fetched by the browser | Not part of the API |
| Nominatim | Once, offline, to build `data/geocoded/city_geocodes.csv` | 0 at runtime |

---

## 2. Runtime containers

What `docker compose up` starts. Each Gunicorn worker keeps the Gazetteer and the station
index **in its own memory**. They are loaded at start-up, so no request pays for loading them.

```mermaid
flowchart TB
    user(["Client"])

    subgraph compose["docker compose"]
        subgraph web["web · python:3.14-slim · uid 1000"]
            entry["entrypoint.sh<br/>migrate + import_fuel_prices"]
            subgraph gunicorn["Gunicorn (3 workers)"]
                django["Django / DRF"]
                mem[("In-process memory<br/>Gazetteer · 32k places<br/>StationIndex · 6.6k stations")]
            end
        end
        pg[("PostgreSQL 17<br/>stations, users")]
        redis[("Redis 7<br/>route + plan cache")]
    end

    osrm[("OSRM")]

    user -- ":8000" --> django
    entry --> pg
    django <--> mem
    django -- "ORM (index rebuild,<br/>stations list, health)" --> pg
    django -- "cache get/set" --> redis
    django -- "httpx, timeouts,<br/>retries" --> osrm
```

---

## 3. Code structure

Small apps with one job each ([Two Scoops](https://www.feldroy.com/two-scoops-press) ch. 4).
The interesting logic lives in **pure modules** (no Django imports), which are unit-tested in
isolation. `services.py` is the only module that ties them together. See
[ADR-0006](adr/0006-pure-domain-modules-thin-services.md).

```mermaid
flowchart TB
    subgraph config["config/"]
        settings["settings/<br/>base · local · test · production"]
        urls["urls.py"]
        wsgi["wsgi.py · warm-up"]
    end

    subgraph core["core"]
        coreapi["api_urls · health<br/>problem+json handler"]
        exc["exceptions.py<br/>HTTP-facing errors"]
        tsm["TimeStampedModel"]
    end

    subgraph geocoding["geocoding"]
        gaz["gazetteer.py ◆"]
        loc["locations.py ◆"]
        cgeo["city_geocodes.py ◆"]
        gsvc["services.py<br/>resolve_location"]
    end

    subgraph stations["stations"]
        model["models.py · Station"]
        fp["fuel_prices.py ◆"]
        cmds["management commands<br/>geocode_station_cities<br/>import_fuel_prices"]
        idx["index.py<br/>StationIndex"]
        sapi["api/ · list"]
    end

    subgraph routing["routing"]
        rapi["api/ · fuel plan · map"]
        rsvc["services.py<br/>plan_fuel_route"]
        geo["geo.py ◆"]
        opt["optimizer.py ◆"]
        prov["providers/<br/>RoutingProvider · OSRM"]
        gj["geojson.py"]
    end

    urls --> coreapi
    coreapi --> rapi & sapi
    rapi --> rsvc & gj
    rsvc --> gsvc & idx & geo & opt & prov & exc
    gsvc --> gaz & loc & cgeo & exc
    idx --> model & geo
    cmds --> fp & cgeo & gaz & model
    sapi --> model
    model --> tsm
    wsgi --> idx & gsvc

    classDef pure fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    class gaz,loc,cgeo,fp,geo,opt pure
```

◆ / green = pure Python (numpy/scipy at most). No ORM, no settings, no HTTP.

| Module | Responsibility |
|---|---|
| `geocoding/gazetteer.py` | Parse the Census file and match `(city, state)` with normalization |
| `geocoding/locations.py` | Parse `"City, ST"`, `"City, State"`, `"City ST"`, `"lat,lng"` |
| `stations/fuel_prices.py` | Read the OPIS CSV: US-only, lowest price per OPIS ID, invalid rows counted |
| `stations/index.py` | Process-wide numpy snapshot of all stations, rebuilt when the table changes |
| `routing/geo.py` | Haversine, resampling, KD-tree corridor search |
| `routing/optimizer.py` | Greedy refuelling plan, empty-start handling, stop consolidation |
| `routing/providers/` | `RoutingProvider` interface and the OSRM implementation |
| `routing/services.py` | Orchestration, caching, mapping domain errors to HTTP errors |

---

## 4. Request lifecycle

`POST /api/v1/routes/fuel-plan/` with `{"start": "Chicago, IL", "finish": "Los Angeles, CA"}`.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant V as FuelPlanView
    participant S as services.plan_fuel_route
    participant G as Gazetteer (memory)
    participant I as StationIndex (memory)
    participant R as Redis
    participant O as OSRM

    C->>V: POST start, finish
    V->>V: FuelPlanRequestSerializer.is_valid()
    V->>S: plan_fuel_route(...)
    S->>G: resolve "Chicago, IL", "Los Angeles, CA"
    G-->>S: coordinates (no network)
    S->>I: get_station_index()
    I-->>S: arrays + data version
    S->>R: GET plan key
    alt plan cached
        R-->>S: FuelRoutePlan
        Note over S: ~3 ms · external_calls = 0
    else plan not cached
        S->>R: GET route key
        alt route cached (e.g. new corridor, same trip)
            R-->>S: Route
        else first time for this trip
            S->>O: GET /route/v1/driving/... overview=full
            O-->>S: GeoJSON geometry, distance, duration
            S->>R: SET route (24 h)
        end
        S->>S: resample route · KD-tree corridor search
        S->>S: optimizer → stops, gallons, cost
        S->>R: SET plan (24 h)
    end
    S-->>V: FuelRoutePlan + meta
    V->>V: FuelPlanSerializer + GeoJSON + map URL
    V-->>C: 200 application/json
```

Measured on Chicago → Los Angeles (2,029 mi, 22,843 route vertices): about **32 ms** of our
own compute, about **3 ms** on a plan cache hit, and **1–3 s** for the OSRM call on a cold trip.

---

## 5. Data pipeline

How a CSV with no coordinates becomes 6,618 geocoded stations. The network step runs once
and its output is committed, so neither reviewers nor the app ever repeat it.

```mermaid
flowchart LR
    csv[/"fuel-prices-for-be-assessment.csv<br/>8,151 rows"/]
    gaz[/"2025_Gaz_place_national.txt<br/>31,970 US places"/]
    nom[("Nominatim<br/>1 req/s")]

    subgraph once["geocode_station_cities  (run once, committed)"]
        read1["read_fuel_prices<br/>US-only · dedupe"]
        match["Gazetteer match<br/>3,587 cities"]
        rest["226 unknown cities"]
        out[/"data/geocoded/city_geocodes.csv<br/>3,806 cities"/]
    end

    subgraph import["import_fuel_prices  (every container start, idempotent)"]
        read2["read_fuel_prices"]
        join["join on (city, state)"]
        upsert["bulk upsert by opis_id<br/>delete stale rows<br/>one transaction"]
    end

    pg[("PostgreSQL<br/>6,618 stations")]
    idx[("StationIndex<br/>numpy arrays")]

    csv --> read1 --> match --> out
    gaz --> match
    match --> rest --> nom -- "219 resolved,<br/>checked inside the US" --> out
    csv --> read2 --> join --> upsert --> pg --> idx
    out --> join
```

| Rows in the price file | 8,151 |
|---|---|
| Outside the USA (Canadian provinces) | −620 |
| Duplicate OPIS IDs (lowest price kept) | −905 |
| City not geocodable | −8 |
| **Stations** | **6,618** |

---

## 6. Finding stations along the route

Instead of one SQL query per vertex or per station, all stations sit in memory as **unit
vectors on the sphere**. For two points on the unit sphere, the straight-line (chord)
distance is a monotonic function of the great-circle distance, so a Euclidean KD-tree
answers "within *k* miles" exactly. See [ADR-0003](adr/0003-in-memory-kd-tree-instead-of-postgis.md).

```mermaid
flowchart LR
    route["OSRM geometry<br/>~23k vertices"] --> resample["resample every 0.5 mi<br/>~4k samples, cumulative miles"]
    resample --> xyz1["to unit vectors"] --> tree["cKDTree over<br/>route samples"]
    stations[("StationIndex.xyz<br/>6,618 × 3")] --> query
    tree --> query["tree.query(stations,<br/>distance_upper_bound = chord(corridor))"]
    query --> hits["stations within corridor<br/>+ nearest sample index"]
    hits --> marker["mile marker = cumulative miles at that sample<br/>scaled to OSRM road distance"]
    marker --> opt["optimizer input<br/>(mile, price) sorted"]
```

Mile markers are rescaled so that the markers, the 500-mile range and the reported distance
all use OSRM's road distance as the single yardstick.

---

## 7. The optimizer

The classic gas station problem on a fixed path. The greedy below is optimal. The test
suite checks it against an exact **linear program** on hundreds of random instances
(Hypothesis). See [ADR-0004](adr/0004-greedy-optimizer-verified-against-lp.md).

```mermaid
flowchart TD
    start(["At station i with fuel f"]) --> cheaper{"First strictly cheaper station j<br/>within one tank?"}
    cheaper -- yes --> buyj["Buy max(0, d(i,j) − f)<br/>drive to j"] --> start
    cheaper -- no --> dest{"Destination within one tank?"}
    dest -- yes --> buyd["Buy just enough to arrive"] --> done(["Plan complete"])
    dest -- no --> fill["Fill the tank"] --> reach{"Any station within reach?"}
    reach -- no --> fail(["InfeasibleRouteError<br/>→ 422 with the gap's miles"])
    reach -- yes --> best["Drive to the cheapest one in reach<br/>(ties: the farthest)"] --> start
```

Two practical layers sit on top of the exact algorithm. See
[ADR-0005](adr/0005-empty-start-and-practical-stops.md).

```mermaid
flowchart LR
    a["Empty start:<br/>try every station within<br/>START_GRACE_MILES as first fill"] --> b["Greedy plan<br/>per candidate"] --> c["Consolidate purchases<br/>under MIN_STOP_GALLONS<br/>backward or forward"] --> d["Keep the cheapest plan<br/>(then fewest stops)"]
```

Effect on Chicago → Los Angeles: the exact optimum has **17 stops** (one buys 0.15 gal);
the practical plan has **10 stops for $0.19 more** (+0.03 %).

---

## 8. Caching

Django's cache framework: Redis in Docker and production, local memory in development and
tests. Two levels, so a new corridor or starting fuel on a known trip still makes **zero**
routing calls.

| Key (hashed) | Value | TTL | Invalidated by |
|---|---|---|---|
| `route · provider · start · finish` | `Route` (geometry, distance, duration) | 24 h | TTL |
| `plan · start · finish · corridor · initial fuel · data version · vehicle · min stop` | `FuelRoutePlan` | 24 h | TTL, or a new station data version |

Coordinates are rounded to 4 decimals (~11 m), so `"Chicago, IL"`, `"chicago, il"` and
`"Chicago, Illinois"` share entries. The data version is a fingerprint of the stations
table (row count + latest `modified`), so a re-import never serves stale prices.

---

## 9. Errors

Pure modules raise plain domain exceptions; `routing/services.py` maps them to HTTP errors
in one place, and the DRF exception handler renders a single problem+json shape.

```mermaid
flowchart LR
    subgraph domain["Domain / provider exceptions"]
        e1["ValueError from parse_location_query"]
        e2["point outside every state extent"]
        e3["NoRouteError"]
        e4["InfeasibleRouteError"]
        e5["RoutingError"]
        e6["RoutingTimeoutError"]
    end
    subgraph http["core.exceptions → problem+json"]
        h1["400 location_not_found"]
        h2["400 location_outside_usa"]
        h3["422 route_not_found"]
        h4["422 route_not_feasible"]
        h5["502 routing_provider_error"]
        h6["504 routing_provider_timeout"]
    end
    e1 --> h1
    e2 --> h2
    e3 --> h3
    e4 --> h4
    e5 --> h5
    e6 --> h6
```

Validation errors (400 `invalid`, with per-field `errors`) and throttling (429 `throttled`)
use the same body.
