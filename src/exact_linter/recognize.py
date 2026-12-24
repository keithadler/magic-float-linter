"""Recognition engine: table lookup, then rational check, then relation search.

Beyond naming a constant, the engine also measures how much numerical
accuracy a literal *loses* by being written out as a short decimal instead
of the exact form. A literal like 3.14159 names pi but is only accurate to
six digits inside a double that holds sixteen; that lost precision is often
a real bug, and it is reported as a truncation.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from typing import Any

import mpmath

from . import confidence
from .constants import ConstantEntry, Row, table
from .expr import as_operand, parse
from .search import notation, relations
from .triage import evidence_digits

PSLQ_MIN_DIGITS = 10  # relation searches need strong evidence; skip short literals
LOGSPACE_MIN_DIGITS = 11
MAX_RATIONAL_DENOMINATOR = 10_000

FOLD_RANGE = (0.01, 2.0)  # sizes of entry that "1 - entry" and "entry - 1" make sense for

# A Python float carries about this many significant decimal digits
# (53 * log10(2)). A literal accurate to fewer digits than the exact form
# would give has lost precision.
DOUBLE_DIGITS = 15.95
TRUNCATION_MIN_LOST = 3  # report truncation once this many digits are lost

# Near-miss (typo) detection applies only to short, plausibly hand-typed
# literals. A value written to near-full double precision that sits a
# unit-in-the-last-place off a constant is a machine-precision artifact, not
# a typo, so cap the digits a near-miss may have.
NEAR_MISS_MAX_DIGITS = 12


@dataclass(frozen=True)
class Match:
    form: str  # exact form, e.g. "pi/180"
    suggestion: str  # replacement code, e.g. "math.pi / 180"
    note: str
    tier: str  # "table" | "rational" | "pslq" | "logspace"
    matched_digits: int
    surplus: float
    precision_lost: int = 0  # digits of accuracy lost vs. the exact form
    # a literal close to a known constant but NOT its correct rounding: a
    # written digit is actually wrong (e.g. 2.71827 for e). Likely a typo,
    # not an honest truncation.
    near_miss: bool = False

    @property
    def truncated(self) -> bool:
        # a near-miss is a wrong value, not a faithful-but-short one; don't
        # also label it a truncation
        return self.precision_lost >= TRUNCATION_MIN_LOST and not self.near_miss

    @property
    def code(self) -> str:
        """Stable finding category for --select/--ignore and per-line
        "# exact: ignore[code]" suppression. Every Match falls into exactly
        one of these three (near-miss and truncated are mutually exclusive
        by construction - see `truncated` above); whole-sequence findings
        (sequences.py) are always "sequence", the fourth code."""
        if self.near_miss:
            return "near-miss"
        if self.truncated:
            return "truncated"
        return "recognized"


def _agrees(x: Any, true_value: Any, digits: int) -> bool:
    """True if x equals true_value to within the last digit that x carries."""
    if true_value == 0:
        return False
    return bool(abs(x - true_value) <= abs(true_value) * mpmath.mpf(10) ** (1 - digits))


def _precision_lost(x: Any, true_value: Any) -> int:
    """Digits of accuracy the literal x loses relative to the exact value."""
    if true_value == 0:
        return 0
    rel = abs(x - true_value) / abs(true_value)
    if rel == 0:
        return 0
    accuracy = -mpmath.log10(rel)
    lost = DOUBLE_DIGITS - accuracy
    return max(0, int(mpmath.floor(lost + mpmath.mpf("0.5"))))


def _sigfig_scale(v: Any, digits: int) -> Any:
    exp = int(mpmath.floor(mpmath.log10(abs(v))))
    return mpmath.mpf(10) ** (digits - 1 - exp)


def _round_sigfigs(v: Any, digits: int) -> Any:
    """v rounded to `digits` significant figures."""
    if v == 0:
        return mpmath.mpf(0)
    scale = _sigfig_scale(v, digits)
    return mpmath.nint(v * scale) / scale


def _trunc_sigfigs(v: Any, digits: int) -> Any:
    """v truncated (chopped toward zero) to `digits` significant figures."""
    if v == 0:
        return mpmath.mpf(0)
    scale = _sigfig_scale(v, digits)
    return mpmath.mpf(int(v * scale)) / scale


def _is_faithful(x: Any, true_value: Any, digits: int) -> bool:
    """True if x is what you get by writing true_value to `digits` digits,
    whether the rest was rounded off or simply chopped."""
    if float(x) == float(true_value):
        return True
    tolerance = abs(true_value) * mpmath.mpf(10) ** (mpmath.mpf("0.5") - max(digits, 16))
    return any(
        abs(x - shortened) <= tolerance
        for shortened in (_round_sigfigs(true_value, digits), _trunc_sigfigs(true_value, digits))
    )


def _is_near_miss(x: Any, true_value: Any, digits: int) -> bool:
    """True if x is close to true_value (close enough to have matched) but is
    a *wrong* rendering of it - a written digit is actually incorrect. That is
    the signature of a typo or transcription error (2.71827 for e), as opposed
    to a faithful short rendering.

    Only short literals qualify: a near-full-precision value a unit-in-the-
    last-place off a constant is a machine artifact, not a typo.
    """
    return digits <= NEAR_MISS_MAX_DIGITS and not _is_faithful(x, true_value, digits)


def _table_match(
    x: Any,
    digits: int,
    true_value: Any,
    entry: ConstantEntry,
    table_size: int,
    form: str,
    suggestion: str,
    folded: bool,
) -> Match:
    surplus = confidence.table_surplus(digits, table_size)
    if folded:
        surplus -= confidence.FOLD_PENALTY
    near_miss = _is_near_miss(x, true_value, digits)
    if near_miss:
        surplus -= confidence.NEAR_MISS_PENALTY
    return Match(
        form=form,
        suggestion=suggestion,
        note=entry.note,
        tier="table",
        matched_digits=digits,
        surplus=surplus,
        # an older recommended value is exactly what it was meant to be; measuring
        # it against today's value would report a loss that never happened
        precision_lost=0 if entry.superseded else _precision_lost(x, true_value),
        near_miss=near_miss,
    )


def _closest(
    x: Any, digits: int, candidates: Iterator[tuple[Any, Row]]
) -> tuple[Any, Row] | None:
    """The candidate that best explains x, out of those that agree with it.

    Some constants sit within each other's tolerance window at low precision,
    most of all successive CODATA revisions. A value x is a faithful rendering
    of beats one it merely resembles; among those a current value beats a
    superseded one, since a short literal cannot tell them apart; then the
    closest wins.

    Constants known only as decimals have to be rendered faithfully. Other digits
    are not a typo, but another edition or another source: 8.31448 is neither a
    short nor a mistyped 8.314462618, it is what some equations of state use.
    """
    best: tuple[tuple[bool, bool, Any], Any, Row] | None = None
    for true_value, row in candidates:
        if not _agrees(x, true_value, digits):
            continue
        faithful = _is_faithful(x, true_value, digits)
        if row.entry.decimal is not None and not faithful:
            continue
        rank = (not faithful, row.entry.superseded, abs(x - true_value))
        if best is None or rank < best[0]:
            best = (rank, true_value, row)
    return None if best is None else (best[1], best[2])


def _match_table(x: Any, digits: int, extra: tuple[ConstantEntry, ...] = ()) -> Match | None:
    rows = table(extra)
    approx = float(x)
    # Comparing at 60 digits is slow and nearly every row is nowhere near, so
    # compare as floats first, with enough slack to never rule out a real match.
    slack = max(10.0 ** (1 - digits), 1e-15) * 1.01

    def near(value: float) -> bool:
        return abs(approx - value) <= abs(value) * slack + 1e-15 * abs(approx)

    found = _closest(x, digits, ((row.value, row) for row in rows if near(row.approx)))
    if found is not None:
        true_value, row = found
        entry = row.entry
        return _table_match(
            x, digits, true_value, entry, len(rows), entry.label, entry.suggestion, folded=False
        )

    # Folding: a literal may be a simple transformation of an entry we listed
    # only in its plain form. That extends the table's reach for free, at a
    # confidence charge for the wider search. The literal is always compared
    # with the transformed constant, never the other way round: 1 - 0.0594592
    # agrees with 1 - 0.0594631 to six digits, but the literals only share four.
    def folds() -> Iterator[tuple[Any, Row]]:
        for row in rows:
            if row.approx and near(1 / row.approx):
                yield 1 / row.value, row

    found = _closest(x, digits, folds()) if x != 0 else None
    if found is not None:
        true_value, row = found
        entry = row.entry
        if parse(entry.suggestion) is not None:  # not "define a named constant ..."
            return _table_match(
                x,
                digits,
                true_value,
                entry,
                len(rows),
                f"1/({entry.label})",
                f"1 / {as_operand(entry.suggestion)}",
                folded=True,
            )

    # Complement folding (1 - entry, e.g. exponential-saturation constants like
    # 1 - 1/e) and shift folding (entry - 1), for mathematical constants of
    # ordinary size: "1 - Avogadro's number" and "1 - Planck's constant" are
    # nonsense, and the latter would claim every 0.999999. A misprinted
    # *transformation* of a constant is too long a story to be the likeliest
    # one, so these only count when the literal is faithful.
    for row in rows:
        entry = row.entry
        if entry.decimal is not None or not FOLD_RANGE[0] < row.approx < FOLD_RANGE[1]:
            continue
        if parse(entry.suggestion) is None:
            continue
        operand = as_operand(entry.suggestion)
        for true_value, estimate, form, suggestion in (
            (1 - row.value, 1 - row.approx, f"1-({entry.label})", f"1 - {operand}"),
            (row.value - 1, row.approx - 1, f"({entry.label})-1", f"{operand} - 1"),
        ):
            if (
                near(estimate)
                and _agrees(x, true_value, digits)
                and _is_faithful(x, true_value, digits)
            ):
                return _table_match(
                    x, digits, true_value, entry, len(rows), form, suggestion, folded=True
                )
    return None


def _match_rational(x: Any, digits: int) -> Match | None:
    frac = Fraction(float(x)).limit_denominator(MAX_RATIONAL_DENOMINATOR)
    if frac.denominator == 1:
        return None
    true_value = mpmath.mpf(frac.numerator) / frac.denominator
    if not _agrees(x, true_value, digits):
        return None
    reduced = frac.denominator
    for factor in (2, 5):
        while reduced % factor == 0:
            reduced //= factor
    if reduced == 1:
        # terminating decimal (denominator has only 2s and 5s), e.g. 0.125:
        # exactly representable, almost always intentional
        return None
    surplus = confidence.rational_surplus(digits, frac.numerator, frac.denominator)
    near_miss = _is_near_miss(x, true_value, digits)
    if near_miss:
        surplus -= confidence.NEAR_MISS_PENALTY
    return Match(
        form=f"{frac.numerator}/{frac.denominator}",
        suggestion=f"{frac.numerator} / {frac.denominator}",
        note="repeating decimal",
        tier="rational",
        matched_digits=digits,
        surplus=surplus,
        precision_lost=_precision_lost(x, true_value),
        near_miss=near_miss,
    )


def _match_relation(x: Any, digits: int) -> Match | None:
    """The simplest exact expression the relation searches find for x."""
    if digits < PSLQ_MIN_DIGITS or x <= 0:
        return None
    # PSLQ needs at least 53 bits of working precision; its tolerance still
    # limits claims to the evidence the literal provides
    with mpmath.workdps(max(digits, 16) + 10):
        found = [
            relation
            for relation in relations(x, digits, products=digits >= LOGSPACE_MIN_DIGITS)
            if _agrees(x, relation.value, digits)
        ]
        if not found:
            return None
        best = min(found, key=lambda relation: relation.cost)
        lost = _precision_lost(x, best.value)
        suggestion = best.suggestion_for(x)
    return Match(
        form=notation(suggestion),
        suggestion=suggestion,
        note="found by integer-relation search",
        tier=best.tier,
        matched_digits=digits,
        surplus=confidence.search_surplus(digits, best.cost),
        precision_lost=lost,
    )


def _negated(match: Match) -> Match:
    return replace(
        match,
        form=f"-{match.form}" if match.form.isalnum() else f"-({match.form})",
        suggestion=f"-{as_operand(match.suggestion)}",
    )


@lru_cache(maxsize=None)
def recognize(
    text: str,
    min_surplus: float = confidence.DEFAULT_MIN_SURPLUS,
    extra_entries: tuple[ConstantEntry, ...] = (),
) -> Match | None:
    """Try to recognize a float literal (given as source text) as an exact form.

    Results are cached by (text, min_surplus, extra_entries): the same literal
    text appears many times across a real corpus (placeholder values, planted
    test constants), and the relation searches are expensive. Callers must treat
    the returned Match as immutable - it is shared between identical calls.
    """
    digits = evidence_digits(text)
    with mpmath.workdps(max(digits, 15) + 25):
        try:
            x = mpmath.mpf(text.replace("_", ""))
        except ValueError:
            return None
        if x == 0 or not mpmath.isfinite(x) or float(x) in (0.0, float("inf"), float("-inf")):
            return None

        def confident(match: Match | None) -> bool:
            return match is not None and match.surplus >= min_surplus

        match = _match_table(x, digits, extra_entries)
        if confident(match):
            return match
        for finder in (_match_rational, _match_relation):
            match = finder(x, digits)
            if confident(match):
                return match
    if x < 0:
        # source literals never carry a sign, but sequence elements and
        # `exact identify` do: what is true of |x| is true of x, negated
        match = recognize(text.replace("-", "", 1), min_surplus, extra_entries)
        return None if match is None else _negated(match)
    return None
