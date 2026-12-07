"""Display formatting shared by the UI. The model never formats numbers; code does."""
from __future__ import annotations


def money(value: float) -> str:
    """Format dollars consistently for the UI: -$16, $2,086."""
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"
