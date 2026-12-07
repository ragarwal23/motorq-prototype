from types import SimpleNamespace

from rebalance.data import make_network
from rebalance.economics import branch_impact, plan_greedy
from rebalance.explain import build_facts, money, numbers_grounded, summarize, template_summary
from rebalance.models import Settings


def facts():
    plan = plan_greedy(make_network(), Settings())
    return build_facts("action", plan.actions[0], plan, Settings())


def test_money_formats_negative_and_commas():
    assert money(-16) == "-$16"
    assert money(2086) == "$2,086"


def test_numbers_grounded_accepts_formatted_copies():
    assert numbers_grounded("Value is $2,086 or 2086.", {"value": "$2,086"})
    assert not numbers_grounded("Value is $9,999.", {"value": "$2,086"})


def test_templates_are_grounded():
    plan = plan_greedy(make_network(), Settings())
    for kind, item in [("plan", None), ("action", plan.actions[0]), ("branch", branch_impact(make_network(), Settings(), plan)[0])]:
        for audience in ("hq", "branch", "revenue"):
            assert numbers_grounded(template_summary(audience, build_facts(kind, item, plan, Settings())), build_facts(kind, item, plan, Settings()))


class Client:
    def __init__(self, text=None, error=False): self.text, self.error = text, error
    @property
    def messages(self): return self
    def create(self, **_):
        if self.error: raise RuntimeError("nope")
        return SimpleNamespace(content=[SimpleNamespace(text=self.text)])


def test_summarize_fallbacks_and_grounded_answer(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # empty, so load_dotenv() cannot pull the real key from .env
    f = facts()
    assert summarize("hq", f)[1] == "template"
    assert summarize("hq", f, Client("saves $9,999"))[1] == "template"
    assert summarize("hq", f, Client(error=True))[1] == "template"
    assert summarize("hq", f, Client("The value is " + f["net_value"] + "."))[1] == "ai"



def test_best_alternative_is_never_the_action_itself():
    plan = plan_greedy(make_network(), Settings())
    action = plan.actions[0]
    nothing = action.model_copy(update={"method": "nothing", "net_value": 0, "cost": 0})
    # The gap holds an equal copy of the action plus "nothing": the displayed alternative is "no action".
    only = plan.model_copy(update={"gap_options": {"gap": [action.model_copy(), nothing]}})
    assert build_facts("action", action, only, Settings())["best_alternative_method"] == "no action"


def test_fee_facts_use_charged_route():
    plan = plan_greedy(make_network(), Settings())
    fee = plan.actions[0].model_copy(update={"method": "dropoff_fee", "donor": "Dallas", "receiver": "Austin"})
    assert build_facts("action", fee, plan, Settings())["route"] == "Austin to Dallas"
    assert build_facts("action", fee, plan, Settings())["lever"] == "customer"


def test_relocation_template_is_grounded():
    plan = plan_greedy(make_network(), Settings())
    deal = plan.actions[0].model_copy(update={"method": "relocation", "trucks": 5, "cost": 200})
    f = build_facts("action", deal, plan, Settings())
    assert f["method"] == "customer relocation incentive"
    for audience in ("hq", "branch", "revenue"):
        assert numbers_grounded(template_summary(audience, f), f)


def test_default_client_has_short_timeout_and_no_retries(monkeypatch):
    import anthropic
    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        raise TimeoutError("slow")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", fake)
    assert summarize("hq", facts())[1] == "template"
    assert seen == {"timeout": 10.0, "max_retries": 0}
