"""Build ``data/geocoded/city_geocodes.csv`` for every US city in the price file.

Offline first: the Census Gazetteer resolves most cities. With ``--nominatim``
the leftovers are resolved once against OpenStreetMap Nominatim (1 req/s) and
the result is committed, so this network step never has to run again.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from fuel_route.geocoding import nominatim
from fuel_route.geocoding.city_geocodes import (
    CityGeocode,
    city_key,
    read_city_geocodes,
    write_city_geocodes,
)
from fuel_route.geocoding.gazetteer import Gazetteer
from fuel_route.stations.fuel_prices import read_fuel_prices
from fuel_route.stations.models import GeocodeSource

NOMINATIM_DELAY_SECONDS = 1.1


class Command(BaseCommand):
    help = "Geocode the cities of the fuel price file into a committed CSV."

    def add_arguments(self, parser: CommandParser) -> None:
        config = settings.FUEL_ROUTE
        parser.add_argument("--prices", type=Path, default=config["FUEL_PRICES_CSV"])
        parser.add_argument("--gazetteer", type=Path, default=config["GAZETTEER_FILE"])
        parser.add_argument("--output", type=Path, default=config["CITY_GEOCODES_CSV"])
        parser.add_argument(
            "--nominatim",
            action="store_true",
            help="Resolve cities missing from the Gazetteer with Nominatim (network).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        gazetteer = Gazetteer.from_file(options["gazetteer"])
        previous = read_city_geocodes(options["output"])
        cities = sorted({(s.city, s.state) for s in read_fuel_prices(options["prices"]).stations})

        resolved: list[CityGeocode] = []
        pending: list[tuple[str, str]] = []
        for city, state in cities:
            place = gazetteer.lookup(city, state)
            if place is not None:
                resolved.append(
                    CityGeocode(city, state, place.lat, place.lng, GeocodeSource.GAZETTEER)
                )
            elif (known := previous.get(city_key(city, state))) is not None:
                resolved.append(known)  # reuse an earlier Nominatim answer
            else:
                pending.append((city, state))

        unresolved: list[tuple[str, str]] = []
        if options["nominatim"] and pending:
            self.stdout.write(f"Querying Nominatim for {len(pending)} cities (1 req/s)...")
            with nominatim.build_client() as client:
                for index, (city, state) in enumerate(pending):
                    if index:
                        time.sleep(NOMINATIM_DELAY_SECONDS)
                    coords = nominatim.geocode_city(client, city, state)
                    if coords is None or not gazetteer.contains(*coords):
                        unresolved.append((city, state))
                        continue
                    resolved.append(CityGeocode(city, state, *coords, GeocodeSource.NOMINATIM))
        else:
            unresolved = pending

        write_city_geocodes(options["output"], resolved)
        total = len(cities)
        by_gazetteer = sum(1 for g in resolved if g.source == GeocodeSource.GAZETTEER)
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(resolved)}/{total} cities geocoded ({len(resolved) / total:.1%}): "
                f"gazetteer={by_gazetteer} nominatim={len(resolved) - by_gazetteer} "
                f"unresolved={len(unresolved)} -> {options['output']}"
            )
        )
        for city, state in unresolved:
            self.stdout.write(f"  unresolved: {city}, {state}")
