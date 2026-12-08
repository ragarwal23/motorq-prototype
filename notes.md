# Truck rebalancing: one-page note

**Code:** [github.com/ragarwal23/motorq-prototype](https://github.com/ragarwal23/motorq-prototype) (setup in [README.md](README.md))

## 1. The real problem, and my assumptions
One-way rentals drain trucks from some branches and pile them up at others. The visible question is "which trucks do we move?", but three things keep it unsolved:

1. **No shared measure.** HQ counts lost rental days, branches count their own revenue, revenue management counts discount spend, so one shortage gets three answers. I score every option on one company-wide measure: **net value = rental days recovered × profit per day − cost of the action.**
2. **Branches are penalized for helping.** Managers are judged on their own branch's revenue, so sending a truck away only ever shows up as a loss, even if that truck was sitting idle. I propose a <u>**donor credit**</u>: when a branch sends trucks to another branch, its scorecard is also credited with the profit those trucks earn there (rental days at the receiver × profit per day). In the default plan, Dallas earns $3,525 of credit for trucks sent to Fort Worth and Austin, and San Antonio earns $3,060 for trucks sent to Houston and Austin. It's a scorecard entry, not a cash transfer, so it costs the company nothing and removes the reason to hoard. Fees move no trucks, so they earn no credit.
3. **Moves treat the symptom; prices treat the cause.** A move fixes this week, then one-way traffic drains the branch again. Pricing slows the drain but is slower and uncertain. HQ is right about speed, revenue management about the cause, so the tool compares both on the same measure.

**Assumptions** (every number is a sidebar setting):
- **Data:** synthetic, seeded. 7 Texas branches with real road miles; 3 truck types (pickup, moving, box); daily local demand per branch; fixed daily one-way flows (e.g. Austin → Dallas, 6 moving trucks a day); a 7-day window. Shortages are planted so each kind of option wins somewhere.
- **Economics:** profit per rental day $45 / $75 / $95; an idle truck earns $0; a missed rental is lost (no switching branch or truck type).
- **Pricing response is a guess:** 30% of customers respond, starting after 2 days, shown as a ±50% range.
- **Branch managers are judged on revenue.**

## 2. What I built, and what I left out
A one-page Streamlit tool a planner opens each week. It finds where trucks will run short over the next 7 days and prices every fix on the same net-value measure. It recommends a plan and shows who gains and who loses. **Default result: lost rental days 228.5 → 101.1, worth $5,345 over 7 days.**

1. **Find the shortages.** For each truck type, 7 days in a fixed daily order: scheduled moves leave, then one-way renters (booked ahead), then local renters take what's left. A truck can't leave an empty lot; one-way trucks arrive next morning. Output: lost rental days per branch, each shortage tagged *steady drain* or *one-off*.
2. **Score six options per shortage, each against doing nothing.**

| Lever | Option | Default |
|---|---|---|
| Move trucks | Driver transfer | $1.80/mile, 1 truck, arrives next day |
| | Carrier transfer | $3.00/mile per load (4 pickups or 2 large trucks), arrives in 2 days |
| Price | One-way discount | $25 off trips *toward* the short branch |
| | Keep-trucks fee | $50 on trips that *drain* the short branch |
| | Relocation incentive | $40 to a customer to drive a truck over (≤300 miles, 1 a day) |
| Wait | No action | $0; lost days shown |

   **Rules it never breaks:** a donor keeps its own demand plus 1 truck; a short donor never gets worse; a truck earns only for days left after it arrives; loads fit the carrier; options that don't help the short branch are ruled out.

3. **Build the plan.** A greedy loop takes the best positive action, re-simulates and repeats. It catches a trap: a keep-trucks fee alone in Austin looks profitable, but Austin has no trucks to keep, so the plan brings trucks in with a discount first, then holds them with the fee. For El Paso, 550+ miles from everyone, no action wins.
4. **Show who gains and loses.** For every option, a ledger splits net value across the receiving branch, the donor (with its <u>donor credit</u>), other branches, revenue management and fleet ops, and names who must sign off.

**Left out, on purpose:** demand forecasting (an input; its own project) · a price-response model (no data, so it's a range) · a global optimizer (greedy is easy for three teams to follow at 7 branches; an LP is the next comparison) · driver availability (a 12-truck transfer needs 12 drivers on one day) · customer switching, live data, logins (they don't change the decision being tested) · adopting donor credit (a finance/HR call; I only propose it).

## 3. Deterministic logic vs. AI
- **Deterministic: every number.** Simulation, option scoring, rules, plan and ledger are plain, tested Python ([rebalance/economics.py](rebalance/economics.py)). They move trucks and money, so they must be reproducible and auditable.
- **AI: one judgment call.** An agent ([rebalance/agent.py](rebalance/agent.py), Claude Sonnet 5.5) reads the scored options plus the planner's note on this week's context (e.g. "Dallas has a convention this weekend") and **picks one engine-scored option or escalates**. It can call three read-only tools that rerun the engine (option detail, branch state, lane traffic). It never creates or re-scores an option.
- **Code enforces the boundary:** AI text may contain no digits or number words, so every figure on screen comes from code; to disagree with the engine it must quote the note word for word, or a warning exactly as a tool returned it; limits of 6 tool calls and 45 seconds; any failure, including no API key, falls back to the engine's pick with the reason.
- **Why this split:** the data can't see this week's context, but a planner can describe it in words. The AI turns those words into a choice among options already priced by code. Live check: 5 of 5 smoke cases passed (e.g. "Dallas needs every moving truck" → escalated, quoting the note).
