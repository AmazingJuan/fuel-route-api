"""Builders for a fake OSRM answer along a straight line, plus stations on it."""

from decimal import Decimal

import httpx
import numpy as np

from fuel_route.geocoding.services import resolve_location
from fuel_route.routing import geo
from fuel_route.stations.tests.factories import StationFactory

OSRM_ROUTE_URL = "https://osrm.test/route/v1/driving/"


def straight_route(start: str, finish: str, points: int = 200):
    a, b = resolve_location(start), resolve_location(finish)
    lat = np.linspace(a.lat, b.lat, points)
    lng = np.linspace(a.lng, b.lng, points)
    miles = float(geo.cumulative_miles(lat, lng)[-1])
    return lat, lng, miles


def osrm_payload(lat, lng, miles: float) -> dict[str, object]:
    return {
        "code": "Ok",
        "routes": [
            {
                "distance": miles * 1609.344,
                "duration": miles / 60 * 3600,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[float(x), float(y)] for x, y in zip(lng, lat, strict=True)],
                },
            }
        ],
    }


def osrm_ok(lat, lng, miles: float) -> httpx.Response:
    return httpx.Response(200, json=osrm_payload(lat, lng, miles))


def stations_at(lat, lng, fractions_and_prices, start_id: int = 1):
    """Create one station at each fraction of the route with the given price."""
    created = []
    for offset, (fraction, price) in enumerate(fractions_and_prices):
        i = round(fraction * (len(lat) - 1))
        created.append(
            StationFactory(
                opis_id=start_id + offset,
                latitude=float(lat[i]),
                longitude=float(lng[i]),
                retail_price=Decimal(str(price)),
            )
        )
    return created
