"""The committed city -> coordinates table (``data/geocoded/city_geocodes.csv``).

Built once by ``manage.py geocode_station_cities`` so neither the importer nor
the API ever needs a geocoding call. Pure module: no Django imports.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

FIELDS = ("city", "state", "latitude", "longitude", "source")


@dataclass(frozen=True, slots=True)
class CityGeocode:
    city: str
    state: str
    latitude: float
    longitude: float
    source: str


def city_key(city: str, state: str) -> tuple[str, str]:
    return city.strip().casefold(), state.strip().upper()


def read_city_geocodes(path: Path) -> dict[tuple[str, str], CityGeocode]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        rows = [
            CityGeocode(
                city=row["city"],
                state=row["state"],
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
                source=row["source"],
            )
            for row in csv.DictReader(handle)
        ]
    return {city_key(row.city, row.state): row for row in rows}


def write_city_geocodes(path: Path, geocodes: list[CityGeocode]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(geocodes, key=lambda g: (g.state, g.city.casefold()))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(FIELDS)
        for g in ordered:
            writer.writerow([g.city, g.state, f"{g.latitude:.6f}", f"{g.longitude:.6f}", g.source])
