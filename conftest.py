"""Shared pytest fixtures."""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from fuel_route.stations.index import reset_station_index


@pytest.fixture(autouse=True)
def _isolated_state():
    cache.clear()
    reset_station_index()
    yield
    cache.clear()
    reset_station_index()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()
