"""Process-wide, in-memory snapshot of all stations as numpy arrays.

Loading ~6k rows once and keeping unit vectors in memory turns the
"which stations are near this route" question into a single KD-tree query
instead of thousands of SQL queries. The snapshot is rebuilt lazily when the
table changes (see ``current_data_version``), and building is guarded by a
lock so concurrent threads never build it twice.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from django.db.models import Count, Max

from fuel_route.routing.geo import FloatArray, to_unit_vectors

from .models import Station

logger = logging.getLogger(__name__)

# How long a process trusts its cached data version before re-checking the DB.
VERSION_CHECK_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class StationIndex:
    version: str
    opis_ids: list[int]
    names: list[str]
    addresses: list[str]
    cities: list[str]
    states: list[str]
    retail_prices: list[Decimal]
    prices: FloatArray
    latitudes: FloatArray
    longitudes: FloatArray
    xyz: FloatArray

    def __len__(self) -> int:
        return len(self.opis_ids)


def current_data_version() -> str:
    """Cheap fingerprint of the station table: row count + latest modification."""
    stats = Station.objects.aggregate(count=Count("id"), latest=Max("modified"))
    latest = stats["latest"].timestamp() if stats["latest"] else 0
    return f"{stats['count']}-{latest:.6f}"


def _build(version: str) -> StationIndex:
    rows = list(
        Station.objects.order_by("id").values_list(
            "opis_id", "name", "address", "city", "state", "retail_price", "latitude", "longitude"
        )
    )
    latitudes = np.array([row[6] for row in rows], dtype=float)
    longitudes = np.array([row[7] for row in rows], dtype=float)
    return StationIndex(
        version=version,
        opis_ids=[row[0] for row in rows],
        names=[row[1] for row in rows],
        addresses=[row[2] for row in rows],
        cities=[row[3] for row in rows],
        states=[row[4] for row in rows],
        retail_prices=[row[5] for row in rows],
        prices=np.array([float(row[5]) for row in rows], dtype=float),
        latitudes=latitudes,
        longitudes=longitudes,
        xyz=to_unit_vectors(latitudes, longitudes) if rows else np.empty((0, 3)),
    )


class _IndexHolder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._index: StationIndex | None = None
        self._checked_at = 0.0

    def get(self) -> StationIndex:
        now = time.monotonic()
        index = self._index
        if index is not None and now - self._checked_at < VERSION_CHECK_SECONDS:
            return index
        with self._lock:
            version = current_data_version()
            if self._index is None or self._index.version != version:
                started = time.perf_counter()
                self._index = _build(version)
                logger.info(
                    "station_index.built stations=%s version=%s ms=%.1f",
                    len(self._index),
                    version,
                    (time.perf_counter() - started) * 1000,
                )
            self._checked_at = time.monotonic()
            return self._index

    def reset(self) -> None:
        with self._lock:
            self._index = None
            self._checked_at = 0.0


_holder = _IndexHolder()
get_station_index = _holder.get
reset_station_index = _holder.reset
