"""Labels and the recommendation card: every figure comes from engine values, never from model text."""
from __future__ import annotations

from rebalance.economics import trip_route
from rebalance.explain import money
from rebalance.models import Ledger, Option

METHOD = {
    "drive": "Driver transfer",
    "haul": "Carrier transfer",
    "discount": "One-way rental discount",
    "dropoff_fee": "Keep-trucks fee",
    "relocation": "Customer relocation incentive",
    "nothing": "No action",
}
TINY = 1e-9


def label(method: str) -> str:
    """User-facing name of a method."""
    return METHOD.get(method, method)


def action_label(option: Option) -> str:
    """A user-facing name for an option; fees say where trucks are being retained."""
    if option.method == "dropoff_fee":
        return f"Keep trucks in {option.receiver} fee"
    return label(option.method)


def signed(value: float) -> str:
    """Money with an explicit + for gains: +$75, -$16, $0."""
    return ("+" if value > 0 else "") + money(value)


def option_id(option: Option) -> str:
    """Stable id the agent picks from: method:donor>receiver."""
    return f"{option.method}:{option.donor}>{option.receiver}"


def headline(option: Option) -> str:
    """'Driver transfer · San Antonio → Austin'; 'No action' for nothing."""
    if option.method == "nothing":
        return label("nothing")
    return f"{action_label(option)} · {' → '.join(trip_route(option))}"


def _effect(amount: float) -> str:
    return "gains" if amount > TINY else "loses" if amount < -TINY else "—"


def ledger_rows(ledger: Ledger, option: Option) -> list[dict]:
    """One row per stakeholder; rows after HQ sum to HQ net. `amount` is the raw value, `value` its label."""
    signs = set(ledger.signoffs)
    credit = (f"credit {signed(ledger.donor_credit)} → {signed(ledger.donor_score_with_credit)} on scorecard"
              if ledger.donor_credit > TINY else "")
    parts = [("HQ (network)", ledger.hq_net, "", False),
             (f"{option.receiver} branch", ledger.receiver_value, "", False),
             (f"{option.donor} branch", ledger.donor_value, credit, "donor_branch" in signs),
             ("Other branches", ledger.other_value, "", False),
             ("Revenue mgmt", ledger.rm_cash, "", "revenue_mgmt" in signs),
             ("Fleet ops", -ledger.ops_cost, "", "fleet_ops" in signs)]
    return [{"who": who, "amount": amount, "value": signed(amount), "effect": _effect(amount), "note": note,
             "signs off": "✍️" if signs_off else ""} for who, amount, note, signs_off in parts]


def step_label(name: str, args: dict, by_id: dict[str, Option] | None = None) -> str:
    """Progress line for one agent tool call, built only from the tool name and its validated arguments."""
    by_id = by_id or {}
    if name == "option_detail" and "option_id" in args:
        chosen = by_id.get(args["option_id"])
        return f"Opening {headline(chosen) if chosen else args['option_id']}…"
    if name == "branch_state" and "branch" in args:
        return f"Checking {args['branch']} branch…"
    if name == "lane_traffic" and {"origin", "dest"} <= set(args):
        return f"Checking traffic {args['origin']} → {args['dest']}…"
    return "Checking data…"


def badge(ai_id: str | None, source: str | None, engine_id: str) -> tuple[str, str]:
    """(text, st.badge color) comparing the AI pick with the engine pick; ('', '') before any run."""
    if source is None:
        return "", ""
    if source != "ai":
        return "AI unavailable · showing engine pick", "red"
    if ai_id == "escalate":
        return "Escalate · needs a human decision", "gray"
    if ai_id == engine_id:
        return "✓ AI agrees", "green"
    return "Differs from engine", "orange"
