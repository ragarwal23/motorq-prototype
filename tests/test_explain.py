from rebalance.explain import money, money_range


def test_money_formats_negative_and_commas():
    assert money(-16) == "-$16"
    assert money(2086) == "$2,086"
    assert money(0) == "$0"


def test_explain_has_no_llm_helpers():
    import rebalance.explain as explain
    assert not {"build_facts", "numbers_grounded", "summarize", "template_summary"} & set(dir(explain))


def test_money_range_collapses_when_equal():
    assert money_range(-69, -69) == "-$69"
    assert money_range(0, 0) == "$0"
    assert money_range(100.2, 99.8) == "$100"  # equal once rounded for display


def test_money_range_shows_both_ends():
    assert money_range(-50, 1200) == "-$50 – $1,200"
    assert money_range(-300, -69) == "-$300 – -$69"
