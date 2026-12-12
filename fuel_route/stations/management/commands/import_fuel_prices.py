"""Load the fuel price file into the database. Idempotent: safe to rerun.

Upserts by OPIS ID inside one transaction and removes stations that are no
longer in the file, so the table always mirrors the latest price file.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from fuel_route.geocoding.city_geocodes import city_key, read_city_geocodes
from fuel_route.stations.fuel_prices import FuelPriceFileError, read_fuel_prices
from fuel_route.stations.models import Station

logger = logging.getLogger(__name__)

UPDATE_FIELDS = [
    "name",
    "address",
    "city",
    "state",
    "rack_id",
    "retail_price",
    "latitude",
    "longitude",
    "geocode_source",
    "modified",
]


class Command(BaseCommand):
    help = "Import (upsert) truck stops and prices from the OPIS CSV file."

    def add_arguments(self, parser: CommandParser) -> None:
        config = settings.FUEL_ROUTE
        parser.add_argument("--prices", type=Path, default=config["FUEL_PRICES_CSV"])
        parser.add_argument("--geocodes", type=Path, default=config["CITY_GEOCODES_CSV"])

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            parsed = read_fuel_prices(options["prices"])
        except (OSError, FuelPriceFileError) as exc:
            raise CommandError(f"Cannot read price file: {exc}") from exc

        geocodes = read_city_geocodes(options["geocodes"])
        if not geocodes:
            raise CommandError(
                f"No city geocodes at {options['geocodes']}; run geocode_station_cities first."
            )

        stations: list[Station] = []
        not_geocoded = 0
        for row in parsed.stations:
            geocode = geocodes.get(city_key(row.city, row.state))
            if geocode is None:
                not_geocoded += 1
                logger.info("import.skip_not_geocoded opis_id=%s city=%r", row.opis_id, row.city)
                continue
            stations.append(
                Station(
                    opis_id=row.opis_id,
                    name=row.name,
                    address=row.address,
                    city=row.city,
                    state=row.state,
                    rack_id=row.rack_id,
                    retail_price=row.retail_price,
                    latitude=geocode.latitude,
                    longitude=geocode.longitude,
                    geocode_source=geocode.source,
                )
            )

        with transaction.atomic():
            Station.objects.bulk_create(
                stations,
                batch_size=1000,
                update_conflicts=True,
                unique_fields=["opis_id"],
                update_fields=UPDATE_FIELDS,
            )
            removed, _ = Station.objects.exclude(
                opis_id__in=[station.opis_id for station in stations]
            ).delete()

        summary = (
            f"rows={parsed.total_rows} non_us={parsed.non_us_rows} "
            f"invalid={parsed.invalid_rows} duplicates={parsed.duplicate_rows} "
            f"not_geocoded={not_geocoded} imported={len(stations)} removed={removed}"
        )
        logger.info("import.done %s", summary)
        self.stdout.write(self.style.SUCCESS(f"Fuel prices imported: {summary}"))
