# 0005. The truck starts empty; small purchases are folded into neighbouring stops

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
- "Return the total money spent on fuel." The brief does not say how much fuel the truck
  starts with. Starting full hides up to 500 miles of fuel from the total; starting empty
  pays for every mile driven.
- On a real Chicago → Los Angeles run, the exact optimum has **17 stops**, including
  *buy 0.15 gal* to save a fraction of a cent before a slightly cheaper station 1.5 miles on.
  Correct, but no driver would follow it.

## Decision
- **Default: the truck starts empty**, so `total_cost` is the cost of all the fuel for the
  trip. Callers can pass `initial_fuel_miles` (0–500).
- An empty truck may drive up to `START_GRACE_MILES` (30) to its first station, and that
  approach fuel is billed at that station. **Every** station within the grace distance is
  tried as the first fill, and the cheapest resulting plan wins.
- If no station is that close, assume a full tank and say so in `warnings`.
- **Consolidation**: a purchase smaller than `MIN_STOP_GALLONS` (5) moves to the previous stop
  if its tank has room, or to the next stop if the truck still reaches it without that
  fuel. Both moves keep the plan drivable and the total gallons unchanged.
- Property tests check that consolidated plans are feasible, use the same fuel, never cost
  less than the optimum, and never have more stops.

## Consequences
- Chicago → Los Angeles: **17 → 10 stops for +$0.19 (+0.03 %)**.
- `total_gallons` equals distance ÷ mpg for empty starts, an easy sanity check for reviewers.
- `MIN_STOP_GALLONS=0` restores the exact optimum; `START_GRACE_MILES` and the vehicle
  parameters are all environment variables.
- The approach to the first station is billed at that station's price. This is a modelling
  assumption, documented in the README.

## Alternatives considered
- **Start full**: understates the total by up to ~$150 and makes the first 500 miles free.
- **Minimum-purchase constraint inside the optimizer**: breaks the greedy's optimality
  proof and needs a MILP.
- **Leave the exact optimum**: cheapest on paper, but the output reads as a bug in a demo.
