"""OSRM (Open Source Routing Machine) provider: free, no API key.

One HTTP request per route: ``overview=full`` returns the whole geometry, so
no follow-up calls are needed. Transient failures (timeouts, 429, 5xx) are
retried a bounded number of times with exponential backoff.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
import numpy as np

from .base import LatLng, NoRouteError, Route, RoutingError, RoutingProvider, RoutingTimeoutError

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_NO_ROUTE_CODES = {"NoRoute", "NoSegment"}


class OSRMProvider(RoutingProvider):
    name = "osrm"

    def __init__(
        self,
        base_url: str,
        connect_timeout: float = 3.0,
        read_timeout: float = 15.0,
        max_retries: int = 2,
        user_agent: str = "fuel-route/1.0",
        backoff_seconds: float = 0.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._max_retries = max(0, max_retries)
        self._backoff = backoff_seconds
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(read_timeout, connect=connect_timeout),
            headers={"User-Agent": user_agent},
            transport=transport,
        )

    def route(self, origin: LatLng, destination: LatLng) -> Route:
        path = (
            f"/route/v1/driving/{origin.lng:.6f},{origin.lat:.6f};"
            f"{destination.lng:.6f},{destination.lat:.6f}"
        )
        params = {"overview": "full", "geometries": "geojson", "steps": "false"}
        payload = self._get_with_retries(path, params)
        return self._parse(payload)

    def _get_with_retries(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        attempt = 0
        while True:
            attempt += 1
            try:
                response = self._client.get(path, params=params)
            except httpx.TimeoutException as exc:
                if attempt > self._max_retries:
                    raise RoutingTimeoutError("OSRM timed out") from exc
                logger.warning("osrm.retry attempt=%s reason=timeout", attempt)
            except httpx.HTTPError as exc:
                if attempt > self._max_retries:
                    raise RoutingError(f"OSRM request failed: {exc}") from exc
                logger.warning("osrm.retry attempt=%s reason=%s", attempt, type(exc).__name__)
            else:
                if response.status_code in _RETRYABLE_STATUS and attempt <= self._max_retries:
                    logger.warning("osrm.retry attempt=%s status=%s", attempt, response.status_code)
                else:
                    return self._decode(response)
            time.sleep(self._backoff * 2 ** (attempt - 1))

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise RoutingError(f"OSRM returned non-JSON (HTTP {response.status_code})") from exc
        if not isinstance(payload, dict):
            raise RoutingError("OSRM returned an unexpected payload")
        code = payload.get("code")
        if code in _NO_ROUTE_CODES:
            raise NoRouteError(payload.get("message") or "No route found")
        if response.status_code != 200 or code != "Ok":
            raise RoutingError(f"OSRM error: HTTP {response.status_code} code={code}")
        return payload

    @staticmethod
    def _parse(payload: dict[str, Any]) -> Route:
        try:
            best = payload["routes"][0]
            coordinates = np.asarray(best["geometry"]["coordinates"], dtype=float)
            distance_m = float(best["distance"])
            duration_s = float(best["duration"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingError("OSRM response is missing the route geometry") from exc
        if coordinates.ndim != 2 or coordinates.shape[0] < 2:
            raise RoutingError("OSRM route geometry is empty")
        return Route(
            lat=coordinates[:, 1],
            lng=coordinates[:, 0],
            distance_miles=distance_m / METERS_PER_MILE,
            duration_seconds=duration_s,
        )
