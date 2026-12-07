# Truck rebalancing: notes

## The real problem
One-way rentals keep pulling trucks away from some branches and piling them up at others. On the surface the question is "which trucks should we move?" Underneath, three things keep it unsolved:

1. **Each team measures success differently.** HQ counts lost rental days, branches count their own revenue, and revenue management counts discount dollars. The same truck gets three different answers, so decisions get made case by case. I score every option on one shared measure: **net value = rental days recovered × profit per day − cost of the action**.
2. **Branch managers worry about their scorecard, not about money.** An idle truck earns nothing, but giving it away still looks bad on the branch's report. The fix is a **donor credit**: the donor branch gets credit for the value its trucks create at the receiving branch. HQ and the branches are one company, so the credit costs nothing.
3. **The problem keeps coming back.** Moving trucks fixes this week's shortage, then one-way traffic drains the branch again. Pricing slows the outflow itself, but it takes days to work and the result is uncertain. Revenue management is right about the *cause* and HQ is right about the *speed*, so the tool compares both on the same measure.

## Assumptions
- 7 Texas branches, 3 truck types, a 7-day window. The data is made up but seeded, so every run gives the same result.
- Profit per rental day: pickup $45, moving truck $75, box truck $95.
- Driver transfer: $1.80/mile, arrives the next day. Carrier transfer: $3.00/mile per load (4 pickups or 2 large trucks), arrives in 2 days.
- Customer pricing: a $25 **one-way rental discount** encourages trips toward a short branch; a $50 **keep-trucks fee** discourages trips that would drain a short branch. Each applies only to the useful route, assumes 30% customer response, and starts after 2 days. Results are shown as a ±50% range.
- Customer relocation incentive: 1 new customer a day takes a truck to the short branch for a $40 incentive, paid only on trucks that move. Only offered on routes up to 300 miles, because incentives work locally.
- The demo includes branches with shortages, excess inventory, and one-way traffic; the engine projects each branch's daily truck path from those inputs.
- A missed rental is lost. Customers don't switch to another branch or truck type.
- Branch managers are judged on revenue. If they were judged on utilization, giving away an idle truck would *raise* their score.
- Every number above is a setting the user can change.

## What I built
- **A decision engine** (`economics.py`). For each branch that is short on a truck type, it scores six options in three groups: vehicle moves (driver transfer, carrier transfer), customer behaviour (one-way rental discount, keep-trucks fee, customer relocation incentive), and no action. It also tags each gap as a steady drain or a one-off. It uses a deterministic greedy heuristic: it takes the highest positive-net-value action, updates the daily truck counts, and repeats until no remaining action is worth taking.
- **Rules it never breaks.** A donor branch keeps its own forecast demand plus a one-truck buffer. A truck only earns for the days left after it arrives. A load never exceeds its capacity.
- **A branch impact view.** It shows each branch its trucks in and out, the value gained, and its donor credit, so a branch manager can see what happens to their own numbers.
- **Default demo result:** lost rental days fall from 170.5 to 70.4 over seven days, for $4,612 in expected net value after $2,728 in action costs. The headline choices are a keep-trucks fee on Austin → Dallas trips, which retains moving trucks in Austin; a driver transfer from Dallas to Fort Worth; and a carrier transfer from San Antonio to Houston. The plan also makes a targeted customer relocation incentive. For El Paso box trucks, it correctly recommends no action because the cost of fixing the shortage exceeds the value recovered.
- **A dashboard** (`app.py`). It shows the plan on a map, ranks the options for each shortage, shows branch scorecards and daily truck paths, and gives each audience an explanation in its own terms.

Customer pricing changes behaviour on a specific one-way route. A one-way rental discount encourages customers to take trucks out of an overstocked branch; a keep-trucks fee discourages customers from taking trucks out of a short branch. Both reposition supply through customer trips, but start only after a response delay.

## What I left out, and why
- **Demand forecasting.** The forecast is an input. Building one is a separate project.
- **Price response modeling.** There's no data for it, so the response rate is a setting and the result is shown as a range.
- **A globally optimal optimizer.** This is a deterministic greedy heuristic, not a linear-programming or route optimizer. With 7 branches, a "take the best move first" rule is easy for all three teams to follow; a future version can compare it with a globally optimal model.
- **Customers switching truck types, live data, logins, a database.** None of these change the decision being tested, and the time limit is 3 hours.
- **Changing how branches are scored.** I propose the donor credit. Adopting it is a decision for finance and HR.

## Deterministic logic vs. AI
- **All numbers come from plain, tested Python.** These numbers move trucks and money, so they have to be reproducible, checkable, and identical on every run. The tests cover the worked example, zero inputs, negative inputs, infeasible moves, ties, and the donor-safety rule.
- **AI only explains the results in the dashboard.** An LLM writes a plain-English explanation for each audience from calculated facts. Every number it writes is checked against those facts. If validation fails, or no API key is available, the app shows a fixed template explanation instead.
- **Why this split:** an AI that invents a number in a fleet decision creates risk. An AI that explains the result to three teams with different concerns saves people time. Writing explanations is the job language models do well.
