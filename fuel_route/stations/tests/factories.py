from decimal import Decimal

import factory
from factory.django import DjangoModelFactory

from fuel_route.stations.models import GeocodeSource, Station


class StationFactory(DjangoModelFactory[Station]):
    class Meta:
        model = Station

    opis_id = factory.declarations.Sequence(lambda n: 1000 + n)
    name = factory.declarations.Sequence(lambda n: f"TRUCK STOP #{n}")
    address = "I-80, EXIT 1"
    city = "Joliet"
    state = "IL"
    rack_id = 100
    retail_price = Decimal("3.50000000")
    latitude = 41.5
    longitude = -88.1
    geocode_source = GeocodeSource.GAZETTEER
