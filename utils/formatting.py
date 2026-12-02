from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
from typing import Any


def _to_decimal(amount: Any) -> Decimal:
    if amount is None or isinstance(amount, bool):
        return Decimal("0")
    try:
        val = Decimal(str(amount).strip())
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")
    if val.is_nan() or val.is_infinite():
        return Decimal("0")
    return val


def _group_indian_integer(digits: str) -> str:
    if len(digits) <= 3:
        return digits
    last_three = digits[-3:]
    rest = digits[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last_three


def format_inr(amount: Any, compact: bool = False) -> str:
    """Format a numeric amount in Indian Rupee style (e.g., ₹12,34,567.50 or ₹12.3 L)."""
    val = _to_decimal(amount)
    if val == 0:
        return "₹0.00"

    sign = "-" if val < 0 else ""
    abs_val = abs(val)

    if compact:
        crore = Decimal("10000000")
        lakh = Decimal("100000")
        if abs_val >= crore:
            scaled = (abs_val / crore).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            return f"{sign}₹{scaled} Cr"
        if abs_val >= lakh:
            scaled = (abs_val / lakh).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            if scaled >= Decimal("100.0"):
                crore_scaled = (abs_val / crore).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                return f"{sign}₹{crore_scaled} Cr"
            return f"{sign}₹{scaled} L"

    rounded = abs_val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return "₹0.00"

    int_part, dec_part = f"{rounded:.2f}".split(".")
    grouped_int = _group_indian_integer(int_part)
    return f"{sign}₹{grouped_int}.{dec_part}"
