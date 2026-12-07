import pytest

from rebalance.economics import (add_change, branch_impact, days_recovered, discount_money, drive_cost,
                       dropoff_fee_money, evaluate_options, haul_cost, lost_rental_days, net_flow,
                       plan_greedy, ramp_change, spare_trucks, step_change, stock_path, trip_route, lever_category, gap_kind,
                       best_per_method, capacity_value, shortages, value_breakdown)
from rebalance.models import Branch, BranchStock, CLASSES, Lane, Network, Option, Settings


def network(rows, lanes=()):
    branches = [Branch(name="Dallas", lat=0, lon=0), Branch(name="Austin", lat=1, lon=1)]
    stock = [BranchStock(branch=branch, vehicle_class=cls, on_hand=hand, demand_per_day=demand)
             for branch, cls, hand, demand in rows]
    for name in ("Dallas", "Austin"):
        for cls in CLASSES:
            if not any(x.branch == name and x.vehicle_class == cls for x in stock):
                stock.append(BranchStock(branch=name, vehicle_class=cls, on_hand=10, demand_per_day=0))
    return Network(branches=branches, miles={"Dallas": {"Austin": 200}, "Austin": {"Dallas": 200}}, stock=stock, lanes=list(lanes))


def test_paths_flows_changes_and_zero_cases():
    lanes = [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=2)]
    assert net_flow(lanes, "Austin", "pickup") == 2
    assert stock_path(3, -1, 5) == [3, 2, 1, 0, 0]
    assert lost_rental_days([0, 2], 2) == 2
    assert spare_trucks([4, 3], 2, 1) == 0
    assert step_change(2, 1, 4) == [0, 2, 2, 2]
    assert ramp_change(2, 1, 4) == [0, 2, 4, 6]
    assert add_change([0, 1], [-3, 2]) == [0, 3]
    assert days_recovered([0, 0], 1, [1, 1]) == 2


@pytest.mark.parametrize("fn,args", [(stock_path, (-1, 0, 1)), (drive_cost, (-1, 1, 1)),
    (haul_cost, (1, 1, 0, 1)), (discount_money, (1, -1, 1, 1, 1)), (dropoff_fee_money, (1, 1, -1, 1, 1))])
def test_negative_or_invalid_inputs_raise(fn, args):
    with pytest.raises(ValueError):
        fn(*args)


def test_cost_and_price_money():
    assert drive_cost(200, 3, 1.8) == 1080
    assert haul_cost(200, 3, 2, 3) == 1200
    assert discount_money(10, .3, 25, 75, 5).model_dump() == {"gain": 1125.0, "cost": 1625.0}
    assert dropoff_fee_money(10, .3, 50, 75, 5).model_dump() == {"gain": 1750.0, "cost": 1125.0}


def test_worked_moves_choose_best_truck_count():
    n = network([("Dallas", "moving_truck", 4, 0), ("Austin", "moving_truck", 0, 3)])
    settings = Settings(buffer=1)
    paths = {"Dallas|moving_truck": [4] * 7, "Austin|moving_truck": [0] * 7}
    options = {x.method: x for x in evaluate_options(n, settings, paths, "Dallas", "Austin", "moving_truck")}
    assert options["drive"].trucks == 3
    assert options["drive"].net_value == pytest.approx(270)
    assert options["haul"].trucks == 2
    assert options["haul"].net_value == pytest.approx(150)


def test_infeasible_price_donor_and_late_price():
    lanes = [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=5)]
    n = network([("Dallas", "pickup", 3, 2), ("Austin", "pickup", 0, 3)], lanes)
    paths = {"Dallas|pickup": [3] * 7, "Austin|pickup": [0] * 7}
    choices = {x.method: x for x in evaluate_options(n, Settings(), paths, "Dallas", "Austin", "pickup")}
    assert not choices["discount"].feasible
    assert "would leave Dallas short" in choices["discount"].note
    late = evaluate_options(n, Settings(price_delay=7), paths, "Dallas", "Austin", "pickup")
    assert not {x.method for x in late if x.feasible} & {"discount", "dropoff_fee"}


def test_price_options_require_traffic_on_the_correct_route():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    paths = {"Dallas|pickup": [10] * 7, "Austin|pickup": [0] * 7}
    choices = {x.method: x for x in evaluate_options(n, Settings(), paths, "Dallas", "Austin", "pickup")}
    for method in ("discount", "dropoff_fee"):
        assert not choices[method].feasible
        assert choices[method].note == "no traffic on the route"


def test_plan_applies_stored_changes_and_credit():
    n = network([("Dallas", "moving_truck", 4, 0), ("Austin", "moving_truck", 0, 3)])
    plan = plan_greedy(n, Settings())
    assert plan.actions and plan.lost_days_after <= plan.lost_days_before
    action = plan.actions[0]
    assert plan.paths_after[f"{action.donor}|{action.vehicle_class}"] == add_change(
        plan.paths_before[f"{action.donor}|{action.vehicle_class}"], action.donor_change)
    donor = next(x for x in branch_impact(n, Settings(), plan) if x.branch == action.donor)
    assert donor.donor_credit == pytest.approx(action.receiver_days * Settings().margin[action.vehicle_class])


def test_no_shortages_has_empty_plan():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 10, 0)])
    assert not plan_greedy(n, Settings()).actions


def test_zero_margin_produces_no_actions():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    settings = Settings(margin={"pickup": 0, "moving_truck": 0, "box_truck": 0})
    assert not plan_greedy(n, settings).actions


def test_greedy_tie_uses_alphabetical_method_order():
    n = network([("Dallas", "pickup", 3, 0), ("Austin", "pickup", 0, 1)])
    settings = Settings(drive_per_mile=.5, haul_days=1, haul_per_mile=.5,
                        haul_capacity={"pickup": 1, "moving_truck": 1, "box_truck": 1})
    assert plan_greedy(n, settings).actions[0].method == "drive"


def test_greedy_tie_prefers_lower_cost_before_method_name():
    n = network([("Dallas", "pickup", 3, 0), ("Austin", "pickup", 0, 1)])
    settings = Settings(drive_per_mile=.75, haul_per_mile=.525,
                        haul_capacity={"pickup": 1, "moving_truck": 1, "box_truck": 1})
    assert plan_greedy(n, settings).actions[0].method == "haul"


def test_each_selected_action_keeps_its_donor_above_buffer():
    from rebalance.data import make_network
    n, settings = make_network(), Settings()
    plan, paths = plan_greedy(n, settings), plan_greedy(n, settings).paths_before
    demand = {f"{row.branch}|{row.vehicle_class}": row.demand_per_day for row in n.stock}
    for action in plan.actions:
        donor_key, receiver_key = f"{action.donor}|{action.vehicle_class}", f"{action.receiver}|{action.vehicle_class}"
        paths[donor_key] = add_change(paths[donor_key], action.donor_change)
        paths[receiver_key] = add_change(paths[receiver_key], action.receiver_change)
        assert min(paths[donor_key]) >= demand[donor_key] + settings.buffer


def test_trip_route_reverses_only_dropoff_fee():
    for method in ("drive", "haul", "discount", "nothing"):
        option = Option(method=method, donor="Dallas", receiver="Austin", vehicle_class="pickup")
        assert trip_route(option) == ("Dallas", "Austin")
    fee = Option(method="dropoff_fee", donor="Dallas", receiver="Austin", vehicle_class="pickup")
    assert trip_route(fee) == ("Austin", "Dallas")


def test_lever_category_maps_every_method_and_rejects_unknown():
    expected = {"drive": "vehicle", "haul": "vehicle", "discount": "customer",
                "dropoff_fee": "customer", "nothing": "none"}
    assert {m: lever_category(m) for m in expected} == expected
    with pytest.raises(ValueError):
        lever_category("teleport")


def test_gap_kind_negative_zero_positive_flow():
    lanes = [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=2)]
    assert gap_kind(lanes, "Austin", "pickup") == "steady drain"
    assert gap_kind(lanes, "Dallas", "pickup") == "one-off"
    assert gap_kind([], "Austin", "pickup") == "one-off"
    assert lever_category("relocation") == "customer"


def relocation(n, settings, donor_hand=10):
    paths = {"Dallas|pickup": [donor_hand] * 7, "Austin|pickup": [0] * 7}
    return next(x for x in evaluate_options(n, settings, paths, "Dallas", "Austin", "pickup") if x.method == "relocation")


def test_relocation_cost_only_on_moved_trucks():
    lanes = [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=5)]
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)], lanes)
    settings = Settings(relocation_takers=1, relocation_incentive=40)
    deal = relocation(n, settings)
    assert deal.feasible and deal.trucks == 5 and deal.gain == 0
    assert deal.cost == pytest.approx(40 * 1 * 5)  # 5 active days, 1 taker a day, paid only on moved trucks
    assert deal.receiver_change == [0, 0, 0, 1, 2, 3, 4]
    discount = next(x for x in evaluate_options(n, settings, {"Dallas|pickup": [10] * 7, "Austin|pickup": [0] * 7},
                                                "Dallas", "Austin", "pickup") if x.method == "discount")
    assert deal.cost < discount.cost  # the discount also pays riders who would travel anyway
    assert deal.low <= deal.net_value <= deal.high and deal.low < deal.high


def test_relocation_infeasible_cases():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    assert relocation(n, Settings(relocation_takers=0)).note == "no relocation takers"
    assert relocation(n, Settings(price_delay=7)).note == "too late to act this week"
    assert relocation(n, Settings(relocation_max_miles=100)).note == "too far for a relocation deal"
    short = network([("Dallas", "pickup", 3, 2), ("Austin", "pickup", 0, 3)])
    assert relocation(short, Settings(), donor_hand=3).note == "would leave Dallas short"
    for settings in (Settings(relocation_takers=0), Settings(price_delay=7), Settings(relocation_max_miles=100)):
        assert not relocation(n, settings).feasible


def test_relocation_zero_incentive_is_free_and_positive():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    deal = relocation(n, Settings(relocation_incentive=0))
    assert deal.cost == 0 and deal.net_value > 0


def test_relocation_used_once_per_route():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    plan = plan_greedy(n, Settings())
    deals = [a for a in plan.actions if a.method == "relocation"]
    assert len(deals) == 1


# --- Decision math shown in the UI -----------------------------------------------------------

def austin(cost, **kw):
    fields = dict(method="drive", donor="Dallas", receiver="Austin", vehicle_class="moving_truck", trucks=1,
                  receiver_days=5, cost=cost, net_value=5 * 75 - cost)
    fields.update(kw)
    return Option(**fields)


def test_value_breakdown_austin_worth_doing():
    b = value_breakdown(austin(300), 75)
    assert (b.days_recovered, b.capacity_value, b.cost, b.net_value, b.worth_doing) == (5, 375, 300, 75, True)


def test_value_breakdown_austin_not_worth_doing():
    b = value_breakdown(austin(500), 75)
    assert (b.net_value, b.worth_doing) == (-125, False)


def test_value_breakdown_zero_net_is_not_worth_doing():
    assert not value_breakdown(austin(375), 75).worth_doing


def test_value_breakdown_infeasible_is_not_worth_doing():
    assert not value_breakdown(austin(0, feasible=False, note="no spare trucks", net_value=0, receiver_days=0), 75).worth_doing


def test_value_breakdown_pricing_matches_engine_net():
    n = network([("Dallas", "pickup", 10, 1), ("Austin", "pickup", 0, 2)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4)])
    settings = Settings()
    paths = {f"{x.branch}|{x.vehicle_class}": stock_path(x.on_hand, net_flow(n.lanes, x.branch, x.vehicle_class), 7) for x in n.stock}
    priced = [o for o in evaluate_options(n, settings, paths, "Dallas", "Austin", "pickup") if o.feasible and o.gain]
    assert priced
    for option in priced:
        b = value_breakdown(option, settings.margin["pickup"])
        assert b.other_gain == option.gain
        assert b.net_value == pytest.approx(option.net_value, abs=1e-9)


def test_capacity_value_zero_and_negative_rate():
    assert capacity_value(0, 75) == 0
    assert capacity_value(-2, 75) == -150
    with pytest.raises(ValueError):
        capacity_value(5, -1)


def test_best_per_method_one_row_each_sorted_infeasible_last():
    options = [austin(300), austin(200, donor="Houston"), austin(0, method="haul", feasible=False, net_value=0, note="x"),
               austin(0, method="nothing", net_value=0, receiver_days=0)]
    best = best_per_method(options)
    assert [o.method for o in best] == ["drive", "nothing", "haul"]
    assert best[0].donor == "Houston"


def test_best_per_method_tie_uses_rank_and_empty():
    tie = [austin(300, donor="Waco"), austin(300, donor="Houston")]
    assert best_per_method(tie)[0].donor == "Houston"
    assert best_per_method([]) == []


def test_shortages_seed7_sorted_and_el_paso_nothing():
    from rebalance.data import make_network
    n, settings = make_network(7), Settings()
    found = shortages(n, settings, plan_greedy(n, settings))
    assert len(found) == 4
    values = [x.value_at_stake for x in found]
    assert values == sorted(values, reverse=True)
    el_paso = next(x for x in found if (x.branch, x.vehicle_class) == ("El Paso", "box_truck"))
    assert el_paso.recommended.method == "nothing"
    assert all(x.value_at_stake == x.lost_days * settings.margin[x.vehicle_class] for x in found)


def test_shortages_zero_margin_and_none():
    n = network([("Austin", "pickup", 0, 2)])
    zero = Settings(margin={"pickup": 0, "moving_truck": 0, "box_truck": 0})
    found = shortages(n, zero, plan_greedy(n, zero))
    assert [(x.branch, x.lost_days, x.value_at_stake, x.kind) for x in found] == [("Austin", 14, 0, "one-off")]
    calm = network([])
    assert shortages(calm, Settings(), plan_greedy(calm, Settings())) == []
