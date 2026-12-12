import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.optimize import linprog

from fuel_route.routing.optimizer import (
    FuelStation,
    InfeasibleRouteError,
    NoStationNearStartError,
    Vehicle,
    plan_fuel_stops,
)

TRUCK = Vehicle(range_miles=500, mpg=10)


def stations(*specs):
    return [FuelStation(key=i, mile=m, price=p) for i, (m, p) in enumerate(specs)]


def bought(plan):
    return [(p.station.key, round(p.fuel_miles, 6)) for p in plan.purchases]


class TestGreedyBasics:
    def test_trip_within_initial_fuel_needs_no_stops(self):
        plan = plan_fuel_stops(stations((100, 3.0)), 300, TRUCK, initial_fuel_miles=400)
        assert plan.purchases == []
        assert plan.total_cost == 0

    def test_buys_only_enough_to_reach_a_cheaper_station(self):
        plan = plan_fuel_stops(
            stations((0, 4.0), (200, 3.0)), 600, TRUCK, initial_fuel_miles=0, start_grace_miles=0
        )
        # 200 mi at $4 to reach the cheap station, then 400 mi at $3.
        assert bought(plan) == [(0, 200), (1, 400)]
        assert plan.total_cost == pytest.approx(20 * 4.0 + 40 * 3.0)
        assert plan.total_gallons == pytest.approx(60)

    def test_fills_up_when_nothing_cheaper_is_in_range(self):
        plan = plan_fuel_stops(
            stations((0, 3.0), (300, 3.5), (450, 4.0)), 900, TRUCK, initial_fuel_miles=0
        )
        # Fill 500 mi at $3; then the $3.50 station can only take 300 mi (tank
        # holds 200), so the last 100 mi come from the $4 station.
        assert bought(plan) == [(0, 500), (1, 300), (2, 100)]

    def test_skips_expensive_stations_reachable_with_fuel_on_board(self):
        plan = plan_fuel_stops(stations((100, 5.0), (400, 2.5)), 800, TRUCK, initial_fuel_miles=450)
        assert bought(plan) == [(1, 350)]

    def test_empty_start_bills_the_approach_at_the_first_station(self):
        plan = plan_fuel_stops(
            stations((8, 3.0)), 300, TRUCK, initial_fuel_miles=0, start_grace_miles=30
        )
        assert bought(plan) == [(0, 300)]
        assert plan.total_gallons == pytest.approx(30)

    def test_empty_start_picks_the_best_first_station_within_grace(self):
        plan = plan_fuel_stops(
            stations((0, 3.4), (15, 3.0), (40, 2.0)), 300, TRUCK, start_grace_miles=30
        )
        # Driving 15 mi to the $3.00 station beats buying at $3.40 at the origin.
        assert bought(plan) == [(1, 40), (2, 260)]
        assert plan.total_gallons == pytest.approx(30)

    def test_empty_start_without_a_nearby_station_raises(self):
        with pytest.raises(NoStationNearStartError):
            plan_fuel_stops(stations((50, 3.0)), 300, TRUCK, start_grace_miles=30)

    def test_gap_longer_than_range_is_reported_with_its_location(self):
        with pytest.raises(InfeasibleRouteError) as excinfo:
            plan_fuel_stops(
                stations((0, 3.0), (400, 3.0), (950, 3.0)), 1200, TRUCK, initial_fuel_miles=0
            )
        assert (excinfo.value.gap_start_mile, excinfo.value.gap_end_mile) == (400, 950)

    def test_last_station_too_far_from_destination_is_infeasible(self):
        with pytest.raises(InfeasibleRouteError) as excinfo:
            plan_fuel_stops(stations((0, 3.0)), 700, TRUCK, initial_fuel_miles=0)
        assert excinfo.value.gap_end_mile == 700

    def test_no_stations_and_destination_out_of_reach(self):
        with pytest.raises(InfeasibleRouteError):
            plan_fuel_stops([], 600, TRUCK, initial_fuel_miles=500)

    def test_first_station_beyond_initial_fuel(self):
        with pytest.raises(InfeasibleRouteError):
            plan_fuel_stops(stations((300, 3.0)), 600, TRUCK, initial_fuel_miles=200)

    def test_stations_outside_the_trip_are_ignored(self):
        plan = plan_fuel_stops(
            stations((-5, 1.0), (0, 3.0), (650, 0.5)), 450, TRUCK, initial_fuel_miles=0
        )
        assert bought(plan) == [(1, 450)]

    def test_invalid_arguments(self):
        with pytest.raises(ValueError, match="initial fuel"):
            plan_fuel_stops([], 100, TRUCK, initial_fuel_miles=600)
        with pytest.raises(ValueError, match="distance"):
            plan_fuel_stops([], -1, TRUCK)


def simulate(plan, distance, range_miles, initial_fuel):
    """Drive the plan and assert the tank never runs dry or overflows."""
    fuel, position = initial_fuel, 0.0
    for purchase in plan.purchases:
        fuel -= purchase.station.mile - position
        position = purchase.station.mile
        fuel += purchase.fuel_miles
        assert fuel <= range_miles + 1e-6
        assert fuel >= -1e-6 or (initial_fuel == 0 and purchase is plan.purchases[0])
    assert fuel - (distance - position) >= -1e-6


class TestSmallPurchaseConsolidation:
    def test_tiny_purchase_moves_to_the_previous_stop(self):
        route = stations((0, 3.10), (10, 3.09), (12, 3.00))
        exact = plan_fuel_stops(route, 400, TRUCK, initial_fuel_miles=0)
        assert [p.station.key for p in exact.purchases] == [0, 1, 2]

        practical = plan_fuel_stops(route, 400, TRUCK, initial_fuel_miles=0, min_purchase_miles=50)

        assert bought(practical) == [(0, 12), (2, 388)]
        assert practical.total_gallons == pytest.approx(40)
        assert practical.total_cost - exact.total_cost == pytest.approx(0.2 * (3.10 - 3.09))
        simulate(practical, 400, 500, 0)

    def test_purchase_moves_forward_when_previous_tank_is_full(self):
        route = stations((0, 3.0), (100, 3.1), (300, 3.3), (700, 3.0))
        exact = plan_fuel_stops(route, 1100, TRUCK, initial_fuel_miles=0)
        assert bought(exact) == [(0, 500), (1, 100), (2, 100), (3, 400)]

        plan = plan_fuel_stops(route, 1100, TRUCK, initial_fuel_miles=0, min_purchase_miles=150)

        # Tank is full after mile 0, so the 100 mi top-up moves to mile 300.
        assert bought(plan) == [(0, 500), (2, 200), (3, 400)]
        simulate(plan, 1100, 500, 0)

    def test_purchase_stays_when_it_can_move_nowhere(self):
        route = stations((0, 3.0), (490, 3.5), (510, 3.2))
        plan = plan_fuel_stops(route, 1000, TRUCK, initial_fuel_miles=0, min_purchase_miles=50)
        # Full tank before it, and the next station is out of reach without it.
        assert bought(plan) == [(0, 500), (1, 10), (2, 490)]
        simulate(plan, 1000, 500, 0)


def lp_optimal_cost(specs, distance, range_miles, initial_fuel):
    """Exact optimum of the refuelling problem as a linear program."""
    specs = sorted((m, p) for m, p in specs if 0 <= m <= distance)
    if not specs:
        return 0.0 if distance <= initial_fuel else None
    miles = np.array([m for m, _ in specs])
    prices = np.array([p for _, p in specs])
    n = len(specs)
    rows, bounds = [], []
    for k in range(n):
        before = np.array([1.0 if i < k else 0.0 for i in range(n)])
        upto = np.array([1.0 if i <= k else 0.0 for i in range(n)])
        rows.append(-before)  # arrive with fuel >= 0
        bounds.append(initial_fuel - miles[k])
        rows.append(upto)  # tank never above capacity
        bounds.append(range_miles - initial_fuel + miles[k])
    rows.append(-np.ones(n))  # reach destination
    bounds.append(initial_fuel - distance)
    result = linprog(prices, A_ub=np.array(rows), b_ub=np.array(bounds), bounds=(0, None))
    return result.fun if result.status == 0 else None


station_specs = st.lists(
    st.tuples(
        st.integers(min_value=0, max_value=2000).map(float),
        st.integers(min_value=100, max_value=600).map(lambda c: c / 100),
    ),
    max_size=12,
)


@settings(max_examples=400, deadline=None)
@given(
    specs=station_specs,
    distance=st.integers(min_value=1, max_value=2000).map(float),
    range_miles=st.sampled_from([150.0, 300.0, 500.0]),
    initial_ratio=st.floats(min_value=0, max_value=1),
)
def test_greedy_matches_linear_programming_optimum(specs, distance, range_miles, initial_ratio):
    vehicle = Vehicle(range_miles=range_miles, mpg=10)
    initial = range_miles * initial_ratio
    expected = lp_optimal_cost(specs, distance, range_miles, initial)
    try:
        plan = plan_fuel_stops(stations(*specs), distance, vehicle, initial_fuel_miles=initial)
    except InfeasibleRouteError:
        assert expected is None
        return
    except NoStationNearStartError:
        assert initial <= 1e-9  # "empty" start, and no station at mile 0
        return
    assert expected is not None
    fuel_cost = sum(p.fuel_miles * p.station.price for p in plan.purchases)
    assert math.isclose(fuel_cost, expected, rel_tol=1e-7, abs_tol=1e-6)
    assert plan.total_cost == pytest.approx(expected / vehicle.mpg)


@settings(max_examples=300, deadline=None)
@given(
    specs=station_specs,
    distance=st.integers(min_value=1, max_value=2000).map(float),
    initial_ratio=st.floats(min_value=0, max_value=1),
    min_purchase=st.sampled_from([0.0, 20.0, 50.0, 100.0]),
)
def test_consolidated_plans_stay_feasible_and_near_optimal(
    specs, distance, initial_ratio, min_purchase
):
    initial = 500 * initial_ratio
    try:
        exact = plan_fuel_stops(stations(*specs), distance, TRUCK, initial_fuel_miles=initial)
        practical = plan_fuel_stops(
            stations(*specs),
            distance,
            TRUCK,
            initial_fuel_miles=initial,
            min_purchase_miles=min_purchase,
        )
    except InfeasibleRouteError, NoStationNearStartError:
        return
    simulate(practical, distance, 500, initial if initial > 1e-9 else 0.0)
    assert practical.total_gallons == pytest.approx(exact.total_gallons)
    assert practical.total_cost >= exact.total_cost - 1e-9
    assert len(practical.purchases) <= len(exact.purchases)
