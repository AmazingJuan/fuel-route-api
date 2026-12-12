import logging

import pytest
from django.db import DatabaseError

from fuel_route.routing import warmup

from ...stations.tests.factories import StationFactory


@pytest.mark.django_db
def test_warm_up_loads_gazetteer_and_station_index(caplog):
    StationFactory()
    with caplog.at_level(logging.INFO, logger="fuel_route"):
        warmup.warm_up()
    assert "warmup.done" in caplog.text
    assert "stations=1" in caplog.text


def test_warm_up_never_raises(monkeypatch, caplog):
    def broken():
        raise DatabaseError("db down")

    monkeypatch.setattr(warmup, "get_station_index", broken)
    warmup.warm_up()
    assert "warmup.failed" in caplog.text
