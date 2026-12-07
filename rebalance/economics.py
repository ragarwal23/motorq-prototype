"""All business math for fleet rebalancing, as small pure functions.

Unit everyone shares: net value = rental days recovered x profit per day - cost of the action.
"""
from __future__ import annotations

import math
from typing import Literal

from rebalance.models import Adjustment, BranchImpact, CLASSES, Lane, Ledger, Network, Option, Plan, Settings, Shortage, SimResult, ValueBreakdown, VehicleClass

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


def lost_rental_days(stock: list[float], demand: float) -> float:
    """Rental days customers wanted but no truck was there."""
    _nonnegative(demand, *stock)
    return sum(max(0, demand - count) for count in stock)


def spare_trucks(stock: list[float], demand: float, buffer: int) -> int:
    """Whole trucks a branch can give away on every day and still keep demand + buffer."""
    _nonnegative(demand, buffer, *stock)
    return max(0, math.floor(min(stock, default=0) - demand) - buffer)


TIERS = ("base", "induced", "relocation")


def _lane_demand(lane: Lane, adjustments: list[Adjustment], day: int) -> dict[str, float]:
    """One lane's wanted trips by tier on one day: a fee shrinks base; a discount's extra trips are induced."""
    scale = 1.0
    for a in adjustments:
        if a.kind == "scale" and (a.origin, a.dest) == (lane.origin, lane.dest) and a.from_day <= day:
            scale *= a.amount
    extra = sum(a.amount for a in adjustments
                if a.kind == "extra" and (a.origin, a.dest) == (lane.origin, lane.dest) and a.from_day <= day)
    return {"base": lane.trips_per_day * min(1.0, scale), "induced": lane.trips_per_day * max(0.0, scale - 1.0),
            "relocation": extra}


def simulate_class(network: Network, cls: VehicleClass, horizon: int, adjustments: list[Adjustment]) -> SimResult:
    """Day by day for one class: morning stock, move-outs, one-way trips (base, induced, relocation), then local.

    Nothing leaves an empty lot. One-way rentals last one day and arrive the next morning.
    Served days = local + base + induced one-way; lost days = unserved local + unserved base one-way.
    """
    _nonnegative(*(x for a in adjustments for x in (a.amount, a.from_day, a.arrive_day)))
    if horizon < 1:
        raise ValueError("horizon must be at least 1")
    names = [b.name for b in network.branches]
    if any(a.origin not in names or a.dest not in names or a.origin == a.dest for a in adjustments):
        raise ValueError("adjustments must connect distinct known branches")
    lanes = [x for x in network.lanes if x.vehicle_class == cls]
    for a in adjustments:  # relocation riders may use a route with no regular traffic
        if a.kind == "extra" and not any((x.origin, x.dest) == (a.origin, a.dest) for x in lanes):
            lanes.append(Lane(origin=a.origin, dest=a.dest, vehicle_class=cls, trips_per_day=0))
    on_hand = {x.branch: float(x.on_hand) for x in network.stock if x.vehicle_class == cls}
    stock = {name: [0.0] * horizon for name in names}
    trips = {f"{x.origin}|{x.dest}": {tier: [0.0] * horizon for tier in TIERS} for x in lanes}
    served, lost = {name: 0.0 for name in names}, {name: 0.0 for name in names}
    arriving = {name: 0.0 for name in names}
    moves = [a for a in adjustments if a.kind == "move"]
    for day in range(horizon):
        for name in names:  # 1. morning stock
            on_hand[name] += arriving[name] + sum(a.amount for a in moves if a.dest == name and a.arrive_day == day)
            stock[name][day] = on_hand[name]
        arriving = {name: 0.0 for name in names}
        for origin in names:
            out = sum(a.amount for a in moves if a.origin == origin and a.from_day == day)
            on_hand[origin] -= min(on_hand[origin], out)  # 2. scheduled move-outs first
            wanted = [(lane, _lane_demand(lane, adjustments, day)) for lane in lanes if lane.origin == origin]
            for tier in TIERS:  # 3. one-way trips by priority, split across lanes by demand
                total = sum(d[tier] for _, d in wanted)
                cap = min(on_hand[origin], total)
                for lane, d in wanted:
                    got = cap * d[tier] / total if total else 0.0
                    trips[f"{lane.origin}|{lane.dest}"][tier][day] = got
                    arriving[lane.dest] += got
                on_hand[origin] -= cap
                served[origin] += cap if tier != "relocation" else 0.0
                lost[origin] += total - cap if tier == "base" else 0.0
            local = _demand(network, origin, cls)  # 4. local rentals return the same day
            served[origin] += min(local, on_hand[origin])
            lost[origin] += max(0.0, local - on_hand[origin])
    return SimResult(stock=stock, trips=trips, served=served, lost=lost)


def lane_trips(result: SimResult, origin: str, dest: str, tier: str, from_day: int) -> float:
    """Served trips of one tier on one lane from ``from_day`` on (0 for a lane with no traffic)."""
    return sum(result.trips.get(f"{origin}|{dest}", {}).get(tier, [])[from_day:])


def adjustment_for(option: Option, settings: Settings, response: float | None = None) -> list[Adjustment]:
    """The simulator changes an option makes; ``response`` overrides the customer response (low/high runs)."""
    donor, receiver = option.donor, option.receiver
    if option.method == "nothing":
        return []
    if option.method in ("drive", "haul"):
        days = settings.drive_days if option.method == "drive" else settings.haul_days
        return [Adjustment(kind="move", origin=donor, dest=receiver, amount=option.trucks, arrive_day=days)]
    if option.method == "relocation":
        takers = settings.relocation_takers if response is None else response
        return [Adjustment(kind="extra", origin=donor, dest=receiver, amount=takers, from_day=settings.price_delay)]
    r = settings.response if response is None else response
    if option.method == "discount":
        return [Adjustment(kind="scale", origin=donor, dest=receiver, amount=1 + r, from_day=settings.price_delay)]
    return [Adjustment(kind="scale", origin=receiver, dest=donor, amount=1 - r, from_day=settings.price_delay)]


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


def evaluate_options(network: Network, settings: Settings, applied: list[Adjustment], donor: str,
                     receiver: str, cls: VehicleClass) -> list[Option]:
    """Score every method for one donor -> receiver gap, each as if done alone on top of ``applied``.

    ``applied=[]`` is the no-action baseline every user-facing number uses (D7).
    """
    if donor == receiver:
        raise ValueError("donor and receiver must differ")
    horizon, start = settings.horizon, settings.price_delay
    before = simulate_class(network, cls, horizon, applied)
    donor_floor = _demand(network, donor, cls) + settings.buffer
    miles, margin = network.miles[donor][receiver], settings.margin[cls]
    base = dict(donor=donor, receiver=receiver, vehicle_class=cls, miles=miles)

    def blank(method: str, note: str, feasible: bool = False) -> Option:
        zeros = [0.0] * horizon
        return Option(method=method, feasible=feasible, note=note, donor_change=zeros, receiver_change=zeros, **base)

    def score(method: str, trucks: float = 0.0, response: float | None = None) -> Option:
        proto = Option(method=method, trucks=trucks, **base)
        after = simulate_class(network, cls, horizon, applied + adjustment_for(proto, settings, response))
        if any(a < min(b, donor_floor) - 1e-9 for a, b in zip(after.stock[donor], before.stock[donor])):
            return blank(method, f"would leave {donor} short")  # D8
        days = {n: after.served[n] - before.served[n] for n in after.served}
        receiver_days, donor_days = days.pop(receiver), days.pop(donor)
        if receiver_days <= 1e-9:  # D6
            return blank(method, f"no effect on {receiver}: "
                                 + ("no trucks to keep" if method == "dropoff_fee" else "nothing arrives in time"))
        route = trip_route(proto)
        trips = lambda tier, result=after: lane_trips(result, *route, tier, start)
        cost = gain = 0.0
        if method == "drive":
            cost = drive_cost(miles, trucks, settings.drive_per_mile)
        elif method == "haul":
            cost = haul_cost(miles, trucks, settings.haul_capacity[cls], settings.haul_per_mile)
        elif method == "discount":
            cost, trucks = settings.discount * (trips("base") + trips("induced")), trips("induced")
        elif method == "dropoff_fee":
            gain, trucks = settings.dropoff_fee * trips("base"), trips("base", before) - trips("base")
        else:
            trucks = trips("relocation")
            cost = settings.relocation_incentive * trucks
        other_days = sum(days.values())
        net = (receiver_days + donor_days + other_days) * margin + gain - cost  # D5
        return Option(method=method, trucks=trucks, cost=cost, gain=gain, receiver_days=receiver_days,
                      donor_days=donor_days, other_days=other_days, net_value=net, low=net, high=net,
                      donor_change=[a - b for a, b in zip(after.stock[donor], before.stock[donor])],
                      receiver_change=[a - b for a, b in zip(after.stock[receiver], before.stock[receiver])], **base)

    def move(method: str, travel_days: int) -> Option:
        if travel_days >= horizon:
            return blank(method, "arrives after the planning window")
        spare = spare_trucks(before.stock[donor], _demand(network, donor, cls), settings.buffer)
        if not spare:
            return blank(method, "no spare trucks")
        return min((score(method, q) for q in range(1, spare + 1)), key=rank)  # ties go to fewer trucks

    def customer(method: str) -> Option:
        if start >= horizon:
            return blank(method, "too late to act this week")
        if method == "relocation":
            if miles > settings.relocation_max_miles:
                return blank(method, "too far for a relocation deal")
            if not settings.relocation_takers:
                return blank(method, "no relocation takers")
        elif not _trips(network, *trip_route(Option(method=method, **base)), cls):
            return blank(method, "no traffic on the route")
        expected = score(method)
        if not expected.feasible:
            return expected
        r = settings.relocation_takers if method == "relocation" else settings.response
        high_r = r * (1 + settings.price_range) if method == "relocation" else min(1.0, r * (1 + settings.price_range))
        values = [x.net_value for x in (score(method, response=r * (1 - settings.price_range)), expected,
                                        score(method, response=high_r)) if x.feasible]
        return expected.model_copy(update={"low": min(values), "high": max(values)})

    return [move("drive", settings.drive_days), move("haul", settings.haul_days), customer("discount"),
            customer("dropoff_fee"), customer("relocation"), blank("nothing", "no action", feasible=True)]


def plan_greedy(network: Network, settings: Settings) -> Plan:
    """Take the best positive action, re-simulate, repeat until nothing pays.

    ``gap_options`` are measured against no action (D7); only ``actions`` build on earlier actions.
    """
    names = [b.name for b in network.branches]
    applied: dict[VehicleClass, list[Adjustment]] = {cls: [] for cls in CLASSES}
    baseline = {cls: simulate_class(network, cls, settings.horizon, []) for cls in CLASSES}
    gap_options: dict[str, list[Option]] = {}
    actions: list[Option] = []
    used_levers: set[tuple] = set()

    for round_ in range(MAX_ROUNDS):
        current = {cls: simulate_class(network, cls, settings.horizon, applied[cls]) for cls in CLASSES}
        candidates: list[Option] = []
        for row in network.stock:
            if current[row.vehicle_class].lost[row.branch] <= 1e-9:
                continue
            options = [o for donor in names if donor != row.branch
                       for o in evaluate_options(network, settings, applied[row.vehicle_class], donor, row.branch,
                                                 row.vehicle_class)]
            if round_ == 0:
                gap_options[_key(row.branch, row.vehicle_class)] = options
            candidates += [o for o in options if o.feasible and o.net_value > 0
                           and (o.method, o.donor, o.receiver, o.vehicle_class) not in used_levers]
        if not candidates:
            break
        choice = min(candidates, key=rank)
        applied[choice.vehicle_class] += adjustment_for(choice, settings)
        if choice.method in CUSTOMER_METHODS:
            used_levers.add((choice.method, choice.donor, choice.receiver, choice.vehicle_class))
        actions.append(choice)

    final = {cls: simulate_class(network, cls, settings.horizon, applied[cls]) for cls in CLASSES}

    def paths(results: dict[VehicleClass, SimResult]) -> dict[str, list[float]]:
        return {_key(name, cls): results[cls].stock[name] for cls in CLASSES for name in names}

    return Plan(actions=actions, gap_options=gap_options,
                lost_days_before=sum(sum(x.lost.values()) for x in baseline.values()),
                lost_days_after=sum(sum(x.lost.values()) for x in final.values()),
                total_net_value=sum(x.net_value for x in actions), total_cost=sum(x.cost for x in actions),
                paths_before=paths(baseline), paths_after=paths(final))


def _trucks_moved(option: Option) -> float:
    """Moved trucks plus served relocation and induced trips; a fee's base-trip change is not a truck (D9)."""
    return 0.0 if option.method in ("dropoff_fee", "nothing") else option.trucks


def branch_impact(network: Network, settings: Settings, plan: Plan) -> list[BranchImpact]:
    """Per branch: trucks in/out, local change, and credit for the value its donated trucks create elsewhere (D9)."""
    impacts = []
    for branch in (b.name for b in network.branches):
        received = [a for a in plan.actions if a.receiver == branch]
        donated = [a for a in plan.actions if a.donor == branch]
        local_days = sum(a.receiver_days for a in received) + sum(a.donor_days for a in donated)
        local_value = (sum(a.receiver_days * settings.margin[a.vehicle_class] for a in received)
                       + sum(a.donor_days * settings.margin[a.vehicle_class] for a in donated))
        credit = sum(a.receiver_days * settings.margin[a.vehicle_class] for a in donated if _trucks_moved(a) > 0)
        impacts.append(BranchImpact(branch=branch, trucks_in=sum(_trucks_moved(a) for a in received),
                                    trucks_out=sum(_trucks_moved(a) for a in donated), local_days_change=local_days,
                                    local_value_change=local_value, donor_credit=credit,
                                    scorecard_with_credit=local_value + credit))
    return impacts


def stakeholder_ledger(option: Option, settings: Settings) -> Ledger:
    """Split an option's net value by stakeholder: receiver + donor + others + RM cash - ops cost = HQ net.

    Donor credit (D9) = receiver value whenever the donor's trucks move, whatever the method; a fee moves none.
    """
    margin = settings.margin[option.vehicle_class]
    receiver, donor, other = (x * margin for x in (option.receiver_days, option.donor_days, option.other_days))
    customer = option.method in CUSTOMER_METHODS
    moves = option.method in ("drive", "haul")
    credit = receiver if _trucks_moved(option) > 0 else 0.0
    signoffs = [name for name, needed in (("donor_branch", donor < 0), ("revenue_mgmt", customer), ("fleet_ops", moves))
                if needed]
    return Ledger(hq_net=option.net_value, hq_days=option.receiver_days + option.donor_days + option.other_days,
                  receiver_value=receiver, donor_value=donor, other_value=other, donor_credit=credit,
                  donor_score_with_credit=donor + credit, rm_cash=option.gain - option.cost if customer else 0.0,
                  ops_cost=option.cost if moves else 0.0, signoffs=signoffs)


def _departures(result: SimResult, network: Network, branch: str, cls: VehicleClass) -> float:
    return sum(lane_trips(result, branch, x.dest, tier, 0) for x in network.lanes
               if x.origin == branch and x.vehicle_class == cls for tier in TIERS)


def realism_flags(option: Option, settings: Settings, network: Network) -> list[str]:
    """Fixed, number-free warnings for one option, measured against no action (D7)."""
    flags = []
    cls, receiver = option.vehicle_class, option.receiver
    if (option.feasible and option.method in ("drive", "haul", "relocation")
            and gap_kind(network.lanes, receiver, cls) == "steady drain"):
        before = simulate_class(network, cls, settings.horizon, [])
        after = simulate_class(network, cls, settings.horizon, adjustment_for(option, settings))
        if _departures(after, network, receiver, cls) > _departures(before, network, receiver, cls) + 1e-9:
            flags.append(f"feeds the drain: moved trucks leave {receiver} again as one-way rentals")
    if option.low < 0 < option.high:
        flags.append("uncertain: the result can be negative if customers respond less")
    if option.donor_days < 0:
        flags.append(f"{option.donor} serves fewer local customers")
    return flags


# --- 5. Show the decision ----------------------------------------------------------------------

def capacity_value(days: float, profit_per_day: float) -> float:
    """Rentable days recovered x profit per day (days may be negative when a donor loses rentals)."""
    _nonnegative(profit_per_day)
    return days * profit_per_day


def value_breakdown(option: Option, profit_per_day: float) -> ValueBreakdown:
    """Split an option's net value into capacity value + other gain - cost; worth doing only if net > 0."""
    days = option.receiver_days + option.donor_days + option.other_days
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
    baseline = {cls: simulate_class(network, cls, settings.horizon, []) for cls in CLASSES}
    found = []
    for key, options in plan.gap_options.items():
        branch, cls = key.split("|")
        lost = baseline[cls].lost[branch]
        found.append(Shortage(branch=branch, vehicle_class=cls, kind=gap_kind(network.lanes, branch, cls),
                              lost_days=lost, value_at_stake=capacity_value(lost, settings.margin[cls]),
                              recommended=min(options, key=rank)))
    return sorted(found, key=lambda x: (-x.value_at_stake, x.branch, x.vehicle_class))
