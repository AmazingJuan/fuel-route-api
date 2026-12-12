"""Load in-memory data before the first request, so no user pays for it."""

import logging
import time

from django.db import DatabaseError

from fuel_route.geocoding.services import get_gazetteer
from fuel_route.stations.index import get_station_index

logger = logging.getLogger(__name__)


def warm_up() -> None:
    started = time.perf_counter()
    try:
        places = len(get_gazetteer())
        stations = len(get_station_index())
    except OSError, DatabaseError:
        # Never block start-up: the first request will load lazily instead.
        logger.exception("warmup.failed")
        return
    logger.info(
        "warmup.done places=%s stations=%s ms=%.0f",
        places,
        stations,
        (time.perf_counter() - started) * 1000,
    )
