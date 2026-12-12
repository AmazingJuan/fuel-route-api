import pytest

from fuel_route.core.exceptions import LocationNotFound, LocationOutsideUSA
from fuel_route.geocoding.services import resolve_location


def test_resolves_city_and_state():
    location = resolve_location("Chicago, IL")
    assert location.label == "Chicago, IL"
    assert location.lat == pytest.approx(41.84, abs=0.05)


def test_resolves_station_only_city_from_committed_geocodes(settings, tmp_path):
    from fuel_route.geocoding import services

    path = tmp_path / "geo.csv"
    path.write_text(
        "city,state,latitude,longitude,source\nTruckville,TX,31.5,-97.1,nominatim\n",
        encoding="utf-8",
    )
    settings.FUEL_ROUTE = {**settings.FUEL_ROUTE, "CITY_GEOCODES_CSV": path}
    services._station_city_geocodes.cache_clear()
    try:
        location = resolve_location("Truckville, TX")
    finally:
        services._station_city_geocodes.cache_clear()
    assert (location.lat, location.lng) == (31.5, -97.1)


def test_resolves_coordinates_inside_usa():
    location = resolve_location("41.8781,-87.6298")
    assert (location.lat, location.lng) == (41.8781, -87.6298)


def test_rejects_coordinates_outside_usa():
    with pytest.raises(LocationOutsideUSA):
        resolve_location("19.43,-99.13")


@pytest.mark.parametrize("text", ["Atlantis, ZZ", "Atlantis, CA", "Chicago"])
def test_unknown_places_raise(text):
    with pytest.raises(LocationNotFound):
        resolve_location(text)
