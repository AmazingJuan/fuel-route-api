# 0004. Greedy refuelling algorithm, verified against a linear program

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- "Optimal mostly means cost effective based on fuel prices." Fixed path, stations at known
  positions with known prices, a 500-mile tank, 10 mpg. This is the classic **gas station
  problem**.
- The planner must be fast and, above all, correct. A plausible-looking heuristic that
  overspends would undermine the whole API.

## Decision
- Implement the greedy algorithm in a **pure module** (`routing/optimizer.py`, no Django):
  1. if a strictly cheaper station is within one tank, buy just enough to reach the first one;
  2. else, if the destination is within one tank, buy just enough to arrive;
  3. else fill up and drive to the cheapest station in reach (ties: the farthest).
- O(n log n): "next cheaper station" with a monotonic stack, and the reachable window by
  bisection.
- **Prove it in tests**: a Hypothesis property compares the greedy cost with the exact
  optimum of a **linear program** (`scipy.optimize.linprog`) over random stations, prices,
  ranges and starting fuel. Both must agree on cost and on feasibility.

## Consequences
- The cost is optimal for the given route and stations, and the claim is backed by a test,
  not an argument.
- Gaps longer than the range produce a precise error with the gap's mile markers (HTTP 422).
- The exact optimum can be impractical (tiny purchases); that is handled on top, in
  [ADR-0005](0005-empty-start-and-practical-stops.md), without touching the core algorithm.

## Alternatives considered
- **"Fill up at the cheapest station every ~450 miles"**: simple, but provably suboptimal
  when prices fall along the route.
- **Dynamic programming over discretized fuel levels**: exact only up to the
  discretization, slower, and the result depends on the step size.
- **MILP with per-stop costs**: models "fewer stops" directly, but is a heavier dependency
  and slower. The consolidation layer gets most of the benefit at almost no cost.
