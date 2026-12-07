import pytest

from rebalance.economics import (branch_impact, drive_cost, evaluate_options, haul_cost, lost_rental_days, net_flow,
                       plan_greedy, spare_trucks, trip_route, lever_category, gap_kind,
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
    assert lost_rental_days([0, 2], 2) == 2
    assert spare_trucks([4, 3], 2, 1) == 0


@pytest.mark.parametrize("fn,args", [(drive_cost, (-1, 1, 1)), (haul_cost, (1, 1, 0, 1)),
                                    (lost_rental_days, ([1], -1)), (spare_trucks, ([1], 1, -1))])
def test_negative_or_invalid_inputs_raise(fn, args):
    with pytest.raises(ValueError):
        fn(*args)


def test_move_costs():
    assert drive_cost(200, 3, 1.8) == 1080
    assert haul_cost(200, 3, 2, 3) == 1200


def test_worked_moves_choose_best_truck_count():
    n = network([("Dallas", "moving_truck", 4, 0), ("Austin", "moving_truck", 0, 3)])
    settings = Settings(buffer=1)
    options = {x.method: x for x in evaluate_options(n, settings, [], "Dallas", "Austin", "moving_truck")}
    assert options["drive"].trucks == 3
    assert options["drive"].net_value == pytest.approx(270)
    assert options["haul"].trucks == 2
    assert options["haul"].net_value == pytest.approx(150)


def test_infeasible_price_donor_and_late_price():
    lanes = [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=5)]
    n = network([("Dallas", "pickup", 30, 2), ("Austin", "pickup", 0, 30)], lanes)
    choices = {x.method: x for x in evaluate_options(n, Settings(), [], "Dallas", "Austin", "pickup")}
    assert not choices["discount"].feasible
    assert "would leave Dallas short" in choices["discount"].note
    late = evaluate_options(n, Settings(price_delay=7), [], "Dallas", "Austin", "pickup")
    assert not {x.method for x in late if x.feasible} & {"discount", "dropoff_fee"}


def test_price_options_require_traffic_on_the_correct_route():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    choices = {x.method: x for x in evaluate_options(n, Settings(), [], "Dallas", "Austin", "pickup")}
    for method in ("discount", "dropoff_fee"):
        assert not choices[method].feasible
        assert choices[method].note == "no traffic on the route"


def test_plan_applies_actions_through_the_simulator():
    from rebalance.economics import adjustment_for
    n = network([("Dallas", "moving_truck", 4, 0), ("Austin", "moving_truck", 0, 3)])
    plan = plan_greedy(n, Settings())
    assert plan.actions and plan.lost_days_after < plan.lost_days_before
    after = simulate_class(n, "moving_truck", 7, [a for x in plan.actions for a in adjustment_for(x, Settings())])
    assert plan.paths_after["Austin|moving_truck"] == after.stock["Austin"]
    assert plan.paths_before["Austin|moving_truck"] == simulate_class(n, "moving_truck", 7, []).stock["Austin"]
    assert plan.lost_days_before == pytest.approx(21)


def test_branch_impact_credits_every_donated_truck():
    plan_actions = [austin(300, trucks=2), austin(300, method="discount", donor="Waco", donor_days=-1, trucks=1.5),
                    austin(0, method="dropoff_fee", donor="Waco", trucks=3, gain=50)]
    n = three([], [])
    plan = plan_greedy(n, Settings()).model_copy(update={"actions": plan_actions})
    impact = {x.branch: x for x in branch_impact(n, Settings(), plan)}
    assert impact["Dallas"].donor_credit == pytest.approx(5 * 75)  # idle trucks still earn elsewhere
    assert impact["Waco"].donor_credit == pytest.approx(5 * 75)  # discount credited; the fee moves no truck
    assert impact["Waco"].trucks_out == 1.5  # fee base-trip changes are not trucks
    assert impact["Austin"].trucks_in == 3.5


def test_gap_options_measured_against_baseline():
    n = network([("Dallas", "moving_truck", 8, 0), ("Austin", "moving_truck", 0, 3)])
    plan = plan_greedy(n, Settings())
    assert plan.actions
    assert plan.gap_options["Austin|moving_truck"] == evaluate_options(n, Settings(), [], "Dallas", "Austin", "moving_truck")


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


def test_each_selected_action_keeps_its_donor_safe():
    from rebalance.data import make_network
    from rebalance.economics import adjustment_for
    n, settings = make_network(), Settings()
    plan = plan_greedy(n, settings)
    demand = {(row.branch, row.vehicle_class): row.demand_per_day for row in n.stock}
    applied = {cls: [] for cls in CLASSES}
    for action in plan.actions:
        if action.method in ("drive", "haul", "discount", "relocation"):
            cls = action.vehicle_class
            before = simulate_class(n, cls, settings.horizon, applied[cls]).stock[action.donor]
            after = simulate_class(n, cls, settings.horizon, applied[cls] + adjustment_for(action, settings)).stock[action.donor]
            floor = demand[(action.donor, cls)] + settings.buffer
            assert all(a >= min(b, floor) - 1e-9 for a, b in zip(after, before))
        applied[action.vehicle_class] += adjustment_for(action, settings)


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


def relocation(n, settings):
    return next(x for x in evaluate_options(n, settings, [], "Dallas", "Austin", "pickup") if x.method == "relocation")


def test_relocation_cost_only_on_moved_trucks():
    lanes = [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=5),
             Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=5)]
    n = network([("Dallas", "pickup", 30, 0), ("Austin", "pickup", 0, 3)], lanes)
    settings = Settings(relocation_takers=1, relocation_incentive=40)
    deal = relocation(n, settings)
    assert deal.feasible and deal.trucks == 5 and deal.gain == 0
    assert deal.cost == pytest.approx(40 * 1 * 5)  # 5 active days, 1 taker a day, paid only on moved trucks
    discount = next(x for x in evaluate_options(n, settings, [], "Dallas", "Austin", "pickup") if x.method == "discount")
    assert deal.cost < discount.cost  # the discount also pays riders who would travel anyway
    assert deal.low <= deal.net_value <= deal.high and deal.low < deal.high


def test_relocation_infeasible_cases():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    assert relocation(n, Settings(relocation_takers=0)).note == "no relocation takers"
    assert relocation(n, Settings(price_delay=7)).note == "too late to act this week"
    assert relocation(n, Settings(relocation_max_miles=100)).note == "too far for a relocation deal"
    short = network([("Dallas", "pickup", 3, 2), ("Austin", "pickup", 0, 3)])
    assert relocation(short, Settings()).note == "would leave Dallas short"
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


def test_value_breakdown_counts_third_party_days():
    b = value_breakdown(austin(300, other_days=-2, net_value=-75), 75)
    assert (b.days_recovered, b.net_value) == (3, -75)


def test_value_breakdown_austin_not_worth_doing():
    b = value_breakdown(austin(500), 75)
    assert (b.net_value, b.worth_doing) == (-125, False)


def test_value_breakdown_zero_net_is_not_worth_doing():
    assert not value_breakdown(austin(375), 75).worth_doing


def test_value_breakdown_infeasible_is_not_worth_doing():
    assert not value_breakdown(austin(0, feasible=False, note="no spare trucks", net_value=0, receiver_days=0), 75).worth_doing


def test_value_breakdown_pricing_matches_engine_net():
    n = network([("Dallas", "pickup", 10, 1), ("Austin", "pickup", 0, 2)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4),
                 Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=4)])
    settings = Settings()
    priced = [o for o in evaluate_options(n, settings, [], "Dallas", "Austin", "pickup") if o.feasible and o.gain]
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


# --- One-way-first simulator -----------------------------------------------------------------

from rebalance.economics import simulate_class
from rebalance.models import Adjustment


def fixture():
    """Hand-built Austin case: 2 trucks, demand 8; Dallas 30 trucks, demand 6; 6 out and 4 back a day."""
    return network([("Austin", "pickup", 2, 8), ("Dallas", "pickup", 30, 6)], [
        Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=6),
        Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=4)])


def three(rows, lanes):
    names = ("Dallas", "Austin", "Waco")
    branches = [Branch(name=x, lat=0, lon=0) for x in names]
    stock = [BranchStock(branch=b, vehicle_class=c, on_hand=h, demand_per_day=d) for b, c, h, d in rows]
    stock += [BranchStock(branch=x, vehicle_class=c, on_hand=10, demand_per_day=0) for x in names for c in CLASSES
              if not any(s.branch == x and s.vehicle_class == c for s in stock)]
    miles = {a: {b: 100 for b in names if b != a} for a in names}
    return Network(branches=branches, miles=miles, stock=stock, lanes=list(lanes))


def test_simulate_one_way_first_on_fixture():
    result = simulate_class(fixture(), "pickup", 4, [])
    assert result.stock["Austin"] == [2, 4, 4, 4]
    assert result.trips["Austin|Dallas"]["base"] == [2, 4, 4, 4]
    assert result.lost["Austin"] == pytest.approx(42)
    assert result.served["Austin"] == pytest.approx(14)  # one-way only; no local rentals served
    assert result.served["Dallas"] == pytest.approx(4 * (4 + 6))


def test_simulate_move_out_before_one_way():
    n = network([("Austin", "pickup", 1, 0), ("Dallas", "pickup", 0, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=6)])
    move = Adjustment(kind="move", origin="Austin", dest="Dallas", amount=1, from_day=0, arrive_day=2)
    result = simulate_class(n, "pickup", 3, [move])
    assert result.trips["Austin|Dallas"]["base"] == [0, 0, 0]
    assert result.stock["Dallas"] == [0, 0, 1]


def test_simulate_tiers_base_before_induced_before_relocation():
    n = network([("Austin", "pickup", 3, 0), ("Dallas", "pickup", 0, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=2)])
    result = simulate_class(n, "pickup", 1, [
        Adjustment(kind="scale", origin="Austin", dest="Dallas", amount=1.5),
        Adjustment(kind="extra", origin="Austin", dest="Dallas", amount=2)])
    trips = result.trips["Austin|Dallas"]
    assert (trips["base"], trips["induced"], trips["relocation"]) == ([2], [1], [0])
    assert result.served["Austin"] == 3  # relocation riders are not rental days


def test_simulate_fee_shrinks_base_demand():
    n = network([("Austin", "pickup", 10, 0), ("Dallas", "pickup", 0, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4)])
    result = simulate_class(n, "pickup", 2, [Adjustment(kind="scale", origin="Austin", dest="Dallas", amount=.5, from_day=1)])
    assert result.trips["Austin|Dallas"]["base"] == [4, 2]
    assert result.lost["Austin"] == 0  # customers put off by a fee are not lost rentals of the branch


def test_simulate_splits_capped_origin_across_lanes():
    n = three([("Austin", "pickup", 3, 0)], [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4),
                                              Lane(origin="Austin", dest="Waco", vehicle_class="pickup", trips_per_day=2)])
    result = simulate_class(n, "pickup", 1, [])
    assert result.trips["Austin|Dallas"]["base"] == [2]
    assert result.trips["Austin|Waco"]["base"] == [1]


def test_simulate_exact_stock_for_one_way_demand():
    n = network([("Austin", "pickup", 6, 1), ("Dallas", "pickup", 0, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=6)])
    result = simulate_class(n, "pickup", 2, [])
    assert result.trips["Austin|Dallas"]["base"] == [6, 0]
    assert result.lost["Austin"] == pytest.approx(1 + 7)


def test_simulate_arrivals_next_morning():
    result = simulate_class(fixture(), "pickup", 2, [])
    assert result.stock["Dallas"] == [30, 30 - 4 + 2]


def test_simulate_zero_stock_and_horizon_one():
    n = network([("Austin", "pickup", 0, 8), ("Dallas", "pickup", 0, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=6)])
    result = simulate_class(n, "pickup", 1, [])
    assert result.stock["Austin"] == [0]
    assert result.lost["Austin"] == 14


def test_simulate_rejects_negative():
    with pytest.raises(ValueError):
        simulate_class(fixture(), "pickup", 0, [])
    with pytest.raises(ValueError):
        simulate_class(fixture(), "pickup", 2, [Adjustment(kind="move", origin="Austin", dest="Dallas", amount=-1)])
    with pytest.raises(ValueError):
        simulate_class(fixture(), "pickup", 2, [Adjustment(kind="move", origin="Austin", dest="Nowhere", amount=1)])


def test_adjustment_for_each_method():
    from rebalance.economics import adjustment_for
    s = Settings(drive_days=1, haul_days=2, response=.3, price_delay=2, relocation_takers=1.5)
    opt = lambda method, trucks=0: Option(method=method, donor="Dallas", receiver="Austin", vehicle_class="pickup", trucks=trucks)
    as_tuple = lambda method, **kw: [(a.kind, a.origin, a.dest, a.amount, a.from_day, a.arrive_day)
                                     for a in adjustment_for(opt(method, 3), s, **kw)]
    assert as_tuple("drive") == [("move", "Dallas", "Austin", 3, 0, 1)]
    assert as_tuple("haul") == [("move", "Dallas", "Austin", 3, 0, 2)]
    assert as_tuple("discount") == [("scale", "Dallas", "Austin", 1.3, 2, 0)]
    assert as_tuple("dropoff_fee") == [("scale", "Austin", "Dallas", .7, 2, 0)]
    assert as_tuple("relocation") == [("extra", "Dallas", "Austin", 1.5, 2, 0)]
    assert as_tuple("discount", response=.5) == [("scale", "Dallas", "Austin", 1.5, 2, 0)]


def test_adjustment_for_nothing_is_empty():
    from rebalance.economics import adjustment_for
    assert adjustment_for(Option(method="nothing", donor="Dallas", receiver="Austin", vehicle_class="pickup"), Settings()) == []


def test_lane_trips_sums_one_tier_from_a_day():
    from rebalance.economics import lane_trips
    result = simulate_class(fixture(), "pickup", 4, [])
    assert lane_trips(result, "Austin", "Dallas", "base", 1) == 12
    assert lane_trips(result, "Austin", "Dallas", "induced", 0) == 0
    assert lane_trips(result, "Waco", "Dallas", "base", 0) == 0


def options_for(n, settings=None, donor="Dallas", receiver="Austin", cls="pickup", applied=()):
    return {x.method: x for x in evaluate_options(n, settings or Settings(), list(applied), donor, receiver, cls)}


def test_fee_on_empty_origin_has_no_effect_and_is_infeasible():
    n = network([("Austin", "pickup", 0, 8), ("Dallas", "pickup", 30, 6)], fixture().lanes)
    fee = options_for(n)["dropoff_fee"]
    assert not fee.feasible
    assert fee.note == "no effect on Austin: no trucks to keep"
    assert fee.receiver_days == 0


def test_fee_revenue_on_served_base_trips_only():
    n = network([("Austin", "pickup", 6, 5), ("Dallas", "pickup", 30, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4),
                 Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=3)])
    fee = options_for(n)["dropoff_fee"]
    assert fee.feasible and fee.receiver_days > 0
    assert fee.gain == pytest.approx(50 * 4 * .7 * 5)  # charged on trips that still go, from the start day
    assert fee.net_value == pytest.approx((fee.receiver_days + fee.donor_days + fee.other_days) * 45 + fee.gain - fee.cost)


def test_discount_paid_on_served_trips():
    n = network([("Austin", "pickup", 0, 3), ("Dallas", "pickup", 30, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4),
                 Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=4)])
    discount = options_for(n)["discount"]
    assert discount.feasible
    assert discount.cost == pytest.approx(25 * 4 * 1.3 * 5)  # base and induced trips, from the start day
    assert discount.trucks == pytest.approx(4 * .3 * 5)  # induced trips only


def test_relocation_incentive_on_served_relocation_only():
    n = network([("Dallas", "pickup", 3, 0), ("Austin", "pickup", 0, 3)])
    deal = options_for(n, Settings(buffer=0))["relocation"]
    assert deal.feasible
    assert deal.trucks == 3 and deal.cost == pytest.approx(3 * 40)  # Dallas runs out after three riders


def test_net_value_includes_third_party_days():
    n = three([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 1), ("Waco", "pickup", 0, 5)],
              [Lane(origin="Austin", dest="Waco", vehicle_class="pickup", trips_per_day=2)])
    drive = options_for(n)["drive"]
    assert drive.other_days > 0
    assert drive.net_value == pytest.approx((drive.receiver_days + drive.donor_days + drive.other_days) * 45 - drive.cost)


def test_donor_safe_never_below_buffer():
    n = network([("Dallas", "pickup", 5, 3), ("Austin", "pickup", 0, 3)])
    drive = options_for(n)["drive"]
    assert drive.trucks == 1  # spare = 5 - 3 - buffer 1


def test_donor_safe_already_short_not_worse():
    n = network([("Dallas", "pickup", 2, 3), ("Austin", "pickup", 0, 3)],
                [Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=1),
                 Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=1)])
    found = options_for(n)
    for method in ("drive", "discount", "relocation"):
        assert not found[method].feasible


def test_move_arriving_at_horizon_is_infeasible():
    n = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    found = options_for(n, Settings(horizon=2, haul_days=2))
    assert found["haul"].note == "arrives after the planning window"
    assert found["drive"].feasible


def test_response_zero_and_one():
    n = network([("Austin", "pickup", 0, 3), ("Dallas", "pickup", 30, 0)],
                [Lane(origin="Austin", dest="Dallas", vehicle_class="pickup", trips_per_day=4),
                 Lane(origin="Dallas", dest="Austin", vehicle_class="pickup", trips_per_day=4)])
    assert not options_for(n, Settings(response=0))["discount"].feasible
    full = options_for(n, Settings(response=1, price_range=0))["discount"]
    assert full.feasible and full.low == full.high == full.net_value


def test_buffer_zero_allows_all_spare():
    n = network([("Dallas", "pickup", 4, 0), ("Austin", "pickup", 0, 9)])
    assert options_for(n, Settings(buffer=0, drive_per_mile=.1))["drive"].trucks == 4


# --- Stakeholder ledger + realism flags ------------------------------------------------------

def test_ledger_sums_to_hq_net():
    from rebalance.data import make_network
    from rebalance.economics import stakeholder_ledger
    n, settings = make_network(), Settings()
    options = [o for group in plan_greedy(n, settings).gap_options.values() for o in group if o.feasible]
    assert {o.method for o in options} >= {"drive", "haul", "discount", "dropoff_fee", "relocation", "nothing"}
    for o in options:
        led = stakeholder_ledger(o, settings)
        assert led.receiver_value + led.donor_value + led.other_value + led.rm_cash - led.ops_cost == pytest.approx(led.hq_net)
        assert led.hq_net == pytest.approx(o.net_value)


def test_ledger_nothing_all_zero():
    from rebalance.economics import stakeholder_ledger
    led = stakeholder_ledger(austin(0, method="nothing", receiver_days=0, net_value=0), Settings())
    assert (led.hq_net, led.receiver_value, led.donor_value, led.donor_credit, led.rm_cash, led.ops_cost, led.signoffs) == \
        (0, 0, 0, 0, 0, 0, [])


def test_ledger_donor_credit_offsets_loss():
    from rebalance.economics import stakeholder_ledger
    led = stakeholder_ledger(austin(300, donor_days=-2, net_value=3 * 75 - 300), Settings())
    assert (led.receiver_value, led.donor_value, led.donor_credit, led.donor_score_with_credit) == (375, -150, 375, 225)
    assert led.ops_cost == 300 and led.rm_cash == 0
    assert led.signoffs == ["donor_branch", "fleet_ops"]


def test_ledger_discount_donor_gets_credit():
    from rebalance.economics import stakeholder_ledger
    led = stakeholder_ledger(austin(100, method="discount", donor_days=-1, net_value=4 * 75 - 100), Settings())
    assert led.donor_credit == 375 and led.rm_cash == -100 and led.ops_cost == 0
    assert led.signoffs == ["donor_branch", "revenue_mgmt"]


def test_ledger_idle_donor_still_gets_credit():
    from rebalance.economics import stakeholder_ledger
    led = stakeholder_ledger(austin(300), Settings())
    assert (led.donor_value, led.donor_credit, led.donor_score_with_credit) == (0, 375, 375)
    assert led.signoffs == ["fleet_ops"]  # credit alone needs no donor sign-off


def test_ledger_signoffs_by_method():
    from rebalance.economics import stakeholder_ledger
    fee = stakeholder_ledger(austin(0, method="dropoff_fee", gain=200, net_value=575), Settings())
    assert fee.signoffs == ["revenue_mgmt"] and fee.rm_cash == 200 and fee.donor_credit == 0
    assert stakeholder_ledger(austin(300, method="haul"), Settings()).signoffs == ["fleet_ops"]


def test_realism_flag_feeds_drain():
    from rebalance.economics import realism_flags
    drive = options_for(fixture(), receiver="Austin", donor="Dallas")["drive"]
    assert "feeds the drain: moved trucks leave Austin again as one-way rentals" in realism_flags(drive, Settings(), fixture())
    calm = network([("Dallas", "pickup", 10, 0), ("Austin", "pickup", 0, 3)])
    assert realism_flags(options_for(calm)["drive"], Settings(), calm) == []


def test_realism_flag_range_crosses_zero():
    from rebalance.economics import realism_flags
    n = network([])
    assert realism_flags(austin(0, low=-1, high=1), Settings(), n) == ["uncertain: the result can be negative if customers respond less"]
    assert realism_flags(austin(0, low=0, high=1), Settings(), n) == []


def test_realism_flag_donor_serves_fewer():
    from rebalance.economics import realism_flags
    assert realism_flags(austin(0, donor_days=-1), Settings(), network([])) == ["Dallas serves fewer local customers"]


def test_flags_have_no_digits():
    from rebalance.data import make_network
    from rebalance.economics import realism_flags
    n, settings = make_network(), Settings()
    flags = [f for group in plan_greedy(n, settings).gap_options.values() for o in group for f in realism_flags(o, settings, n)]
    assert flags and not any(ch.isdigit() for f in flags for ch in f)
