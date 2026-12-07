# Plan: realistic options + an AI agent that recommends a decision

## 1. Status
- **v2, 2026-12-07.** Revises v1 after a Codex review. Codex found 18 issues; I accepted all except two (§13 has the changelog).
- Comes after `tasks/industry-practice.md` and `tasks/ui-shortage-first.md`.
- Supersedes: the "LLM only explains" design in [rebalance/explain.py](../rebalance/explain.py) and the 3-audience **Explain** button ([app.py:198-204](../app.py#L198-L204)).
- Three dependent phases. **Each phase is one loop and ends in one commit.** Don't start a phase until the previous phase's acceptance commands exit 0.
  - **A**: realistic engine (code)
  - **B**: stakeholder ledger + realism flags (code)
  - **C**: recommendation agent + UI (model, narrow, number-free)

## 2. Why & goal
**The bet.** Today's engine models stock as a net-flow vector. [`stock_path`](../rebalance/economics.py#L30-L33) assumes Austin loses 6 − 4 = 2 moving trucks a day and clamps the result at 0. [`ramp_change`](../rebalance/economics.py#L56-L59) then *adds* trucks on top of that clamped zero, so the model never asks whether Austin had a truck to rent.

The result: the keep-trucks fee on Austin → Dallas charges $50 on 4.2 trips a day that can't happen ($1,050 "gain") and books 26 recovered rental days. That is $2,326 of the $4,612 demo headline, and it is the top recommendation. HQ, branch managers and revenue management will each reject a tool that recommends things that can't happen, and each needs to see what a decision does to *their* numbers.

**What this plan delivers:**
1. **Realistic engine (code).** A day-by-day simulator with a fixed order of events. One-way renters are served first because they book ahead, and nothing can leave a lot that has no trucks. An option that doesn't help the short branch is ruled out.
2. **Stakeholder ledger (code).** Every option shows who gains and who loses: HQ, the receiving branch, the donor branch (plus donor credit), revenue management and fleet ops. It also shows who must sign off, and fixed realism warnings.
3. **Recommendation agent (model).** A Claude Sonnet 5.5 tool loop.
   - It gets a system prompt, the scored options and the assumptions up front, plus 3 read-only tools to check details.
   - It picks one engine-scored option, or escalates. **It writes no numbers.** Every number on screen comes from code.
   - If it departs from the engine's pick, it must cite the context note word for word or name a flag the tools returned. Code checks both.

**Use case.** The HQ planner selects "Austin · moving truck". They type "Dallas has a convention Fri–Sun; RM froze fee changes this month" and press **Recommend**.
- The engine's pick uses Dallas as the donor.
- The agent calls `branch_state("Dallas")` and `option_detail` on the San Antonio driver transfer. It picks that transfer and quotes "Dallas has a convention Fri–Sun" as its evidence.
- The card shows the engine pick and the AI pick side by side. Under them is the code-built ledger: the San Antonio branch loses local value, offset by donor credit, so the SA manager signs off.

## 3. Definition of Done

### Acceptance criteria (`exit 0` is the only pass signal)
| # | Phase | Command |
|---|---|---|
| A1 | A | `.venv/bin/python -m pytest -q tests/test_economics.py -k "simulate or adjustment or no_effect or third_party or baseline or donor_safe"` |
| A2 | A | `.venv/bin/python -m pytest -q tests/test_models_data.py -k "demo"` (includes `test_demo_has_no_phantom_austin_fee` and `test_demo_plan_is_not_empty`) |
| A3 | A | `.venv/bin/python -m pytest -q` (full suite green) |
| B1 | B | `.venv/bin/python -m pytest -q tests/test_economics.py -k "ledger or realism_flag"` |
| B2 | B | `.venv/bin/python -m pytest -q` |
| C1 | C | `.venv/bin/python -m pytest -q tests/test_agent.py` |
| C2 | C | `.venv/bin/python -m pytest -q tests/test_app.py -k "recommend or no_explain"` |
| C3 | C | `.venv/bin/python -c "import subprocess,sys,time; t=time.time(); r=subprocess.run([sys.executable,'-m','pytest','-q']); sys.exit(r.returncode or int(time.time()-t>=90))"` (full suite green **and** under 90 s; no network: tests set `ANTHROPIC_API_KEY=""` and inject fake clients) |

**Not a pass condition:** `scripts/eval_recommend.py` is a manual live smoke test. It costs real API money, so the executor asks the user before running it. Its result is reported, not gated on.

### Budgets (going over one = stop and ask)
| Budget | Max |
|---|---|
| New files | 4: `rebalance/agent.py`, `tests/test_agent.py`, `scripts/eval_recommend.py`, `rebalance/ui_card.py` (per [ui-recommend.md](ui-recommend.md); this plan file already exists) |
| LOC `rebalance/agent.py` | 200 |
| LOC `tests/test_agent.py` | 200 |
| LOC `scripts/eval_recommend.py` | 70 |
| `rebalance/economics.py` total LOC after Phase B | 430 (now 332; deleting the path helpers and money helpers frees ~50) |
| `rebalance/explain.py` after Phase C | `money()` only, ≤ 15 LOC |
| New pydantic models | 4: `Adjustment`, `SimResult`, `Ledger`, `Recommendation` (already drafted in `models.py`, uncommitted; reshape per §6) |
| New `Option` fields | 1: `other_days` |
| New `Settings` fields | 0 |
| New dependencies | 0 (`anthropic==2.17.0`, which Codex checked supports every API used here) |
| DB tables / columns / metric names | 0 / 0 / 0 |
| Agent limits, enforced in code | ≤ 6 tool calls, ≤ 7 model turns, 45 s wall-clock total |

### Must-handle edge cases (each one has a named test in §10)
- **Engine:**
  - an empty origin (departures = 0)
  - a scheduled move-out competing with one-way demand for the last truck
  - an origin with exactly as many trucks as one-way demand
  - two outbound lanes splitting a capped origin
  - `horizon=1`; `price_delay >= horizon`; `response=0` and `response=1`; `buffer=0`
  - a donor already below demand + buffer before any action
  - move travel time ≥ horizon
  - relocation riders competing with base riders
  - ties in rank
- **Ledger:**
  - the `nothing` option (all zeros, no sign-offs)
  - a donor whose loss is fully offset by credit
  - a discount that drains the donor (gets credit, D9)
  - a price range that crosses zero
- **Agent, validation failures** (each falls back to the engine's pick):
  - no API key; refusal; deadline; tool-call cap; turn cap
  - `end_turn` without a submit; an option id outside the set
  - any digit or number word in the model's text
  - a deviation with no evidence; a context quote not found in the note; a flag not returned by a tool
  - a deviation without `option_detail` having been called on the chosen id
- **Agent, tool-call problems:** an unknown tool name; bad arguments (unknown branch); an empty context note.

### Out of scope
- **Not building:**
  - an optimizer (greedy stays)
  - per-route prices or per-lane transit times (all one-way rentals arrive next morning, D3)
  - multi-shortage or whole-plan recommendations
  - letting the AI create, edit or re-score options
  - persisting recommendations
  - streaming tokens
  - Managed Agents
  - gating on a live eval
  - updating `docs/plan.md` and `docs/ui-plan.md` (they become historical; flag it to the user) and `scripts/check_llm.py`
- **Forbidden by name:**
  - no agent framework (LangGraph, Claude Agent SDK, `tool_runner` beta); a manual Messages API loop only
  - no new module besides `rebalance/agent.py` and `rebalance/ui_card.py`
  - no `Tool` base class or registry (use a plain `dict[str, Callable]`)
  - no new `Settings` field
  - no regex number-grounding layer: the model writes no numbers (D2)
  - no vector store, memory or retrieval
  - no caching of fallback results
  - no prompt rule about a structured field that code can compute: if you write "if net_value < 0…" in the prompt, move it into code
  - no new dependency

## 4. File inventory (closed; touching any other file = stop and ask)
| Path | Action | Why this file owns it |
|---|---|---|
| `CLAUDE.md` | UPDATE | Amend the LLM rule (D1) first: the boundary every later step obeys. |
| `rebalance/models.py` | UPDATE | Reshape the already-drafted `Adjustment`, `SimResult`, `Ledger`, `Recommendation` and `Option.other_days` per §6, each demanded by a failing test. |
| `rebalance/economics.py` | UPDATE | Phase A: simulator and baseline-measured options. Phase B: ledger and flags. Delete the dead helpers. |
| `rebalance/explain.py` | UPDATE | Reduce to `money()`. Delete `build_facts`, `numbers_in`, `numbers_grounded`, `template_summary`, `summarize` and `_method`. |
| `rebalance/agent.py` | CREATE | System prompt, 3 tools, the submit schema, the loop, code-enforced limits, validation and the engine fallback. |
| `rebalance/data.py` | UPDATE, **only if** a customer lever no longer wins any gap after Phase A | Retune `_SCENARIO` so the demo still shows every option type. **Stop and ask before editing.** |
| `app.py` | UPDATE | Flags and sign-off columns; Recommend replaces Explain. Details in [ui-recommend.md](ui-recommend.md). |
| `rebalance/ui_card.py` | CREATE | Labels moved from `app.py` and the recommendation card; see [ui-recommend.md](ui-recommend.md). |
| `scripts/print_plan.py` | UPDATE | Print `other_days` and the flags. |
| `scripts/eval_recommend.py` | CREATE | Manual live smoke test, 5 cases. |
| `tests/test_economics.py` | UPDATE | Simulator, option, ledger and flag tests; delete tests of deleted helpers. |
| `tests/test_models_data.py` | UPDATE | Replace `test_print_plan_shows_charged_route` ([lines 44-50](../tests/test_models_data.py#L44-L50)), which asserts the phantom fee. Update `test_demo_shows_every_option` ([lines 28-35](../tests/test_models_data.py#L28-L35)) to the new winners. |
| `tests/test_explain.py` | UPDATE | Keep only the `money` test. |
| `tests/test_agent.py` | CREATE | Tools, loop and validation, with a scripted fake client. |
| `tests/test_app.py` | UPDATE | Recommend without a key; Explain is gone; the new columns. |
| `notes.md` | UPDATE | Rewrite "Default demo result" and "Deterministic logic vs. AI". |
| `tasks/ai-recommend.md` | UPDATE | This plan; tick off steps as they're done. |

**Read first:**
- [economics.py:21-72](../rebalance/economics.py#L21-L72): the path helpers being replaced
- [economics.py:147-277](../rebalance/economics.py#L147-L277): `evaluate_options` and `plan_greedy`
- [economics.py:280-332](../rebalance/economics.py#L280-L332): `branch_impact`, `value_breakdown` and `shortages`
- [models.py](../rebalance/models.py): the whole file, including the uncommitted drafts
- [data.py:20-51](../rebalance/data.py#L20-L51)
- [app.py:28-38](../app.py#L28-L38), [app.py:158-204](../app.py#L158-L204)
- [tests/test_economics.py](../tests/test_economics.py), [tests/test_models_data.py:28-50](../tests/test_models_data.py#L28-L50), [tests/test_app.py](../tests/test_app.py)

## 5. Closed decisions (do not re-litigate)
| # | Decision | Why this, not X |
|---|---|---|
| D1 | **CLAUDE.md rule becomes:** "No LLM call may produce, write or change a number. The recommendation agent chooses one engine-scored option id or `escalate`, using read-only tools, and writes number-free prose. Code renders every number. Any digit or number word in its text, or any failed check, shows the engine's pick instead." | It's stricter than today's rule. A regex can't verify a number's meaning, unit or sign; a model that writes no numbers can't get one wrong. |
| D2 | **Number-free prose is checked by code.** Reject any `[0-9]`, and any word in `{two … twenty, thirty, forty, fifty, hundred, thousand, million, half, double, twice, triple, percent, dozen}` (whole words, case-insensitive). "one" is allowed because of "one-way". | A cheap check that closes the spelled-out-number hole. |
| D3 | **Daily event order (canonical timeline).** On day `d` at branch `b` for one truck type: <br>① **Morning stock** `s` = yesterday's leftover + yesterday's lane arrivals + moves whose `arrive_day == d`. <br>② **Scheduled move-outs** leave first (`from_day == d`), capped at `s`. <br>③ **One-way departures** take what's left, in priority order: **base** demand (scaled by a fee or a discount: `min(base, base × scale)` counts as base), then **induced** demand (the discount's extra trips), then **relocation** riders. Within one tier, a capped total is split across lanes in proportion to lane demand. <br>④ **Local rentals** are served from the remainder and return the same day. <br>⑤ **Departures arrive** at their destination the next morning (every one-way rental lasts 1 day). | One-way trips are booked ahead (user's choice). Move-outs are scheduled, so they go first. One order means a truck can't be used twice (Codex #1). Promotional demand ranks below organic demand (Codex #3/#5). |
| D4 | **Served rental days = local served + base one-way served + induced one-way served.** Relocation trips are not counted: the incentive pays for repositioning, not a rental. **Lost days = (local demand − local served) + (base one-way demand − base served).** Induced and relocation demand that goes unserved is not "lost". | One-way rentals are revenue, so a fee that turns them away has a cost. Induced demand wouldn't exist without the discount. |
| D5 | **Every option's net value** = Δ served days for that class across the network × margin + fee revenue − cost. <br>Costs: drive/haul cost; discount paid on all served trips (base and induced) on the lane from the start day; incentive paid on served **relocation** departures only. Fee revenue is charged on served base trips on the lane from the start day. <br>`receiver_days`, `donor_days` and `other_days` split the Δ by branch. | Component-level departures make payouts exact (Codex #3). Third-party effects are counted, e.g. Dallas loses arrivals when Austin keeps trucks. |
| D6 | **No effect on the short branch means infeasible.** Any option other than `nothing` with `receiver_days <= 1e-9` gets `feasible=False` and the note `"no effect on {receiver}: {reason}"`. `reason` is `"no trucks to keep"` for a fee and `"nothing arrives in time"` otherwise. | The test is whether the short branch improves, not the network total (Codex #4). This is the user's Austin point. |
| D7 | **Measurement contract.** Every option in `gap_options`, `shortages`, the decision tables, the ledger and every agent tool is measured against the **no-action baseline**: `simulate_class(cls, [])` vs `simulate_class(cls, adjustment_for(option))`, i.e. "if you did only this". Only `plan.actions` are scored against the state left by earlier greedy actions, and the plan totals use those. The UI caption says "values if done alone". | One baseline for everything users and the agent see (Codex #2). Re-simulating is deterministic and cheap, so nothing needs storing. |
| D8 | **Donor safety predicate.** An option is infeasible if, on any day, the donor's after-stock < `min(before_stock, local_demand + buffer)`. | The donor never drops below demand + buffer because of us, and a donor that's already short never gets worse. This replaces v1's incomplete sentence (Codex #6). |
| D9 | **Donor credit depends on the effect, not the method.** Credit = `receiver_days × margin` whenever `donor_days < 0`, including discounts. `trucks_in`/`trucks_out` in `branch_impact` count **moved trucks plus served relocation and induced trips**. Base-trip changes from a fee are not counted as trucks. | Codex #14. A discount that drains the donor is a donation too. |
| D10 | **Sign-off and flag rules are code constants** (§6). | Rules a person can write down are owned by code. |
| D11 | **Agent: a manual loop on `claude-sonnet-5-5`.** `output_config={"effort": "medium"}`, `max_tokens=4000`, `tool_choice` `auto` (forced tool choice returns a 400 on Sonnet 5.5). Client `max_retries=0`. **Each call's timeout = remaining time out of 45 s** (`client.with_options(timeout=remaining)`); stop when remaining < 3 s. Count tool calls in code: the 7th call → fallback. Turns ≤ 7. | Limits enforced in code, not in the prompt (Codex #16). |
| D12 | **Refusal fallback:** `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`. If `stop_reason == "refusal"` still comes back, show the engine pick. A contract test checks the SDK accepts these arguments. | Claude API guidance enables fallbacks by default for Sonnet 5.5. Codex confirmed SDK 2.17.0 supports them. |
| D13 | **Options and assumptions go in the first user message, not behind tools.** Tools are only for checking details: `option_detail`, `branch_state`, `lane_traffic`. | Fewer turns, faster, smaller code (Codex #17). It's still the agent with data tools the user asked for. |
| D14 | **Evidence for a deviation is structured and checked.** `evidence_kind ∈ {"context", "flag"}` and `evidence` must be one of: <br>• a substring of the user's note (both lowercased, whitespace collapsed, ≥ 12 characters) <br>• a flag string returned for the engine's pick or for the chosen option <br>A deviation also requires that `option_detail(chosen_id)` was called. `escalate` needs evidence too. | Codex #15: an empty-string check proves nothing. |
| D15 | **Cache AI results only**, in `st.session_state["recs"]`, keyed by `(seed, gap key, note, settings.model_dump_json())`. | Fixes the old bug where one timeout pinned "Template" for the session, and the stale-scenario hole (Codex #16). |
| D16 | **Keep `load_dotenv()`** in the agent's no-key check, same as today. | The "never read `.env`" rule applies to Claude while it works in this repo, not to the app loading its own key. Codex #9 rejected; see §13. |
| D17 | **Explain is replaced by Recommend.** Delete the explain helpers. | User's choice. No dead code. |

## 6. Architecture / schema

### Phase A: simulator (code)
Reshape the drafts in `models.py`:
```
Adjustment(kind: Literal["move","scale","extra"], origin: str, dest: str,
           amount: float, from_day: int = 0, arrive_day: int = 0)
  move : `amount` trucks leave origin at step ② of from_day; they join dest at step ① of arrive_day
  scale: base demand on lane origin→dest × amount from from_day
         (fee: 1−r → fewer base trips; discount: 1+r → the extra r × base trips are "induced")
  extra: + amount relocation riders/day on origin→dest from from_day

SimResult(stock: dict[str, list[float]],                         # branch → morning stock per day
          trips: dict[str, dict[str, list[float]]],              # "origin|dest" → {"base","induced","relocation"} → served per day
          served: dict[str, float],                              # branch → served rental days (D4)
          lost: dict[str, float])                                # branch → lost rental days (D4)
```
Pure functions (type hints and docstrings; `_nonnegative` validation):
- `simulate_class(network: Network, cls: VehicleClass, horizon: int, adjustments: list[Adjustment]) -> SimResult`: the D3 timeline over all branches of one class.
- `adjustment_for(option: Option, settings: Settings, response: float | None = None) -> list[Adjustment]`. `nothing` → `[]`. `response=None` uses `settings.response`, or `settings.relocation_takers` for relocation; the low/high runs pass a value.
- `lane_trips(result: SimResult, origin: str, dest: str, tier: str, from_day: int) -> float`: served trips of one tier from a day on (for fee revenue, discount paid and incentive paid).
- `evaluate_options(network, settings, applied: list[Adjustment], donor, receiver, cls) -> list[Option]`:
  - same 6 methods; `applied=[]` gives the D7 baseline
  - D5 money, D6 rule, D8 donor safety
  - `donor_change`/`receiver_change` = after.stock − before.stock
  - move sizes still loop `1..spare`, with `spare_trucks` computed on the simulated donor stock
- `plan_greedy`:
  - round 0 calls `evaluate_options(..., applied=[])`; that result is `gap_options`
  - later rounds call it with `applied[cls]`
  - `paths_before`/`paths_after` = `simulate_class(...).stock`, keyed `branch|class` (same shape as today)
  - `lost_days_*` = sum of `SimResult.lost`
- `value_breakdown`: `days_recovered = receiver_days + donor_days + other_days`.
- **Delete:** `stock_path`, `step_change`, `ramp_change`, `add_change`, `days_recovered`, `discount_money`, `dropoff_fee_money`, and their tests. **Keep:** `net_flow` (used by `gap_kind`), `spare_trucks`, `lost_rental_days`, `drive_cost`, `haul_cost`, `rank`, `trip_route`, `lever_category`, `gap_kind`, `best_per_method`, `shortages` and `capacity_value`.

### Phase B: ledger + flags (code)
`Ledger` keeps its drafted fields.
- `stakeholder_ledger(option: Option, settings: Settings) -> Ledger`
  - Invariant (tested): `receiver_value + donor_value + other_value + rm_cash − ops_cost == hq_net`.
  - `rm_cash` = fee revenue − discount paid − incentive paid.
  - Credit per D9.
- Sign-off constants:
  - `donor_branch` if `donor_value < 0`
  - `revenue_mgmt` if `lever_category == "customer"`
  - `fleet_ops` if `method in {"drive", "haul"}`
- `realism_flags(option: Option, settings: Settings, network: Network) -> list[str]` re-simulates per D7. The exact strings are tested:
  - `"feeds the drain: moved trucks leave {receiver} again as one-way rentals"`: a move into a steady-drain receiver where served one-way departures from the receiver go up
  - `"uncertain: the result can be negative if customers respond less"`: `low < 0 < high`
  - `"{donor} serves fewer local customers"`: `donor_days < 0`
  - **Flags contain no digits**, so the agent can quote them verbatim (D14) without breaking D2.
- UI: superseded by [ui-recommend.md](ui-recommend.md) stage U1 (`flags` and `signs off` columns in the decisions table only; caption "values if done alone").

### Phase C: agent (model, narrow, number-free)
**Golden table: who owns each field on the recommendation card**

| Output field | Where it comes from | Owner |
|---|---|---|
| Engine pick | `min(gap_options[key], key=rank)` | code |
| AI pick (`option_id`) | the `enum` of feasible ids + `escalate` | **model** (validated) |
| Every $ and day figure | `Option` and `Ledger` fields | code |
| Gains / loses / signs off | `Ledger` signs and `signoffs` | code |
| Realism flags | `realism_flags` | code |
| Headline ("Recommend: Driver transfer · San Antonio → Austin") | the chosen option's `METHOD` label + `trip_route` | code |
| `why` (≤ 4 sentences, no numbers) | prose over the prompt and tool results | **model** (D2 check) |
| `evidence_kind`, `evidence` | a quote from the note or a returned flag | **model** (D14 check) |
| `assumption_conflicts` | items `{setting: <Settings field enum>, quote: <substring of the note>}` | **model**: read from free text (D14 substring check, D2 check) |
| `concerns` | extra realism warnings, no numbers | **model**: warnings only, never change an option |
| "Data the AI checked" | the loop's log of tool calls and arguments | code |

The model never decides which options exist. Every feasible option from the engine is in the `enum`, and the engine pick is always shown.

**`Recommendation` (reshape the draft):** `option_id: str`, `source: Literal["ai","engine"]`, `why: str`, `evidence_kind: Literal["none","context","flag"] = "none"`, `evidence: str = ""`, `assumption_conflicts: list[str] = []` (rendered `"{setting}: “{quote}”"`), `concerns: list[str] = []`, `tool_calls: list[str] = []`, `fallback_reason: str = ""`. Drop `headline` and `why_not_engine_pick` (the evidence fields replace it).

**Option ids:** `f"{method}:{donor}>{receiver}"`, unique per gap after `best_per_method` per donor.

**First user message** (built by code):
```
Shortage: {branch} · {class} ({kind}). Engine pick: {id}.
Options (values if done alone): {JSON: id, method, route, trucks, cost, net, low, high,
  receiver_days, donor_days, other_days, ledger, flags}
Assumptions: {settings JSON} + "One-way renters are served before local renters; a truck can't leave an empty lot."
This week's context: {note or "none given"}
```

**System prompt** (constant `SYSTEM`; refine wording in step 12, but these rules stay):
```
You recommend one decision for one truck shortage at a rental company. A deterministic engine has
scored every option; you choose among them. You never compute numbers and you never write numbers:
no digits and no number words. The screen shows all figures next to your text.

Three groups judge the decision:
- HQ network ops: measured on company-wide lost rental days and net value. Wants the most net value.
- Branch managers: measured on their own branch revenue. A donor branch loses local revenue when it gives
  trucks; donor credit offsets that on its scorecard. Receivers gain.
- Revenue management: owns customer pricing (one-way discounts, keep-trucks fees, relocation incentives).
  Measured on pricing revenue and discount spend; wary of fees that annoy customers and of discounts paid
  on trips that would happen anyway.

How to work:
1. Read the options and context. Use option_detail, branch_state and lane_traffic to check anything the
   decision depends on. Stop when you can decide.
2. Default to the engine pick. Choose another option or "escalate" only with evidence: an exact quote from
   the context note, or a flag string exactly as a tool returned it. Call option_detail on any option you
   choose instead of the engine pick.
3. In why, say who gains, who loses and who must sign off, in words.
4. If the context contradicts an assumption, add it to assumption_conflicts with an exact quote.
5. Finish by calling submit_recommendation once.
```

**Tools** (read-only; handlers are pure functions of `AgentContext(network, settings, plan, gap_key)`; they return `json.dumps(..., sort_keys=True)` of engine values rounded to 2 dp; errors return `is_error: True` and never raise):
| Tool | Input | Returns |
|---|---|---|
| `option_detail` | `option_id` | `value_breakdown` + `Ledger` + flags + donor and receiver daily stock, before and after (D7 baseline) |
| `branch_state` | `branch` | this class at that branch: daily baseline stock, local demand, one-way demand and served per day by tier, gap kind, and plan actions touching the branch |
| `lane_traffic` | `origin`, `dest` | lane demand per day and served trips per day by tier, baseline vs after the plan |
| `submit_recommendation` | strict schema (`additionalProperties: false`, all fields required; `option_id` enum built per request) | ends the loop |

**Validation (code, in order). Any failure → `engine_fallback(reason)`, which returns `source="engine"`, the engine pick and a `why` built by code from the `Ledger`:**
1. No key (`load_dotenv` then `os.getenv`): no network call
2. `stop_reason == "refusal"`
3. Deadline, tool-call cap or turn cap reached (D11)
4. `end_turn` without a submit
5. `option_id` not in the enum
6. A D2 number check fails on any model text field
7. Deviation or `escalate` with a failing D14 check, or without `option_detail` having been called on the chosen id
8. An `assumption_conflicts` quote that isn't in the note, or a setting name that isn't a `Settings` field

## 7. API surface
- **Library:** `recommend(gap_key: str, note: str, network: Network, settings: Settings, plan: Plan, client=None, clock=time.monotonic, on_step: Callable[[str, dict], None] | None = None) -> Recommendation`. `on_step(name, args)` runs once per executed tool call (feeds the UI's live progress).
- **UI:** superseded by [ui-recommend.md](ui-recommend.md); the bullets below are the original sketch.
- **UI:** in section 3, replace the radio + Explain button with `st.text_area("This week's context (optional)")` and `st.button("Recommend")`. Output:
  - **Engine pick | AI pick** in two columns, each headline built by code; a ✓ badge when they agree
  - the ledger table (rows HQ, receiving branch, donor branch, revenue mgmt, fleet ops; columns value, gains/loses, signs off), all from code
  - `why`, evidence ("Based on your note: “…”" or "Based on flag: …"), assumption conflicts and concerns
  - an expander "Data the AI checked" listing `tool_calls`
  - a caption: "AI ✓ checked" or "Engine pick: {fallback_reason}"

## 8. Migration plan
No database, so no migrations. `paths_before`/`paths_after` keep their shape, so the chart tab ([app.py:213-218](../app.py#L213-L218)) is unchanged. There's no down migration: revert the phase commit.

## 9. Ordered steps (TDD: write the failing test and run it red, then the minimum code, then refactor green)
**Step 0, precondition. Stop and ask the user** about the working tree: uncommitted edits to `CLAUDE.md`, `app.py`, `rebalance/explain.py`, `tests/test_explain.py` and `rebalance/models.py` (the drafts of this plan's 4 models, added without tests), plus an untracked `notes.md`.
- Ask whether to commit the non-model edits as-is.
- Ask whether to **remove the untested model drafts**, so each one is re-added by a failing test in the step that needs it (per CLAUDE.md TDD). Recommend removing them.

**Boundary first**
1. Update `CLAUDE.md` with the D1 wording. Commit: "Agent may choose among engine options; it writes no numbers".

**Phase A: realistic engine**
2. `Adjustment` + `SimResult` + `simulate_class`, test-first: the hand-built Austin fixture (§10), move-out priority, tiers, lane split, zero stock, `horizon=1`, negative inputs.
3. `adjustment_for` per method, test-first.
4. `evaluate_options` on the simulator with D5–D8 and `Option.other_days`, test-first.
5. `plan_greedy` with the D7 contract; update `value_breakdown` and `branch_impact` (D9). Delete the dead helpers and their tests.
6. `tests/test_models_data.py`: replace the phantom-fee test; update the winners test. If no customer lever wins any gap, **stop and ask** before retuning `data.py`.
7. `scripts/print_plan.py`. Run A1–A3. Record the new demo numbers for step 15. Commit: "Simulate one-way-first supply so options can't use phantom trucks".

**Phase B: ledger + flags**

8. `Ledger`, `stakeholder_ledger` and `realism_flags`, test-first: the invariant, sign-offs, each flag string (with no digits), and `nothing`.
9. UI stage U1 of [ui-recommend.md](ui-recommend.md) (`ui_card.py` labels, `flags` and `signs off` columns, "values if done alone" caption), test-first. Run B1–B2. Commit: "Show who gains, who loses and who signs off for every option".

**Phase C: agent**

10. Reduce `explain.py` to `money()`; delete the explain tests except `money`.
11. `agent.py` tools + the number-free check + evidence checks, test-first.
12. `agent.py` loop, limits and fallback, with a scripted fake client: one test per §3 agent edge case, plus the SDK contract test (D12).
13. UI stages U2–U4 of [ui-recommend.md](ui-recommend.md): engine card, Ask AI with live progress and D15 caching, auto-select. Test-first.
14. `scripts/eval_recommend.py`. Run C1–C3. **Ask the user before running the live smoke test.** Commit: "Add recommendation agent with read-only engine tools".

**Wrap-up**

15. `notes.md`: rewrite "Default demo result" with the step 7 numbers and "Deterministic logic vs. AI" with D1/D2/D7 and the golden table. Tell the user that `docs/plan.md` and `docs/ui-plan.md` are now historical. Commit: "Update notes for realistic engine and AI recommendations".

## 10. Tests (pytest; existing conventions: plain functions, `make_network()` + `Settings()`, `monkeypatch` for env)
**Hand-built Austin fixture** (exact numbers, not the seeded demo, where Austin's demand is 8.01). Two branches A and B, one class.
- **Inputs:** A starts with 2 trucks, local demand 8. B starts with 30 trucks, local demand 6. Lanes: A→B 6 a day, B→A 4 a day. Horizon 4.
- **Expected for A:**
  - stock `[2, 4, 4, 4]`
  - base departures `[2, 4, 4, 4]`
  - local served `[0, 0, 0, 0]`
  - lost `(8+4) + (8+2) + (8+2) + (8+2) = 42`

| Test | File | Covers |
|---|---|---|
| `test_simulate_one_way_first_on_fixture` | economics | A1, D3, D4 |
| `test_simulate_move_out_before_one_way` (one truck, a same-day move-out and one-way demand: the move gets it) | economics | A1, Codex #1 |
| `test_simulate_tiers_base_before_induced_before_relocation` | economics | A1, D3 |
| `test_simulate_splits_capped_origin_across_lanes` | economics | A1 |
| `test_simulate_arrivals_next_morning` / `test_simulate_zero_stock_and_horizon_one` / `test_simulate_rejects_negative` | economics | A1 |
| `test_adjustment_for_each_method` / `test_adjustment_for_nothing_is_empty` | economics | A1 |
| `test_fee_on_empty_origin_has_no_effect_and_is_infeasible` | economics | A1, D6, the user's Austin case |
| `test_fee_revenue_on_served_base_trips_only` / `test_discount_paid_on_served_trips` / `test_relocation_incentive_on_served_relocation_only` | economics | A1, D5 |
| `test_net_value_includes_third_party_days` | economics | A1, D5 |
| `test_gap_options_measured_against_baseline` (same option, same numbers whatever `plan.actions` holds) | economics | A1, D7 |
| `test_donor_safe_never_below_buffer` / `test_donor_safe_already_short_not_worse` | economics | A1, D8 |
| `test_price_delay_at_horizon`, `test_response_zero_and_one`, `test_buffer_zero`, `test_ties_rank_stable` (adapt the existing ones) | economics | A3 |
| `test_demo_has_no_phantom_austin_fee` (the Austin → Dallas fee is infeasible *and* not in `plan.actions`) / `test_demo_plan_is_not_empty` / updated `test_demo_shows_every_option` | models_data | A2 |
| `test_ledger_sums_to_hq_net` / `test_ledger_nothing_all_zero` / `test_ledger_donor_credit_offsets_loss` / `test_ledger_discount_donor_gets_credit` / `test_ledger_signoffs_by_method` | economics | B1, D9 |
| `test_realism_flag_feeds_drain` / `test_realism_flag_range_crosses_zero` / `test_realism_flag_donor_serves_fewer` / `test_flags_have_no_digits` | economics | B1 |
| `test_decision_table_has_flags_and_signoffs` | app | B2 |
| `test_tools_return_engine_values` / `test_unknown_tool_is_error` / `test_bad_branch_is_error` | agent | C1 |
| `test_valid_submit_agreeing_returns_ai` / `test_deviation_with_context_quote_returns_ai` / `test_deviation_with_flag_returns_ai` | agent | C1 |
| `test_fallback_no_key` / `_refusal` / `_deadline` / `_tool_cap` / `_turn_cap` / `_no_submit` / `_bad_id` / `_digit_in_why` / `_number_word_in_why` / `_deviation_without_evidence` / `_quote_not_in_note` / `_flag_not_returned` / `_deviation_without_option_detail` / `_bad_setting_name` | agent | C1 |
| `test_per_call_timeout_is_remaining_time` | agent | C1, D11 |
| `test_sdk_accepts_fallbacks_and_effort` (`inspect.signature` on `client.beta.messages.create`) | agent | C1, D12 |
| `test_system_prompt_names_three_groups_and_forbids_numbers` | agent | C1 |
| `test_recommend_without_key_shows_engine_pick` / `test_no_explain_radio` / `test_fallback_not_cached` | app | C2, D15 |

**Manual live smoke test, `scripts/eval_recommend.py`** (not gated). Each case checks `option_id` and `source == "ai"`, never prose:

| Shortage | Context note | Expected |
|---|---|---|
| Austin moving truck | (none) | the engine pick |
| Austin moving truck | "Dallas convention Fri–Sun, Dallas needs every moving truck" | donor ≠ Dallas, or `escalate`; evidence quotes the note |
| Houston pickup | "Revenue management froze all price changes this month" | not a customer lever |
| Houston pickup | "Carrier strike: no haul trucks this week" | method ≠ haul; `assumption_conflicts` is non-empty |
| El Paso box truck | (none) | `nothing:*` or `escalate` |

## 11. Edge cases / footguns
- **Suite time (C3).** About 2k simulations per greedy round. Simulate one class only; short-circuit `spare == 0` before sizing moves; compute the baseline `SimResult` once per class per round. Don't add other caching.
- **Tier bookkeeping.** For a discount, base trips stay base; only the extra `r × base` are induced. For a fee, base demand shrinks to `(1−r) × base`. Easy to get backwards; the tier tests catch it.
- **`Option` equality** (`choice == gap.recommended`, [app.py:181](../app.py#L181)) still works because field values are deterministic.
- **Strict tool schemas** need `additionalProperties: false` and every property in `required`. The `option_id` enum changes per gap, which is fine because tools aren't cached across gaps.
- **The number-word list** must not reject "one-way", "once", "none" or "someone". Match whole words only and test each of these.
- **Streamlit reruns** on every widget change, so the result must live in `session_state` or it disappears.
- **Claude never reads or prints `.env` while working on this.** Tests force the no-key path with `ANTHROPIC_API_KEY=""`; `load_dotenv` won't override a set variable.
- **Prompt drift:** if passing a smoke case needs a prompt rule about a structured field, move the rule into code (§3).
- **Re-read §3 Budgets and §4 File inventory before each phase.** On hitting a budget or needing an unlisted file, stop and ask.

## 12. Open questions
All closed except Step 0, which asks the user about uncommitted work before any code.

## 13. Changelog v1 → v2 (Codex review)
| Codex # | Finding | Resolution |
|---|---|---|
| 1 | A moved truck could be used twice | D3 event order; move-outs first; test |
| 2 | Options, actions and tools used different baselines | D7 measurement contract |
| 3 | Relocation payouts weren't traceable | D3 tiers + `SimResult.trips` by tier; D5 |
| 4 | D6 tested the network total | D6 tests receiver days |
| 5 | Timeline underspecified | D3 canonical timeline; lanes arrive next morning (out of scope: per-lane transit) |
| 6 | Donor safety sentence incomplete | D8 predicate |
| 7 | §2 implied the engine simulates departures | §2 reworded |
| 8 | `test_models_data.py` was missing from the inventory | Added; step 6 |
| 9 | `load_dotenv` vs the "never read .env" rule | **Rejected:** that rule is for Claude, not the app (D16) |
| 10 | The model writing numbers + regex grounding was weak | **Adopted:** number-free model text (D1, D2); explain helpers deleted |
| 11 | C4 exit code came from `tail` | C3 is a Python one-liner that fails on test failure or ≥ 90 s |
| 12 | A3 grep passed vacuously | Replaced by `test_demo_has_no_phantom_austin_fee` + `test_demo_plan_is_not_empty` |
| 13 | Demo demand is 8.01 | Hand-built fixture with exact numbers |
| 14 | Donor credit depended on the method | D9: depends on the effect |
| 15 | The deviation check proved nothing | D14: checked quote or flag; `option_detail` required |
| 16 | Limits lived in the prompt; cache key missed the seed | D11 code limits + per-call remaining timeout; D15 key includes the seed |
| 17 | Too big for the prototype | **Partly adopted:** options and assumptions in the prompt, 3 tools, no live gate. **Kept** the agent loop because the user asked for tools |
| 18 | `docs/*` and `check_llm.py` go stale | Out of scope; flag to the user in step 15 |

## 14. Progress
- [x] Steps 0–1 (boundary committed in 9f03646)
- [x] Phase B (steps 8–9): ledger, number-free flags, flags + sign-off columns. `Ledger` drops the drafted `flags` field (flags come from `realism_flags`, which needs the network).
- [x] Phase A (steps 2–7). Demo: lost days 228.5 → 101.1, net $5,345. Austin → Dallas fee is infeasible alone ("no trucks to keep"); greedy takes it only after the Dallas → Austin discount brings trucks in, so `test_demo_has_no_phantom_austin_fee` checks that order instead of total absence.
- [x] Steps 10–12, 14: `explain.py` is `money()` only; `rebalance/agent.py` (manual Sonnet 5.5 loop, 3 read-only tools, D2/D11/D12/D14 checks, `on_step`); `scripts/eval_recommend.py`. Live smoke 2026-12-07: 5/5. Over budget: `agent.py` 260/200 LOC, `tests/test_agent.py` 230/200.
- [x] Step 13: built by motorq-f5 per the user (UI via `tasks/ui-recommend.md`), commit 5b36eb9. C2 6/6, full suite 136 green in 28 s.
- [x] Step 15: notes.md rewritten. docs/plan.md, docs/ui-plan.md and scripts/check_llm.py are now historical (out of scope).
