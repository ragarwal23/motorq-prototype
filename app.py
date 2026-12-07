"""Shortage-first rebalancing screen: see the gaps, pick a decision, read its math."""
from __future__ import annotations

import time

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st
from pydantic import ValidationError

from rebalance import agent
from rebalance.data import make_network
from rebalance.economics import (best_per_method, branch_impact, lever_category, plan_greedy, rank, realism_flags,
                                 shortages, stakeholder_ledger, trip_route, value_breakdown)
from rebalance.explain import money, money_range
from rebalance.models import CLASSES, Settings
from rebalance.ui_card import action_label, label, option_id, render_recommendation, signed, step_label

st.set_page_config(page_title="Motorq · Fleet rebalance", layout="wide")
HIGHLIGHT, AI_TINT = "background-color: #e3f2e1", "background-color: #e3eefa"


@st.cache_data
def network(seed: int):
    return make_network(seed)


def lever_label(method: str) -> str:
    return {"vehicle": "Vehicle move", "customer": "Customer behaviour", "none": "No action"}[lever_category(method)]


def cls_name(cls: str) -> str:
    return cls.replace("_", " ")


SIGNOFF = {"donor_branch": "donor branch", "revenue_mgmt": "revenue mgmt", "fleet_ops": "fleet ops"}


def scorecard_rows(impacts):
    return [{"Branch": x.branch, "Trucks in": f"{x.trucks_in:.1f}", "Trucks out": f"{x.trucks_out:.1f}",
             "Local rental days": f"{x.local_days_change:+.1f}", "Local value": signed(x.local_value_change),
             "Donor credit": signed(x.donor_credit), "Score with credit": signed(x.scorecard_with_credit)}
            for x in impacts]


def option_rows(options, recommended=None, ai_id=None):
    return [{"recommended": "★" if x == recommended else "", "AI": "🤖" if option_id(x) == ai_id else "",
             "method": action_label(x), "lever": lever_label(x.method),
             "route": " → ".join(trip_route(x)) if x.method != "nothing" else "—", "trucks": f"{x.trucks:.1f}",
             "net value": signed(x.net_value), "cost": money(x.cost), "range": money_range(x.low, x.high),
             "feasible": x.feasible, "reason": x.note,
             "flags": "; ".join(realism_flags(x, settings, net)) if x.feasible else "",
             "who signs off": ", ".join(SIGNOFF[s] for s in stakeholder_ledger(x, settings).signoffs) if x.feasible else ""}
            for x in options]


def highlight(frame: pd.DataFrame):
    tint = lambda row: HIGHLIGHT if row["recommended"] == "★" else AI_TINT if row["AI"] == "🤖" else ""
    return frame.style.apply(lambda row: [tint(row)] * len(row), axis=1)


def picked(event, size: int, default: int = 0) -> int:
    rows = event.selection.rows if event else []
    return rows[0] if rows and rows[0] < size else default


with st.sidebar:
    st.header("Scenario")
    seed = st.number_input("Seed", min_value=0, value=7, step=1)
    st.subheader("Planning")
    horizon = st.number_input("Horizon (days)", min_value=0, value=7)
    buffer = st.number_input("Buffer (trucks)", min_value=-1, value=1)
    st.subheader("Profit per day")
    margin = {cls: st.number_input(cls.replace("_", " ").title(), min_value=0.0, value=value)
              for cls, value in (("pickup", 45.0), ("moving_truck", 75.0), ("box_truck", 95.0))}
    st.subheader("Moving")
    drive_per_mile = st.number_input("Drive $/mi", min_value=0.0, value=1.8)
    drive_days = st.number_input("Drive days", min_value=0, value=1)
    haul_per_mile = st.number_input("Haul $/mi", min_value=0.0, value=3.0)
    haul_days = st.number_input("Haul days", min_value=0, value=2)
    st.subheader("Pricing")
    discount = st.number_input("One-way discount ($)", min_value=0.0, value=25.0,
                               help="Discount offered to customers who take a truck toward a short branch.")
    dropoff_fee = st.number_input("Keep-trucks fee ($)", min_value=0.0, value=50.0,
                                  help="Extra fee on one-way rentals that would take trucks away from a short branch.")
    response = st.slider("Customer response", 0.0, 1.0, 0.30)
    price_delay = st.number_input("Price delay", min_value=0, value=2)
    price_range = st.slider("Response range", 0.0, 1.0, 0.50)
    st.subheader("Relocation deals")
    relocation_takers = st.number_input("Takers per day", min_value=0.0, value=1.0)
    relocation_incentive = st.number_input("Incentive per truck", min_value=0.0, value=40.0)
    relocation_max_miles = st.number_input("Max miles", min_value=0.0, value=300.0)

try:
    settings = Settings(horizon=horizon, buffer=buffer, margin=margin, drive_per_mile=drive_per_mile,
        drive_days=drive_days, haul_per_mile=haul_per_mile, haul_days=haul_days, discount=discount,
        dropoff_fee=dropoff_fee, response=response, price_delay=price_delay, price_range=price_range,
        relocation_takers=relocation_takers, relocation_incentive=relocation_incentive,
        relocation_max_miles=relocation_max_miles)
except ValidationError as exc:
    field = ".".join(str(x) for x in exc.errors()[0]["loc"])
    st.error(f"Please correct {field}: {exc.errors()[0]['msg']}")
    st.stop()

net = network(int(seed))
plan = plan_greedy(net, settings)
impacts = branch_impact(net, settings, plan)
gaps = shortages(net, settings, plan)

a, b, c, d = st.columns(4)
a.metric("Net value vs doing nothing", money(plan.total_net_value))
b.metric("Lost rental days", f"{plan.lost_days_before:.1f} → {plan.lost_days_after:.1f}")
c.metric("Actions", len(plan.actions))
d.metric("Cost of actions", money(plan.total_cost))
if not plan.actions:
    st.info("Nothing to fix today")

st.subheader("1 · Where are the shortages?")
left, right = st.columns((3, 2))
with left:
    st.caption("Click a shortage to see the decisions for it.")
    short_frame = pd.DataFrame([{"branch": x.branch, "truck type": cls_name(x.vehicle_class), "kind": x.kind,
                                 "lost days": round(x.lost_days, 1), "at stake": money(x.value_at_stake),
                                 "recommended": label(x.recommended.method), "net": signed(x.recommended.net_value)}
                                for x in gaps], columns=["branch", "truck type", "kind", "lost days", "at stake", "recommended", "net"])
    short_event = st.dataframe(short_frame, hide_index=True, use_container_width=True, key="t_short",
                               on_select="rerun", selection_mode="single-row")
with right:
    by_branch = {}
    for x in gaps:
        by_branch.setdefault(x.branch, []).append(f"{cls_name(x.vehicle_class)} short {x.lost_days:.1f} days")
    coords = {x.name: (x.lon, x.lat) for x in net.branches}
    dots = [{"name": x.name, "lon": x.lon, "lat": x.lat, "color": [214, 69, 65] if x.name in by_branch else [144, 144, 144],
             "tip": f"{x.name} · " + ("; ".join(by_branch[x.name]) if x.name in by_branch else "no shortage")}
            for x in net.branches]
    arcs = [{"source": coords[trip_route(x)[0]], "target": coords[trip_route(x)[1]],
             "tip": f"{action_label(x)} · {' → '.join(trip_route(x))} · {x.trucks:.1f} trucks · {signed(x.net_value)}"}
            for x in plan.actions]
    st.pydeck_chart(pdk.Deck(map_style="light", tooltip={"text": "{tip}"},
        initial_view_state=pdk.ViewState(latitude=31.0, longitude=-100.8, zoom=4.7), layers=[
        pdk.Layer("ArcLayer", arcs, id="actions", get_source_position="source", get_target_position="target",
                  get_width=4, get_source_color=[42, 33, 27], get_target_color=[42, 120, 60], pickable=True),
        pdk.Layer("ScatterplotLayer", dots, id="branches", get_position="[lon, lat]", get_fill_color="color",
                  get_radius=18000, pickable=True),
        pdk.Layer("TextLayer", dots, id="labels", get_position="[lon, lat]", get_text="name", get_size=12,
                  get_color=[40, 40, 40], get_pixel_offset=[0, -14])]), height=320)
    st.caption("Red = short. Arcs = planned actions. Hover for details.")

if gaps:
    gap = gaps[picked(short_event, len(gaps))]
    key = f"{gap.branch}|{gap.vehicle_class}"
    ss, by_id = st.session_state, agent.choices(agent.AgentContext(net, settings, plan, key))
    for name in ("recs", "focus", "focus_rows"):
        ss.setdefault(name, {})
    note_key = f"note_{key}"
    cache_key = (int(seed), key, ss.get(note_key, ""), settings.model_dump_json())
    rec = ss.recs.get(cache_key)
    ai = by_id.get(rec.option_id) if rec else None
    if key in ss.focus and (rec is None or ss.focus[key] != rec.option_id):
        del ss.focus[key]  # the note or settings changed: that AI pick no longer applies
    options = best_per_method(plan.gap_options[key])
    options += [ai] if ai is not None and ai not in options else []
    st.subheader(f"2 · Decisions for {gap.branch} · {cls_name(gap.vehicle_class)} ({gap.kind})")
    st.caption("Best option of each kind, values if done alone. ★ = recommended (highest net value). "
               "Click one to see its math.")
    decision_event = st.dataframe(highlight(pd.DataFrame(option_rows(options, gap.recommended, rec and rec.option_id))), hide_index=True,
                                  use_container_width=True, key=f"t_dec_{key}", on_select="rerun",
                                  selection_mode="single-row")
    with st.expander(f"All {len(plan.gap_options[key])} options"):
        everything = sorted(plan.gap_options[key], key=rank)
        st.dataframe(highlight(pd.DataFrame(option_rows(everything, gap.recommended))), hide_index=True,
                     use_container_width=True)
    rows_now = list(decision_event.selection.rows) if decision_event else []
    if key in ss.focus:  # an AI pick shows in section 3 until the user clicks another row
        if ss.focus_rows.get(key) is None:
            ss.focus_rows[key] = rows_now
        elif rows_now != ss.focus_rows[key]:
            del ss.focus[key]
    choice = by_id[ss.focus[key]] if key in ss.focus else options[picked(decision_event, len(options))]

    st.subheader(f"3 · The math: {action_label(choice)}" + (f" · {' → '.join(trip_route(choice))}" if choice.method != "nothing" else ""))
    if not choice.feasible:
        st.text(f"Not possible: {choice.note}")
    elif choice.method == "nothing":
        st.text("Doing nothing: $0 cost, $0 recovered.")
        st.text("✅ Doing nothing is best: every action costs more than it recovers." if choice == gap.recommended
                else "❌ Not the best choice: another action is worth more than doing nothing.")
    else:
        br = value_breakdown(choice, settings.margin[choice.vehicle_class])
        lines = [f"  Rental days recovered  {br.days_recovered:>10.2f}   ({choice.receiver} {choice.receiver_days:+.2f}, "
                 f"{choice.donor} {choice.donor_days:+.2f})",
                 f"× profit per day        {money(br.profit_per_day):>10}   ({cls_name(choice.vehicle_class)})",
                 f"= capacity value        {money(br.capacity_value):>10}"]
        if br.other_gain:
            lines.append(f"+ other gain            {money(br.other_gain):>10}   (fee revenue)")
        lines += [f"− cost                  {money(br.cost):>10}",
                  f"= net value             {signed(br.net_value):>10}   " + ("✅ Worth doing" if br.worth_doing else "❌ Not worth it")]
        if money(choice.low) != money(choice.high):
            lines.append(f"  range if customer response varies: {money_range(choice.low, choice.high)}")
        st.code("\n".join(lines), language=None)

    st.subheader("4 · Recommendation")
    with st.form(f"f_{key}", border=False):
        st.text_area("This week's context (optional)", key=note_key, height=80,
                     placeholder="e.g. Dallas has a convention Fri–Sun; RM froze fee changes this month")
        go = st.form_submit_button("Ask AI", type="primary")
    if go and rec is None:
        with st.status("Asking the AI…", expanded=True) as box:
            start = time.monotonic()
            rec = agent.recommend(key, ss.get(note_key, ""), net, settings, plan,
                                  on_step=lambda name, args: box.write(step_label(name, args, by_id)))
            ok = rec.source == "ai"
            box.update(label=f"AI checked {len(rec.tool_calls)} data sources · {time.monotonic() - start:.0f} s" if ok
                       else f"AI unavailable: {rec.fallback_reason}", state="complete" if ok else "error", expanded=not ok)
        if ok:
            ss.recs[cache_key] = rec
            if rec.option_id in by_id:
                ss.focus[key], ss.focus_rows[key] = rec.option_id, None
            st.rerun()
    render_recommendation(gap.recommended, by_id.get(rec.option_id) if rec else None, rec, settings)

st.divider()
tabs = st.tabs(["Full plan", "Branch scorecard", "Truck counts"])
with tabs[0]:
    st.dataframe(pd.DataFrame(option_rows(plan.actions)).drop(columns=["recommended", "AI"]),
                 hide_index=True, use_container_width=True)
with tabs[1]:
    st.dataframe(pd.DataFrame(scorecard_rows(impacts)), hide_index=True, use_container_width=True)
with tabs[2]:
    branch = st.selectbox("Branch", [x.name for x in net.branches])
    cls = st.selectbox("Vehicle class", CLASSES, format_func=lambda x: x.replace("_", " "))
    demand = next(x.demand_per_day for x in net.stock if x.branch == branch and x.vehicle_class == cls)
    chart_data = pd.DataFrame({"day": list(range(settings.horizon)) * 3, "trucks": plan.paths_before[f"{branch}|{cls}"] + plan.paths_after[f"{branch}|{cls}"] + [demand] * settings.horizon, "series": ["before"] * settings.horizon + ["after"] * settings.horizon + ["demand"] * settings.horizon})
    st.altair_chart(alt.Chart(chart_data).mark_line().encode(x="day:Q", y="trucks:Q", tooltip=["day", "trucks", "series"],
        color=alt.Color("series:N", scale=alt.Scale(domain=["before", "after", "demand"], range=["#1c1c1c", "#f59958", "#c1b2a2"])),
        strokeDash=alt.condition(alt.datum.series == "demand", alt.value([6, 4]), alt.value([1, 0]))), use_container_width=True)
