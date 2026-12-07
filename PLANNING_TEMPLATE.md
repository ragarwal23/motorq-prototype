# Plan

## The problem in one line
One-way rentals steadily drain trucks from some branches and pile them up at others. Trucks sit idle in one place while customers are turned away somewhere else, and every one of those days is a lost rental.

## Who uses this
- **HQ ops planner** makes the decision every day.
- **Branch managers** and **revenue management** have to accept it, so the screen must answer each of them in their own terms:
  - Branch manager: "What happens to *my* numbers?"
  - Revenue management: "Why not just use pricing?"

## The decision
Every day, for each truck type (moving truck, pickup, box truck), and for each branch that's short, pick one:

| Option | How it works | Speed | Capacity | Cost |
|---|---|---|---|---|
| **Drive** | An employee drives the truck over | Arrives in 1 day | 1 truck per driver | $ per mile (fuel + labor + driver's trip back) |
| **Haul** | Trucks go on a carrier | Arrives in 2 days | 4 pickups or 2 big trucks per load | $ per mile per load, shared by the trucks on it |
| **Price** | Discount on one-way rentals *out of* the overstocked branch, or a higher drop-off fee *into* it | Starts working after ~2 days | Limited by how many customers travel that route | Discounts given up, or customers lost to the fee |
| **Do nothing** | Absorb the shortage | — | — | $0, but we lose the rentals |

## How we score every option (one ruler for everyone)
**Net value = rental days saved × profit per rental day − cost of the action**

- **Timing matters.** A truck arriving on day 2 of a 7-day window can only earn for 5 days, so fast and expensive can beat slow and cheap.
- **Worked example.** Austin needs 3 moving trucks. Dallas has 3 idle ones 200 miles away. Profit is $75 per day.
  - Drive: costs 3 × 200 × $1.80 = $1,080 and saves 3 × 6 days = 18 days ($1,350). **Net +$270.**
  - Haul: needs 2 loads, costs 2 × 200 × $3 = $1,200, and saves 3 × 5 days = 15 days ($1,125). **Net −$75.**
  - Do nothing: $0, but 21 truck-days of rentals ($1,575) are lost.
- **Pricing is shown as a range** (low / expected / high) because we can't be sure how many customers respond.

## What's really going on
1. **Everyone uses a different ruler.** HQ counts lost rental days, branches count their own revenue, and pricing counts money saved. The same truck gets three different answers, so decisions stay ad hoc. The fix is one shared measure: net value to the whole company.
2. **The branch manager's problem is the scorecard, not the money.** An idle truck earns the branch nothing, but losing it still looks bad on the report. HQ and branches are one company, so giving the donor branch a credit for the value its trucks create elsewhere costs nothing, and it removes the reason to hold on to idle trucks.
3. **It's a leak, not a one-time spill.** Moving trucks fixes today's shortage, then one-way rentals drain them again next week. Pricing slows the drain itself but is slow and uncertain. Revenue management is right about the *cause*, HQ is right about the *speed*. Move trucks for urgent gaps and use pricing for routes that drain every week.

## Assumptions (every number is a slider or config value)
**Network**
- 7 branches, 3 truck types, 7-day planning window
- Made-up data with a fixed random seed, so results are the same every run

**Per branch and truck type**
- Trucks on hand today
- Forecast rentals per day
- One-way trucks arriving per day, and one-way trucks leaving per day

**Money**
- Profit per rental day (rental price minus running cost): pickup $45, moving truck $75, box truck $95

**Moving trucks**
- Drive: $1.80/mile all-in, 1 truck, arrives in 1 day
- Haul: $3.00/mile per load, 4 pickups or 2 big trucks, arrives in 2 days
- Distances between branches come from a fixed table

**Pricing**
- Discount or fee amount: slider
- Response rate (share of customers who change behavior): slider
- The discount also goes to customers who would have made that trip anyway. That counts as a cost.

**Customers and branches**
- A missed rental is lost. Customers don't switch to another truck type or branch.
- Branch managers are scored on their branch's revenue. If they were scored on utilization %, losing an idle truck would actually *raise* their score, so the real worry must be revenue, fleet size, or running short later.

## Rules
- **Never create a new shortage to fix one.** A donor branch keeps enough trucks for its own forecast plus a safety cushion.
- **A truck can only save the days left after it arrives.**
- **A haul load can't exceed its capacity.**
- **Pricing can't shift more trucks than customers already drive on that route.**

## What we must send (exact words from the prompt)
- "A working prototype (any stack you like) that solves the above stated problem."
- "A link to the prototype, or a short screen recording"
- "A one-page note covering:
  - what you think the real problem is, and the assumptions you made
  - what you chose to build, and what you deliberately left out and why
  - where you used deterministic logic vs. AI or agentic reasoning, and why"
- Their priority: "We care more about how you reason about the problem than about polish."

## Not building (and why)
- **Real demand forecasting.** The forecast is an input; building one is a separate project.
- **Estimating how customers react to prices.** There's no data, so response rate is a slider.
- **Mathematically optimal routing.** With 7 branches, a simple "best move first" rule is good enough, and anyone can follow why it chose each move.
- **Customers switching truck types.** It adds complexity and doesn't change the main decision.
- **Live data, logins, databases.** It's a 3-hour prototype.
- **Changing how branches are actually scored.** We propose the credit; adopting it is a finance/HR decision.

## Checkpoints
- 10:20 — plan approved, file layout proposed
- 11:40 — calculator working end to end (if not, drop the AI explanations)
- 12:40 — re-read "What we must send"; test a fresh copy of the repo
- 12:55 — make the repo public and submit
