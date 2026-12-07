# Plan: make the code, data and UI reflect industry practice

## 1. Status
- v1, 2026-12-07. Phase 3, after `docs/ui-plan.md`. Supersedes nothing.
- On approval, the executing agent copies this file to `tasks/industry-practice.md`. That is the only new file, and it is counted in §3.

## 2. Context: why and goal
Industry-practice feedback said five things. Here is what the audit of the repo found:

| Practice | What the repo does today | Gap |
|---|---|---|
| Price the route, not the branch (U-Haul) | **Math is route-specific.** The discount applies only to donor→receiver trips and the fee only to receiver→donor trips ([economics.py:167-181](rebalance/economics.py#L167-L181)). | **Bug:** a fee shows as "Dallas → Austin", but it is charged on Austin → Dallas trips. Affects [app.py:31](app.py#L31), the arc tooltip at [app.py:108](app.py#L108), and the `route` fact in [explain.py:41](rebalance/explain.py#L41). |
| Central decisions over a pool | [`plan_greedy`](rebalance/economics.py#L196) scores all branches centrally. | None. |
| Three options: nothing / customer / vehicle repositioning | All three exist (nothing; discount and fee; drive and haul). | The UI never names them as categories. |
| Relocation deals | Missing. | Add a 6th option, `relocation`. |
| Leaky bucket: incentives for steady nearby flows, trucks for big or urgent gaps | The engine can express it. | **The data has no leak.** Lanes are 6/6 and 1/1, so `net_flow` = 0 everywhere and stock paths stay flat. Gaps aren't tagged as drain or one-off. |

**Use case:** the HQ planner sees that Austin is a *steady drain* (6 trucks leave for Dallas each day, 4 arrive). The recommended fix is a **customer** lever, a drop-off fee on **Austin → Dallas** trips. Fort Worth gets a **vehicle** move (drive) plus a fee for its drain.

## 3. Definition of Done
**Acceptance criteria** (`exit 0` is the only pass signal):
1. `.venv/bin/python -m pytest -q`: the full suite passes, including every new test named in §10.
2. `.venv/bin/python -m pytest -q tests/test_economics.py -k "trip_route or lever_category or gap_kind or relocation"`
3. `.venv/bin/python -m pytest -q tests/test_models_data.py -k "demo or drain"`
4. `.venv/bin/python -m pytest -q tests/test_app.py tests/test_explain.py`
5. `.venv/bin/python scripts/print_plan.py` runs without error.

**Budgets** (going over one means stop and ask):

| Budget | Max |
|---|---|
| New files | 1 (`tasks/industry-practice.md`) |
| LOC added to economics.py | 70 |
| New `Settings` fields | 3 (`relocation_takers`, `relocation_incentive`, `relocation_max_miles`) |
| New `Option.method` values | 1 (`relocation`) |
| New `Option` / `Plan` fields | 0 |
| DB tables / columns / metrics | 0 / 0 / 0 |
| New dependencies | 0 |

**Must-handle edge cases** (each one has a test):
- Relocation: zero takers, too late (`price_delay >= horizon`), route over `relocation_max_miles`, donor would drop below demand + buffer, zero incentive, and the cost applies only to trucks that move.
- `trip_route` for every method. `nothing` returns donor → receiver.
- `gap_kind` for a negative, zero and positive net flow.
- The demo still has a winner for every gap type, and relocation appears in the plan's actions.

**Out of scope**
- Not building: per-route price amounts, credit for value after the planning window, an optimizer, LLM changes beyond the new fact keys, and edits to `notes.md` or `docs/*.md`. The notes' demo numbers will go stale; flag this to the user, don't fix it.
- Forbidden by name: no new module, no `Lever` class hierarchy or strategy pattern, no combined "discount + fee" option, no new field on `Option`/`Plan` (labels are computed by functions), and no new dependency.

## 4. File inventory (closed)
- `rebalance/economics.py`: UPDATE. Owns all math: `trip_route`, `lever_category`, `gap_kind`, and the relocation option.
- `rebalance/models.py`: UPDATE. Adds 3 `Settings` fields and `"relocation"` to the `Option.method` Literal.
- `rebalance/data.py`: UPDATE. One-sided lanes create the leak.
- `rebalance/explain.py`: UPDATE. The `route` fact uses `trip_route`, plus a new `lever` fact and a `relocation deal` label.
- `app.py`: UPDATE. Route and lever columns, a gap-kind tag, the tooltip route, and relocation sidebar inputs.
- `tests/test_economics.py`, `tests/test_models_data.py`, `tests/test_explain.py`, `tests/test_app.py`: UPDATE.
- `tasks/industry-practice.md`: CREATE (copy of this plan).

**Read first:** [economics.py:103-233](rebalance/economics.py#L103-L233), [models.py:59-107](rebalance/models.py#L59-L107), [data.py:20-51](rebalance/data.py#L20-L51), [explain.py:25-90](rebalance/explain.py#L25-L90), [app.py:30-143](app.py#L30-L143), [tests/test_economics.py](tests/test_economics.py), [tests/test_models_data.py:28-34](tests/test_models_data.py#L28-L34).

## 5. Closed decisions (do not re-litigate)
- **Global price amounts stay.** The route-specific application already captures U-Haul's idea. Per-route amounts would add config with no change to the decision.
- **The leak is data plus a label only.** The one-ruler formula and the 7-day window don't change. Pricing wins on drains naturally.
- **Relocation uses its own taker pool,** not a share of lane traffic. These customers wouldn't have rented otherwise, so there's no leakage and no rental margin is earned.
- **Relocation has a distance cap** (`relocation_max_miles`, default 300). This follows Citi Bike's finding that incentives work locally and long moves need staff. Without the cap, a $40 deal would "fix" El Paso, 550+ miles away, and break the do-nothing case.
- **Labels are pure functions, not stored fields,** so the `Option` and `Plan` schemas stay the same.
- **Relocation's range reuses `price_range`, applied to takers.** Low = takers × (1 − range), high = takers × (1 + range), with no cap at 1.

## 6. Design
```python
# economics.py
CUSTOMER_METHODS = {"discount", "dropoff_fee", "relocation"}   # replaces PRICE_METHODS everywhere

def trip_route(option: Option) -> tuple[str, str]:
    """(origin, dest) of the trips the action changes: dropoff_fee -> (receiver, donor); all others -> (donor, receiver)."""

def lever_category(method: str) -> Literal["customer", "vehicle", "none"]:
    """drive/haul -> vehicle; discount/dropoff_fee/relocation -> customer; nothing -> none. Unknown -> ValueError."""

def gap_kind(lanes: list[Lane], branch: str, cls: VehicleClass) -> Literal["steady drain", "one-off"]:
    """'steady drain' if net_flow < 0, else 'one-off'."""
```
**Relocation inside `evaluate_options`.** Add `relocation(takers)` next to `price()`, reusing `score`, `ramp_change`, `blank` and the `price_with_range` pattern:
- **Infeasible checks, in order:** `active == 0` → "too late to act this week"; `miles > relocation_max_miles` → "too far for a relocation deal"; `takers == 0` → "no relocation takers".
- **Truck changes:** `donor_change = ramp_change(-takers, delay, h)`, `receiver_change = ramp_change(takers, delay + 1, h)`.
- **Money:** `cost = relocation_incentive * takers * active`, `gain = 0`, `trucks = takers * active`.
- **Return list:** relocation is appended after `dropoff_fee` and before `nothing`.

**In `plan_greedy`,** `used_levers` uses `CUSTOMER_METHODS`, so relocation is used at most once per route and class.

**Settings** (models.py, each with `ge=0`): `relocation_takers: float = 1`, `relocation_incentive: float = 40`, `relocation_max_miles: float = 300`.

**Data:** replace the lanes at [data.py:45-50](rebalance/data.py#L45-L50) with:
- Dallas→Austin moving 4, Austin→Dallas 6 (Austin −2/day)
- Dallas→Fort Worth moving 1, Fort Worth→Dallas 2 (Fort Worth −1/day)
- Houston→San Antonio pickup 1 (Houston −1/day)

A dry run with today's 5 options keeps the same gap winners: Fort Worth=drive, Austin=dropoff_fee, Houston=haul, El Paso=nothing. Lost days go from 199.5 to 75.3, for a net of +$5,833. The values will shift once relocation is added. Tune only `_SCENARIO`, the lanes and the relocation defaults if the demo test fails.

## 7. API surface (UI and facts)
- **`option_rows`:** `route` = `" → ".join(trip_route(x))`, plus a new `lever` column = `lever_category(x.method)`.
- **Gap subheader:** `"Austin · moving truck · steady drain"`, using `gap_kind`.
- **Arc tooltip:** shows the trip route. The arc geometry stays donor → receiver, the way the trucks end up.
- **Sidebar:** a new "Relocation deals" section with takers/day, incentive $ and max miles, passed into `Settings`.
- **`build_facts`:** `route` = `" to ".join(trip_route(item))`, plus a new `lever` fact. `_method` maps `relocation` to `"relocation deal"`. The fact strings carry no new numbers, so the grounding check doesn't change.

## 8. Migration
None: no database, and the new `Settings` fields have defaults.

## 9. Ordered steps
TDD on every step: write a failing test, run it to see it fail, write the minimum code, then refactor with tests green. Commit after each step.

1. **Route label bug.** Tests for `trip_route`, then update `explain.build_facts` and `app.py` to use it. Commit: "Show the route each price is charged on".
2. **Labels.** Tests for `lever_category` and `gap_kind`, then the UI column, the subheader tag and the `lever` fact. Commit: "Label levers and drain vs one-off gaps".
3. **Relocation lever.** Settings and Literal changes, the relocation tests, `evaluate_options`, then `CUSTOMER_METHODS` in `plan_greedy`. Commit: "Add relocation-deal lever".
4. **Leak data.** Drain test first (it fails on today's symmetric lanes), then the new lanes, then extend the demo test and tune if needed. Commit: "Add one-way drain to demo data".
5. **UI inputs.** Sidebar fields and the app test, then run all acceptance commands. Commit: "Expose relocation settings in sidebar".

## 10. Tests (all named up front)
- `test_economics.py`:
  - `test_trip_route_reverses_only_dropoff_fee` (AC2)
  - `test_lever_category_maps_every_method_and_rejects_unknown` (AC2)
  - `test_gap_kind_negative_zero_positive_flow` (AC2)
  - `test_relocation_cost_only_on_moved_trucks`: cost = incentive × takers × active, and it stays lower than a discount on the same route with traffic (AC2)
  - `test_relocation_infeasible_cases`: zero takers, too late, over max miles, donor would be left short (AC2)
  - `test_relocation_zero_incentive_is_free_and_positive` (AC2)
  - `test_relocation_used_once_per_route` (AC2)
- `test_models_data.py`:
  - `test_demo_has_steady_drains`: Austin, Fort Worth and Houston are "steady drain" (AC3)
  - extend `test_demo_shows_every_option`: `"relocation"` is in the plan's action methods, the existing winner checks still pass, and nothing is relocated to El Paso (AC3)
- `test_explain.py`:
  - `test_fee_facts_use_charged_route`: a fee with donor Dallas and receiver Austin gives route "Austin to Dallas" (AC4)
  - `test_relocation_template_is_grounded` (AC4)
- `test_app.py`:
  - `test_app_shows_lever_and_relocation_inputs`: AppTest finds the "Relocation deals" inputs and runs without an exception (AC4)

## 11. Footguns
- **`rank` tie order** is alphabetical by method, so `relocation` sorts after `nothing` on equal value. Don't rely on ties in tests.
- **`price_with_range`** caps high response at 1.0. Relocation takers must **not** be capped, so write a separate range path or add a parameter. Don't reuse the cap.
- **`explain.build_facts` alternatives** match on `x.receiver`, which still holds after the route fix. Don't switch it to `trip_route`.
- **Cache:** `app.network` is `st.cache_data`, so restart the app after changing the data.
- **Stale docs:** `notes.md` demo numbers (171→75, $3,393) will be wrong after step 4. Report this; don't edit the file.
- **CLAUDE.md rule:** this plan is the "propose layout and signatures" step, so wait for an explicit OK before step 1.

## 12. Open questions
All closed.

## Verification
- Run every command in §3. Then `/launch-motorq`.
- Hover the Austin arc: the tooltip shows "drop-off fee", route "Austin → Dallas", lever "customer".
- The "Options per gap" tab shows "steady drain" tags and a relocation row.
