from pydantic import ValidationError
import pytest

from rebalance.data import make_network
from rebalance.economics import gap_kind, plan_greedy, rank
from rebalance.models import Branch, BranchStock, Network, Settings


def test_network_is_deterministic_and_complete():
    assert make_network().model_dump() == make_network().model_dump()
    assert len(make_network().stock) == 21


def test_invalid_stock_and_network_rejected():
    with pytest.raises(ValidationError):
        BranchStock(branch="x", vehicle_class="pickup", on_hand=-1, demand_per_day=0)
    with pytest.raises(ValidationError):
        Network(branches=[Branch(name="A", lat=0, lon=0)], miles={"A": {}}, stock=[], lanes=[])


def test_settings_reject_invalid_economic_inputs():
    with pytest.raises(ValidationError):
        Settings(margin={"pickup": -1, "moving_truck": 75, "box_truck": 95})
    with pytest.raises(ValidationError):
        Settings(haul_capacity={"pickup": 0, "moving_truck": 2, "box_truck": 2})


def test_demo_shows_every_option():
    plan = plan_greedy(make_network(), Settings())
    winners = {min(options, key=rank).method for options in plan.gap_options.values()}
    assert {"drive", "haul", "nothing"} <= winners
    assert winners & {"discount", "dropoff_fee", "relocation"}
    assert not any(action.donor == "Waco" and action.receiver == "Austin" for action in plan.actions)
    assert {"discount", "dropoff_fee"} & {action.method for action in plan.actions}
    assert not any(action.receiver == "El Paso" for action in plan.actions)


def test_demo_has_no_phantom_austin_fee():
    """Alone, a fee can't keep trucks Austin doesn't have; in the plan it only follows a move into Austin."""
    plan = plan_greedy(make_network(), Settings())
    fee = next(o for o in plan.gap_options["Austin|moving_truck"] if o.method == "dropoff_fee" and o.donor == "Dallas")
    assert not fee.feasible and fee.note == "no effect on Austin: no trucks to keep"
    fees = [i for i, a in enumerate(plan.actions) if a.method == "dropoff_fee" and a.receiver == "Austin"]
    for i in fees:
        assert any(a.receiver == "Austin" and a.method != "dropoff_fee" for a in plan.actions[:i])
        assert plan.actions[i].receiver_days > 0


def test_demo_plan_is_not_empty():
    plan = plan_greedy(make_network(), Settings())
    assert plan.actions and plan.total_net_value > 0
    assert plan.lost_days_after < plan.lost_days_before


def test_demo_has_steady_drains():
    lanes = make_network().lanes
    for branch, cls in (("Austin", "moving_truck"), ("Fort Worth", "moving_truck"), ("Houston", "pickup")):
        assert gap_kind(lanes, branch, cls) == "steady drain"


def test_print_plan_shows_third_party_days():
    import subprocess, sys
    from pathlib import Path
    script = Path(__file__).parents[1] / "scripts" / "print_plan.py"
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=True).stdout
    assert all("other days" in line for line in out.splitlines()[:-2] if line.strip())
