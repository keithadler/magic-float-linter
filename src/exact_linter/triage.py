"""Decide which float literals are worth trying to recognize.

Most floats in real code are boring (0.5, tolerances, table data). Skipping
them aggressively is what keeps the false-positive rate near zero: a literal
only reaches the recognition engine when it carries enough digits to serve
as evidence for a claim.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal

from .extract import FloatLiteral

MIN_DIGITS = 6
FLOAT_DIGITS = 16  # decimal digits a float can tell apart, near enough
MAX_SMALL_INTEGRAL = 1_000_000
MAX_DATA_SEQUENCE = 3  # literals in numeric sequences longer than this are treated as data


def significant_digits(text: str) -> int:
    t = text.lower().replace("_", "").lstrip("+-")
    mantissa = t.split("e", 1)[0].replace(".", "").lstrip("0")
    return len(mantissa)


def evidence_digits(text: str) -> int:
    """How many digits of a literal say something about the number it means.

    That is all of them, except in a literal that is a printed float. A float
    holds not quite 16 digits; print more and the rest are the float's own
    rounding error, plus whatever the arithmetic behind it added. Python shows
    math.pi / 3 as 1.0471975511965976, but pi/3 is 1.04719755119659774...
    """
    digits = significant_digits(text)
    if digits <= FLOAT_DIGITS:
        return digits
    try:
        printed = Context(prec=digits).create_decimal_from_float(float(text))
        return FLOAT_DIGITS if printed == Decimal(text) else digits
    except (ValueError, ArithmeticError):
        return digits


def is_placeholder(text: str) -> bool:
    """True for digits typed by running a finger along the keyboard: 1.23456789.

    They are common in tests, docs and defaults, and land close enough to
    tenths of 1/81 (0.0123456790...) to be mistaken for a misprint of one.
    """
    mantissa = text.lower().replace("_", "").split("e", 1)[0]
    digits = mantissa.lstrip("+-").replace(".", "").lstrip("0")
    run = 1
    for previous, current in zip(reversed(digits[:-1]), reversed(digits)):
        if (int(previous) + 1) % 10 != int(current):
            break
        run += 1
    return run >= 6 and 2 * run >= len(digits)


def is_round_off(value: float, digits: int) -> bool:
    """True for a short decimal seen through floating-point arithmetic, such as
    0.30000000000000004. Somebody pasted a computed 0.3; there is no constant."""
    if digits < 15:
        return False
    short = float(f"{value:.12g}")
    return abs(value - short) <= 8 * math.ulp(value) and significant_digits(repr(short)) <= 8


def skip_reason(lit: FloatLiteral, min_digits: int = MIN_DIGITS) -> str | None:
    """Return why this literal should be skipped, or None if it is a candidate."""
    try:
        value = float(lit.text)
    except ValueError:
        return "unparseable"
    if math.isnan(value) or math.isinf(value):
        return "non-finite"
    if value == 0:
        return "zero"
    digits = significant_digits(lit.text)
    if digits < min_digits:
        return f"fewer than {min_digits} significant digits"
    if abs(value) < MAX_SMALL_INTEGRAL and value == int(value):
        return "small integral value"
    if lit.sequence_size > MAX_DATA_SEQUENCE:
        return "inside a numeric data sequence"
    if is_placeholder(lit.text):
        return "placeholder digits"
    if is_round_off(value, digits):
        return "round-off of a short decimal"
    return None
