"""Shared number and price formatting."""

from __future__ import annotations

import math
from collections.abc import Sequence


def parse_float(value: object) -> float | None:
    """Parse a quote field, returning ``None`` for blanks and sentinels."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip().replace(",", "")
    if text in {"", "-", "--", "null", "None"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def plausible_price(value: float | None, anchors: Sequence[float]) -> float | None:
    """Drop quote fields that are not on the same scale as the minute bars.

    A mis-indexed quote array sometimes yields volume or turnover in a price
    slot. Those values are far outside the session range and are ignored.
    """
    if value is None or value <= 0:
        return None
    finite = [item for item in anchors if item > 0 and math.isfinite(item)]
    if not finite:
        return value
    low, high = min(finite), max(finite)
    if value < low * 0.5 or value > high * 1.5:
        return None
    return value


def price_decimals(reference: float) -> int:
    """Two decimals for stocks and indexes, three for sub-10 yuan names such as ETFs."""
    return 2 if abs(reference) >= 10 else 3


def format_price(value: float, reference: float) -> str:
    return f"{value:.{price_decimals(reference)}f}"


def format_pct(value: float, *, signed: bool = True) -> str:
    percent = value * 100
    if signed:
        return f"{percent:+.2f}%"
    return f"{percent:.2f}%"


def format_volume(value: float, unit: str) -> str:
    if value >= 1e8:
        return f"{value / 1e8:.2f} 亿{unit}"
    if value >= 1e4:
        return f"{value / 1e4:.2f} 万{unit}"
    return f"{value:.0f} {unit}"


def format_amount(value: float) -> str:
    """Format turnover in yuan."""
    if value >= 1e8:
        return f"{value / 1e8:.2f} 亿元"
    if value >= 1e4:
        return f"{value / 1e4:.2f} 万元"
    return f"{value:.0f} 元"
