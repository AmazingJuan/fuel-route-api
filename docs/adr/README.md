# Architecture Decision Records

Short records of the decisions that shape this codebase: what was decided, why, and what
it costs. Format: a lightweight [MADR](https://adr.github.io/madr/). Add a new record
rather than rewriting an accepted one. If a decision changes, write a new ADR that
supersedes it.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-offline-geocoding-with-census-gazetteer.md) | Geocode offline with the US Census Gazetteer; Nominatim only as a one-off committed batch | Accepted |
| [0002](0002-single-routing-call-behind-a-provider-interface.md) | One OSRM call per trip behind a `RoutingProvider` interface, with two-level caching | Accepted |
| [0003](0003-in-memory-kd-tree-instead-of-postgis.md) | In-memory KD-tree on unit vectors instead of PostGIS | Accepted |
| [0004](0004-greedy-optimizer-verified-against-lp.md) | Greedy refuelling algorithm, verified against a linear program | Accepted |
| [0005](0005-empty-start-and-practical-stops.md) | The truck starts empty; small purchases are folded into neighbouring stops | Accepted |
| [0006](0006-pure-domain-modules-thin-services.md) | Pure domain modules and one thin service, no full service/selector layer | Accepted |

Template for new records: [`template.md`](template.md).
