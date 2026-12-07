import pytest

from economics import (add_change, branch_impact, days_recovered, discount_money, drive_cost,
                       dropoff_fee_money, evaluate_options, haul_cost, lost_rental_days, net_flow,
                       plan_greedy, ramp_change, spare_trucks, step_change, stock_path)
from models import Branch, BranchStock, CLASSES, Lane, Network, Settings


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
