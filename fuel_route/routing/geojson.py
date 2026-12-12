"""GeoJSON for the planned trip: route line, start/finish and fuel stops."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .services import FuelRoutePlan


def plan_to_feature_collection(plan: FuelRoutePlan) -> dict[str, Any]:
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": [[lng, lat] for lat, lng in plan.geometry],
            },
            "properties": {"kind": "route", "distance_miles": plan.distance_miles},
        }
    ]
    for kind, location in (("start", plan.start), ("finish", plan.finish)):
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [location.lng, location.lat]},
                "properties": {"kind": kind, "label": location.label},
            }
        )
    for stop in plan.fuel_stops:
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [stop.lng, stop.lat]},
                "properties": {
                    "kind": "fuel_stop",
                    "order": stop.order,
                    "name": stop.name,
                    "city": stop.city,
                    "state": stop.state,
                    "price_per_gallon": str(stop.price_per_gallon),
                    "gallons": str(stop.gallons),
                    "cost": str(stop.cost),
                    "mile_marker": stop.mile_marker,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}
