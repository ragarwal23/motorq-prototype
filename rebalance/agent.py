"""Recommendation agent: picks one engine-scored option (or escalates) using read-only tools.

The model writes no numbers (D2) and never changes an option; code checks every reply and falls
back to the engine's pick on any failure.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Callable, NamedTuple

from rebalance.economics import (adjustment_for, gap_kind, rank, realism_flags, simulate_class, stakeholder_ledger,
                                 trip_route, value_breakdown, TIERS)
from rebalance.models import Network, Option, Plan, Recommendation, Settings

MODEL, DEADLINE, MIN_LEFT, MAX_TOOL_CALLS, MAX_TURNS = "claude-sonnet-5-5", 45.0, 3.0, 6, 7
NUMBER_WORDS = {"two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
                "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty",
                "fifty", "hundred", "thousand", "million", "half", "double", "twice", "triple", "percent", "dozen"}
SYSTEM = """You recommend one decision for one truck shortage at a rental company. A deterministic engine has
scored every option; you choose among them. You never compute numbers and you never write numbers:
no digits and no number words. The screen shows all figures next to your text.

These groups judge the decision:
- HQ network ops: measured on company-wide lost rental days and net value. Wants the most net value.
- Branch managers: measured on their own branch revenue. A donor branch loses local revenue when it gives
  trucks; donor credit offsets that on its scorecard. Receivers gain.
- Revenue management: owns customer pricing (one-way discounts, keep-trucks fees, relocation incentives).
  Measured on pricing revenue and discount spend; wary of fees that annoy customers and of discounts paid
  on trips that would happen anyway.

How to work:
- Read the options and context. Use option_detail, branch_state and lane_traffic to check anything the
  decision depends on. Stop when you can decide.
- Default to the engine pick. Choose another option or "escalate" only with evidence: an exact quote from
  the context note, or a flag string exactly as a tool returned it. Call option_detail on any option you
  choose instead of the engine pick.
- In why, say who gains, who loses and who must sign off, in words. Keep it short.
- If the context contradicts an assumption, add it to assumption_conflicts with an exact quote.
- Finish by calling submit_recommendation once."""


class AgentContext(NamedTuple):
    network: Network
    settings: Settings
    plan: Plan
    gap_key: str


def option_id(option: Option) -> str:
    """Stable id the model chooses by: method:donor>receiver."""
    return f"{option.method}:{option.donor}>{option.receiver}"


def engine_pick(ctx: AgentContext) -> Option:
    return min(ctx.plan.gap_options[ctx.gap_key], key=rank)


def choices(ctx: AgentContext) -> dict[str, Option]:
    """Every scored option of the gap by id; "nothing" is kept once (its best-ranked copy)."""
    ranked = sorted(ctx.plan.gap_options[ctx.gap_key], key=rank)
    nothing = next(o for o in ranked if o.method == "nothing")
    return {option_id(o): o for o in ranked if o.method != "nothing" or o is nothing}


def has_numbers(text: str) -> bool:
    """D2: any digit or number word (whole words, so "one-way", "once" and "none" pass)."""
    return bool(re.search(r"\d", text)) or bool(NUMBER_WORDS & set(re.findall(r"[a-z]+", text.lower())))


def _r(value):
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, dict):
        return {k: _r(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_r(v) for v in value]
    return value


def _cls(ctx: AgentContext):
    return ctx.gap_key.split("|")[1]


def _option_detail(ctx: AgentContext, option_id: str) -> dict:
    option = choices(ctx)[option_id]
    s, cls = ctx.settings, option.vehicle_class
    before = simulate_class(ctx.network, cls, s.horizon, [])
    after = simulate_class(ctx.network, cls, s.horizon, adjustment_for(option, s))
    return {"id": option_id, "feasible": option.feasible, "note": option.note, "route": list(trip_route(option)),
            "value": value_breakdown(option, s.margin[cls]).model_dump(), "ledger": stakeholder_ledger(option, s).model_dump(),
            "flags": realism_flags(option, s, ctx.network) if option.feasible else [],
            "donor_stock": {"before": before.stock[option.donor], "after": after.stock[option.donor]},
            "receiver_stock": {"before": before.stock[option.receiver], "after": after.stock[option.receiver]}}


def _branch_state(ctx: AgentContext, branch: str) -> dict:
    cls, net = _cls(ctx), ctx.network
    base = simulate_class(net, cls, ctx.settings.horizon, [])
    out = {x.dest: {"demand_per_day": x.trips_per_day, "served_per_day": {t: base.trips[f"{branch}|{x.dest}"][t] for t in TIERS}}
           for x in net.lanes if x.origin == branch and x.vehicle_class == cls}
    return {"branch": branch, "vehicle_class": cls, "gap_kind": gap_kind(net.lanes, branch, cls),
            "local_demand_per_day": next(x.demand_per_day for x in net.stock if (x.branch, x.vehicle_class) == (branch, cls)),
            "stock_per_day": base.stock[branch], "lost_days": base.lost[branch], "one_way_out": out,
            "plan_actions": [option_id(a) for a in ctx.plan.actions if a.vehicle_class == cls and branch in (a.donor, a.receiver)]}


def _lane_traffic(ctx: AgentContext, origin: str, dest: str) -> dict:
    cls, s = _cls(ctx), ctx.settings
    applied = [a for x in ctx.plan.actions if x.vehicle_class == cls for a in adjustment_for(x, s)]
    runs = {"baseline": simulate_class(ctx.network, cls, s.horizon, []), "after_plan": simulate_class(ctx.network, cls, s.horizon, applied)}
    zero = {t: [0.0] * s.horizon for t in TIERS}
    return {"lane": f"{origin} -> {dest}", "vehicle_class": cls,
            "demand_per_day": sum(x.trips_per_day for x in ctx.network.lanes if (x.origin, x.dest, x.vehicle_class) == (origin, dest, cls)),
            **{k: r.trips.get(f"{origin}|{dest}", zero) for k, r in runs.items()}}


def run_tool(ctx: AgentContext, name: str, args: dict) -> tuple[str, bool]:
    """Run one read-only tool; returns (JSON text, is_error). Never raises."""
    names = {b.name for b in ctx.network.branches}
    try:
        if name == "option_detail" and args.get("option_id") in choices(ctx):
            result = _option_detail(ctx, args["option_id"])
        elif name == "branch_state" and args.get("branch") in names:
            result = _branch_state(ctx, args["branch"])
        elif name == "lane_traffic" and {args.get("origin"), args.get("dest")} <= names:
            result = _lane_traffic(ctx, args["origin"], args["dest"])
        else:
            return json.dumps({"error": f"unknown tool or bad arguments: {name} {json.dumps(args, sort_keys=True)}"}), True
        return json.dumps(_r(result), sort_keys=True), False
    except Exception as exc:  # a tool must never crash the loop
        return json.dumps({"error": type(exc).__name__}), True


def _tool(name: str, description: str, properties: dict) -> dict:
    return {"name": name, "description": description, "strict": True, "input_schema": {
        "type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}}


def tools(ctx: AgentContext) -> list[dict]:
    text, ids = {"type": "string"}, [i for i, o in choices(ctx).items() if o.feasible] + ["escalate"]
    return [
        _tool("option_detail", "Value, stakeholder ledger, flags and donor/receiver daily stock for one option id.",
              {"option_id": {"type": "string", "enum": list(choices(ctx))}}),
        _tool("branch_state", "This truck type at one branch: daily stock, demand, one-way traffic, plan actions.", {"branch": text}),
        _tool("lane_traffic", "One-way trips on one lane per day by tier, before and after the plan.", {"origin": text, "dest": text}),
        _tool("submit_recommendation", "Submit the final choice. Ends the task.", {
            "option_id": {"type": "string", "enum": ids}, "why": text,
            "evidence_kind": {"type": "string", "enum": ["none", "context", "flag"]}, "evidence": text,
            "assumption_conflicts": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                "required": ["setting", "quote"], "properties": {"setting": {"type": "string", "enum": list(Settings.model_fields)}, "quote": text}}},
            "concerns": {"type": "array", "items": text}})]


def first_message(ctx: AgentContext, note: str) -> str:
    branch, cls = ctx.gap_key.split("|")
    rows = [{"id": i, "method": o.method, "route": " -> ".join(trip_route(o)), "trucks": o.trucks, "cost": o.cost,
             "net": o.net_value, "low": o.low, "high": o.high, "receiver_days": o.receiver_days, "donor_days": o.donor_days,
             "other_days": o.other_days, "ledger": stakeholder_ledger(o, ctx.settings).model_dump(),
             "flags": realism_flags(o, ctx.settings, ctx.network)} for i, o in choices(ctx).items() if o.feasible]
    return (f"Shortage: {branch} · {cls} ({gap_kind(ctx.network.lanes, branch, cls)}). Engine pick: {option_id(engine_pick(ctx))}.\n"
            f"Options (values if done alone): {json.dumps(_r(rows), sort_keys=True)}\n"
            f"Assumptions: {ctx.settings.model_dump_json()} One-way renters are served before local renters; "
            f"a truck can't leave an empty lot.\nThis week's context: {note.strip() or 'none given'}")


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def engine_fallback(ctx: AgentContext, reason: str, calls: list[str] | None = None) -> Recommendation:
    """The engine's pick, with a code-built explanation from its ledger."""
    pick, ledger = engine_pick(ctx), stakeholder_ledger(engine_pick(ctx), ctx.settings)
    who = ", ".join(ledger.signoffs).replace("_", " ") or "nobody"
    why = ("No action beats every scored option." if pick.method == "nothing" else
           f"Highest net value if done alone. {pick.receiver} gains" + (f"; {pick.donor} loses local rentals, offset by donor credit"
                                                                        if ledger.donor_value < 0 else "") + f". Sign-off: {who}.")
    return Recommendation(option_id=option_id(pick), source="engine", why=why, tool_calls=calls or [], fallback_reason=reason)


def _validate(ctx: AgentContext, note: str, given: dict, opened: set[str], calls: list[str]) -> Recommendation:
    chosen, engine = given.get("option_id"), option_id(engine_pick(ctx))
    feasible = {i for i, o in choices(ctx).items() if o.feasible}
    if chosen not in feasible | {"escalate"}:
        return engine_fallback(ctx, "chose an option the engine did not score", calls)
    conflicts = given.get("assumption_conflicts") or []
    texts = [given.get("why", ""), given.get("evidence", ""), *given.get("concerns", []), *(c.get("quote", "") for c in conflicts)]
    if any(has_numbers(t) for t in texts):
        return engine_fallback(ctx, "AI text contained a number", calls)
    kind, evidence = given.get("evidence_kind", "none"), given.get("evidence", "")
    if chosen != engine:
        flags = realism_flags(engine_pick(ctx), ctx.settings, ctx.network)
        if chosen != "escalate":
            flags += realism_flags(choices(ctx)[chosen], ctx.settings, ctx.network)
        quoted = kind == "context" and len(_norm(evidence)) >= 12 and _norm(evidence) in _norm(note)
        if not (quoted or (kind == "flag" and evidence in flags)):
            return engine_fallback(ctx, "deviation without checked evidence", calls)
        if chosen != "escalate" and chosen not in opened:
            return engine_fallback(ctx, "deviation without option_detail", calls)
    if any(c.get("setting") not in Settings.model_fields or not c.get("quote", "").strip()
           or _norm(c["quote"]) not in _norm(note) for c in conflicts):
        return engine_fallback(ctx, "assumption conflict not quoted from the note", calls)
    return Recommendation(option_id=chosen, source="ai", why=given.get("why", ""), evidence_kind=kind, evidence=evidence,
                          assumption_conflicts=[f"{c['setting']}: “{c['quote']}”" for c in conflicts],
                          concerns=list(given.get("concerns", [])), tool_calls=calls)


def recommend(gap_key: str, note: str, network: Network, settings: Settings, plan: Plan, client=None,
              clock: Callable[[], float] = time.monotonic,
              on_step: Callable[[str, dict], None] | None = None) -> Recommendation:
    """Ask the model to choose among the engine's options; any failure returns the engine's pick.

    ``on_step(name, args)`` runs before each tool call (not the submit), e.g. to show live progress.
    """
    ctx, calls, opened = AgentContext(network, settings, plan, gap_key), [], set()
    if client is None:
        from dotenv import load_dotenv
        load_dotenv()
        if not os.getenv("ANTHROPIC_API_KEY"):
            return engine_fallback(ctx, "no API key")
        import anthropic
        client = anthropic.Anthropic(max_retries=0)
    start, messages = clock(), [{"role": "user", "content": first_message(ctx, note)}]
    for _ in range(MAX_TURNS):
        left = DEADLINE - (clock() - start)
        if left < MIN_LEFT:
            return engine_fallback(ctx, "out of time", calls)
        try:
            response = client.with_options(timeout=left).beta.messages.create(
                model=MODEL, max_tokens=4000, system=SYSTEM, tools=tools(ctx), tool_choice={"type": "auto"},
                messages=messages, output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        except Exception as exc:
            return engine_fallback(ctx, f"API error: {type(exc).__name__}", calls)
        if response.stop_reason == "refusal":
            return engine_fallback(ctx, "the AI declined", calls)
        uses = [b for b in response.content if b.type == "tool_use"]
        final = next((b for b in uses if b.name == "submit_recommendation"), None)
        if final:
            return _validate(ctx, note, dict(final.input), opened, calls)
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "pause_turn":
            continue
        if response.stop_reason != "tool_use" or not uses:
            return engine_fallback(ctx, "no recommendation submitted", calls)
        results = []
        for block in uses:
            if len(calls) >= MAX_TOOL_CALLS:
                return engine_fallback(ctx, "too many tool calls", calls)
            calls.append(f"{block.name}({json.dumps(block.input, sort_keys=True)})")
            if on_step:
                on_step(block.name, dict(block.input))
            text, error = run_tool(ctx, block.name, dict(block.input))
            if block.name == "option_detail" and not error:
                opened.add(block.input["option_id"])
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": error})
        messages.append({"role": "user", "content": results})
    return engine_fallback(ctx, "too many turns", calls)
