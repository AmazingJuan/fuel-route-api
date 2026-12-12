"""Orchestration of a fuel plan request.

The flow is: geocode (offline) -> route (one external call, cached) -> stations
in the corridor (in-memory KD-tree) -> greedy optimizer. Domain errors from
the pure modules are translated to API exceptions here, in one place.

This is the only "service" module: the logic itself lives in pure utility
modules (``geo``, ``optimizer``), following Two Scoops' "fat models, utility
modules, thin views" rather than a full service/selector layer.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import numpy as np
from django.conf import settings
from django.core.cache import cache

from fuel_route.core.exceptions import (
    RouteNotFeasible,
    RouteNotFound,
    RoutingProviderError,
    RoutingProviderTimeout,
)
from fuel_route.geocoding.services import ResolvedLocation, resolve_location
from fuel_route.stations.index import StationIndex, get_station_index

from . import geo
from .optimizer import (
    FuelStation,
    InfeasibleRouteError,
    NoStationNearStartError,
    Vehicle,
    plan_fuel_stops,
)
from .providers import get_routing_provider
from .providers.base import LatLng, NoRouteError, Route, RoutingError, RoutingTimeoutError

logger = logging.getLogger(__name__)

CENTS = Decimal("0.01")
THOUSANDTHS = Decimal("0.001")
# Spacing of the route geometry returned to clients (vertex decimation).
GEOMETRY_STEP_MILES = 0.25


@dataclass(frozen=True, slots=True)
class FuelStop:
    order: int
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lng: float
    mile_marker: float
    offset_miles: float
    price_per_gallon: Decimal
    gallons: Decimal
    cost: Decimal


@dataclass(slots=True)
class FuelRoutePlan:
    start: ResolvedLocation
    finish: ResolvedLocation
    distance_miles: float
    duration_hours: float
    vehicle: Vehicle
    corridor_miles: float
    initial_fuel_miles: float
    stations_considered: int
    fuel_stops: list[FuelStop]
    total_gallons: Decimal
    total_cost: Decimal
    geometry: list[tuple[float, float]]  # (lat, lng)
    warnings: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def get_vehicle() -> Vehicle:
    config = settings.FUEL_ROUTE
    return Vehicle(range_miles=config["VEHICLE_RANGE_MILES"], mpg=config["VEHICLE_MPG"])


def _coordinate_key(location: ResolvedLocation) -> str:
    precision = settings.FUEL_ROUTE["COORDINATE_CACHE_PRECISION"]
    return f"{location.lat:.{precision}f},{location.lng:.{precision}f}"


def _cache_key(*parts: object) -> str:
    raw = ":".join(str(part) for part in parts)
    return "fuel_route:" + hashlib.sha256(raw.encode()).hexdigest()


def _fetch_route(start: ResolvedLocation, finish: ResolvedLocation) -> tuple[Route, bool]:
    """Return the route and whether it came from the cache."""
    provider = get_routing_provider()
    key = _cache_key("route", provider.name, _coordinate_key(start), _coordinate_key(finish))
    cached: Route | None = cache.get(key)
    if cached is not None:
        return cached, True
    try:
        route = provider.route(LatLng(start.lat, start.lng), LatLng(finish.lat, finish.lng))
    except NoRouteError as exc:
        raise RouteNotFound(f"No drivable route between {start.label} and {finish.label}.") from exc
    except RoutingTimeoutError as exc:
        raise RoutingProviderTimeout from exc
    except RoutingError as exc:
        logger.warning("routing.provider_error error=%s", exc)
        raise RoutingProviderError from exc
    cache.set(key, route, settings.FUEL_ROUTE["PLAN_CACHE_TIMEOUT"])
    return route, False


def _decimate(route: Route, step_miles: float) -> list[tuple[float, float]]:
    """Keep original vertices at least ``step_miles`` apart (shape-preserving)."""
    cumulative = geo.cumulative_miles(route.lat, route.lng)
    buckets = np.floor(cumulative / step_miles)
    keep = np.flatnonzero(np.concatenate(([True], np.diff(buckets) > 0)))
    if keep[-1] != len(cumulative) - 1:
        keep = np.append(keep, len(cumulative) - 1)
    return [(round(float(route.lat[i]), 5), round(float(route.lng[i]), 5)) for i in keep]


def _build_stops(
    plan_purchases: list[Any], index: StationIndex, offsets: dict[int, float]
) -> list[FuelStop]:
    stops = []
    for order, purchase in enumerate(plan_purchases, start=1):
        i = purchase.station.key
        price = index.retail_prices[i]
        gallons = Decimal(repr(purchase.gallons))
        stops.append(
            FuelStop(
                order=order,
                opis_id=index.opis_ids[i],
                name=index.names[i],
                address=index.addresses[i],
                city=index.cities[i],
                state=index.states[i],
                lat=float(index.latitudes[i]),
                lng=float(index.longitudes[i]),
                mile_marker=round(purchase.station.mile, 1),
                offset_miles=round(offsets[i], 1),
                price_per_gallon=price.quantize(THOUSANDTHS, ROUND_HALF_UP),
                gallons=gallons.quantize(THOUSANDTHS, ROUND_HALF_UP),
                cost=(gallons * price).quantize(CENTS, ROUND_HALF_UP),
            )
        )
    return stops


def _compute_plan(
    start: ResolvedLocation,
    finish: ResolvedLocation,
    route: Route,
    corridor_miles: float,
    initial_fuel_miles: float,
    index: StationIndex,
) -> FuelRoutePlan:
    config = settings.FUEL_ROUTE
    vehicle = get_vehicle()
    path = geo.resample(route.lat, route.lng, config["ROUTE_SAMPLE_MILES"])
    hits = geo.stations_along_route(path, index.xyz, corridor_miles)

    # Express mile markers in the provider's road distance, so markers, the
    # 500 mi range and the reported distance all use the same yardstick.
    scale = route.distance_miles / path.length_miles if path.length_miles > 0 else 1.0
    markers = hits.mile_markers * scale
    candidates = [
        FuelStation(key=int(i), mile=float(mile), price=float(index.prices[i]))
        for i, mile in zip(hits.indices, markers, strict=True)
    ]
    offsets = {int(i): float(o) for i, o in zip(hits.indices, hits.offset_miles, strict=True)}

    min_purchase_miles = config["MIN_STOP_GALLONS"] * vehicle.mpg
    warnings: list[str] = []
    try:
        try:
            plan = plan_fuel_stops(
                candidates,
                route.distance_miles,
                vehicle,
                initial_fuel_miles=initial_fuel_miles,
                start_grace_miles=config["START_GRACE_MILES"],
                min_purchase_miles=min_purchase_miles,
            )
        except NoStationNearStartError:
            warnings.append(
                f"No fuel station within {config['START_GRACE_MILES']:.0f} miles of the start; "
                "assumed the vehicle starts with a full tank."
            )
            initial_fuel_miles = vehicle.range_miles
            plan = plan_fuel_stops(
                candidates,
                route.distance_miles,
                vehicle,
                initial_fuel_miles,
                min_purchase_miles=min_purchase_miles,
            )
    except InfeasibleRouteError as exc:
        raise RouteNotFeasible(str(exc)) from exc

    stops = _build_stops(plan.purchases, index, offsets)
    return FuelRoutePlan(
        start=start,
        finish=finish,
        distance_miles=round(route.distance_miles, 1),
        duration_hours=round(route.duration_seconds / 3600, 2),
        vehicle=vehicle,
        corridor_miles=corridor_miles,
        initial_fuel_miles=initial_fuel_miles,
        stations_considered=len(candidates),
        fuel_stops=stops,
        total_gallons=sum((s.gallons for s in stops), Decimal("0.000")),
        total_cost=sum((s.cost for s in stops), Decimal("0.00")),
        geometry=_decimate(route, GEOMETRY_STEP_MILES),
        warnings=warnings,
    )


def plan_fuel_route(
    start: str,
    finish: str,
    corridor_miles: float | None = None,
    initial_fuel_miles: float = 0.0,
) -> FuelRoutePlan:
    """Plan the cheapest fuel stops between two US locations."""
    started = time.perf_counter()
    config = settings.FUEL_ROUTE
    corridor = corridor_miles if corridor_miles is not None else config["DEFAULT_CORRIDOR_MILES"]

    origin, destination = resolve_location(start), resolve_location(finish)
    index = get_station_index()
    plan_key = _cache_key(
        "plan",
        _coordinate_key(origin),
        _coordinate_key(destination),
        corridor,
        initial_fuel_miles,
        index.version,
        config["VEHICLE_RANGE_MILES"],
        config["VEHICLE_MPG"],
        config["MIN_STOP_GALLONS"],
    )
    plan: FuelRoutePlan | None = cache.get(plan_key)
    plan_cached = plan is not None
    route_cached = True
    if plan is None:
        route, route_cached = _fetch_route(origin, destination)
        plan = _compute_plan(origin, destination, route, corridor, initial_fuel_miles, index)
        cache.set(plan_key, plan, config["PLAN_CACHE_TIMEOUT"])
    # Echo the caller's own text, even when the plan came from the cache.
    plan.start = ResolvedLocation(start.strip(), origin.label, origin.lat, origin.lng)
    plan.finish = ResolvedLocation(
        finish.strip(), destination.label, destination.lat, destination.lng
    )

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    plan.meta = {
        "routing_provider": get_routing_provider().name,
        "external_calls": 0 if route_cached else 1,
        "cache_hit": plan_cached,
        "elapsed_ms": elapsed_ms,
    }
    logger.info(
        "fuel_plan.done start=%r finish=%r miles=%s stops=%s cost=%s cache_hit=%s ms=%s",
        origin.label,
        destination.label,
        plan.distance_miles,
        len(plan.fuel_stops),
        plan.total_cost,
        plan_cached,
        elapsed_ms,
    )
    return plan
