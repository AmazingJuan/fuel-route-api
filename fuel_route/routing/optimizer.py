"""Cheapest refuelling plan along a fixed route (the "gas station problem").

Greedy strategy, optimal for a single path with a fixed tank (proved by an
exchange argument and checked in the tests against a linear program):

* At a station, if a strictly cheaper station is within one tank, buy just
  enough fuel to reach the first such station.
* Otherwise, if the destination is within one tank, buy just enough to arrive.
* Otherwise fill the tank and drive to the cheapest station within reach.

Fuel is tracked in "miles of range" and converted to gallons only for output.
Runs in O(n log n) for n stations. Pure module: no Django, no I/O.
"""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass, field

_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class Vehicle:
    range_miles: float
    mpg: float

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.mpg


@dataclass(frozen=True, slots=True)
class FuelStation:
    key: int  # caller's identifier (e.g. index into the station arrays)
    mile: float  # position along the route
    price: float  # USD per gallon


@dataclass(slots=True)
class Purchase:
    station: FuelStation
    fuel_miles: float
    mpg: float

    @property
    def gallons(self) -> float:
        return self.fuel_miles / self.mpg

    @property
    def cost(self) -> float:
        return self.gallons * self.station.price


@dataclass(slots=True)
class FuelPlan:
    purchases: list[Purchase] = field(default_factory=list)

    @property
    def total_gallons(self) -> float:
        return sum(p.gallons for p in self.purchases)

    @property
    def total_cost(self) -> float:
        return sum(p.cost for p in self.purchases)


class InfeasibleRouteError(Exception):
    """A stretch of the route is longer than the vehicle's range."""

    def __init__(self, gap_start_mile: float, gap_end_mile: float, range_miles: float) -> None:
        self.gap_start_mile = gap_start_mile
        self.gap_end_mile = gap_end_mile
        super().__init__(
            f"No fuel station between mile {gap_start_mile:.0f} and mile {gap_end_mile:.0f}; "
            f"the vehicle can only cover {range_miles:.0f} miles per tank."
        )


class NoStationNearStartError(Exception):
    """The vehicle starts empty but no station is close enough to the origin."""


def plan_fuel_stops(
    stations: Sequence[FuelStation],
    distance_miles: float,
    vehicle: Vehicle,
    initial_fuel_miles: float = 0.0,
    start_grace_miles: float = 0.0,
) -> FuelPlan:
    """Return the cheapest set of purchases to drive ``distance_miles``.

    ``initial_fuel_miles`` is the range already in the tank at the origin. When
    it is zero the vehicle starts empty: it may drive up to ``start_grace_miles``
    to the first station, and that approach fuel is billed at that station so
    the plan pays for every mile of the trip.
    """
    if distance_miles < 0:
        raise ValueError("distance must be non-negative")
    if not 0 <= initial_fuel_miles <= vehicle.range_miles:
        raise ValueError("initial fuel must be between 0 and the vehicle range")

    route = sorted(
        (s for s in stations if -_EPS <= s.mile <= distance_miles + _EPS),
        key=lambda s: (s.mile, s.price),
    )

    approach: Purchase | None = None
    if initial_fuel_miles <= _EPS and distance_miles > _EPS:
        if not route or route[0].mile > start_grace_miles + _EPS:
            raise NoStationNearStartError
        approach = Purchase(route[0], route[0].mile, vehicle.mpg)
        initial_fuel_miles = route[0].mile

    plan = _greedy(route, distance_miles, vehicle, initial_fuel_miles)
    if approach is not None and approach.fuel_miles > _EPS:
        if plan.purchases and plan.purchases[0].station is approach.station:
            plan.purchases[0].fuel_miles += approach.fuel_miles
        else:
            plan.purchases.insert(0, approach)
    return plan


def _next_cheaper(route: Sequence[FuelStation]) -> list[int | None]:
    """Index of the first later station with a strictly lower price."""
    result: list[int | None] = [None] * len(route)
    stack: list[int] = []
    for i in range(len(route) - 1, -1, -1):
        while stack and route[stack[-1]].price >= route[i].price:
            stack.pop()
        result[i] = stack[-1] if stack else None
        stack.append(i)
    return result


def _greedy(
    route: Sequence[FuelStation], distance: float, vehicle: Vehicle, fuel: float
) -> FuelPlan:
    plan = FuelPlan()
    capacity = vehicle.range_miles
    if distance <= fuel + _EPS:
        return plan
    if not route:
        raise InfeasibleRouteError(0.0, distance, capacity)
    if route[0].mile > fuel + _EPS:
        raise InfeasibleRouteError(0.0, route[0].mile, capacity)

    miles = [s.mile for s in route]
    next_cheaper = _next_cheaper(route)

    def buy(station: FuelStation, amount: float) -> None:
        if amount <= _EPS:
            return
        if plan.purchases and plan.purchases[-1].station is station:
            plan.purchases[-1].fuel_miles += amount
        else:
            plan.purchases.append(Purchase(station, amount, vehicle.mpg))

    i = 0
    fuel -= route[0].mile
    while True:
        here = route[i]
        cheaper = next_cheaper[i]
        if cheaper is not None and route[cheaper].mile - here.mile <= capacity + _EPS:
            leg = route[cheaper].mile - here.mile
            top_up = max(0.0, leg - fuel)
            buy(here, top_up)
            fuel += top_up - leg
            i = cheaper
            continue

        to_destination = distance - here.mile
        if to_destination <= capacity + _EPS:
            buy(here, max(0.0, to_destination - fuel))
            return plan

        buy(here, capacity - fuel)
        fuel = capacity
        reach = bisect.bisect_right(miles, here.mile + capacity + _EPS)
        if reach <= i + 1:
            gap_end = miles[i + 1] if i + 1 < len(route) else distance
            raise InfeasibleRouteError(here.mile, gap_end, capacity)
        # Cheapest station in reach; on ties prefer the farthest (fewer stops).
        best = min(range(i + 1, reach), key=lambda k: (route[k].price, -route[k].mile))
        fuel -= route[best].mile - here.mile
        i = best
