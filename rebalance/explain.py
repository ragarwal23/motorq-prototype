"""Display formatting shared by the UI. The model never formats numbers; code does."""
from __future__ import annotations


def money(value: float) -> str:
    """Format dollars consistently for the UI: -$16, $2,086."""
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def money_range(low: float, high: float) -> str:
    """A low–high dollar range, or one value when both ends display the same: -$69, -$50 – $1,200."""
    lo, hi = money(low), money(high)
    return lo if lo == hi else f"{lo} – {hi}"
