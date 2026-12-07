"""Grounded, audience-specific wording for rebalancing results."""
from __future__ import annotations

import json
import os
import re
from typing import Literal

from rebalance.economics import lever_category, rank, trip_route
from rebalance.models import BranchImpact, Option, Plan, Settings

Audience = Literal["hq", "branch", "revenue"]
_NUMBER = re.compile(r"(?<![A-Za-z])[-−]?\$?\d[\d,]*(?:\.\d+)?%?")


def money(value: float) -> str:
    """Format dollars consistently for the UI and explanation facts."""
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _method(method: str) -> str:
    return {"drive": "driver transfer", "haul": "carrier transfer", "discount": "one-way rental discount",
            "dropoff_fee": "keep-trucks fee", "relocation": "customer relocation incentive",
            "nothing": "no action"}.get(method, method)


def build_facts(kind: str, item: Option | BranchImpact | None, plan: Plan,
                settings: Settings) -> dict[str, str]:
    """Return display-ready engine facts; this function performs no new math."""
    facts = {
        "horizon_days": _number(settings.horizon),
        "plan_net_value": money(plan.total_net_value),
        "lost_days_before": _number(plan.lost_days_before),
        "lost_days_after": _number(plan.lost_days_after),
        "action_count": _number(len(plan.actions)),
    }
    if isinstance(item, Option):
        facts.update({
            "method": _method(item.method), "lever": lever_category(item.method), "route": " to ".join(trip_route(item)),
            "vehicle_class": item.vehicle_class.replace("_", " "), "trucks": _number(item.trucks),
            "cost": money(item.cost), "net_value": money(item.net_value),
            "low": money(item.low), "high": money(item.high),
            "receiver_days": _number(item.receiver_days),
        })
        alternatives = [x for group in plan.gap_options.values() for x in group
                        if x.receiver == item.receiver and x.vehicle_class == item.vehicle_class
                        and (x.method, x.donor) != (item.method, item.donor)]  # never the item itself
        best = min(alternatives, key=rank, default=None)
        facts["best_alternative_method"] = _method(best.method) if best else "none"
        facts["best_alternative_net_value"] = money(best.net_value) if best else money(0)
    elif isinstance(item, BranchImpact):
        facts.update({"branch": item.branch, "trucks_in": _number(item.trucks_in),
                      "trucks_out": _number(item.trucks_out),
                      "local_change": _number(item.local_days_change),
                      "donor_credit": money(item.donor_credit),
                      "score_with_credit": money(item.scorecard_with_credit)})
    return facts


def numbers_in(text: str) -> list[float]:
    """Extract absolute numeric values from normal dashboard formatting."""
    return [abs(float(token.replace("−", "-").replace("$", "").replace(",", "").rstrip("%")))
            for token in _NUMBER.findall(text)]


def numbers_grounded(text: str, facts: dict[str, str]) -> bool:
    """Accept text only when every displayed number was supplied as a fact."""
    allowed = numbers_in(" ".join(facts.values()))
    return all(any(abs(value - fact) < 1e-9 for fact in allowed) for value in numbers_in(text))


def template_summary(audience: Audience, facts: dict[str, str]) -> str:
    """Safe deterministic fallback using only supplied fact strings."""
    if "route" in facts:
        detail = (f"{facts['method'].title()} on {facts['route']} moves {facts['trucks']} "
                  f"{facts['vehicle_class']} trucks at {facts['cost']}. It creates {facts['net_value']} "
                  f"in net value, with a range from {facts['low']} to {facts['high']}.")
    elif "branch" in facts:
        detail = (f"{facts['branch']} has {facts['trucks_in']} trucks in and {facts['trucks_out']} trucks out. "
                  f"Its donor credit is {facts['donor_credit']} and its score with credit is "
                  f"{facts['score_with_credit']}.")
    else:
        detail = (f"The plan has {facts['action_count']} actions and {facts['plan_net_value']} in net value. "
                  f"Lost rental days move from {facts['lost_days_before']} to {facts['lost_days_after']} "
                  f"over {facts['horizon_days']} days.")
    lens = {"hq": "Network view: ", "branch": "Branch view: ", "revenue": "Revenue view: "}[audience]
    return lens + detail


def summarize(audience: Audience, facts: dict[str, str], client=None) -> tuple[str, Literal["ai", "template"]]:
    """Make one constrained model request and reject unsafe replies."""
    fallback = template_summary(audience, facts)
    try:
        if client is None:
            from dotenv import load_dotenv
            import anthropic
            load_dotenv()
            if not os.getenv("ANTHROPIC_API_KEY"):
                return fallback, "template"
            client = anthropic.Anthropic(timeout=10.0, max_retries=0)
        lens = {"hq": "network value versus doing nothing", "branch": "branch operations and credit",
                "revenue": "how pricing compares"}[audience]
        response = client.messages.create(model="claude-haiku-5-5", max_tokens=250,
            system=("Write 2 to 4 plain-English sentences for " + lens +
                    ". Use only numbers copied exactly from FACTS. Give no advice."),
            messages=[{"role": "user", "content": "FACTS:\n" + json.dumps(facts, sort_keys=True)}])
        text = response.content[0].text.strip()
        if text and numbers_grounded(text, facts):
            return text, "ai"
    except Exception:
        pass
    return fallback, "template"
