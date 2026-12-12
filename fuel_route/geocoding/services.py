"""Resolve user-supplied location text to coordinates, with no network calls."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from django.conf import settings

from fuel_route.core.exceptions import LocationNotFound, LocationOutsideUSA

from .city_geocodes import CityGeocode, city_key, read_city_geocodes
from .gazetteer import Gazetteer
from .locations import CityQuery, parse_location_query


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    query: str
    label: str
    lat: float
    lng: float


@cache
def get_gazetteer() -> Gazetteer:
    return Gazetteer.from_file(settings.FUEL_ROUTE["GAZETTEER_FILE"])


@cache
def _station_city_geocodes() -> dict[tuple[str, str], CityGeocode]:
    return read_city_geocodes(settings.FUEL_ROUTE["CITY_GEOCODES_CSV"])


def resolve_location(text: str) -> ResolvedLocation:
    try:
        parsed = parse_location_query(text)
    except ValueError as exc:
        raise LocationNotFound(str(exc)) from exc

    gazetteer = get_gazetteer()
    query = text.strip()
    if not isinstance(parsed, CityQuery):
        if not gazetteer.contains(parsed.lat, parsed.lng):
            raise LocationOutsideUSA(f"{query!r} is not inside the United States.")
        return ResolvedLocation(query, f"{parsed.lat:.5f},{parsed.lng:.5f}", parsed.lat, parsed.lng)

    place = gazetteer.lookup(parsed.city, parsed.state)
    if place is not None:
        return ResolvedLocation(query, f"{place.name}, {place.state}", place.lat, place.lng)
    known = _station_city_geocodes().get(city_key(parsed.city, parsed.state))
    if known is not None:
        return ResolvedLocation(
            query, f"{known.city}, {known.state}", known.latitude, known.longitude
        )
    raise LocationNotFound(
        f"Unknown US place {parsed.city!r} in {parsed.state}. "
        "Check the spelling or send coordinates as 'lat,lng'."
    )
