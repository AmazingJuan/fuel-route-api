import httpx
import pytest
import respx

from fuel_route.routing.providers import get_routing_provider
from fuel_route.routing.providers.base import (
    LatLng,
    NoRouteError,
    RoutingError,
    RoutingTimeoutError,
)
from fuel_route.routing.providers.osrm import OSRMProvider

BASE = "https://osrm.test"
CHICAGO, STL = LatLng(41.8781, -87.6298), LatLng(38.6270, -90.1994)
OK_PAYLOAD = {
    "code": "Ok",
    "routes": [
        {
            "distance": 476_000.0,
            "duration": 16_000.0,
            "geometry": {
                "type": "LineString",
                "coordinates": [[-87.6298, 41.8781], [-90.1994, 38.627]],
            },
        }
    ],
}


@pytest.fixture
def provider():
    return OSRMProvider(BASE, max_retries=2, backoff_seconds=0)


@respx.mock
def test_single_request_returns_route(provider):
    route_call = respx.get(url__startswith=f"{BASE}/route/v1/driving/").mock(
        return_value=httpx.Response(200, json=OK_PAYLOAD)
    )
    route = provider.route(CHICAGO, STL)

    assert route_call.call_count == 1
    request = route_call.calls[0].request
    assert "-87.629800,41.878100;-90.199400,38.627000" in request.url.path
    assert request.url.params["overview"] == "full"
    assert route.distance_miles == pytest.approx(295.77, abs=0.01)
    assert route.lat.tolist() == [41.8781, 38.627]
    assert route.lng.tolist() == [-87.6298, -90.1994]


@respx.mock
def test_retries_transient_errors_then_succeeds(provider):
    route_call = respx.get(url__startswith=BASE).mock(
        side_effect=[
            httpx.Response(503),
            httpx.ConnectError("boom"),
            httpx.Response(200, json=OK_PAYLOAD),
        ]
    )
    provider.route(CHICAGO, STL)
    assert route_call.call_count == 3


@respx.mock
def test_timeouts_exhaust_retries(provider):
    route_call = respx.get(url__startswith=BASE).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(RoutingTimeoutError):
        provider.route(CHICAGO, STL)
    assert route_call.call_count == 3


@respx.mock
def test_network_errors_exhaust_retries(provider):
    respx.get(url__startswith=BASE).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(RoutingError, match="request failed"):
        provider.route(CHICAGO, STL)


@respx.mock
@pytest.mark.parametrize(
    ("response", "error"),
    [
        (
            httpx.Response(400, json={"code": "NoRoute", "message": "Impossible route"}),
            NoRouteError,
        ),
        (httpx.Response(200, json={"code": "NoSegment"}), NoRouteError),
        (httpx.Response(400, json={"code": "InvalidQuery"}), RoutingError),
        (httpx.Response(503), RoutingError),
        (httpx.Response(200, text="<html>"), RoutingError),
        (httpx.Response(200, json=[1, 2]), RoutingError),
        (httpx.Response(200, json={"code": "Ok", "routes": []}), RoutingError),
        (
            httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [
                        {"distance": 1, "duration": 1, "geometry": {"coordinates": [[0, 0]]}}
                    ],
                },
            ),
            RoutingError,
        ),
    ],
)
def test_upstream_failures_map_to_routing_errors(provider, response, error):
    respx.get(url__startswith=BASE).mock(return_value=response)
    with pytest.raises(error):
        provider.route(CHICAGO, STL)


def test_provider_is_built_from_settings():
    get_routing_provider.cache_clear()
    provider = get_routing_provider()
    assert isinstance(provider, OSRMProvider)
    assert provider is get_routing_provider()
