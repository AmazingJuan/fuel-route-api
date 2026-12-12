from decimal import Decimal

import pytest

from fuel_route.stations import index as index_module
from fuel_route.stations.index import get_station_index, reset_station_index

from .factories import StationFactory


@pytest.fixture(autouse=True)
def _fresh_index():
    reset_station_index()
    yield
    reset_station_index()


@pytest.mark.django_db
def test_index_snapshots_stations_as_arrays():
    StationFactory(opis_id=7, retail_price=Decimal("3.25"), latitude=41.0, longitude=-87.0)
    index = get_station_index()
    assert len(index) == 1
    assert index.opis_ids == [7]
    assert index.prices.tolist() == [3.25]
    assert index.xyz.shape == (1, 3)


@pytest.mark.django_db
def test_empty_table_gives_empty_index():
    index = get_station_index()
    assert len(index) == 0
    assert index.xyz.shape == (0, 3)


@pytest.mark.django_db
def test_index_is_reused_until_the_data_changes(monkeypatch):
    StationFactory()
    first = get_station_index()
    assert get_station_index() is first  # within the re-check window

    monkeypatch.setattr(index_module, "VERSION_CHECK_SECONDS", 0)
    assert get_station_index() is first  # re-checked, same version

    StationFactory()
    rebuilt = get_station_index()
    assert rebuilt is not first
    assert len(rebuilt) == 2
