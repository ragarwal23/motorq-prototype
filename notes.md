# Truck rebalancing: one-page note

**Prototype:** TODO(link): prototype URL or screen recording · **Code and setup:** [README.md](README.md)

## The real problem, and my assumptions
One-way rentals keep pulling trucks out of some branches and piling them up at others. The surface question is "which trucks should we move?" Three things keep it unsolved:

1. **Each team measures success differently.** HQ counts lost rental days, branches count their own revenue, and revenue management counts discount spend. The same shortage gets three answers. I score every option on one shared measure: **net value = rental days recovered × profit per day − cost of the action.**
2. **Branch managers protect their scorecard, not the company.** An idle truck earns nothing, but giving it away still looks bad on the branch report. I propose a **donor credit**: the donor gets credit for the value its trucks create elsewhere. It's one company, so the credit costs nothing.
3. **The shortage comes back.** A truck move fixes this week, then one-way traffic drains the branch again. Pricing slows the outflow, but it is slow and uncertain. Revenue management is right about the *cause*, and HQ is right about the *speed*, so the tool compares both on the same measure.

**Assumptions.**
- **Data:** synthetic but seeded: 7 Texas branches with real road miles, 3 truck types, a 7-day window.
- **Supply:** a truck can't leave an empty lot. One-way renters book ahead, so they are served first, and a missed rental is lost.
- **Pricing response is a guess:** 30% of customers, shown as a ±50% range.
- **Branch managers are judged on revenue,** not utilization.
- **Every number is a sidebar setting.**

## What I built, and what I left out
**Built:** a single-page Streamlit tool that runs as see the shortages → compare options → check the math → ask the AI.
- **Decision engine.** A day-by-day simulation scores six options per shortage against doing nothing: driver or carrier transfer, one-way discount, keep-trucks fee, relocation incentive, or no action. A donor never drops below its own demand plus a buffer, and an option that doesn't help the short branch is ruled out. A greedy loop builds the plan from the best positive actions.
- **Demo result:** lost rental days fall from 228.5 to 101.1, worth $5,345 over 7 days. The engine also catches a trap. A keep-trucks fee alone in Austin looks profitable on paper, but Austin has no trucks to keep. The plan brings trucks in with a discount first, then holds them with the fee.
- **Who gains, who loses, who signs off.** Every option has a stakeholder ledger that adds up to HQ net value. It covers the receiving branch, the donor branch (with donor credit), other branches, revenue management and fleet ops, plus fixed warnings such as "feeds the drain".
- **AI recommendation.** The planner types this week's context and presses **Ask AI**. They see each data check live, then the engine's pick and the AI's pick side by side, with the AI's quoted evidence.

**Left out, on purpose:**
- **Demand forecasting:** the forecast is an input; building one is its own project.
- **A price-response model:** there's no data to fit one, so response is a setting shown as a range.
- **A global optimizer:** with 7 branches, "best move first" is easy for three teams to follow. An LP is the next comparison.
- **Customers switching branch or truck type, live data, logins:** none change the decision being tested.
- **Adopting donor credit:** I propose it, but changing how branches are scored is a decision for finance and HR.

## Deterministic logic vs. AI
- **Every number comes from plain, tested Python** ([rebalance/economics.py](rebalance/economics.py)). These numbers move trucks and money, so they must be reproducible and checkable.
- **The AI only chooses** ([rebalance/agent.py](rebalance/agent.py), Claude Sonnet 5.5).
  - **Input:** the engine's scored options and the planner's note.
  - **Checks:** it can call three read-only tools that rerun the engine (option detail, branch state, lane traffic).
  - **Output:** one engine-scored option, or "escalate". It never creates or re-scores an option.
- **Code enforces the boundary:**
  - The AI's text may contain no digits or number words; every figure on screen comes from code.
  - To differ from the engine, it must quote the planner's note word for word, or name a warning exactly as a tool returned it.
  - Hard limits are 6 tool calls and 45 seconds. Any failure, including a missing key, shows the engine's pick and the reason.
- **Why this split:** the AI adds judgment about context the data doesn't have, such as "Dallas has a convention this weekend". It can only act on that judgment by choosing among options the engine has already priced.
- **Live check:** 5 of 5 smoke cases passed. For example, given "Dallas needs every moving truck", it escalated and quoted the note.
