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
    assert len(at.metric) == 4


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


def test_no_llm_call_without_explain_click(monkeypatch):
    import rebalance.explain as explain
    calls = []

    def fake(audience, facts, client=None):
        calls.append(audience)
        return "Explained.", "template"
    monkeypatch.setattr(explain, "summarize", fake)
    at = AppTest.from_file(APP).run(timeout=30)
    assert calls == []
    next(x for x in at.button if x.label == "Explain").click().run(timeout=30)
    assert calls == ["hq"]
    assert any("Explained." in x.value for x in at.text)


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
