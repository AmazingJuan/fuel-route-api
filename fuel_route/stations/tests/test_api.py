from decimal import Decimal

import pytest
from django.urls import reverse

from .factories import StationFactory

pytestmark = pytest.mark.django_db
URL = reverse("api:station_list")


def test_lists_stations_paginated_without_primary_keys(api_client):
    StationFactory.create_batch(3)
    body = api_client.get(URL).json()
    assert body["count"] == 3
    assert set(body["results"][0]) == {
        "opis_id", "name", "address", "city", "state", "retail_price", "latitude", "longitude",
    }  # fmt: skip


def test_filters_by_state_and_orders_by_price(api_client):
    StationFactory(state="TX", retail_price=Decimal("3.5"))
    StationFactory(state="TX", retail_price=Decimal("2.9"))
    StationFactory(state="OK")

    body = api_client.get(URL, {"state": "tx", "ordering": "price"}).json()

    assert body["count"] == 2
    assert [r["retail_price"] for r in body["results"]] == ["2.90000000", "3.50000000"]


@pytest.mark.parametrize("params", [{"state": "Texas"}, {"ordering": "pk"}])
def test_rejects_bad_filters(api_client, params):
    response = api_client.get(URL, params)
    assert response.status_code == 400
    assert response["Content-Type"] == "application/problem+json"
