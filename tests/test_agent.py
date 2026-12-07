import inspect
import json
from types import SimpleNamespace

import pytest

from rebalance import agent
from rebalance.data import make_network
from rebalance.economics import plan_greedy
from rebalance.models import Settings

NET, SETTINGS = make_network(), Settings()
PLAN = plan_greedy(NET, SETTINGS)
GAP = "Austin|moving_truck"
ENGINE = "discount:Dallas>Austin"  # range crosses zero, so it carries the "uncertain" flag
ALT = "drive:San Antonio>Austin"
NOTE = "Dallas has a convention Fri–Sun; RM froze fee changes this month"
UNCERTAIN = "uncertain: the result can be negative if customers respond less"


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")


class Fake:
    """Scripted stand-in for anthropic.Anthropic: returns queued responses, records requests."""
    def __init__(self, *responses):
        self.responses, self.calls, self.timeouts = list(responses), [], []
    def with_options(self, timeout):
        self.timeouts.append(timeout)
        return self
    @property
    def beta(self): return self
    @property
    def messages(self): return self
    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def reply(*blocks, stop="tool_use"):
    return SimpleNamespace(stop_reason=stop, content=list(blocks))


def use(name, **args):
    return SimpleNamespace(type="tool_use", id=f"tu_{name}_{len(json.dumps(args))}", name=name, input=args)


def submit(option_id=ENGINE, why="Austin gains customers; revenue management signs off.", kind="none", evidence="",
           conflicts=(), concerns=()):
    return use("submit_recommendation", option_id=option_id, why=why, evidence_kind=kind, evidence=evidence,
               assumption_conflicts=list(conflicts), concerns=list(concerns))


def run(*responses, note=NOTE, clock=None):
    client = Fake(*responses)
    rec = agent.recommend(GAP, note, NET, SETTINGS, PLAN, client=client, **({"clock": clock} if clock else {}))
    return rec, client


def test_tools_return_engine_values():
    ctx = agent.AgentContext(NET, SETTINGS, PLAN, GAP)
    detail, err = agent.run_tool(ctx, "option_detail", {"option_id": ENGINE})
    engine = agent.engine_pick(ctx)
    assert not err and json.loads(detail)["ledger"]["hq_net"] == round(engine.net_value, 2)
    assert json.loads(detail)["flags"] == [UNCERTAIN]
    state, err = agent.run_tool(ctx, "branch_state", {"branch": "Austin"})
    assert not err and json.loads(state)["gap_kind"] == "steady drain"
    lane, err = agent.run_tool(ctx, "lane_traffic", {"origin": "Dallas", "dest": "Austin"})
    assert not err and json.loads(lane)["demand_per_day"] == 4


def test_unknown_tool_is_error():
    ctx = agent.AgentContext(NET, SETTINGS, PLAN, GAP)
    assert agent.run_tool(ctx, "delete_branch", {})[1]
    assert agent.run_tool(ctx, "option_detail", {"option_id": "teleport:X>Y"})[1]


def test_bad_branch_is_error():
    ctx = agent.AgentContext(NET, SETTINGS, PLAN, GAP)
    assert agent.run_tool(ctx, "branch_state", {"branch": "Paris"})[1]
    assert agent.run_tool(ctx, "lane_traffic", {"origin": "Paris", "dest": "Austin"})[1]


def test_empty_note_and_options_in_first_message():
    rec, client = run(reply(submit()), note="")
    first = client.calls[0]["messages"][0]["content"]
    assert "none given" in first and ENGINE in first and rec.source == "ai"


def test_valid_submit_agreeing_returns_ai():
    rec, client = run(reply(use("branch_state", branch="Dallas")), reply(submit()))
    assert (rec.source, rec.option_id, rec.fallback_reason) == ("ai", ENGINE, "")
    assert rec.tool_calls == ['branch_state({"branch": "Dallas"})']
    assert client.calls[0]["model"] == "claude-sonnet-5-5" and client.calls[0]["fallbacks"] == "default"


def test_deviation_with_context_quote_returns_ai():
    rec, _ = run(reply(use("option_detail", option_id=ALT)),
                 reply(submit(ALT, kind="context", evidence="dallas has a  convention Fri–Sun")))
    assert (rec.source, rec.option_id, rec.evidence_kind) == ("ai", ALT, "context")


def test_deviation_with_flag_returns_ai():
    rec, _ = run(reply(use("option_detail", option_id=ALT)), reply(submit(ALT, kind="flag", evidence=UNCERTAIN)))
    assert rec.source == "ai" and rec.option_id == ALT


def test_unknown_tool_in_loop_continues():
    rec, client = run(reply(use("delete_branch")), reply(submit()))
    assert rec.source == "ai"
    assert client.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def fallback(*responses, note=NOTE, clock=None):
    rec, _ = run(*responses, note=note, clock=clock)
    assert rec.source == "engine" and rec.option_id == ENGINE and rec.why
    return rec.fallback_reason


def test_fallback_no_key():
    rec = agent.recommend(GAP, NOTE, NET, SETTINGS, PLAN)
    assert (rec.source, rec.option_id, rec.fallback_reason) == ("engine", ENGINE, "no API key")


def test_fallback_refusal():
    assert fallback(reply(stop="refusal")) == "the AI declined"


def test_fallback_api_error():
    assert "error" in fallback(RuntimeError("down"))


def test_fallback_deadline():
    times = iter([0, 0, 43])  # start, first call, second call with < 3 s left
    assert fallback(reply(use("branch_state", branch="Dallas")), clock=lambda: next(times)) == "out of time"


def test_fallback_tool_cap():
    assert fallback(reply(*[use("branch_state", branch=b) for b in
                            ("Dallas", "Austin", "Waco", "Houston", "El Paso", "Fort Worth", "San Antonio")])) == "too many tool calls"


def test_fallback_turn_cap():
    assert fallback(*[reply(stop="pause_turn") for _ in range(7)]) == "too many turns"


def test_fallback_no_submit():
    assert fallback(reply(SimpleNamespace(type="text", text="Done."), stop="end_turn")) == "no recommendation submitted"


def test_fallback_bad_id():
    assert fallback(reply(submit("teleport:Mars>Austin"))) == "chose an option the engine did not score"


def test_fallback_digit_in_why():
    assert fallback(reply(submit(why="Saves 3 days."))) == "AI text contained a number"


@pytest.mark.parametrize("why", ["Saves two days.", "Half the trucks.", "A dozen rentals.", "Twice as many."])
def test_fallback_number_word_in_why(why):
    assert fallback(reply(submit(why=why))) == "AI text contained a number"


@pytest.mark.parametrize("text", ["A one-way deal helps once.", "None of the donors; someone signs off."])
def test_number_check_allows_one_way_once_none_someone(text):
    assert not agent.has_numbers(text)


def test_fallback_deviation_without_evidence():
    assert fallback(reply(use("option_detail", option_id=ALT)), reply(submit(ALT))) == "deviation without checked evidence"


def test_fallback_quote_not_in_note():
    assert fallback(reply(use("option_detail", option_id=ALT)),
                    reply(submit(ALT, kind="context", evidence="Houston is closed all week"))) == "deviation without checked evidence"


def test_fallback_flag_not_returned():
    assert fallback(reply(use("option_detail", option_id=ALT)),
                    reply(submit(ALT, kind="flag", evidence="trucks are dirty"))) == "deviation without checked evidence"


def test_fallback_deviation_without_option_detail():
    assert fallback(reply(submit(ALT, kind="context", evidence="Dallas has a convention"))) == "deviation without option_detail"


def test_escalate_needs_evidence_but_not_option_detail():
    assert fallback(reply(submit("escalate"))) == "deviation without checked evidence"
    rec, _ = run(reply(submit("escalate", kind="context", evidence="RM froze fee changes")))
    assert (rec.source, rec.option_id) == ("ai", "escalate")


def test_fallback_bad_setting_name():
    bad = [{"setting": "weather", "quote": "Dallas has a convention"}]
    assert fallback(reply(submit(conflicts=bad))) == "assumption conflict not quoted from the note"
    good = [{"setting": "dropoff_fee", "quote": "RM froze fee changes"}]
    rec, _ = run(reply(submit(conflicts=good)))
    assert rec.assumption_conflicts == ["dropoff_fee: “RM froze fee changes”"]


def test_per_call_timeout_is_remaining_time():
    times = iter([0, 0, 10, 30])
    _, client = run(reply(use("branch_state", branch="Dallas")), reply(use("branch_state", branch="Waco")),
                    reply(submit()), clock=lambda: next(times))
    assert client.timeouts == [45, 35, 15]


def test_sdk_accepts_fallbacks_and_effort():
    import anthropic
    params = inspect.signature(anthropic.resources.beta.messages.Messages.create).parameters
    assert {"fallbacks", "betas", "output_config", "tool_choice"} <= set(params)


def test_system_prompt_names_three_groups_and_forbids_numbers():
    for phrase in ("HQ network ops", "Branch managers", "Revenue management", "no digits and no number words"):
        assert phrase in agent.SYSTEM
    assert not agent.has_numbers(agent.SYSTEM.replace("submit_recommendation", ""))


def test_on_step_called_once_per_tool_call():
    seen = []
    agent.recommend(GAP, NOTE, NET, SETTINGS, PLAN, on_step=lambda name, args: seen.append((name, args)),
                    client=Fake(reply(use("branch_state", branch="Dallas"), use("lane_traffic", origin="Dallas", dest="Austin")),
                                reply(submit())))
    assert seen == [("branch_state", {"branch": "Dallas"}), ("lane_traffic", {"origin": "Dallas", "dest": "Austin"})]
