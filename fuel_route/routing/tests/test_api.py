from unittest import mock

import httpx
import pytest
import respx
from django.urls import reverse
from rest_framework.throttling import AnonRateThrottle

from .helpers import OSRM_ROUTE_URL, osrm_ok, stations_at, straight_route

pytestmark = pytest.mark.django_db

URL = reverse("api:fuel_plan")
MAP_URL = reverse("api:fuel_plan_map")


@pytest.fixture
def chicago_la_osrm():
    lat, lng, miles = straight_route("Chicago, IL", "Los Angeles, CA")
    stations_at(lat, lng, [(0.0, 3.5), (0.2, 3.1), (0.4, 3.3), (0.6, 2.9), (0.8, 3.2)])
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))
        yield route


def test_post_returns_full_plan(api_client, chicago_la_osrm):
    response = api_client.post(
        URL, {"start": "Chicago, IL", "finish": "Los Angeles, CA"}, format="json"
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "start", "finish", "distance_miles", "duration_hours", "vehicle", "corridor_miles",
        "initial_fuel_miles", "stations_considered", "fuel_stops", "total_gallons",
        "total_cost", "warnings", "map", "meta",
    }  # fmt: skip
    assert body["start"]["label"] == "Chicago, IL"
    assert body["vehicle"] == {"range_miles": 500.0, "mpg": 10.0, "tank_gallons": 50.0}
    stop = body["fuel_stops"][0]
    assert set(stop) == {
        "order", "opis_id", "name", "address", "city", "state", "lat", "lng",
        "mile_marker", "offset_miles", "price_per_gallon", "gallons", "cost",
    }  # fmt: skip
    assert isinstance(body["total_cost"], str)  # money as decimal strings
    features = body["map"]["geojson"]["features"]
    assert features[0]["geometry"]["type"] == "LineString"
    assert [f["properties"]["kind"] for f in features[1:3]] == ["start", "finish"]
    assert sum(f["properties"]["kind"] == "fuel_stop" for f in features) == len(body["fuel_stops"])
    assert body["map"]["html_url"].startswith("http://testserver/api/v1/routes/map/?start=")
    assert body["meta"]["external_calls"] == 1


def test_get_with_query_params_hits_cache_on_repeat(api_client, chicago_la_osrm):
    params = {"start": "Chicago, IL", "finish": "Los Angeles, CA", "corridor_miles": 10}
    first = api_client.get(URL, params)
    second = api_client.get(URL, params)

    assert first.status_code == second.status_code == 200
    assert second.json()["meta"]["cache_hit"] is True
    assert second.json()["meta"]["external_calls"] == 0
    assert chicago_la_osrm.call_count == 1


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"finish": "Los Angeles, CA"}, "start"),
        ({"start": "Chicago, IL", "finish": "chicago, il"}, "finish"),
        ({"start": "Chicago, IL", "finish": "Dallas, TX", "corridor_miles": 0}, "corridor_miles"),
        (
            {"start": "Chicago, IL", "finish": "Dallas, TX", "initial_fuel_miles": 501},
            "initial_fuel_miles",
        ),
    ],
)
def test_invalid_input_is_a_problem_400(api_client, payload, field):
    response = api_client.post(URL, payload, format="json")

    assert response.status_code == 400
    assert response["Content-Type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "invalid"
    assert field in body["errors"]


@pytest.mark.parametrize(
    ("start", "code"),
    [("Toronto, ON", "location_not_found"), ("19.43,-99.13", "location_outside_usa")],
)
def test_locations_outside_usa_are_rejected_without_routing(api_client, start, code):
    with respx.mock:  # any routing call would fail the test
        response = api_client.post(URL, {"start": start, "finish": "Dallas, TX"}, format="json")
    assert response.status_code == 400
    assert response.json()["type"] == code


@respx.mock
@pytest.mark.parametrize(
    ("upstream", "status", "code"),
    [
        (httpx.Response(400, json={"code": "NoRoute"}), 422, "route_not_found"),
        (httpx.Response(500), 502, "routing_provider_error"),
        (httpx.ConnectTimeout("slow"), 504, "routing_provider_timeout"),
    ],
)
def test_routing_failures_map_to_problem_responses(api_client, upstream, status, code):
    route = respx.get(url__startswith=OSRM_ROUTE_URL)
    if isinstance(upstream, Exception):
        route.mock(side_effect=upstream)
    else:
        route.mock(return_value=upstream)
    response = api_client.get(URL, {"start": "Chicago, IL", "finish": "Miami, FL"})

    assert response.status_code == status
    assert response.json() == {
        "type": code,
        "title": response.json()["title"],
        "status": status,
        "detail": response.json()["detail"],
    }


def test_infeasible_route_is_422(api_client):
    lat, lng, miles = straight_route("Chicago, IL", "Los Angeles, CA")
    stations_at(lat, lng, [(0.0, 3.0)])
    with respx.mock:
        respx.get(url__startswith=OSRM_ROUTE_URL).mock(return_value=osrm_ok(lat, lng, miles))
        response = api_client.get(URL, {"start": "Chicago, IL", "finish": "Los Angeles, CA"})
    assert response.status_code == 422
    assert response.json()["type"] == "route_not_feasible"
    assert "No fuel station between mile" in response.json()["detail"]


def test_throttling_returns_429(api_client, chicago_la_osrm):
    params = {"start": "Chicago, IL", "finish": "Los Angeles, CA"}
    with mock.patch.object(AnonRateThrottle, "THROTTLE_RATES", {"anon": "2/min"}):
        codes = [api_client.get(URL, params).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_map_page_renders_plan(api_client, chicago_la_osrm):
    response = api_client.get(MAP_URL, {"start": "Chicago, IL", "finish": "Los Angeles, CA"})

    assert response.status_code == 200
    html = response.content.decode()
    assert "Chicago, IL &rarr; Los Angeles, CA" in html
    assert 'id="plan-geojson"' in html
    assert "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" in html
    # OSM's tile policy requires a Referer; send only the origin, never the query.
    assert response["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_map_page_shows_errors_as_html(api_client):
    response = api_client.get(MAP_URL, {"start": "Atlantis, ZZ", "finish": "Dallas, TX"})
    assert response.status_code == 400
    assert "Could not plan this trip" in response.content.decode()

    missing = api_client.get(MAP_URL, {"start": "Chicago, IL"})
    assert missing.status_code == 400
    assert "Invalid parameters" in missing.content.decode()


def test_map_page_escapes_user_input(api_client):
    response = api_client.get(
        MAP_URL, {"start": "<script>alert(1)</script>, TX", "finish": "Dallas, TX"}
    )
    assert "<script>alert(1)</script>" not in response.content.decode()
