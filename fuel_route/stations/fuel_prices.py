"""Reading the OPIS fuel price file supplied with the assessment.

Rules (documented in the README):
- Rows outside the 50 states + DC (Canadian provinces) are dropped: trips are US-only.
- One station per OPIS ID; when an ID repeats, the row with the lowest price wins.
- Rows with unusable values are skipped and counted, never guessed.

Pure module: no Django imports.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fuel_route.geocoding.gazetteer import US_STATES

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = (
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
)


class FuelPriceFileError(ValueError):
    """The file cannot be used at all (as opposed to a single bad row)."""


@dataclass(frozen=True, slots=True)
class FuelPriceRow:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    rack_id: int | None
    retail_price: Decimal


@dataclass(slots=True)
class FuelPriceFile:
    stations: list[FuelPriceRow] = field(default_factory=list)
    total_rows: int = 0
    non_us_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0


def _parse_row(row: dict[str, str]) -> FuelPriceRow:
    city = row["City"]
    if not city:
        raise ValueError("missing city")
    price = Decimal(row["Retail Price"])
    if not price.is_finite() or price <= 0:
        raise ValueError("price must be positive")
    rack = row["Rack ID"]
    return FuelPriceRow(
        opis_id=int(row["OPIS Truckstop ID"]),
        name=row["Truckstop Name"],
        address=row["Address"],
        city=city,
        state=row["State"].upper(),
        rack_id=int(rack) if rack else None,
        retail_price=price,
    )


def read_fuel_prices(path: Path) -> FuelPriceFile:
    result = FuelPriceFile()
    best: dict[int, FuelPriceRow] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = [column.strip() for column in reader.fieldnames or []]
        missing = [column for column in REQUIRED_COLUMNS if column not in header]
        if missing:
            raise FuelPriceFileError(f"{path.name}: missing columns {missing}")
        reader.fieldnames = header

        for line_number, raw in enumerate(reader, start=2):
            result.total_rows += 1
            row = {key: (value or "").strip() for key, value in raw.items() if key}
            if row["State"].upper() not in US_STATES:
                result.non_us_rows += 1
                continue
            try:
                parsed = _parse_row(row)
            except (ValueError, InvalidOperation) as exc:
                result.invalid_rows += 1
                logger.warning("fuel_prices.invalid_row line=%s reason=%s", line_number, exc)
                continue
            current = best.get(parsed.opis_id)
            if current is not None:
                result.duplicate_rows += 1
                if parsed.retail_price >= current.retail_price:
                    continue
            best[parsed.opis_id] = parsed

    result.stations = sorted(best.values(), key=lambda station: station.opis_id)
    return result
