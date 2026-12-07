import pytest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).parents[1] / "app.py"


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    """Empty key: load_dotenv() won't override it, so tests never call the real API."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")


def test_app_runs_without_api_key():
    at = AppTest.from_file(APP).run(timeout=30)
    assert not at.exception
    assert [x.label for x in at.metric][:4] == ["Net value vs doing nothing", "Lost rental days", "Actions",
                                                "Cost of actions"]


def test_app_shows_shortage_list_first():
    at = AppTest.from_file(APP).run(timeout=30)
    shortages = at.dataframe[0].value
    assert {"branch", "truck type", "kind", "lost days", "at stake", "recommended", "net"} <= set(shortages.columns)
    assert len(shortages) == 4
    assert set(shortages["kind"]) <= {"steady drain", "one-off"}


def test_decisions_have_one_recommended():
    at = AppTest.from_file(APP).run(timeout=30)
    decisions = at.dataframe[1].value
    assert "lever" in decisions.columns
    assert list(decisions["recommended"]).count("★") == 1
    assert decisions["recommended"].iloc[0] == "★"


def test_math_panel_has_verdict():
    at = AppTest.from_file(APP).run(timeout=30)
    text = "\n".join(x.value for x in at.code)  # monospace so the sum lines up
    assert "capacity value" in text
    assert "Worth doing" in text or "Not worth it" in text


def test_app_shows_lever_and_relocation_inputs():
    at = AppTest.from_file(APP).run(timeout=30)
    labels = {x.label for x in at.number_input}
    assert {"Takers per day", "Incentive per truck", "Max miles"} <= labels
    assert "Relocation deals" in {x.value for x in at.subheader}
    takers = next(x for x in at.number_input if x.label == "Takers per day")
    takers.set_value(0).run()
    assert not at.exception


def test_invalid_settings_show_friendly_error():
    at = AppTest.from_file(APP).run(timeout=30)
    at.number_input[2].set_value(-1).run()
    assert at.error
    assert not at.exception


def test_zero_margin_shows_nothing_to_fix():
    at = AppTest.from_file(APP).run(timeout=30)
    for index in (3, 4, 5):
        at.number_input[index].set_value(0).run()
    at.number_input[11].set_value(0).run()
    at.slider[0].set_value(0.0).run()
    assert any("Nothing to fix today" in x.value for x in at.info)


def test_decision_trucks_show_one_decimal():
    at = AppTest.from_file(APP).run(timeout=30)
    assert all(isinstance(x, str) and len(x.split(".")[-1]) == 1 for x in at.dataframe[1].value["trucks"])


def test_decision_table_has_flags_and_signoffs():
    at = AppTest.from_file(APP).run(timeout=30)
    decisions = at.dataframe[1].value
    assert {"flags", "who signs off"} <= set(decisions.columns)
    assert any("values if done alone" in x.value for x in at.caption)
    assert any("revenue mgmt" in x for x in decisions["who signs off"])


# --- 4 · Recommendation card ---------------------------------------------------------------

import rebalance.agent as agent
from rebalance.models import Recommendation


def fake_recommend(calls, pick=lambda ids, engine: engine, source="ai", **extra):
    """A scripted agent: records each call, reports one tool step, returns a pick from the real option ids."""
    def fake(gap_key, note, network, settings, plan, client=None, clock=None, on_step=None):
        calls.append(note)
        ctx = agent.AgentContext(network, settings, plan, gap_key)
        if on_step:
            on_step("branch_state", {"branch": "Dallas"})
        chosen = pick(list(agent.choices(ctx)), agent.option_id(agent.engine_pick(ctx)))
        return Recommendation(option_id=chosen, source=source, why="Dallas can spare it.",
                              tool_calls=['branch_state({"branch": "Dallas"})'],
                              fallback_reason="" if source == "ai" else "deadline", **extra)
    return fake


def ask(at, note=""):
    at.text_area[0].input(note)
    next(x for x in at.button if x.label == "Ask AI").click()
    return at.run(timeout=30)


def texts(at):
    return "\n".join(str(x.value) for kind in ("markdown", "caption", "info", "warning", "subheader")
                     for x in getattr(at, kind))


def test_engine_card_shows_before_any_click(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls))
    at = AppTest.from_file(APP).run(timeout=30)
    assert "4 · Recommendation" in [x.value for x in at.subheader]
    assert "Net value if done alone" in [x.label for x in at.metric]
    ledger = next(x.value for x in at.dataframe if "who" in x.value.columns)
    assert len(ledger) == 6 and "amount" not in ledger.columns
    assert calls == []


def test_no_explain_radio():
    at = AppTest.from_file(APP).run(timeout=30)
    assert not at.radio
    assert "Explain" not in [x.label for x in at.button]


def test_recommend_without_key_shows_engine_pick():
    at = ask(AppTest.from_file(APP).run(timeout=30))
    assert not at.exception
    assert "AI unavailable" in texts(at) and "no API key" in texts(at)


def test_recommend_agree_shows_badge(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls))
    at = ask(AppTest.from_file(APP).run(timeout=30))
    assert "✓ AI agrees" in texts(at) and "Dallas can spare it." in texts(at)
    assert at.expander and any(x.label == "Data the AI checked" for x in at.expander)


def test_recommend_deviation_shows_evidence_and_focuses_ai_pick(monkeypatch):
    calls = []
    other = lambda ids, engine: next(x for x in ids if x.startswith("relocation"))
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, other, evidence_kind="context",
                                                           evidence="Dallas has a convention"))
    at = ask(AppTest.from_file(APP).run(timeout=30), "Dallas has a convention Fri–Sun")
    assert "Differs from engine" in texts(at)
    assert "Based on your note: “Dallas has a convention”" in texts(at)
    assert any(x.value.startswith("3 · The math: Customer relocation incentive") for x in at.subheader)
    assert list(at.dataframe[1].value["AI"]).count("🤖") == 1


def test_focus_adds_missing_ai_row(monkeypatch):
    calls = []
    before = AppTest.from_file(APP).run(timeout=30)
    rows = len(before.dataframe[1].value)
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, lambda ids, e: "drive:Houston>Austin"))
    at = ask(AppTest.from_file(APP).run(timeout=30))
    table = at.dataframe[1].value
    assert len(table) == rows + 1 and table["AI"].iloc[-1] == "🤖"
    assert any(x.value.startswith("3 · The math: Driver transfer · Houston → Austin") for x in at.subheader)


def test_focus_cleared_by_row_click(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, lambda ids, e: "drive:Houston>Austin"))
    at = ask(AppTest.from_file(APP).run(timeout=30))
    key = at.dataframe[1].key
    at.session_state[key] = {"selection": {"rows": [0], "columns": [], "cells": []}}
    at.run(timeout=30)
    assert not any("Houston → Austin" in x.value for x in at.subheader if x.value.startswith("3 ·"))


def test_focus_not_set_on_escalate(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, lambda ids, e: "escalate", evidence_kind="context",
                                                           evidence="RM froze all prices"))
    at = ask(AppTest.from_file(APP).run(timeout=30), "RM froze all prices this month")
    assert "Escalate" in texts(at)
    assert "🤖" not in list(at.dataframe[1].value["AI"])
    assert any(x.value.startswith("3 · The math: One-way rental discount") for x in at.subheader)


def test_recommend_step_labels_in_status(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, source="engine"))
    at = ask(AppTest.from_file(APP).run(timeout=30))
    assert "Checking Dallas branch…" in texts(at)


def test_ai_result_cached_per_note(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls))
    at = ask(AppTest.from_file(APP).run(timeout=30), "quiet week")
    at = ask(at, "quiet week")
    assert calls == ["quiet week"]
    ask(at, "busy week")
    assert calls == ["quiet week", "busy week"]


def test_fallback_not_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "recommend", fake_recommend(calls, source="engine"))
    at = ask(AppTest.from_file(APP).run(timeout=30))
    ask(at)
    assert len(calls) == 2


def test_scorecard_has_friendly_columns_and_dollars():
    at = AppTest.from_file(APP).run(timeout=30)
    card = next(x.value for x in at.dataframe if "Donor credit" in x.value.columns)
    assert list(card.columns) == ["Branch", "Trucks in", "Trucks out", "Local rental days", "Local value",
                                  "Donor credit", "Score with credit"]
    dallas = card[card["Branch"] == "Dallas"].iloc[0]
    assert dallas["Donor credit"] == "+$3,525"
    assert all("$" in v for v in card["Local value"])
