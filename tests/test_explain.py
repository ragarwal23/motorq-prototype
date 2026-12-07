from rebalance.explain import money


def test_money_formats_negative_and_commas():
    assert money(-16) == "-$16"
    assert money(2086) == "$2,086"
    assert money(0) == "$0"


def test_explain_has_no_llm_helpers():
    import rebalance.explain as explain
    assert not {"build_facts", "numbers_grounded", "summarize", "template_summary"} & set(dir(explain))
