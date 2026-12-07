"""Labels and the recommendation card: every figure comes from engine values, never from model text."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from rebalance.agent import option_id  # one id format for the agent and the screen
from rebalance.economics import stakeholder_ledger, trip_route
from rebalance.explain import money, money_range
from rebalance.models import Ledger, Option, Recommendation, Settings

METHOD = {"drive": "Driver transfer", "haul": "Carrier transfer", "discount": "One-way rental discount",
          "dropoff_fee": "Keep-trucks fee", "relocation": "Customer relocation incentive", "nothing": "No action"}
TINY = 1e-9
GAIN, LOSS = "color: #1a7f37", "color: #c62828"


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


def _pick_card(title: str, option: Option) -> None:
    st.caption(title)
    st.markdown(f"**{headline(option)}**")
    st.metric("Net value if done alone", signed(option.net_value))
    if money(option.low) != money(option.high):
        st.caption(f"Range if customers respond differently: {money_range(option.low, option.high)}")


def render_recommendation(engine: Option, ai: Option | None, rec: Recommendation | None, settings: Settings) -> None:
    """Engine pick | AI pick, then the code-built ledger and the AI's checked evidence. Draws only."""
    text, color = badge(rec.option_id if rec else None, rec.source if rec else None, option_id(engine))
    left, right = st.columns(2)
    with left.container(border=True):
        _pick_card("Engine pick", engine)
    with right.container(border=True):
        if rec is None:
            st.caption("AI pick")
            st.markdown("Add this week's context and press **Ask AI** to check the engine's pick against it.")
        else:
            st.badge(text, color=color)
            if ai is not None and ai != engine and rec.source == "ai":
                _pick_card("AI pick", ai)
            st.markdown(rec.why)
            ok = rec.source == "ai"
            st.caption(f"AI ✓ checked {len(rec.tool_calls)} data sources" if ok else f"Engine pick: {rec.fallback_reason}")
    shown = ai if ai is not None and rec is not None and rec.source == "ai" else engine
    st.caption(f"Who gains, who loses: {headline(shown)}")
    rows = pd.DataFrame(ledger_rows(stakeholder_ledger(shown, settings), shown)).drop(columns="amount")
    st.dataframe(rows.style.map(lambda v: GAIN if v[0] == "+" else LOSS if v[0] == "-" else "", subset=["value"]), hide_index=True, width="stretch")
    if rec is not None and rec.source == "ai":
        if rec.evidence_kind == "context":
            st.info(f"Based on your note: “{rec.evidence}”")
        elif rec.evidence_kind == "flag":
            st.info(f"Based on flag: {rec.evidence}")
        for conflict in rec.assumption_conflicts:
            st.warning(f"Assumption conflict · {conflict}")
        if rec.concerns:
            st.markdown("\n".join(f"- {c}" for c in rec.concerns))
    if rec is not None and rec.tool_calls:
        with st.expander("Data the AI checked"):
            st.markdown("\n".join(f"- `{c}`" for c in rec.tool_calls))
