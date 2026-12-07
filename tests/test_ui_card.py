from rebalance.economics import stakeholder_ledger
from rebalance.models import Option, Settings
from rebalance.ui_card import badge, headline, ledger_rows, option_id, step_label


def move(**kw) -> Option:
    base = dict(method="drive", donor="San Antonio", receiver="Austin", vehicle_class="moving_truck", trucks=2,
                cost=150, receiver_days=6, donor_days=-2, other_days=0, net_value=150)
    return Option(**(base | kw))


NOTHING = Option(method="nothing", donor="Austin", receiver="Austin", vehicle_class="moving_truck")


def test_option_id_format():
    assert option_id(move()) == "drive:San Antonio>Austin"


def test_headline_move_and_nothing():
    assert headline(move()) == "Driver transfer · San Antonio → Austin"
    assert headline(move(method="dropoff_fee")) == "Keep trucks in Austin fee · Austin → San Antonio"
    assert headline(NOTHING) == "No action"


def test_ledger_rows_cover_every_stakeholder_and_sum_to_hq():
    option = move()
    rows = ledger_rows(stakeholder_ledger(option, Settings()), option)
    assert [r["who"] for r in rows] == ["HQ (network)", "Austin branch", "San Antonio branch", "Other branches",
                                        "Revenue mgmt", "Fleet ops"]
    assert rows[1]["effect"] == "gains" and rows[2]["effect"] == "loses"
    assert "credit" in rows[2]["note"]
    assert [r["signs off"] for r in rows] == ["", "", "✍️", "", "", "✍️"]
    parts = sum(r["amount"] for r in rows[1:])
    assert abs(parts - rows[0]["amount"]) < 1e-6


def test_ledger_rows_nothing_all_dashes():
    rows = ledger_rows(stakeholder_ledger(NOTHING, Settings()), NOTHING)
    assert all(r["effect"] == "—" and r["signs off"] == "" for r in rows)


def test_step_label_humanizes_tools():
    by_id = {option_id(move()): move()}
    assert step_label("branch_state", {"branch": "Dallas"}) == "Checking Dallas branch…"
    assert step_label("lane_traffic", {"origin": "Austin", "dest": "Dallas"}) == "Checking traffic Austin → Dallas…"
    assert step_label("option_detail", {"option_id": "drive:San Antonio>Austin"}, by_id) == \
        "Opening Driver transfer · San Antonio → Austin…"
    assert step_label("option_detail", {"option_id": "haul:X>Y"}, by_id) == "Opening haul:X>Y…"
    assert step_label("mystery", {}) == "Checking data…"


def test_step_label_has_no_model_text_beyond_args():
    assert step_label("branch_state", {}) == "Checking data…"


def test_badge_states():
    assert badge(None, None, "drive:A>B") == ("", "")
    assert badge("drive:A>B", "engine", "drive:A>B") == ("AI unavailable · showing engine pick", "red")
    assert badge("drive:A>B", "ai", "drive:A>B") == ("✓ AI agrees", "green")
    assert badge("haul:C>B", "ai", "drive:A>B") == ("Differs from engine", "orange")
    assert badge("escalate", "ai", "drive:A>B") == ("Escalate · needs a human decision", "gray")
