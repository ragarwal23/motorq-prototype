# Plan: Data + math for truck rebalancing

## Status
- v2, 2026-12-07 ~10:45 CT. Covers **data and math only**. UI and AI come in a later plan.
- Problem and assumptions: `docs/PLANNING.md`. Repo rules: `CLAUDE.md`.
- Gate: the engine prints correct recommendations by **11:40**.

## Goal
Build a calculator that, for each branch that's short on a truck type, scores every way to fix it
(drive, haul, discount, drop-off fee, do nothing) with one rule, picks the best ones, and credits donor branches:

**Net value = rental days recovered × profit per day − cost of the action**

## Done when (exit 0 = pass)
1. `.venv/bin/python -m pytest -q` → all tests pass.
2. Plan prints:
   `.venv/bin/python -c "from rebalance.data import make_network; from rebalance.models import Settings; from rebalance.economics import plan_greedy; p=plan_greedy(make_network(), Settings()); [print(a.method,a.donor,'->',a.receiver,a.vehicle_class,a.trucks,round(a.net_value)) for a in p.actions]; assert p.actions and p.total_net_value>0 and p.lost_days_after<p.lost_days_before"`
3. Demo data shows every kind of winner: `pytest tests/test_models_data.py::test_demo_shows_every_option -q`.
   Source = **initial per-gap winners**: for each short (branch, class) in `Plan.gap_options`, the option with the highest net value
   (ties → same sort key as greedy; `nothing` wins when no feasible option is > 0). Across all gaps those winners must include
   `drive`, `haul`, at least one of `discount`/`dropoff_fee`, and `nothing`. (Not `Plan.actions`: greedy can close a gap before its price option is picked.)

## Files (closed list — anything else = stop and ask)
| Path | Why |
|---|---|
| `pytest.ini` | `pythonpath = .` so tests can import the modules |
| `rebalance/models.py` | Pydantic inputs and results, with validation |
| `rebalance/data.py` | seeded synthetic network of 7 Texas branches |
| `rebalance/economics.py` | ALL the math, as pure functions |
| `tests/test_models_data.py` | validation, determinism, demo coverage |
| `tests/test_economics.py` | every economics function |

Budgets: 6 files · economics ≤ 300 LOC · models/data ≤ 130 · tests ≤ 300 each · 0 new dependencies.
Banned: LP/optimizer libraries, config files, class hierarchies for options, math outside `rebalance/economics.py`.

## Key decisions (closed)
1. **Each branch gets a daily truck count** for the next 7 days. Timing and the steady drain fall out naturally.
2. **A move adds trucks once, on the day they arrive. Pricing adds a few more trucks each day** after a delay.
3. **Greedy:** take the best action, update the counts, repeat. Easy for three teams to follow.
4. **Moves choose their best number of trucks**, because the last truck may not pay for itself.
5. **Each price lever is used at most once per route and truck type.** Ranked by expected value, with a low/high range.
6. **Donor credit** = the receiving branch's rental days recovered × profit per day.
7. **Demo numbers are tuned in `data.py` only**, never in the math.

## Data (`models.py`, `data.py`)
```python
VehicleClass = Literal["pickup", "moving_truck", "box_truck"]
Branch:      name, lat, lon
BranchStock: branch, vehicle_class, on_hand (int ≥ 0), demand_per_day (≥ 0)   # trucks wanted on rent each day
Lane:        origin, dest, vehicle_class, trips_per_day (≥ 0)                 # normal one-way traffic
Network:     branches, miles[a][b], stock, lanes    # validated: known branches, origin ≠ dest, miles symmetric, one stock row per branch × class
Settings:    horizon 7, buffer 1, margin {pickup 45, moving 75, box 95},
             drive $1.80/mi 1 day, haul $3.00/mi 2 days, haul capacity {pickup 4, others 2},
             discount $25 response 0.30, drop-off fee $50 response 0.30, price delay 2 days, range ±50%
Option:      method, donor, receiver, vehicle_class, miles, trucks, cost, gain,
             receiver_days, donor_days, net_value, low, high, feasible, note,
             donor_change: list[float], receiver_change: list[float]   # exact per-day change greedy applies (length H; zeros for nothing/infeasible)
Plan:        actions, gap_options, lost_days_before, lost_days_after, total_net_value, total_cost, paths_before, paths_after
BranchImpact: branch, trucks_in, trucks_out, local_days_change, local_value_change, donor_credit, scorecard_with_credit
```
`make_network(seed=7)`: Dallas, Fort Worth, Austin, San Antonio, Houston, Waco, El Paso with hard-coded road miles, plus ±10% seeded noise on demand.
The scenario is designed so that:
- **drive wins** a short hop: Dallas → Fort Worth moving trucks
- **haul wins** many pickups over a mid distance: San Antonio → Houston
- **a price lever wins** on the busy Dallas → Austin moving-truck route
- **nothing wins** for El Paso, which is 550+ miles from everyone

## Math (`economics.py`), where H = 7 days and m = profit per day
| Function | Rule |
|---|---|
| `net_flow(lanes, branch, cls)` | trips in − trips out |
| `stock_path(on_hand, flow, H)` | `max(0, on_hand + flow·d)` for each day d |
| `lost_rental_days(stock, demand)` | Σ max(0, demand − trucks that day) |
| `spare_trucks(stock, demand, buffer)` | max(0, floor(lowest day's (trucks − demand)) − buffer) |
| `step_change(trucks, from_day, H)` | +trucks from the arrival day on (a move) |
| `ramp_change(per_day, from_day, H)` | +per_day, +2·per_day, … from the start day on (pricing) |
| `add_change(stock, change)` | add day by day, never below 0 |
| `days_recovered(stock, demand, change)` | lost days before − lost days after |
| `drive_cost(miles, trucks, $/mi)` | miles × trucks × $/mi |
| `haul_cost(miles, trucks, capacity, $/mi)` | loads (rounded up) × miles × $/mi |
| `discount_money(baseline, response, discount, m, active_days) → Money(gain, cost)` | extra = baseline × response; gain = extra × m × active_days; cost = discount × (baseline + extra) × active_days (includes people who'd go anyway) |
| `dropoff_fee_money(baseline, response, fee, m, active_days) → Money(gain, cost)` | put_off = baseline × response; gain = fee × (baseline − put_off) × active_days; cost = put_off × m × active_days |
| `evaluate_options(network, settings, paths, donor, receiver, cls)` | always returns 5 options (drive, haul, discount, drop-off fee, nothing), each with net value, or marked infeasible with a reason |
| `plan_greedy(network, settings)` | loop: best positive option → apply → repeat; ties → lower cost, then alphabetical |
| `branch_impact(network, settings, plan)` | per branch: trucks in/out, local days and $ change, donor credit, scorecard with credit |

Price levers act on routes: a **discount** on one-ways from the overstocked branch to the short one, or a **drop-off fee** on one-ways from the short branch into the overstocked one.
- **Active days** = `max(0, H − delay)`. Both gain and cost multiply by it; if it's 0, both are 0 and the option is infeasible ("too late to act this week").
- **Per-day changes (stored on the Option, applied verbatim by greedy):**
  - drive/haul: donor `step_change(−q, 0)`, receiver `step_change(+q, travel_days)`
  - discount: donor `ramp_change(−extra, delay)`, receiver `ramp_change(+extra, delay + 1)`
  - drop-off fee: receiver `ramp_change(+put_off, delay)` (trucks stay), donor `ramp_change(−put_off, delay + 1)`
- **Donor safety, for every method:** an option is infeasible if `add_change(donor_path, donor_change)` falls below `demand + buffer` on any day
  (note: "would leave {donor} short"). For moves, this is the same as `q ≤ spare_trucks`.
- Negative inputs → `ValueError`.

## Steps (stop after each, explain in plain words, commit)
Step 1 starts **only after you reply "go"** on this plan. That reply is the layout and signature approval CLAUDE.md requires.

| Step | Clock | Build | Check |
|---|---|---|---|
| 1 | 10:45–11:00 | `pytest.ini`, `models.py`, `data.py`, `tests/test_models_data.py` | tests pass; print the branch table |
| 2 | 11:00–11:20 | economics building blocks (truck counts → costs → price money) + tests | `pytest tests/test_economics.py -q` |
| 3 | 11:20–11:40 | `evaluate_options`, `plan_greedy`, `branch_impact` + tests; tune demo data | Done when #2 and #3 |

## Must-have tests
- **Worked example:** Austin is short 3 moving trucks all week, Dallas 200 miles away has spares. Driving 3 trucks nets **+$270**. Hauling is best at 2 trucks with **+$150**; hauling 3 would be −$75.
- **Zero cases:** zero trucks, zero demand, zero response, zero margin.
- **Negative inputs raise errors.**
- **Infeasible cases:** no spare trucks; arrival after the window; no traffic on the route.
- **Never drain a donor** below its demand plus buffer, for moves *and* price levers (`test_price_option_infeasible_if_donor_would_go_short`).
- **Zero active days** (delay ≥ H) → price money is 0/0 and the option is infeasible.
- **Greedy applies the stored per-day changes:** after one action, both paths equal `add_change(before, change)`.
- **Ties broken the same way every run;** the same seed always gives the same data.
- **No shortages → empty plan;** lost days after ≤ lost days before.
- **Donor credit** equals the value its trucks created at the receiver.

## Footguns
- Run Python only via `.venv/bin/python`. Never read `.env`.
- Use `pytest.approx` for money. Round only when printing.
- Use `"Branch|class"` string keys (Pydantic can't serialize tuple keys).
- The greedy loop is capped at 100 rounds.
