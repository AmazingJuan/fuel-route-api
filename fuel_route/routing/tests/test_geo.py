import numpy as np
import pytest

from fuel_route.routing import geo

# Chicago -> St. Louis, roughly along I-55 (three vertices).
ROUTE_LAT = np.array([41.8781, 40.6331, 38.6270])
ROUTE_LNG = np.array([-87.6298, -89.3985, -90.1994])


def test_haversine_known_distance():
    # Chicago -> Los Angeles great-circle distance is ~1745 miles.
    miles = geo.haversine_miles(41.8781, -87.6298, 34.0522, -118.2437)
    assert miles == pytest.approx(1745, rel=0.01)


def test_cumulative_miles_starts_at_zero_and_is_monotonic():
    cumulative = geo.cumulative_miles(ROUTE_LAT, ROUTE_LNG)
    assert cumulative[0] == 0
    assert np.all(np.diff(cumulative) > 0)
    assert cumulative[-1] == pytest.approx(
        geo.haversine_miles(ROUTE_LAT[0], ROUTE_LNG[0], ROUTE_LAT[1], ROUTE_LNG[1])
        + geo.haversine_miles(ROUTE_LAT[1], ROUTE_LNG[1], ROUTE_LAT[2], ROUTE_LNG[2])
    )


def test_resample_keeps_endpoints_and_spacing():
    path = geo.resample(ROUTE_LAT, ROUTE_LNG, step_miles=1.0)
    assert (path.lat[0], path.lng[0]) == (ROUTE_LAT[0], ROUTE_LNG[0])
    assert path.lat[-1] == pytest.approx(ROUTE_LAT[-1])
    assert np.diff(path.miles).max() <= 1.0 + 1e-9
    assert path.miles[-1] == pytest.approx(geo.cumulative_miles(ROUTE_LAT, ROUTE_LNG)[-1])


def test_resample_handles_degenerate_routes():
    path = geo.resample(np.array([41.0, 41.0]), np.array([-87.0, -87.0]), step_miles=1.0)
    assert len(path.lat) == 1
    assert path.miles[-1] == 0


def test_stations_along_route_filters_by_corridor_and_assigns_mile_markers():
    path = geo.resample(ROUTE_LAT, ROUTE_LNG, step_miles=0.5)
    station_lat = np.array([41.8781, 40.6331 + 0.02, 39.0, 38.6270])
    station_lng = np.array([-87.6298, -89.3985, -95.0, -90.1994])  # #2 is in Kansas
    xyz = geo.to_unit_vectors(station_lat, station_lng)

    hits = geo.stations_along_route(path, xyz, corridor_miles=5)

    assert hits.indices.tolist() == [0, 1, 3]
    assert hits.mile_markers[0] == pytest.approx(0, abs=0.5)
    assert hits.mile_markers[-1] == pytest.approx(path.miles[-1], abs=0.5)
    # 0.02 deg north of a vertex is 1.38 mi, less once measured across the diagonal route.
    assert 0.5 < hits.offset_miles[1] < 1.38


def test_stations_along_route_with_no_stations():
    path = geo.resample(ROUTE_LAT, ROUTE_LNG, step_miles=1)
    hits = geo.stations_along_route(path, np.empty((0, 3)), corridor_miles=5)
    assert hits.indices.size == 0
