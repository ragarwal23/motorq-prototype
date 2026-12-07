"""All business math for fleet rebalancing, as small pure functions.

Unit everyone shares: net value = rental days recovered x profit per day - cost of the action.
"""
from __future__ import annotations

import math
from typing import Literal

from rebalance.models import BranchImpact, Lane, Money, Network, Option, Plan, Settings, Shortage, ValueBreakdown, VehicleClass

CUSTOMER_METHODS = {"discount", "dropoff_fee", "relocation"}
MAX_ROUNDS = 100


def _nonnegative(*values: float) -> None:
    if any(value < 0 for value in values):
        raise ValueError("inputs must be non-negative")


# --- 1. Where is each branch heading? -------------------------------------------------------

def net_flow(lanes: list[Lane], branch: str, cls: VehicleClass) -> float:
    """Daily one-way trucks arriving minus leaving."""
    arriving = sum(x.trips_per_day for x in lanes if x.vehicle_class == cls and x.dest == branch)
    leaving = sum(x.trips_per_day for x in lanes if x.vehicle_class == cls and x.origin == branch)
    return arriving - leaving


def stock_path(on_hand: float, flow: float, horizon: int) -> list[float]:
    """Trucks on the lot each morning (never below zero)."""
    _nonnegative(on_hand, horizon)
    return [max(0, on_hand + flow * day) for day in range(horizon)]


def lost_rental_days(stock: list[float], demand: float) -> float:
    """Rental days customers wanted but no truck was there."""
    _nonnegative(demand, *stock)
    return sum(max(0, demand - count) for count in stock)


def spare_trucks(stock: list[float], demand: float, buffer: int) -> int:
    """Whole trucks a branch can give away on every day and still keep demand + buffer."""
    _nonnegative(demand, buffer, *stock)
    return max(0, math.floor(min(stock, default=0) - demand) - buffer)


# --- 2. What does an action do to the path? -------------------------------------------------

def step_change(trucks: float, from_day: int, horizon: int) -> list[float]:
    """A move: all trucks appear (or leave) on one day and stay."""
    _nonnegative(from_day, horizon)
    return [trucks if day >= from_day else 0 for day in range(horizon)]


def ramp_change(per_day: float, from_day: int, horizon: int) -> list[float]:
    """Pricing: a few more trucks each day from the start day on."""
    _nonnegative(from_day, horizon)
    return [per_day * (day - from_day + 1) if day >= from_day else 0 for day in range(horizon)]


def add_change(stock: list[float], change: list[float]) -> list[float]:
    """Apply a change day by day, never below zero."""
    if len(stock) != len(change):
        raise ValueError("stock and change must have the same length")
    return [max(0, count + delta) for count, delta in zip(stock, change)]


def days_recovered(stock: list[float], demand: float, change: list[float]) -> float:
    """Lost rental days before minus after (negative if the change hurts)."""
    return lost_rental_days(stock, demand) - lost_rental_days(add_change(stock, change), demand)


# --- 3. What does it cost? ------------------------------------------------------------------

def drive_cost(miles: float, trucks: float, per_mile: float) -> float:
    """One driver per truck."""
    _nonnegative(miles, trucks, per_mile)
    return miles * trucks * per_mile


def haul_cost(miles: float, trucks: float, capacity: int, per_mile: float) -> float:
    """Pay per load; a part-full load costs the same as a full one."""
    _nonnegative(miles, trucks, per_mile)
    if capacity < 1:
        raise ValueError("capacity must be at least 1")
    return math.ceil(trucks / capacity) * miles * per_mile


def discount_money(baseline: float, response: float, discount: float, margin: float, active_days: int) -> Money:
    """Gain: extra one-way trips are 1-day rentals. Cost: discount paid on every trip, even ones that would happen anyway."""
    _nonnegative(baseline, response, discount, margin, active_days)
    extra = baseline * response
    return Money(gain=extra * margin * active_days, cost=discount * (baseline + extra) * active_days)


def dropoff_fee_money(baseline: float, response: float, fee: float, margin: float, active_days: int) -> Money:
    """Gain: fee from trips that still happen. Cost: rentals lost from customers the fee puts off."""
    _nonnegative(baseline, response, fee, margin, active_days)
    put_off = baseline * response
    return Money(gain=fee * (baseline - put_off) * active_days, cost=put_off * margin * active_days)


# --- 4. Compare and decide ------------------------------------------------------------------

def _key(branch: str, cls: VehicleClass) -> str:
    return f"{branch}|{cls}"


def _demand(network: Network, branch: str, cls: VehicleClass) -> float:
    return next(x.demand_per_day for x in network.stock if x.branch == branch and x.vehicle_class == cls)


def _trips(network: Network, origin: str, dest: str, cls: VehicleClass) -> float:
    return sum(x.trips_per_day for x in network.lanes if (x.origin, x.dest, x.vehicle_class) == (origin, dest, cls))


def trip_route(option: Option) -> tuple[str, str]:
    """(origin, dest) of the trips the action changes: a drop-off fee is charged on receiver -> donor trips."""
    if option.method == "dropoff_fee":
        return option.receiver, option.donor
    return option.donor, option.receiver


_CATEGORY = {"drive": "vehicle", "haul": "vehicle", "discount": "customer", "dropoff_fee": "customer",
             "relocation": "customer", "nothing": "none"}


def lever_category(method: str) -> Literal["customer", "vehicle", "none"]:
    """Customer repositioning (prices, deals), vehicle repositioning (drive, haul), or none."""
    if method not in _CATEGORY:
        raise ValueError(f"unknown method: {method}")
    return _CATEGORY[method]


def gap_kind(lanes: list[Lane], branch: str, cls: VehicleClass) -> Literal["steady drain", "one-off"]:
    """A branch losing trucks to one-way traffic every day is a steady drain."""
    return "steady drain" if net_flow(lanes, branch, cls) < 0 else "one-off"


def rank(option: Option) -> tuple:
    """Sort key, best first: higher net value, lower cost, then alphabetical. Infeasible sorts last."""
    value = -option.net_value if option.feasible else math.inf
    return (value, option.cost, option.method, option.donor, option.receiver, option.vehicle_class)


def evaluate_options(network: Network, settings: Settings, paths: dict[str, list[float]], donor: str,
                     receiver: str, cls: VehicleClass) -> list[Option]:
    """Score drive, haul, discount, drop-off fee and nothing for one donor -> receiver gap."""
    if donor == receiver:
        raise ValueError("donor and receiver must differ")
    horizon, delay = settings.horizon, settings.price_delay
    donor_path, receiver_path = paths[_key(donor, cls)], paths[_key(receiver, cls)]
    donor_demand, receiver_demand = _demand(network, donor, cls), _demand(network, receiver, cls)
    miles, margin = network.miles[donor][receiver], settings.margin[cls]
    base = dict(donor=donor, receiver=receiver, vehicle_class=cls, miles=miles)

    def blank(method: str, note: str, feasible: bool = False) -> Option:
        zeros = [0.0] * horizon
        return Option(method=method, feasible=feasible, note=note, donor_change=zeros, receiver_change=zeros, **base)

    def score(method: str, trucks: float, cost: float, donor_change: list[float],
              receiver_change: list[float], gain: float = 0.0) -> Option:
        if any(count < donor_demand + settings.buffer for count in add_change(donor_path, donor_change)):
            return blank(method, f"would leave {donor} short")
        received = days_recovered(receiver_path, receiver_demand, receiver_change)
        donor_days = days_recovered(donor_path, donor_demand, donor_change)
        net = (received + donor_days) * margin + gain - cost
        return Option(method=method, trucks=trucks, cost=cost, gain=gain, receiver_days=received,
                      donor_days=donor_days, net_value=net, low=net, high=net,
                      donor_change=donor_change, receiver_change=receiver_change, **base)

    def move(method: str, travel_days: int) -> Option:
        if travel_days >= horizon:
            return blank(method, "arrives after the planning window")
        spare = spare_trucks(donor_path, donor_demand, settings.buffer)
        if not spare:
            return blank(method, "no spare trucks")

        def cost(q: int) -> float:
            if method == "drive":
                return drive_cost(miles, q, settings.drive_per_mile)
            return haul_cost(miles, q, settings.haul_capacity[cls], settings.haul_per_mile)

        sizes = [score(method, q, cost(q), step_change(-q, 0, horizon), step_change(q, travel_days, horizon))
                 for q in range(1, spare + 1)]
        return min(sizes, key=rank)  # ties go to fewer trucks (lower cost)

    active = max(0, horizon - delay)

    def price(method: str, response: float) -> Option:
        origin, dest = (donor, receiver) if method == "discount" else (receiver, donor)
        baseline = _trips(network, origin, dest, cls)
        if not active:
            return blank(method, "too late to act this week")
        if not baseline:
            return blank(method, "no traffic on the route")
        shifted = baseline * response
        if method == "discount":  # more trucks leave the donor, then arrive at the receiver
            money = discount_money(baseline, response, settings.discount, margin, active)
            donor_change, receiver_change = ramp_change(-shifted, delay, horizon), ramp_change(shifted, delay + 1, horizon)
        else:  # fewer trucks leave the receiver, so fewer arrive at the donor
            money = dropoff_fee_money(baseline, response, settings.dropoff_fee, margin, active)
            donor_change, receiver_change = ramp_change(-shifted, delay + 1, horizon), ramp_change(shifted, delay, horizon)
        return score(method, shifted * active, money.cost, donor_change, receiver_change, money.gain)

    def price_with_range(method: str) -> Option:
        expected = price(method, settings.response)
        if not expected.feasible:
            return expected
        low_r = settings.response * (1 - settings.price_range)
        high_r = min(1.0, settings.response * (1 + settings.price_range))
        values = [x.net_value for x in (price(method, low_r), expected, price(method, high_r)) if x.feasible]
        return expected.model_copy(update={"low": min(values), "high": max(values)})

    def relocation(takers: float) -> Option:
        """Targeted cheap one-way deal: new customers drive trucks donor -> receiver; incentive paid per truck moved."""
        if not active:
            return blank("relocation", "too late to act this week")
        if miles > settings.relocation_max_miles:
            return blank("relocation", "too far for a relocation deal")
        if not takers:
            return blank("relocation", "no relocation takers")
        return score("relocation", takers * active, settings.relocation_incentive * takers * active,
                     ramp_change(-takers, delay, horizon), ramp_change(takers, delay + 1, horizon))

    def relocation_with_range() -> Option:
        expected = relocation(settings.relocation_takers)
        if not expected.feasible:
            return expected
        spread = [settings.relocation_takers * (1 - settings.price_range), settings.relocation_takers * (1 + settings.price_range)]
        values = [x.net_value for x in [expected] + [relocation(t) for t in spread] if x.feasible]
        return expected.model_copy(update={"low": min(values), "high": max(values)})

    return [move("drive", settings.drive_days), move("haul", settings.haul_days),
            price_with_range("discount"), price_with_range("dropoff_fee"), relocation_with_range(),
            blank("nothing", "no action", feasible=True)]


def plan_greedy(network: Network, settings: Settings) -> Plan:
    """Take the best positive action, update the truck counts, repeat until nothing pays."""
    before = {_key(x.branch, x.vehicle_class): stock_path(x.on_hand, net_flow(network.lanes, x.branch, x.vehicle_class),
                                                          settings.horizon) for x in network.stock}
    paths = dict(before)
    names = [b.name for b in network.branches]
    gap_options: dict[str, list[Option]] = {}
    actions: list[Option] = []
    used_levers: set[tuple] = set()

    for round_ in range(MAX_ROUNDS):
        candidates: list[Option] = []
        for row in network.stock:
            key = _key(row.branch, row.vehicle_class)
            if lost_rental_days(paths[key], row.demand_per_day) == 0:
                continue
            options = [o for donor in names if donor != row.branch
                       for o in evaluate_options(network, settings, paths, donor, row.branch, row.vehicle_class)]
            if round_ == 0:
                gap_options[key] = options
            candidates += [o for o in options if o.feasible and o.net_value > 0
                           and (o.method, o.donor, o.receiver, o.vehicle_class) not in used_levers]
        if not candidates:
            break
        choice = min(candidates, key=rank)
        donor_key, receiver_key = _key(choice.donor, choice.vehicle_class), _key(choice.receiver, choice.vehicle_class)
        paths[donor_key] = add_change(paths[donor_key], choice.donor_change)
        paths[receiver_key] = add_change(paths[receiver_key], choice.receiver_change)
        if choice.method in CUSTOMER_METHODS:
            used_levers.add((choice.method, choice.donor, choice.receiver, choice.vehicle_class))
        actions.append(choice)

    def total_lost(p: dict[str, list[float]]) -> float:
        return sum(lost_rental_days(p[_key(x.branch, x.vehicle_class)], x.demand_per_day) for x in network.stock)

    return Plan(actions=actions, gap_options=gap_options, lost_days_before=total_lost(before),
                lost_days_after=total_lost(paths), total_net_value=sum(x.net_value for x in actions),
                total_cost=sum(x.cost for x in actions), paths_before=before, paths_after=paths)


def branch_impact(network: Network, settings: Settings, plan: Plan) -> list[BranchImpact]:
    """Per branch: trucks in/out, local change, and credit for value its trucks created elsewhere."""
    impacts = []
    for branch in (b.name for b in network.branches):
        received = [a for a in plan.actions if a.receiver == branch]
        donated = [a for a in plan.actions if a.donor == branch]
        local_days = sum(a.receiver_days for a in received) + sum(a.donor_days for a in donated)
        local_value = (sum(a.receiver_days * settings.margin[a.vehicle_class] for a in received)
                       + sum(a.donor_days * settings.margin[a.vehicle_class] for a in donated))
        credit = sum(a.receiver_days * settings.margin[a.vehicle_class] for a in donated)
        impacts.append(BranchImpact(branch=branch, trucks_in=sum(a.trucks for a in received),
                                    trucks_out=sum(a.trucks for a in donated), local_days_change=local_days,
                                    local_value_change=local_value, donor_credit=credit,
                                    scorecard_with_credit=local_value + credit))
    return impacts


# --- 5. Show the decision ----------------------------------------------------------------------

def capacity_value(days: float, profit_per_day: float) -> float:
    """Rentable days recovered x profit per day (days may be negative when a donor loses rentals)."""
    _nonnegative(profit_per_day)
    return days * profit_per_day


def value_breakdown(option: Option, profit_per_day: float) -> ValueBreakdown:
    """Split an option's net value into capacity value + other gain - cost; worth doing only if net > 0."""
    days = option.receiver_days + option.donor_days
    capacity = capacity_value(days, profit_per_day)
    net = capacity + option.gain - option.cost
    return ValueBreakdown(days_recovered=days, profit_per_day=profit_per_day, capacity_value=capacity,
                          other_gain=option.gain, cost=option.cost, net_value=net,
                          worth_doing=option.feasible and net > 0)


def best_per_method(options: list[Option]) -> list[Option]:
    """The best option of each method (by rank), best first; infeasible ones sort last."""
    best: dict[str, Option] = {}
    for option in sorted(options, key=rank):
        best.setdefault(option.method, option)
    return sorted(best.values(), key=rank)


def shortages(network: Network, settings: Settings, plan: Plan) -> list[Shortage]:
    """Every gap before any action, biggest value at stake first (ties by branch name)."""
    found = []
    for key, options in plan.gap_options.items():
        branch, cls = key.split("|")
        lost = lost_rental_days(plan.paths_before[key], _demand(network, branch, cls))
        found.append(Shortage(branch=branch, vehicle_class=cls, kind=gap_kind(network.lanes, branch, cls),
                              lost_days=lost, value_at_stake=capacity_value(lost, settings.margin[cls]),
                              recommended=min(options, key=rank)))
    return sorted(found, key=lambda x: (-x.value_at_stake, x.branch, x.vehicle_class))
