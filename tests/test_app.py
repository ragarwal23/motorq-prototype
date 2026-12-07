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


def test_app_tags_gaps_and_shows_lever_column():
    at = AppTest.from_file(APP).run(timeout=30)
    gaps = [x.value for x in at.subheader if "·" in x.value]
    assert gaps and all(x.endswith(("· steady drain", "· one-off")) for x in gaps)
    assert "lever" in at.dataframe[0].value.columns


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
