"""Print today's recommended actions (the 11:40 gate). Run: .venv/bin/python scripts/print_plan.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rebalance.data import make_network
from rebalance.economics import plan_greedy, trip_route
from rebalance.models import Settings

plan = plan_greedy(make_network(), Settings())
for a in plan.actions:
    origin, dest = trip_route(a)
    print(f"{a.method:<12} {origin:>12} -> {dest:<12} {a.vehicle_class:<13} "
          f"trucks {a.trucks:5.1f}   net ${a.net_value:>8,.0f}   range ${a.low:,.0f}..${a.high:,.0f}   "
          f"days {a.receiver_days:+.1f} receiver {a.donor_days:+.1f} donor {a.other_days:+.1f} other days")
print(f"\nLost rental days {plan.lost_days_before:.1f} -> {plan.lost_days_after:.1f}; "
      f"net value ${plan.total_net_value:,.0f} vs doing nothing")
