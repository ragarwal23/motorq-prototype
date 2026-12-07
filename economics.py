"""Pure, deterministic economic calculations for fleet rebalancing."""
from __future__ import annotations

import math
from collections import defaultdict

from models import BranchImpact, Lane, Money, Network, Option, Plan, Settings, VehicleClass


def _nonnegative(*values: float) -> None:
    if any(value < 0 for value in values):
        raise ValueError("inputs must be non-negative")


def net_flow(lanes: list[Lane], branch: str, cls: VehicleClass) -> float:
    """Daily inbound minus outbound one-way rentals."""
    return sum((lane.trips_per_day if lane.dest == branch else -lane.trips_per_day if lane.origin == branch else 0)
               for lane in lanes if lane.vehicle_class == cls)


def stock_path(on_hand: float, flow: float, horizon: int) -> list[float]:
    """Stock available at the start of each planning day."""
    _nonnegative(on_hand, horizon)
    return [max(0, on_hand + flow * day) for day in range(horizon)]


def lost_rental_days(stock: list[float], demand: float) -> float:
    _nonnegative(demand, *stock)
    return sum(max(0, demand - count) for count in stock)


def spare_trucks(stock: list[float], demand: float, buffer: int) -> int:
    _nonnegative(demand, buffer, *stock)
    return max(0, math.floor(min(stock, default=0) - demand) - buffer)


def step_change(trucks: float, from_day: int, horizon: int) -> list[float]:
    _nonnegative(abs(trucks), from_day, horizon)
    return [trucks if day >= from_day else 0 for day in range(horizon)]


def ramp_change(per_day: float, from_day: int, horizon: int) -> list[float]:
    _nonnegative(abs(per_day), from_day, horizon)
    return [per_day * (day - from_day + 1) if day >= from_day else 0 for day in range(horizon)]


def add_change(stock: list[float], change: list[float]) -> list[float]:
    if len(stock) != len(change):
        raise ValueError("stock and change must have the same length")
    return [max(0, count + delta) for count, delta in zip(stock, change)]


def days_recovered(stock: list[float], demand: float, change: list[float]) -> float:
    return lost_rental_days(stock, demand) - lost_rental_days(add_change(stock, change), demand)


def drive_cost(miles: float, trucks: float, per_mile: float) -> float:
    _nonnegative(miles, trucks, per_mile)
    return miles * trucks * per_mile


def haul_cost(miles: float, trucks: float, capacity: int, per_mile: float) -> float:
    _nonnegative(miles, trucks, capacity, per_mile)
    if capacity == 0:
        raise ValueError("capacity must be positive")
    return math.ceil(trucks / capacity) * miles * per_mile


def discount_money(baseline: float, response: float, discount: float, margin: float, active_days: int) -> Money:
    _nonnegative(baseline, response, discount, margin, active_days)
    extra = baseline * response
    return Money(gain=extra * margin * active_days, cost=discount * (baseline + extra) * active_days)


def dropoff_fee_money(baseline: float, response: float, fee: float, margin: float, active_days: int) -> Money:
    _nonnegative(baseline, response, fee, margin, active_days)
    put_off = baseline * response
    return Money(gain=fee * (baseline - put_off) * active_days, cost=put_off * margin * active_days)


def _stock(network: Network, branch: str, cls: VehicleClass):
    return next(row for row in network.stock if row.branch == branch and row.vehicle_class == cls)


def _lane(network: Network, origin: str, dest: str, cls: VehicleClass) -> float:
    return sum(x.trips_per_day for x in network.lanes if (x.origin, x.dest, x.vehicle_class) == (origin, dest, cls))


def _invalid(method: str, donor: str, receiver: str, cls: VehicleClass, miles: float, horizon: int, note: str) -> Option:
    return Option(method=method, donor=donor, receiver=receiver, vehicle_class=cls, miles=miles,
                  feasible=False, note=note, donor_change=[0] * horizon, receiver_change=[0] * horizon)


def _option(method: str, donor: str, receiver: str, cls: VehicleClass, miles: float, trucks: float,
            cost: float, donor_path: list[float], receiver_path: list[float], donor_demand: float,
            receiver_demand: float, margin: float, donor_change: list[float], receiver_change: list[float],
            settings: Settings) -> Option:
    safe = all(value >= donor_demand + settings.buffer for value in add_change(donor_path, donor_change))
    if not safe:
        return _invalid(method, donor, receiver, cls, miles, settings.horizon, f"would leave {donor} short")
    received = days_recovered(receiver_path, receiver_demand, receiver_change)
    donor_days = -days_recovered(donor_path, donor_demand, donor_change)
    net = received * margin - cost
    spread = settings.price_range * abs(net) if method in {"discount", "dropoff_fee"} else 0
    return Option(method=method, donor=donor, receiver=receiver, vehicle_class=cls, miles=miles, trucks=trucks,
                  cost=cost, gain=received * margin, receiver_days=received, donor_days=donor_days,
                  net_value=net, low=net - spread, high=net + spread, feasible=True,
                  donor_change=donor_change, receiver_change=receiver_change)


def evaluate_options(network: Network, settings: Settings, paths: dict[str, list[float]], donor: str,
                     receiver: str, cls: VehicleClass) -> list[Option]:
    """Score the best sized drive, haul and two price choices for one donor/gap."""
    key_d, key_r = f"{donor}|{cls}", f"{receiver}|{cls}"
    donor_row, receiver_row = _stock(network, donor, cls), _stock(network, receiver, cls)
    donor_path, receiver_path = paths[key_d], paths[key_r]
    miles, margin = network.miles[donor][receiver], settings.margin[cls]
    spare = spare_trucks(donor_path, donor_row.demand_per_day, settings.buffer)

    def best_move(method: str, travel: int) -> Option:
        if travel >= settings.horizon:
            return _invalid(method, donor, receiver, cls, miles, settings.horizon, "arrives after the planning window")
        if not spare:
            return _invalid(method, donor, receiver, cls, miles, settings.horizon, "no spare trucks")
        options = []
        for q in range(1, spare + 1):
            cost = drive_cost(miles, q, settings.drive_per_mile) if method == "drive" else haul_cost(miles, q, settings.haul_capacity[cls], settings.haul_per_mile)
            options.append(_option(method, donor, receiver, cls, miles, q, cost, donor_path, receiver_path,
                donor_row.demand_per_day, receiver_row.demand_per_day, margin,
                step_change(-q, 0, settings.horizon), step_change(q, travel, settings.horizon), settings))
        return max(options, key=_rank)

    drive, haul = best_move("drive", settings.drive_days), best_move("haul", settings.haul_days)
    active = max(0, settings.horizon - settings.price_delay)

    def price(method: str) -> Option:
        if not active:
            return _invalid(method, donor, receiver, cls, miles, settings.horizon, "too late to act this week")
        baseline = _lane(network, donor, receiver, cls) if method == "discount" else _lane(network, receiver, donor, cls)
        if not baseline:
            return _invalid(method, donor, receiver, cls, miles, settings.horizon, "no traffic on the route")
        shifted = baseline * settings.response
        if method == "discount":
            money = discount_money(baseline, settings.response, settings.discount, margin, active)
            dc, rc = ramp_change(-shifted, settings.price_delay, settings.horizon), ramp_change(shifted, settings.price_delay + 1, settings.horizon)
        else:
            money = dropoff_fee_money(baseline, settings.response, settings.dropoff_fee, margin, active)
            dc, rc = ramp_change(-shifted, settings.price_delay + 1, settings.horizon), ramp_change(shifted, settings.price_delay, settings.horizon)
        return _option(method, donor, receiver, cls, miles, shifted, money.cost, donor_path, receiver_path,
            donor_row.demand_per_day, receiver_row.demand_per_day, margin, dc, rc, settings)

    discount, fee = price("discount"), price("dropoff_fee")
    nothing = Option(method="nothing", donor=donor, receiver=receiver, vehicle_class=cls, miles=miles,
                     note="no action", donor_change=[0] * settings.horizon, receiver_change=[0] * settings.horizon)
    return [drive, haul, discount, fee, nothing]


def _rank(option: Option) -> tuple[float, float, str]:
    """Stable choice rule: value, then lower cost, then alphabetical method."""
    return (option.net_value if option.feasible else float("-inf"), -option.cost, "".join(chr(255 - ord(c)) for c in option.method))


def _paths(network: Network, settings: Settings) -> dict[str, list[float]]:
    return {f"{row.branch}|{row.vehicle_class}": stock_path(row.on_hand, net_flow(network.lanes, row.branch, row.vehicle_class), settings.horizon) for row in network.stock}


def plan_greedy(network: Network, settings: Settings) -> Plan:
    """Repeatedly take the best positive feasible action, capped at 100 moves."""
    before, paths = _paths(network, settings), _paths(network, settings)
    gap_options: dict[str, list[Option]] = {}
    actions: list[Option] = []
    used_prices: set[tuple[str, str, str, str]] = set()
    for round_ in range(100):
        candidates: list[Option] = []
        for row in network.stock:
            key = f"{row.branch}|{row.vehicle_class}"
            if lost_rental_days(paths[key], row.demand_per_day) <= 0:
                continue
            all_options = []
            for other in (b.name for b in network.branches if b.name != row.branch):
                opts = evaluate_options(network, settings, paths, other, row.branch, row.vehicle_class)
                for option in opts:
                    if option.method in {"discount", "dropoff_fee"} and (option.method, option.donor, option.receiver, option.vehicle_class) in used_prices:
                        option = option.model_copy(update={"feasible": False, "note": "price lever already used"})
                    all_options.append(option)
                    if option.feasible and option.net_value > 0:
                        candidates.append(option)
            if round_ == 0:
                gap_options[key] = all_options
        if not candidates:
            break
        choice = max(candidates, key=_rank)
        paths[f"{choice.donor}|{choice.vehicle_class}"] = add_change(paths[f"{choice.donor}|{choice.vehicle_class}"], choice.donor_change)
        paths[f"{choice.receiver}|{choice.vehicle_class}"] = add_change(paths[f"{choice.receiver}|{choice.vehicle_class}"], choice.receiver_change)
        if choice.method in {"discount", "dropoff_fee"}:
            used_prices.add((choice.method, choice.donor, choice.receiver, choice.vehicle_class))
        actions.append(choice)
    lost_before = sum(lost_rental_days(before[f"{r.branch}|{r.vehicle_class}"], r.demand_per_day) for r in network.stock)
    lost_after = sum(lost_rental_days(paths[f"{r.branch}|{r.vehicle_class}"], r.demand_per_day) for r in network.stock)
    return Plan(actions=actions, gap_options=gap_options, lost_days_before=lost_before, lost_days_after=lost_after,
                total_net_value=sum(x.net_value for x in actions), total_cost=sum(x.cost for x in actions),
                paths_before=before, paths_after=paths)


def branch_impact(network: Network, settings: Settings, plan: Plan) -> list[BranchImpact]:
    """Return each branch's local result and donor credit from selected actions."""
    impacts = []
    for branch in network.branches:
        inbound = outbound = local_days = local_value = credit = 0.0
        for action in plan.actions:
            margin = settings.margin[action.vehicle_class]
            if action.receiver == branch.name:
                inbound += action.trucks; local_days += action.receiver_days; local_value += action.receiver_days * margin
            if action.donor == branch.name:
                outbound += action.trucks; local_days += action.donor_days; local_value += action.donor_days * margin; credit += action.receiver_days * margin
        impacts.append(BranchImpact(branch=branch.name, trucks_in=inbound, trucks_out=outbound,
            local_days_change=local_days, local_value_change=local_value, donor_credit=credit,
            scorecard_with_credit=local_value + credit))
    return impacts
