# Truck rebalancing decision tool

## Problem
One-way rentals keep draining trucks from some branches and piling them up at others. HQ network ops, branch managers and revenue management each measure success differently, so the same shortage gets three different answers.

This tool scores every option on one shared measure:

> **net value = rental days recovered × profit per day − cost of the action**

For each shortage it recommends the option with the highest net value. It also shows who gains, who loses and who has to sign off.

## Run it

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # optional: add ANTHROPIC_API_KEY to turn on "Ask AI"
streamlit run app.py          # opens http://localhost:8501
```

- **Without an API key** everything works except the AI pick. "Ask AI" shows the engine's pick and the reason ("no API key").
- **Tests:** `pytest`
- **Plan in the terminal:** `python scripts/print_plan.py` prints the day's recommended actions and the headline totals.
- **AI smoke test:** `python scripts/eval_recommend.py` runs 5 live cases against the agent. It calls the real API and costs money.
- **API key check:** `python scripts/check_llm.py` confirms the key in `.env` works.

## The data
The data is synthetic but seeded ([rebalance/data.py](rebalance/data.py)), so every run gives the same result. You can change the seed in the sidebar.

- **7 Texas branches:** Dallas, Fort Worth, Austin, San Antonio, Houston, Waco and El Paso, with real road miles between them.
- **3 truck types:** pickup, moving truck and box truck. Each branch has trucks on hand and a forecast of local demand per day for each type. Only demand varies with the seed (±10%).
- **One-way routes:** a fixed number of one-way trips per day, for example Austin → Dallas, 6 moving trucks a day. These are what keep draining Austin, Fort Worth and Houston.
- **Shortages built in on purpose,** so that each kind of option wins somewhere:

| Shortage | Why it's there | What wins |
|---|---|---|
| Fort Worth · moving truck | 35 miles from overstocked Dallas | Driver transfer |
| Austin · moving truck | Busy Austin ⇄ Dallas route | Pricing, plus a carrier transfer |
| Houston · pickup | San Antonio has 35 pickups | Carrier transfer, plus a keep-trucks fee |
| El Paso · box truck | 550+ miles from every other branch | No action |

## How it decides
The engine is plain, tested Python in [rebalance/economics.py](rebalance/economics.py).

1. **Simulate 7 days for each truck type.** Each day runs in a fixed order: scheduled truck moves leave first, then one-way renters (they book ahead), then local renters take whatever is left. A truck can't leave an empty lot. One-way rentals arrive the next morning. A missed rental is lost.
2. **Find the shortages.** Each one is tagged as a *steady drain* (one-way traffic keeps pulling trucks out) or a *one-off*.
3. **Score six options for each shortage, each as if done alone, against doing nothing:**
   - *Vehicle moves:* driver transfer and carrier transfer.
   - *Customer pricing:* one-way rental discount, keep-trucks fee, and customer relocation incentive.
   - *No action.*
4. **Apply the rules it never breaks.**
   - A donor branch never drops below its own demand plus a one-truck buffer because of a move.
   - A donor that is already short never gets worse.
   - A truck earns only for the days left after it arrives.
   - A load never exceeds the carrier's capacity.
   - An option that doesn't help the short branch is ruled out.
5. **Build the plan.** A deterministic greedy loop takes the action with the highest positive net value, re-simulates, and repeats. It stops when no remaining action is worth taking.

**Worked example (default data):** lost rental days fall from **228.5 to 101.1**, for **$5,345** in net value over 7 days.

| Action | Route | Truck type | Net value |
|---|---|---|---|
| Driver transfer | Dallas → Fort Worth | moving truck | $2,409 |
| Carrier transfer | San Antonio → Houston | pickup | $570 |
| Keep-trucks fee | Houston → San Antonio | pickup | $266 |
| One-way rental discount | Dallas → Austin | moving truck | $160 (range −$170 to $476) |
| Keep-trucks fee | Austin → Dallas | moving truck | $1,490 |
| Carrier transfer | San Antonio → Austin | moving truck | $450 |

The discount brings trucks into Austin first, and the fee then keeps them there. The engine rules out a fee on its own, because Austin has no trucks to keep. For El Paso box trucks, no action wins.

## Assumptions

| Input | Default | Why | Where to change it |
|---|---|---|---|
| Planning window | 7 days | One weekly planning cycle | Sidebar · Planning |
| Donor buffer | 1 truck | Protects the donor branch | Sidebar · Planning |
| Profit per rental day | pickup $45, moving truck $75, box truck $95 | Larger trucks earn more | Sidebar · Profit per day |
| Driver transfer | $1.80/mile, arrives the next day | One driver, one truck | Sidebar · Moving |
| Carrier transfer | $3.00/mile per load (4 pickups or 2 large trucks), arrives in 2 days | Cheaper per truck over long routes | Sidebar · Moving |
| One-way rental discount | $25, 30% of customers respond, starts after 2 days, shown as ±50% | Brings trucks toward a short branch | Sidebar · Pricing |
| Keep-trucks fee | $50, same response and delay | Slows trips that drain a short branch | Sidebar · Pricing |
| Relocation incentive | $40, 1 taker a day, routes up to 300 miles | Incentives only work locally | Sidebar · Relocation deals |

Every setting is checked with Pydantic ([rebalance/models.py](rebalance/models.py)). A bad value shows a friendly error, not a stack trace.

## What the UI shows
[app.py](app.py) is a single Streamlit page.

- **Headline metrics:** net value against doing nothing, lost rental days (before → after), number of actions, and their total cost.
- **1 · Where are the shortages?** A table of shortages with lost days, value at stake and the recommended option. Next to it is a map: red dots are short branches and arcs are planned actions. Hover over either to see the numbers.
- **2 · Decisions:** click a shortage to see the best option of each kind (★ = recommended). An expander lists every option the engine scored.
- **3 · The math:** click an option to see its arithmetic: days recovered × profit per day − cost = net value. Pricing options also show their uncertainty range.
- **4 · Recommendation:**
  - *Engine and AI picks:* the engine's pick sits next to the AI's, with a badge: *AI agrees*, *Differs from engine*, *Escalate* or *AI unavailable*.
  - *Stakeholder ledger:* shows the receiving branch, the donor branch (with donor credit: the value its trucks create at the receiver), other branches, revenue management and fleet ops. It adds up to net value.
  - *Your note:* type this week's context (for example "Dallas has a convention") and press **Ask AI**. Live progress lines show each data source the AI checks.
- **Tabs:**
  - *Full plan:* every planned action.
  - *Branch scorecard:* trucks in and out, value gained and donor credit for each branch.
  - *Truck counts:* daily truck counts for each branch, before and after the plan.
- **Sidebar:** every assumption above, plus the data seed.

## Architecture

```
app.py                     Streamlit page: layout and state only; no business math
rebalance/
  models.py                Pydantic models: Network, Settings, Option, Plan, Ledger, Recommendation…
  data.py                  Seeded synthetic Texas network
  economics.py             All business math (pure functions): simulation, option scoring,
                           greedy plan, branch impact, stakeholder ledger, realism flags
  agent.py                 AI recommender: read-only tools, tool loop, validation, engine fallback
  ui_card.py               Recommendation card, ledger rows, badges, progress labels
  explain.py               Money formatting shared by the UI
scripts/                   print_plan.py, eval_recommend.py, check_llm.py
tests/                     pytest: one file per module, plus an app smoke test (Streamlit AppTest)
```

**Data flow:** `make_network()` and `Settings` go into `plan_greedy()`, which produces a `Plan` (actions plus every scored option for each shortage). From the plan come `shortages()`, `branch_impact()` and `stakeholder_ledger()`, which the UI draws. When the user presses **Ask AI**, `agent.recommend()` reads the same plan and returns one option id.

**Why this stack:** Python and Streamlit give one language, one process, and a working UI in hours. There is no database, login or frontend build, because none of them change the decision being tested.

## What the AI does, and with what
The AI ([rebalance/agent.py](rebalance/agent.py), Claude Sonnet 5.5) **only chooses among options the engine has already scored.** It never creates, edits or re-scores an option, and it writes no numbers.

**What it receives**
- The shortage, its kind and the engine's pick.
- Every feasible option, with its values if done alone, net value range, stakeholder ledger and realism flags.
- All current settings, and the simulation order.
- The user's note about this week's context.

**Read-only tools (each one reruns the engine; none of them change anything)**

| Tool | Returns |
|---|---|
| `option_detail(option_id)` | Value breakdown, ledger, flags, and donor and receiver truck counts before and after |
| `branch_state(branch)` | Gap kind, local demand, daily truck count, lost days, one-way trips out (requested vs served), plan actions touching the branch |
| `lane_traffic(origin, dest)` | One-way demand and daily trips served, before and after the plan |

It finishes by submitting one option id or `escalate`, together with number-free text: why, evidence, concerns and any conflicts with the assumptions.

**Code checks every answer.** If any check fails, the screen shows the engine's pick and the reason.
- **Valid choice:** the id must be a feasible engine-scored option, or `escalate`.
- **No numbers in text:** no digits or number words. Every figure on screen comes from code.
- **Evidence for departures:** to differ from the engine, the AI must quote the user's note word for word (at least 12 characters) or name a flag exactly as a tool returned it. It must also have opened that option with `option_detail`.
- **Quoted conflicts:** an assumption conflict must name a real setting and quote the note.
- **Hard limits:** 6 tool calls, 7 model turns and 45 seconds, with no retries. A refusal, timeout, bad reply or missing key falls back to the engine.

**Why this split:** the numbers move trucks and money, so they must be reproducible and tested. What a language model adds is judgment about this week's context, as long as it can only choose among options the engine has already priced.

## Testing
Run `pytest`. The tests cover:
- **Economics:** the worked example, zero and negative inputs, infeasible moves, ties, the donor-safety rule, the simulation order (no trucks from an empty lot), load capacity and ledger totals.
- **Agent:** tool outputs, the no-numbers check, rejection of departures without evidence, all time and turn limits, and the fallback when there's no key. These use a fake client, so no API calls.
- **UI:** card labels, badges, ledger rows and progress lines, plus Streamlit `AppTest` runs of the full page.
- **Live smoke test** (`scripts/eval_recommend.py`, run 2026-12-07): 5 of 5 cases passed.
  - *No note:* the AI agreed with the engine.
  - *"Dallas needs every moving truck":* it escalated, quoting the note.
  - *Price freeze:* it avoided customer pricing.
  - *Carrier strike:* it avoided carrier transfer and flagged the assumption conflict.
  - *El Paso:* it chose no action.

## Limitations and next steps
- **Synthetic data.** Next step: plug in real Motorq telemetry for truck locations and a real demand forecast.
- **No price-response model.** Customer response is a setting, shown as a range, until there is data to fit it.
- **Greedy plan, not a global optimum.** It's easy for three teams to follow. Compare it with an LP or routing model later.
- **Driver availability isn't modelled.** A 12-truck driver transfer needs 12 drivers on one day; fleet ops must confirm they have them.
- **Missed rentals are lost.** Customers don't switch branches or truck types.
- **Not built:** login, saving results, monitoring, settings per customer, live data.
- **Donor credit is a proposal.** Changing how branches are scored is a decision for finance and HR.
