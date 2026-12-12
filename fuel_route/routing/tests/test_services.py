from decimal import Decimal

import httpx
import pytest
import respx

from fuel_route.core.exceptions import (
    RouteNotFeasible,
    RouteNotFound,
    RoutingProviderError,
    RoutingProviderTimeout,
)
from fuel_route.routing.services import plan_fuel_route

from .helpers import OSRM_ROUTE_URL, osrm_ok, stations_at, straight_route

pytestmark = pytest.mark.django_db


@pytest.fixture
def chicago_la():
    return straight_route("Chicago, IL", "Los Angeles, CA")


@respx.mock
def test_plan_pays_for_every_mile_and_prefers_cheap_stations(chicago_la):
    lat, lng, miles = chicago_la
    stations_at(lat, lng, [(0.0, 4.0), (0.2, 3.0), (0.4, 3.9), (0.6, 2.9), (0.8, 3.8)])
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))

    plan = plan_fuel_route("Chicago, IL", "Los Angeles, CA")

    assert plan.distance_miles == pytest.approx(miles, abs=0.1)
    # Starts empty: the plan buys fuel for the whole trip, 10 mpg.
    assert float(plan.total_gallons) == pytest.approx(miles / 10, abs=0.01)
    assert plan.total_cost == sum(stop.cost for stop in plan.fuel_stops)
    prices = [stop.price_per_gallon for stop in plan.fuel_stops]
    assert prices[0] == Decimal("4.000")  # first station: just enough to reach $3.00
    assert plan.fuel_stops[0].gallons < Decimal("40")
    assert Decimal("2.900") in prices
    assert [s.order for s in plan.fuel_stops] == list(range(1, len(plan.fuel_stops) + 1))
    assert plan.meta == {
        "routing_provider": "osrm",
        "external_calls": 1,
        "cache_hit": False,
        "elapsed_ms": plan.meta["elapsed_ms"],
    }
    assert plan.geometry[0] == pytest.approx((lat[0], lng[0]), abs=1e-4)


@respx.mock
def test_second_request_is_served_from_cache_without_external_calls(chicago_la):
    lat, lng, miles = chicago_la
    stations_at(lat, lng, [(0.0, 3.0), (0.25, 3.0), (0.5, 3.0), (0.75, 3.0)])
    osrm = respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))

    first = plan_fuel_route("Chicago, IL", "Los Angeles, CA")
    second = plan_fuel_route("chicago, il", "Los Angeles, California")
    wider = plan_fuel_route("Chicago, IL", "Los Angeles, CA", corridor_miles=20)

    assert osrm.call_count == 1
    assert second.meta["cache_hit"] is True
    assert second.meta["external_calls"] == 0
    assert second.start.query == "chicago, il"  # echoes the caller's text
    assert second.total_cost == first.total_cost
    assert wider.meta == {**wider.meta, "cache_hit": False, "external_calls": 0}


@respx.mock
def test_missing_station_near_start_falls_back_to_full_tank_with_warning(chicago_la):
    lat, lng, miles = chicago_la
    stations_at(lat, lng, [(0.2, 3.0), (0.45, 3.0), (0.7, 3.0), (0.9, 3.0)])
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))

    plan = plan_fuel_route("Chicago, IL", "Los Angeles, CA")

    assert plan.initial_fuel_miles == 500
    assert "full tank" in plan.warnings[0]
    assert float(plan.total_gallons) == pytest.approx((miles - 500) / 10, abs=0.01)


@respx.mock
def test_initial_fuel_reduces_purchases(chicago_la):
    lat, lng, miles = chicago_la
    stations_at(lat, lng, [(0.0, 3.0), (0.25, 3.0), (0.5, 3.0), (0.75, 3.0)])
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))

    plan = plan_fuel_route("Chicago, IL", "Los Angeles, CA", initial_fuel_miles=200)

    assert float(plan.total_gallons) == pytest.approx((miles - 200) / 10, abs=0.01)


@respx.mock
def test_gap_longer_than_range_is_not_feasible(chicago_la):
    lat, lng, miles = chicago_la
    stations_at(lat, lng, [(0.0, 3.0), (0.1, 3.0)])
    respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))

    with pytest.raises(RouteNotFeasible, match="No fuel station between mile"):
        plan_fuel_route("Chicago, IL", "Los Angeles, CA")


@respx.mock
@pytest.mark.parametrize(
    ("upstream", "error"),
    [
        (httpx.Response(400, json={"code": "NoRoute"}), RouteNotFound),
        (httpx.ReadTimeout("slow"), RoutingProviderTimeout),
        (httpx.Response(500), RoutingProviderError),
    ],
)
def test_provider_failures_map_to_api_errors(upstream, error):
    route = respx.get(url__startswith=OSRM_ROUTE_URL)
    if isinstance(upstream, Exception):
        route.mock(side_effect=upstream)
    else:
        route.mock(return_value=upstream)

    with pytest.raises(error):
        plan_fuel_route("Chicago, IL", "Saint Louis, MO")
