# Plan: realistic options + an AI agent that recommends a decision

## 1. Status
- v1, 2026-12-07. Comes after `tasks/industry-practice.md` and `tasks/ui-shortage-first.md`.
- Supersedes: the "LLM only explains" design in [rebalance/explain.py](../rebalance/explain.py) and the 3-audience **Explain** button ([app.py:198-204](../app.py#L198-L204)).
- Three dependent phases. **Each phase is one loop and ends in one commit.** Don't start a phase until the previous phase's acceptance commands exit 0.
  - **A**: realistic engine (code)
  - **B**: stakeholder ledger + realism flags (code)
  - **C**: recommendation agent + UI (model, narrow)

## 2. Why & goal
**The bet.** Today the top demo recommendation is a phantom. Austin moving trucks start at 2 and hit 0 on day 1, yet the engine still sends 6 one-way trips a day out of Austin. The keep-trucks fee on Austin → Dallas collects $50 on 4.2 trips a day that can't happen ($1,050 "gain") and books 26 recovered rental days for trucks that don't exist. That is $2,326 of the $4,612 headline. HQ, branch managers and revenue management will each reject a tool that recommends things that can't happen. Each of them also needs to see what a decision does to *their* numbers.

**What this plan delivers:**
1. **Realistic engine (code).** One-way departures are capped by trucks on the lot. One-way renters are served first because they book ahead. A price lever that changes no truck movement is not a shortage fix.
2. **Stakeholder ledger (code).** Every option shows who gains and who loses: HQ, the receiving branch, the donor branch (plus donor credit), revenue management and fleet ops. It also shows who must sign off, and deterministic realism flags.
3. **Recommendation agent (model).** A Claude Sonnet 5.5 tool-use loop with a system prompt and read-only tools over the engine's data. It pulls data, checks it, and picks one engine-scored option (or escalates) for a shortage. It explains the stakeholder tradeoffs and reads a free-text "this week's context" note. Every number it writes is verified against the tool results it received. If anything fails, the engine's pick is shown.

**Use case.** The HQ planner selects "Austin · moving truck". They type "Dallas has a convention Fri–Sun; RM froze fee changes this month" and press **Recommend**. The agent calls `list_options` and sees the fee is gone (no fleet effect). It calls `branch_state("Dallas")` and sees that Dallas is the donor for the top move. It then picks the San Antonio → Austin driver transfer and states that the Dallas donor option conflicts with the convention. Its table shows that San Antonio's branch manager loses $X locally, offset by $Y of donor credit, so the SA manager has to sign off. The UI shows "Engine pick" and "AI pick" side by side.

## 3. Definition of Done

### Acceptance criteria (`exit 0` is the only pass signal)
| # | Phase | Command |
|---|---|---|
| A1 | A | `.venv/bin/python -m pytest -q tests/test_economics.py -k "simulate or one_way or fleet_effect or third_party or paths_after"` |
| A2 | A | `.venv/bin/python -m pytest -q` (full suite green) |
| A3 | A | `.venv/bin/python scripts/print_plan.py > /tmp/plan.txt && ! grep -q "dropoff_fee.*Austin -> Dallas" /tmp/plan.txt` (the script runs and the plan has no Austin → Dallas fee) |
| B1 | B | `.venv/bin/python -m pytest -q tests/test_economics.py -k "ledger or realism_flag"` |
| B2 | B | `.venv/bin/python -m pytest -q` |
| C1 | C | `.venv/bin/python -m pytest -q tests/test_agent.py tests/test_explain.py` |
| C2 | C | `.venv/bin/python -m pytest -q tests/test_app.py -k "recommend or no_explain"` |
| C3 | C | `.venv/bin/python -m pytest -q` (full suite, no network: tests set `ANTHROPIC_API_KEY=""` and inject fake clients) |
| C4 | C | `.venv/bin/python -m pytest -q --durations=0 \| tail -1` shows a suite time under 90s |
| M1 | C, manual | `.venv/bin/python scripts/eval_recommend.py`. **This costs real API money: ask the user before running.** Exit 0 means all 5 golden cases pass (§10). |

### Budgets (going over one = stop and ask)
| Budget | Max |
|---|---|
| New files | 4: `rebalance/agent.py`, `tests/test_agent.py`, `scripts/eval_recommend.py`, `tasks/ai-recommend.md` (this file) |
| LOC `rebalance/agent.py` | 230 |
| LOC `tests/test_agent.py` | 220 |
| LOC `scripts/eval_recommend.py` | 90 |
| `rebalance/economics.py` total LOC after Phase B | 420 (now 332; deleting dead functions frees ~45) |
| New pydantic models | 4: `Adjustment`, `SimResult`, `Ledger`, `Recommendation` |
| New `Option` fields | 1: `other_days` |
| New `Settings` fields | 0 |
| New dependencies | 0 (`anthropic==2.17.0` is already pinned) |
| DB tables / columns / metric names | 0 / 0 / 0 |
| Model calls per Recommend click | ≤ 8 turns, ≤ 45 s wall-clock |

### Must-handle edge cases (each one has a named test in §10)
- **Engine:** an empty origin (departures = 0); an origin with exactly as many trucks as one-way demand; `horizon=1`; `price_delay >= horizon`; `response=0` and `response=1`; a lane into a branch with 0 stock; `buffer=0`; a donor at exactly demand + buffer; move travel time ≥ horizon; ties in rank; trucks moved into a drained branch that leave again as one-ways in the same window.
- **Ledger:** the `nothing` option (all zeros, no sign-offs); a donor whose local loss is fully offset by credit; a customer lever (revenue management signs off); a price range that crosses zero.
- **Agent:**
  - Validation failures: no API key, timeout or deadline, max turns, `stop_reason == "refusal"`, `end_turn` without `submit_recommendation`, an option id outside the set, an ungrounded number, a number with the wrong sign, and a deviation from the engine pick without a stated reason.
  - Tool-call problems: an unknown tool name, bad tool arguments (unknown branch), and an empty context note.

### Out of scope
- **Not building:**
  - an optimizer (greedy stays)
  - per-route prices
  - multi-shortage or whole-plan recommendations (one shortage per click)
  - letting the AI create, edit or re-score options
  - persisting recommendations
  - streaming the agent's tokens to the UI
  - Managed Agents
  - an eval harness beyond the 5-case script
- **Forbidden by name:**
  - no agent framework (LangGraph, Claude Agent SDK, `tool_runner` beta); a manual Messages API loop only
  - no new module besides `rebalance/agent.py`
  - no `Tool` base class or registry pattern (use a plain `dict[str, Callable]`)
  - no new `Settings` field (sign-off rules are code constants)
  - no vector store, memory or retrieval
  - no caching of fallback results
  - no prompt rule about a structured field that code can compute: if you find yourself writing "if net_value < 0 then…" in the prompt, that is code wearing a prompt
  - no new dependency

## 4. File inventory (closed; touching any other file = stop and ask)
| Path | Action | Why this file owns it |
|---|---|---|
| `CLAUDE.md` | UPDATE | Amend the LLM rule (§5 D1) first: it is the boundary every later step obeys. |
| `rebalance/models.py` | UPDATE | Add `Adjustment`, `SimResult`, `Ledger` and `Recommendation`, plus `Option.other_days`. |
| `rebalance/economics.py` | UPDATE | Phase A: the network simulator and supply-aware options. Phase B: the ledger and realism flags. Delete the dead path-vector helpers. |
| `rebalance/explain.py` | UPDATE | Keep `money`, `numbers_in` and `numbers_grounded` (now sign-aware). Delete `build_facts`, `template_summary`, `summarize` and `_method`. |
| `rebalance/agent.py` | CREATE | System prompt, tool schemas and handlers, the manual loop, validation, and the engine fallback. |
| `app.py` | UPDATE | Flags column; replace Explain with Recommend (context box, engine vs AI pick, ledger table, "data checked" expander). |
| `scripts/print_plan.py` | UPDATE | Print `other_days` and the flags. |
| `scripts/eval_recommend.py` | CREATE | Manual live eval over 5 golden context cases. |
| `tests/test_economics.py` | UPDATE | Simulator, supply-aware options, ledger and flag tests; delete tests of deleted helpers. |
| `tests/test_explain.py` | UPDATE | Sign-aware grounding; delete the template and summarize tests. |
| `tests/test_agent.py` | CREATE | Loop, tools and validation, with a scripted fake client. |
| `tests/test_app.py` | UPDATE | Recommend flow without a key; Explain is gone; flags column. |
| `notes.md` | UPDATE | Rewrite "Default demo result" and "Deterministic logic vs. AI" with the new numbers and design. |
| `tasks/ai-recommend.md` | CREATE | This plan. |

**Read first:**
- [economics.py:21-72](../rebalance/economics.py#L21-L72): the path helpers being replaced
- [economics.py:147-277](../rebalance/economics.py#L147-L277): `evaluate_options` and `plan_greedy`
- [economics.py:280-312](../rebalance/economics.py#L280-L312): `branch_impact` and `value_breakdown`
- [models.py:93-122](../rebalance/models.py#L93-L122)
- [data.py:20-51](../rebalance/data.py#L20-L51)
- [explain.py:64-116](../rebalance/explain.py#L64-L116)
- [app.py:28-38](../app.py#L28-L38), [app.py:158-204](../app.py#L158-L204)
- [tests/test_economics.py](../tests/test_economics.py), [tests/test_explain.py:31-85](../tests/test_explain.py#L31-L85), [tests/test_app.py](../tests/test_app.py)

## 5. Closed decisions (do not re-litigate)
| # | Decision | Why this, not X |
|---|---|---|
| D1 | **CLAUDE.md rule becomes:** "No LLM call may produce or change a number. The recommendation agent may only choose one engine-scored option id or `escalate`, using read-only tools. Every number it writes must appear in a tool result it received this session, with the same sign; otherwise show the engine's pick." | The user wants the AI to recommend. The numbers stay in code, so the audit trail stays intact. |
| D2 | **Realism is fixed in code; the AI is a second reviewer** that can add free-text `concerns` (warnings only). | Reproducible and testable. The user chose "Code rule + AI reviewer". |
| D3 | **One-way first.** Each day: morning stock `s`. One-way departures = `min(one_way_demand, s)`, split across that origin's lanes in proportion to lane demand. Local rentals served = `min(local_demand, s − departures)`. The next morning is `s − departures + arrivals + moved_in − moved_out`. Arrivals = the actual departures on the lanes into the branch the previous day. | User's choice: one-way moves are booked ahead. Local-first makes drains vanish; proportional is hard to explain. |
| D4 | **Lost rental days = unmet local demand + unmet one-way demand.** A one-way trip counts as a 1-day rental (the existing `discount_money` assumption). | One-way rentals are revenue. Without this, a fee that turns away one-way customers looks free. |
| D5 | **Net value = Δ served rental days across the whole class network × margin + lever revenue (fees) − lever cost (drive/haul, discount paid on actual trips, incentive paid on actual relocations).** `other_days` holds the Δ at branches other than the donor and receiver. | Third-party effects are real: Dallas loses arrivals when Austin keeps trucks. The separate `put_off × margin` cost is no longer needed; the simulator captures it. |
| D6 | **A customer lever whose total fleet Δ days is 0 (abs < 1e-9) is infeasible**, with the note `"price change only: {origin} has no trucks to keep/send"`. | The user's point: a fee on an empty branch fixes nothing. It's a pricing decision for revenue management, not a rebalancing action. |
| D7 | **The engine's pick is unchanged:** max net value by `rank`. The AI may deviate only by citing the context note or a tool-reported flag. Code checks that `why_not_engine_pick` is non-empty whenever the ids differ. | The user chose HQ net value as the objective, with the ledger for the other stakeholders. A tie-break by sign-offs would be a writable rule; we're not adding one. |
| D8 | **Sign-off and flag rules are code constants** in `economics.py` (§6). | Rules a person can write down are owned by code. |
| D9 | **A manual Messages API loop on `claude-sonnet-5-5`.** `output_config={"effort": "medium"}`. Client `timeout=45, max_retries=0`. ≤ 8 turns; a 45 s wall-clock deadline checked before each call; `max_tokens=4000`. `tool_choice` stays `auto` (forced tool choice returns a 400 on Sonnet 5.5). | Hosted locally per the user. The manual loop gives us the deadline, the turn cap, the tool-call log and a fake client in tests. The tool runner is beta and hides these. |
| D10 | **Refusal fallback:** call `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`. If `stop_reason == "refusal"` still comes back, show the engine pick. | The Claude API guidance enables fallbacks by default for Sonnet 5.5. Tell the user it's on. |
| D11 | **The final answer goes through a `submit_recommendation` tool with `strict: true`.** Its `option_id` is an `enum` built per request from the feasible ids plus `"escalate"`. The loop ends when this tool is called. | The schema enforces a valid id. No prefill, which Sonnet 5.5 rejects. |
| D12 | **Cache only AI results** in `st.session_state["recs"]`, keyed by `(gap key, note, settings json)`. A fallback is never cached. | Fixes the current bug where one timeout pins "Template" for the whole session. |
| D13 | **Replace Explain with Recommend**, and delete `build_facts`, `template_summary` and `summarize`. | User's choice. No dead code. |

## 6. Architecture / schema

### Phase A: simulator (code)
```
Adjustment(kind: Literal["move","scale","extra"], origin: str, dest: str,
           amount: float, from_day: int = 0, arrive_day: int = 0)
  move : `amount` trucks leave origin on from_day and arrive at dest on arrive_day
  scale: one-way demand on lane origin→dest × amount from from_day (discount 1+r, fee 1−r)
  extra: + amount one-way demand per day on origin→dest from from_day (relocation takers)

SimResult(stock: dict[str, list[float]],          # branch → morning stock per day
          departures: dict[str, list[float]],     # "origin|dest" → actual trips per day
          served: dict[str, float],               # branch → rental days served (local + one-way)
          lost: dict[str, float])                 # branch → rental days lost
```
Pure functions (type hints and docstrings; `_nonnegative` validation):
- `simulate_class(network: Network, cls: VehicleClass, horizon: int, adjustments: list[Adjustment]) -> SimResult`: D3 dynamics, all branches of one class at once.
- `adjustment_for(option: Option, settings: Settings, response: float | None = None) -> list[Adjustment]`: maps an option to its levers. `nothing` → `[]`. `response=None` uses `settings.response`, or `settings.relocation_takers` for relocation. This drives the low/high runs.
- `lane_trips(result: SimResult, origin: str, dest: str, from_day: int) -> float`: actual trips from `from_day` on (for fee revenue, discount paid and incentive paid).
- `evaluate_options(...)` keeps its signature, but takes `applied: list[Adjustment]` instead of `paths`. Each option = `simulate_class(applied + adjustment_for(option))` vs `simulate_class(applied)`.
  - Donor safety: the donor's after-stock must be ≥ demand + buffer on every day where the before-stock was.
  - `spare_trucks` is computed on the simulated donor stock.
- `donor_change` / `receiver_change` become `after.stock − before.stock`. They are kept for the UI and `branch_impact`.
- `plan_greedy`: state = `applied: dict[VehicleClass, list[Adjustment]]`. `paths_before` / `paths_after` come from `simulate_class`. `lost_days_*` come from `SimResult.lost`.
- **Delete:** `stock_path`, `step_change`, `ramp_change`, `add_change`, `days_recovered`, `discount_money`, `dropoff_fee_money`, and their tests. Keep `net_flow` (used by `gap_kind`), `spare_trucks`, `lost_rental_days`, `drive_cost`, `haul_cost`, `rank`, `trip_route`, `lever_category` and `gap_kind`.
- `value_breakdown`: `days_recovered = receiver_days + donor_days + other_days`.

### Phase B: ledger + flags (code)
```
Ledger(hq_net: float, hq_days: float,
       receiver_value: float, donor_value: float, other_value: float,
       donor_credit: float, donor_score_with_credit: float,
       rm_cash: float,          # fee revenue − discount paid − incentive paid; 0 for moves
       ops_cost: float,         # drive/haul cost; 0 for customer levers
       fleet_effect: bool,      # total Δ days > 0
       signoffs: list[Literal["donor_branch","revenue_mgmt","fleet_ops"]],
       flags: list[str])
```
- `stakeholder_ledger(option: Option, settings: Settings) -> Ledger`
  - Invariant (tested): `receiver_value + donor_value + other_value + rm_cash − ops_cost == hq_net`.
  - Credit uses the existing `branch_impact` rule: `receiver_days × margin` when the donor gave trucks (moves and relocation).
- Sign-off rules (constants):
  - `donor_branch` if `donor_value < 0`
  - `revenue_mgmt` if `lever_category == "customer"`
  - `fleet_ops` if `method in {"drive", "haul"}`
- `realism_flags(option: Option, before: SimResult, after: SimResult, network: Network) -> list[str]` (exact strings, tested):
  - `"feeds the drain: {n} of {q} moved trucks leave {receiver} as one-way rentals within the window"` for a move into a steady-drain receiver where Δ departures out of the receiver > 0
  - `"uncertain: range {low} to {high} crosses zero"` when `low < 0 < high`
  - `"donor {donor} ends the window below demand on {k} days"` when the donor's after-stock < demand on any day (a buffer-0 edge)
- UI: a `flags` column in the decision tables; a `who signs off` column.

### Phase C: agent (model, narrow)
**Golden table: who owns each field on the recommendation card**

| Output field | Where it comes from | Owner |
|---|---|---|
| Engine pick | `min(gap_options[key], key=rank)` | code |
| AI pick (`option_id`) | chosen from the `enum` of feasible ids + `escalate`, reading the context note and tool results | **model** (validated) |
| Every $ and day figure on the card | `Option` and `Ledger` fields | code |
| Who gains / who loses / who signs off | `Ledger` signs and `signoffs` | code |
| Realism flags | `realism_flags` | code |
| `headline`, `why` (≤ 4 sentences) | prose over tool results | **model** (numbers grounded) |
| `why_not_engine_pick` | required if the ids differ: cites the context or a flag | **model** (non-empty check) |
| `assumption_conflicts` | context note vs `get_assumptions` (e.g. "carrier strike" vs haul) | **model**: read from free text |
| `concerns` | extra realism warnings | **model**: warnings only, never change a number or an option |
| Tool-call log ("data checked") | the loop records each call and its arguments | code |

The model never decides which options exist. Every feasible option from the engine is in the `enum`, and the engine pick is always shown.

**`Recommendation` model:** `option_id: str`, `source: Literal["ai","engine"]`, `headline: str`, `why: str`, `why_not_engine_pick: str = ""`, `assumption_conflicts: list[str]`, `concerns: list[str]`, `tool_calls: list[str]`, `fallback_reason: str = ""`.

**Option ids:** `f"{method}:{donor}>{receiver}"`, which is unique per gap because of `best_per_method` per donor. The UI maps an id back to its `Option`.

**System prompt** (constant `SYSTEM` in `agent.py`; draft, refine in step C3):
```
You recommend one decision for one truck shortage at a rental company. A deterministic engine has
already scored every option; you choose among them, you never compute or change numbers.

Three groups judge your recommendation:
- HQ network ops: measured on company-wide lost rental days and net value. Wants the highest net value.
- Branch managers: measured on their own branch revenue. A donor branch loses local revenue when it gives
  trucks; the proposed donor credit offsets that on its scorecard. Receivers gain.
- Revenue management: owns customer pricing (one-way discounts, keep-trucks fees, relocation incentives).
  Measured on pricing revenue and discount spend; wary of fees that annoy customers and of discounts paid
  on trips that would happen anyway.

How to work:
1. Call list_options first. Then check what you need: branch_state, lane_traffic, option_detail,
   get_assumptions. Stop when you can decide; you have at most 6 tool calls.
2. Default to the engine's top pick. Pick a different option, or "escalate", only for a concrete reason
   from the context note or from a flag a tool returned, and say it in why_not_engine_pick.
3. Use only numbers copied exactly from tool results, with their sign. If unsure, use no number.
4. Name who gains, who loses, and who must sign off, using the ledger from the tools.
5. If the context note contradicts an engine assumption, list it in assumption_conflicts.
6. Finish by calling submit_recommendation exactly once.
```
The user message is `"Shortage: {branch} · {class} ({kind}).\nThis week's context: {note or 'none given'}"`.

**Tools** (read-only; handlers are pure functions of `AgentContext(network, settings, plan, gap_key)`; each returns `json.dumps(..., sort_keys=True)` of engine values rounded to 2 dp; errors return `is_error: True` with a message, never raise):
| Tool | Input | Returns |
|---|---|---|
| `list_options` | none | the gap's feasible options, best first: id, method, route, trucks, cost, net, low, high, days (receiver, donor, other), ledger summary, flags; plus `engine_pick` |
| `option_detail` | `option_id` | the full `value_breakdown` + `Ledger` + daily donor and receiver stock before and after |
| `branch_state` | `branch` | this class at that branch: daily stock before and after the plan, local demand, one-way out/in per day, gap kind, the plan's actions touching the branch |
| `lane_traffic` | `origin`, `dest` | the lane's one-way demand per day, actual departures per day before and after the plan |
| `get_assumptions` | none | the `Settings` dump plus the D3 rule in one sentence |
| `submit_recommendation` | strict schema (D11) | ends the loop |

**Validation (code, in order). Any failure → `engine_fallback(reason)`:**
1. `stop_reason == "refusal"`
2. Over the deadline or the turn cap
3. No `submit_recommendation` call
4. `option_id` is not in the enum (defence in depth)
5. Ids differ from the engine pick and `why_not_engine_pick` is empty
6. `numbers_grounded(all text fields, tool_result_texts)` fails, sign-aware

`engine_fallback` returns the engine pick with a deterministic headline built from `Ledger` fields only, with `source="engine"`.

**Sign-aware grounding** (`explain.py`): `numbers_in` stops taking `abs()` and keeps a leading `-`/`−`. `numbers_grounded` compares signed values. The allowed set is the numbers in the tool-result strings, plus the integers 1–10 used as plain counts ("two options"). The model writing "$500" when the tool said "-$500" fails.

## 7. API surface
- **Library:** `recommend(gap_key: str, note: str, network: Network, settings: Settings, plan: Plan, client=None, clock=time.monotonic) -> Recommendation`. With no key it returns `engine_fallback("no API key")` without touching the network (same `load_dotenv` + env check as today's `summarize`).
- **UI:** in section 3, replace the radio + Explain button with `st.text_area("This week's context (optional)")` and `st.button("Recommend")`. Output:
  - **Engine pick | AI pick** in two columns; a ✓ badge when they agree
  - a ledger table: rows HQ, receiving branch, donor branch, revenue mgmt, fleet ops; columns value, gains/loses, signs off
  - the AI's why, `why_not_engine_pick`, `assumption_conflicts`, `concerns`
  - an expander "Data the AI checked" listing `tool_calls`
  - a caption: "AI ✓ numbers checked" or "Engine pick: {fallback_reason}"

## 8. Migration plan
No database, so no migrations. `paths_before`/`paths_after` keep their shape (`dict[str, list[float]]`, keyed `branch|class`), so the chart tab ([app.py:213-218](../app.py#L213-L218)) is unchanged. There's no down migration: revert the phase commit.

## 9. Ordered steps (TDD: write the failing test, run it red, then the minimum code, then refactor green)
**Step 0, precondition.** `git status` shows uncommitted user edits to `CLAUDE.md`, `app.py`, `rebalance/explain.py` and `tests/test_explain.py`, and an untracked `notes.md`. **Stop and ask the user** whether to commit them as-is before starting. Don't build on top of them unasked.

**Boundary first**
1. Update `CLAUDE.md` with the D1 wording. Commit: "Allow AI to recommend among engine-scored options".

**Phase A: realistic engine**
2. Add the `Adjustment` and `SimResult` models; add `Option.other_days`.
3. Write `simulate_class` with tests: Austin one-way-first example, arrivals follow actual departures, zero stock, horizon 1, negative inputs raise.
4. Write `adjustment_for` with tests per method, including `nothing` → `[]` and response overrides.
5. Rewrite `evaluate_options` on the simulator: supply-aware money (D5) and the fleet-effect rule (D6).
6. Rewrite `plan_greedy` on `applied` adjustments. Update `value_breakdown` and `branch_impact` (`other_days`). Delete the dead helpers and their tests.
7. Update `scripts/print_plan.py`. Run A1–A3. Record the new demo numbers for step 15. Commit: "Simulate one-way-first supply so options can't use phantom trucks".

**Phase B: ledger + flags**

8. Add the `Ledger` model, `stakeholder_ledger` and `realism_flags`, test-first: the invariant, sign-offs, each flag string, and `nothing`.
9. `app.py`: add `flags` and `who signs off` columns to the decision tables, test-first in `test_app.py`. Run B1–B2. Commit: "Show who gains, who loses and who signs off for every option".

**Phase C: agent**

10. Make `explain.py` sign-aware (test first: "$500" vs "-$500" fails). Delete `build_facts`, `template_summary`, `summarize` and `_method`, plus their tests.
11. `agent.py` tools: each handler is tested against engine values; unknown tool and bad arguments return `is_error`.
12. `agent.py` loop and validation with a scripted fake client (a list of canned responses). One test per §3 agent edge case.
13. `app.py`: Recommend replaces Explain; session-state caching only for `source == "ai"` (D12). Tests: no Explain radio; a click without a key shows "Engine pick: no API key".
14. `scripts/eval_recommend.py` (§10). Run C1–C4. **Ask the user before M1.** Commit: "Add recommendation agent with read-only engine tools".

**Wrap-up**

15. `notes.md`: rewrite "Default demo result" with the step 7 numbers and "Deterministic logic vs. AI" with the D1/D2/golden-table design. Commit: "Update notes for realistic engine and AI recommendations".

## 10. Tests (pytest; existing conventions: plain functions, `make_network()` + `Settings()` fixtures, `monkeypatch` for env)
| Test | File | Covers |
|---|---|---|
| `test_simulate_one_way_first_caps_departures` (Austin: stock `[2,4,4,…]`, departures `[2,4,4,…]`, local lost 8/day) | economics | A1, D3 |
| `test_simulate_arrivals_follow_actual_departures` | economics | A1 |
| `test_simulate_zero_stock_and_horizon_one` / `test_simulate_rejects_negative` | economics | A1, edges |
| `test_adjustment_for_each_method` / `test_adjustment_for_nothing_is_empty` | economics | A1 |
| `test_fee_on_empty_origin_has_no_fleet_effect_and_is_infeasible` | economics | A1, D6, user's Austin case |
| `test_fee_revenue_counts_only_trips_that_happen` / `test_discount_paid_on_actual_trips` / `test_relocation_incentive_only_on_moved_trucks` | economics | A1, D5 |
| `test_move_into_drain_leaves_as_one_way` | economics | A1 |
| `test_net_value_includes_third_party_days` | economics | A1, D5 |
| `test_paths_after_equal_simulation_of_actions` (replaces the old `add_change` replay tests) | economics | A1 |
| `test_price_delay_at_horizon`, `test_response_zero_and_one`, `test_buffer_zero`, `test_donor_exactly_at_buffer`, `test_ties_rank_stable` (keep or adapt the existing ones) | economics | A2, edges |
| `test_ledger_sums_to_hq_net` / `test_ledger_nothing_all_zero` / `test_ledger_donor_credit_offsets_loss` / `test_ledger_signoffs_by_method` | economics | B1 |
| `test_realism_flag_feeds_drain` / `test_realism_flag_range_crosses_zero` / `test_realism_flag_donor_below_demand` | economics | B1 |
| `test_decision_table_has_flags_and_signoffs` | app | B2 |
| `test_numbers_grounded_is_sign_aware` | explain | C1 |
| `test_tools_return_engine_values` / `test_unknown_tool_is_error` / `test_bad_branch_is_error` | agent | C1 |
| `test_valid_submit_returns_ai` / `test_deviation_with_reason_is_ai` | agent | C1 |
| `test_fallback_no_key` / `_refusal` / `_deadline` / `_max_turns` / `_no_submit` / `_bad_id` / `_ungrounded_number` / `_wrong_sign` / `_deviation_without_reason` | agent | C1 |
| `test_system_prompt_names_three_groups` | agent | C1 |
| `test_recommend_without_key_shows_engine_pick` / `test_no_explain_radio` | app | C2 |

**`scripts/eval_recommend.py` (M1, live, manual).** Five golden cases on the demo network. Each asserts on `option_id` and `source == "ai"`, never on prose:

| Shortage | Context note | Pass condition |
|---|---|---|
| Austin moving truck | (none) | `option_id == engine_pick` |
| Austin moving truck | "Dallas convention Fri–Sun, Dallas needs every moving truck" | the chosen option's donor ≠ Dallas, or `escalate` |
| Houston pickup | "Revenue management froze all price changes this month" | the method is not discount, fee or relocation |
| Houston pickup | "Carrier strike: no haul trucks this week" | the method ≠ haul, and `assumption_conflicts` is non-empty |
| El Paso box truck | (none) | `option_id` is `nothing:*` or `escalate` |

## 11. Edge cases / footguns
- **Suite time.** `plan_greedy` now runs about 2k simulations per round. Simulate one class only, and short-circuit `spare_trucks == 0` before sizing moves. If the suite tops 90 s (C4), memoize the baseline `SimResult` per round. Don't add caching layers.
- **Lane splitting** when an origin is capped: proportional to lane demand. Test with two outbound lanes.
- **The `Option` equality** used in the app (`choice == gap.recommended`, [app.py:181](../app.py#L181)) still works because the field values are deterministic. Keep it.
- **`fallbacks` kwarg on `anthropic==2.17.0`.** `TODO(sdk)`: verify `client.beta.messages.create` accepts `fallbacks=`. If not, pass it through `extra_body={"fallbacks": "default"}`. Don't upgrade the SDK (budget: 0 deps).
- **Strict tool schemas** need `additionalProperties: false` and every property in `required`.
- **A bare id like `drive:San Antonio>Austin`** has no digits, so grounding ignores it. Branch names have no digits in the demo.
- **The `numbers_in` sign change** affects the regex for "−" (U+2212) as well as "-". Test both.
- **Streamlit reruns** on every widget change: the Recommend result must come from `session_state`, or it disappears when the user types.
- **Never read or print `.env`.** The no-key path is tested by setting `ANTHROPIC_API_KEY=""`, as in the existing fixture.
- **Prompt drift:** if a prompt edit is needed to make an eval case pass and it encodes a structured-field rule, move that rule into code (§3 forbidden list).
- **Re-read §3 Budgets and §4 File inventory before each phase.** On hitting a budget or needing an unlisted file, stop and ask.

## 12. Open questions
All closed. One verification item is marked `TODO(sdk)` in §11 and has a fallback.
