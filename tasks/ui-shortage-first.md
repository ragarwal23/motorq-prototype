# Plan: Shortage-first UI, working hover, fast clicks

## 1. Status
- v1, 2026-12-07. Supersedes the screen layout in `docs/ui-plan.md`. The engine math is unchanged.
- After approval, step 0 copies this file to `tasks/ui-shortage-first.md`. Plan mode allowed only this file to be written.

## 2. Why & goal
The user reported three problems:
- **Hover is broken.** The map tooltip shows `Dallas{route}\n{method}\n{trucks} trucks\n{net}\n{range}`. One template is shared by both layers ([app.py:120](app.py#L120)), so each layer prints the other layer's field names as literal text.
- **Clicks hang.** Every map or table click reruns the page, which calls `summarize()` ([app.py:134](app.py#L134)). That makes an Anthropic call with no timeout and default retries ([rebalance/explain.py:92-114](rebalance/explain.py#L92-L114)). The engine takes only 0.03s, so the delay comes from the LLM call.
- **Hard to navigate.** Shortages, options, actions and explanations sit in separate tabs, so there's no clear flow.

**Goal flow:** (1) see where the shortages are → (2) click one to see its decisions, with the recommended one highlighted → (3) click a decision to see its math as a plain sum.

**Use case (the user's example, which becomes a test):** Austin is short one moving truck for 5 days, so 5 rental days are recovered. 5 × $75/day = $375 capacity value. With a $300 cost the net is +$75: ✅ worth doing. With a $500 cost the net is −$125: ❌ not worth it.

## 3. Definition of Done

### Acceptance criteria (exit 0 = pass)
1. `.venv/bin/python -m pytest -q`: every test passes, both old and new.
2. `.venv/bin/python -m pytest tests/test_economics.py -q -k "capacity or breakdown or best_per_method or shortages"`: the new economics functions pass, including the $300 / $500 Austin example.
3. `.venv/bin/python -m pytest tests/test_app.py -q`: the app renders with no API key. The first dataframe is the shortage list, and the decisions table has a `recommended` column with exactly one ★. The math panel text contains "Worth doing" or "Not worth it". No `summarize` runs until the Explain button is clicked.
4. `.venv/bin/python -m pytest tests/test_explain.py -q`: a client that raises a timeout makes `summarize` return the template.
5. `grep -n '{route}\|{method}\|{net}\|{range}' app.py` finds nothing (the shared tooltip is gone). Command: `! grep -q '{route}' app.py`.
6. Manual check (user): `.venv/bin/streamlit run app.py`. Hovering a dot or arc shows a clean single tooltip. Clicking a shortage, then a decision, updates within about 1s.

### Budgets (exceeding any one = stop and ask)
| Budget | Max |
|---|---|
| New files | 0 (only `tasks/ui-shortage-first.md`, the plan copy) |
| `app.py` total LOC | 220 |
| New functions in `economics.py` | 4 (listed in §6) |
| New pydantic models | 2 (`Shortage`, `ValueBreakdown`) |
| New DB tables / columns | 0 / 0 |
| New metric / event names | 0 |
| New dependencies | 0 |
| LLM calls per click | 0 (only on the Explain button) |

### Must-handle edge cases
- **Net = 0** → "Not worth it". This matches the planner's `net_value > 0` rule.
- **Infeasible option** (for example "would leave Dallas short") → the math panel shows the reason instead of a sum. It is never highlighted as recommended.
- **Best option is "nothing"** (El Paso box trucks) → "nothing" is highlighted and the panel says "Doing nothing is best: every action costs more than it recovers."
- **Pricing options**: `gain` (fee revenue) shows as a separate "+ other gain" line, and donor days lost show as a negative day count. The panel's net must equal `option.net_value` exactly.
- **No shortages** (all margins 0, or no gaps) → "Nothing to fix today". The decision and math panels are hidden, and nothing errors.
- **Invalid settings** → the existing friendly `st.error` plus `st.stop()`, unchanged.
- **API timeout or missing key** → template text, returned within 10s.
- **`$` in markdown** → escape as `\$` or use `st.text`, because Streamlit renders `$…$` as math.

### Out of scope
- **Not building:** new levers, any change to the math in `plan_greedy` or `evaluate_options`, map click selection, a multi-page app, or custom JS/CSS components.
- **Forbidden by name:** no arithmetic in `app.py`. The capacity value, net and verdict come from `value_breakdown`. The AI call is never triggered by selection. No new config file, no `st.experimental_*`, no React, no new dependency.

## 4. File inventory (closed)
| Path | Action | Why |
|---|---|---|
| `rebalance/models.py` | UPDATE | Add the `Shortage` and `ValueBreakdown` result models |
| `rebalance/economics.py` | UPDATE | Add 4 pure functions. All business math lives here |
| `rebalance/explain.py` | UPDATE | Create the client with `timeout=10, max_retries=0` |
| `app.py` | UPDATE | Shortage-first layout, per-row tooltips, Explain button |
| `tests/test_economics.py` | UPDATE | Tests for the 4 new functions |
| `tests/test_explain.py` | UPDATE | Test that a timeout falls back to the template |
| `tests/test_app.py` | UPDATE | Rewrite `test_app_tags_gaps_and_shows_lever_column` for the new layout, and add flow tests |
| `tasks/ui-shortage-first.md` | CREATE | Copy of this plan (skill convention) |

Read first: [app.py](app.py) (all of it), [rebalance/economics.py:140-150](rebalance/economics.py#L140-L150) (`rank`), [rebalance/economics.py:170-180](rebalance/economics.py#L170-L180) (`score`: net = (receiver_days + donor_days) × margin + gain − cost), [rebalance/economics.py:240-275](rebalance/economics.py#L240-L275) (`plan_greedy`, `gap_options` keys `"Branch|class"`), [rebalance/models.py:93-131](rebalance/models.py#L93-L131), [tests/test_app.py](tests/test_app.py).

## 5. Closed decisions (do not re-litigate)
- **Show the best option per method (6 rows), with an expander for all 36.** User's choice. A list of 36 rows is unreadable.
- **The AI runs only from an "Explain" button**, with a 10s timeout and 0 retries. User's choice. It's the only reliable fix for the hang.
- **The map is hover-only.** User's choice. Each row carries a prebuilt `tip` string and the deck uses `tooltip={"text": "{tip}"}`. Why not keep per-layer templates: pydeck 0.9 supports only one tooltip per deck.
- **Selection comes from `st.dataframe(selection_mode="single-row", on_select=...)`**, which is already the pattern in `pick_row`. The decision table's key includes the gap key, so a new shortage starts fresh. The default selection is the recommended row.
- **The recommended row is the first after `sorted(options, key=rank)`**, the planner's existing rule. There is no new ranking logic.
- **Highlighting uses a `★ Recommended` column plus a pandas `Styler` row background.** If Styler breaks selection in Streamlit 1.68, keep only the ★ column and note it.

## 6. Architecture

### New models (`rebalance/models.py`)
```python
class ValueBreakdown(BaseModel):
    days_recovered: float      # receiver_days + donor_days
    profit_per_day: float
    capacity_value: float      # days_recovered * profit_per_day
    other_gain: float          # option.gain (fee revenue); 0 for moves
    cost: float
    net_value: float           # capacity_value + other_gain - cost
    worth_doing: bool          # feasible and net_value > 0

class Shortage(BaseModel):
    branch: str
    vehicle_class: VehicleClass
    kind: Literal["steady drain", "one-off"]
    lost_days: float           # before any action
    value_at_stake: float      # lost_days * profit_per_day
    recommended: Option        # min(options, key=rank)
```

### New pure functions (`rebalance/economics.py`, type hints and docstrings)
- `capacity_value(days: float, profit_per_day: float) -> float`: returns days × rate. Raises `ValueError` if the rate is negative. Days may be negative (a donor loses days).
- `value_breakdown(option: Option, profit_per_day: float) -> ValueBreakdown`: decomposes an option. Invariant: `net_value == option.net_value` within 1e-9.
- `best_per_method(options: list[Option]) -> list[Option]`: the best option of each method by `rank`, sorted by `rank`. An empty input returns `[]`.
- `shortages(network: Network, settings: Settings, plan: Plan) -> list[Shortage]`: one entry per `plan.gap_options` key, with `lost_days` taken from `lost_rental_days(plan.paths_before[key], demand)`. Sorted by `value_at_stake` descending, ties broken by branch name.

### UI layout (`app.py`, top to bottom)
1. The 4 metrics, unchanged.
2. **"1 · Where are the shortages?"** Left (2/3): the shortage table (Branch, Truck type, Kind, Lost days, At stake, Recommended, Net). Selecting a row sets `st.session_state.gap`, default the first row. Right (1/3): the map, hover-only. Short branches are red, with tip `"Austin · moving truck short 12.5 days"`. Other branches have tip `"Dallas · no shortage"`. Arcs are the plan actions, with tip `"Drop-off fee Austin → Dallas · 9 trucks · +$2,086"`.
3. **"2 · Decisions for Austin · moving truck"**: the `best_per_method` table with ★ on the recommended row and the row highlighted. Selecting a row sets the option, default the recommended one. An expander shows "All 36 options".
4. **"3 · The math"** for the selected option, as `st.text` lines:
   ```
   Rental days recovered   5.0   (Austin +5.0, Dallas 0.0)
   × profit per day        $75
   = capacity value        $375
   + other gain            $0      (only if non-zero)
   − cost                  $300
   = net value             +$75    ✅ Worth doing
   ```
   An infeasible option shows `"Not possible: <note>"` instead.
5. **Explain**: an audience radio plus an "Explain" button. Only the button calls `cached_summary` with `build_facts("option", item, …)`.
6. Tabs: "Full plan" (the actions table), "Branch scorecard", "Truck counts". The tables are unchanged, but their `on_select` handlers are removed. Remove the "Options per gap" tab, which is replaced by step 2.

## 7. API surface
- `summarize()` keeps its signature. Internally it uses `anthropic.Anthropic(timeout=10.0, max_retries=0)`.
- `pick_map` and the map's `on_select` are deleted.

## 8. Migration plan
None, because there's no persistent state.

## 9. Ordered steps (TDD: red → green → refactor, commit after each)
0. Copy this plan to `tasks/ui-shortage-first.md`.
1. **`capacity_value` + `value_breakdown`.** Red: tests for the Austin $300 → +$75 worth doing and $500 → −$125 not worth it, net 0 → not worth doing, an infeasible option → not worth doing, a negative rate → `ValueError`, and a pricing option where the breakdown net equals `option.net_value`. Then green. Commit "Add value breakdown for decisions".
2. **`best_per_method`.** Red: a tie inside one method resolves by `rank`, empty input gives `[]`, an infeasible option sorts last, and there is one row per method. Then green. Commit.
3. **`shortages`.** Red: on the seed-7 network there are 4 shortages, El Paso box truck recommends `nothing`, the list is sorted by value at stake, and zero margins give a value at stake of 0. Then green. Commit.
4. **Explain timeout.** Red: a fake client whose `messages.create` raises `TimeoutError` → template. Also test that the default client is built with `timeout=10` and `max_retries=0`, by monkeypatching `anthropic.Anthropic`. Then green. Commit.
5. **App rewrite.** Red: update and add the app tests in §10. Then rewrite `app.py` per §6. Commit "Shortage-first screen with working hover".
6. Run the full suite, then launch with the `launch-motorq` skill and hover and click manually (acceptance 6).

## 10. Tests
| Test | File | Criterion |
|---|---|---|
| `test_value_breakdown_austin_worth_doing` / `_not_worth_doing` / `_zero_net` / `_infeasible` / `_pricing_matches_net` | test_economics.py | #2 |
| `test_capacity_value_negative_rate_raises` | test_economics.py | #2 |
| `test_best_per_method_*` (ties, empty, infeasible last) | test_economics.py | #2 |
| `test_shortages_seed7_sorted_and_el_paso_nothing` | test_economics.py | #2 |
| `test_summarize_timeout_falls_back` / `test_default_client_has_timeout` | test_explain.py | #4 |
| `test_app_shows_shortage_list_first` | test_app.py | #3 |
| `test_decisions_have_one_recommended` | test_app.py | #3 |
| `test_math_panel_has_verdict` | test_app.py | #3 |
| `test_no_llm_call_without_explain_click` (monkeypatch `rebalance.explain.summarize` to count calls) | test_app.py | #3 |
| existing: no API key, invalid settings, zero margin → nothing to fix, relocation inputs | test_app.py | #1 |

## 11. Footguns
- **The `AppTest` dataframe index shifts.** The shortage table is now `at.dataframe[0]`. Fix tests that assumed the actions table was first.
- **The existing zero-margin test** sets inputs by index (`number_input[3..5]`, `[11]`). Keep the sidebar order unchanged.
- **Monkeypatching `summarize` in AppTest**: `app.py` imports it by name, so patch `rebalance.explain.summarize` before `AppTest.from_file`. Otherwise use a counter via `st.session_state` and skip the patch.
- **`st.cache_data` on `cached_summary`** must stay, so re-clicking Explain doesn't call the AI again.
- **A selection index can be stale** after a settings change shrinks a list. Clamp it to the list length, or fall back to the default.

## 12. Open questions
All closed.
