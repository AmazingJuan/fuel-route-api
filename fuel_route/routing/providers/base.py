"""Routing provider contract. Swap OSRM for OpenRouteService/GraphHopper by
implementing ``RoutingProvider`` and pointing ``ROUTING_PROVIDER['BACKEND']`` at it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from fuel_route.routing.geo import FloatArray


@dataclass(frozen=True, slots=True)
class LatLng:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class Route:
    lat: FloatArray
    lng: FloatArray
    distance_miles: float
    duration_seconds: float


class RoutingError(Exception):
    """The provider failed (bad response, HTTP error, network error)."""


class RoutingTimeoutError(RoutingError):
    """The provider did not answer within the configured timeout."""


class NoRouteError(RoutingError):
    """The provider answered, but there is no drivable route."""


class RoutingProvider(ABC):
    name: str

    @abstractmethod
    def route(self, origin: LatLng, destination: LatLng) -> Route:
        """Return the driving route; exactly one upstream request per call (plus retries)."""
