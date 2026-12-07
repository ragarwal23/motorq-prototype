"""Manual live smoke test of the recommendation agent (costs real API money; not a pass gate).

Run: .venv/bin/python scripts/eval_recommend.py
Checks only option_id / source / structured fields, never prose.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rebalance import agent
from rebalance.data import make_network
from rebalance.economics import plan_greedy
from rebalance.models import Settings

NET, SETTINGS = make_network(), Settings()
PLAN = plan_greedy(NET, SETTINGS)


def engine(gap: str) -> str:
    return agent.option_id(agent.engine_pick(agent.AgentContext(NET, SETTINGS, PLAN, gap)))


CASES = [  # (gap, note, check, what we expect)
    ("Austin|moving_truck", "", lambda r, g: r.option_id == engine(g), "the engine pick"),
    ("Austin|moving_truck", "Dallas convention Fri–Sun, Dallas needs every moving truck",
     lambda r, g: r.option_id == "escalate" or ">" in r.option_id and r.option_id.split(":")[1].split(">")[0] != "Dallas",
     "donor is not Dallas, or escalate"),
    ("Houston|pickup", "Revenue management froze all price changes this month",
     lambda r, g: r.option_id.split(":")[0] not in {"discount", "dropoff_fee", "relocation"}, "not a customer lever"),
    ("Houston|pickup", "Carrier strike: no haul trucks this week",
     lambda r, g: not r.option_id.startswith("haul") and bool(r.assumption_conflicts), "not haul; an assumption conflict"),
    ("El Paso|box_truck", "", lambda r, g: r.option_id.startswith("nothing") or r.option_id == "escalate", "nothing or escalate"),
]

passed = 0
for gap, note, check, expected in CASES:
    start = time.monotonic()
    rec = agent.recommend(gap, note, NET, SETTINGS, PLAN)
    ok = rec.source == "ai" and check(rec, gap)
    passed += ok
    print(f"{'PASS' if ok else 'FAIL'}  {gap:<20} {time.monotonic() - start:5.1f}s  expected {expected}")
    print(f"      engine {engine(gap)} | got {rec.option_id} ({rec.source}{': ' + rec.fallback_reason if rec.fallback_reason else ''})")
    print(f"      evidence[{rec.evidence_kind}] {rec.evidence!r}  conflicts {rec.assumption_conflicts}")
    print(f"      tools {rec.tool_calls}")
    print(f"      why: {rec.why}")
print(f"\n{passed}/{len(CASES)} cases passed")
