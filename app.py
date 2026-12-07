"""Interactive rebalancing plan screen."""
from __future__ import annotations

import json

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st
from pydantic import ValidationError

from rebalance.data import make_network
from rebalance.economics import branch_impact, gap_kind, lever_category, rank, plan_greedy, trip_route
from rebalance.explain import build_facts, money, summarize
from rebalance.models import CLASSES, Settings

st.set_page_config(page_title="Motorq · Fleet rebalance", layout="wide")


@st.cache_data
def network(seed: int):
    return make_network(seed)


@st.cache_data(show_spinner=False)
def cached_summary(audience: str, facts_json: str):
    return summarize(audience, json.loads(facts_json))


def option_rows(options):
    return [{"method": x.method.replace("_", " "), "lever": lever_category(x.method), "route": " → ".join(trip_route(x)),
             "class": x.vehicle_class.replace("_", " "), "trucks": x.trucks, "net value": money(x.net_value),
             "cost": money(x.cost), "range": f"{money(x.low)} – {money(x.high)}", "feasible": x.feasible,
             "reason": x.note} for x in options]


def pick_row(key: str, kind: str, ids: list[object]):
    """Callback: runs before the rerun, so the summary panel sees the new click."""
    def callback():
        rows = st.session_state[key].selection.get("rows", [])
        if rows:
            st.session_state.selected = (kind, ids[rows[0]])
    return callback


def pick_map():
    objects = st.session_state["map"].selection.get("objects", {})
    if objects.get("actions"):
        st.session_state.selected = ("action", objects["actions"][0]["action_index"])
    elif objects.get("branches"):
        st.session_state.selected = ("branch", objects["branches"][0]["name"])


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
    discount = st.number_input("Discount", min_value=0.0, value=25.0)
    dropoff_fee = st.number_input("Drop-off fee", min_value=0.0, value=50.0)
    response = st.slider("Response", 0.0, 1.0, 0.30)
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
if "selected" not in st.session_state:
    st.session_state.selected = ("plan", None)

a, b, c, d = st.columns(4)
a.metric("Net value vs doing nothing", money(plan.total_net_value))
b.metric("Lost rental days", f"{plan.lost_days_before:.1f} → {plan.lost_days_after:.1f}")
c.metric("Actions", len(plan.actions))
d.metric("Cost of actions", money(plan.total_cost))
if not plan.actions:
    st.info("Nothing to fix today")

left, right = st.columns((2, 1))
with left:
    branch_rows = []
    for branch in net.branches:
        short = any(plan.paths_before[f"{branch.name}|{cls}"][day] < next(s.demand_per_day for s in net.stock if s.branch == branch.name and s.vehicle_class == cls)
                    for cls in CLASSES for day in range(settings.horizon))
        branch_rows.append({"name": branch.name, "lat": branch.lat, "lon": branch.lon,
                            "color": [245, 153, 88] if short else [144, 113, 93]})
    arcs = [{"action_index": i, "source_lon": next(b.lon for b in net.branches if b.name == x.donor), "source_lat": next(b.lat for b in net.branches if b.name == x.donor),
             "target_lon": next(b.lon for b in net.branches if b.name == x.receiver), "target_lat": next(b.lat for b in net.branches if b.name == x.receiver),
             "route": " → ".join(trip_route(x)), "method": x.method.replace("_", " "), "trucks": x.trucks,
             "net": money(x.net_value), "range": f"{money(x.low)} – {money(x.high)}"} for i, x in enumerate(plan.actions)]
    deck = pdk.Deck(map_style="light", initial_view_state=pdk.ViewState(latitude=31.1, longitude=-98.1, zoom=5.2), tooltip={"text": "{name}{route}\n{method}\n{trucks} trucks\n{net}\n{range}"}, layers=[
        pdk.Layer("ScatterplotLayer", branch_rows, id="branches", get_position="[lon, lat]", get_color="color", get_radius=18000, pickable=True),
        pdk.Layer("ArcLayer", arcs, id="actions", get_source_position="[source_lon, source_lat]", get_target_position="[target_lon, target_lat]", get_width=4, get_source_color=[42, 33, 27], get_target_color=[42, 33, 27], pickable=True)])
    st.pydeck_chart(deck, key="map", on_select=pick_map, selection_mode="single-object")
with right:
    audience = st.radio("Audience", ["hq", "branch", "revenue"], format_func=lambda x: {"hq": "HQ", "branch": "Branch manager", "revenue": "Revenue management"}[x])
    kind, ident = st.session_state.selected
    item = plan.actions[ident] if kind == "action" and isinstance(ident, int) and ident < len(plan.actions) else None
    if kind == "branch": item = next((x for x in impacts if x.branch == ident), None)
    if kind == "option":
        gap, index = str(ident).rsplit("|", 1)
        item = sorted(plan.gap_options.get(gap, []), key=rank)[int(index)]
    facts = build_facts(kind, item, plan, settings)
    text, source = cached_summary(audience, json.dumps(facts, sort_keys=True))
    st.caption("AI ✓ numbers checked" if source == "ai" else "Template")
    st.text(text)

tabs = st.tabs(["Actions", "Options per gap", "Branch scorecard", "Truck counts"])
with tabs[0]:
    frame = pd.DataFrame(option_rows(plan.actions))
    st.dataframe(frame, hide_index=True, use_container_width=True, key="t_actions", selection_mode="single-row",
                 on_select=pick_row("t_actions", "action", list(range(len(plan.actions)))),
                 column_config={"net value": st.column_config.TextColumn("Net value", help="Rental value recovered less action cost")})
with tabs[1]:
    for gap, options in plan.gap_options.items():
        gap_branch, gap_cls = gap.split("|")
        st.subheader(f"{gap_branch} · {gap_cls.replace('_', ' ')} · {gap_kind(net.lanes, gap_branch, gap_cls)}")
        ordered = sorted(options, key=rank)
        rows = option_rows(ordered)
        if rows:
            rows[0]["recommended"] = "✅"
        key = f"t_gap_{gap}"
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, key=key, selection_mode="single-row",
                     on_select=pick_row(key, "option", [f"{gap}|{i}" for i, _ in enumerate(ordered)]),
                     column_config={"reason": st.column_config.TextColumn("Reason", help="Why an infeasible option cannot be used")})
with tabs[2]:
    impact_frame = pd.DataFrame([x.model_dump() for x in impacts])
    st.dataframe(impact_frame, hide_index=True, use_container_width=True, key="t_branches", selection_mode="single-row",
                 on_select=pick_row("t_branches", "branch", impact_frame["branch"].tolist()))
with tabs[3]:
    branch = st.selectbox("Branch", [x.name for x in net.branches])
    cls = st.selectbox("Vehicle class", CLASSES, format_func=lambda x: x.replace("_", " "))
    demand = next(x.demand_per_day for x in net.stock if x.branch == branch and x.vehicle_class == cls)
    chart_data = pd.DataFrame({"day": list(range(settings.horizon)) * 3, "trucks": plan.paths_before[f"{branch}|{cls}"] + plan.paths_after[f"{branch}|{cls}"] + [demand] * settings.horizon, "series": ["before"] * settings.horizon + ["after"] * settings.horizon + ["demand"] * settings.horizon})
    st.altair_chart(alt.Chart(chart_data).mark_line().encode(x="day:Q", y="trucks:Q", tooltip=["day", "trucks", "series"],
        color=alt.Color("series:N", scale=alt.Scale(domain=["before", "after", "demand"], range=["#1c1c1c", "#f59958", "#c1b2a2"])),
        strokeDash=alt.condition(alt.datum.series == "demand", alt.value([6, 4]), alt.value([1, 0]))), use_container_width=True)
