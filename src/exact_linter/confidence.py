"""Evidence scoring: do the matched digits justify the complexity of the claim?

The core idea: a literal with d significant digits provides roughly d digits
of evidence. A claimed match "costs" the digits needed to describe it plus
the (log10) size of the space that was searched to find it. The surplus is
evidence minus cost; findings below the surplus threshold are suppressed as
likely coincidences.
"""

from __future__ import annotations

import math

DEFAULT_MIN_SURPLUS = 2.0

# effective log10 of the number of candidate expressions the integer-relation
# searches cover between them, beyond what the cost of the expression pays for
RELATION_SEARCH_DIGITS = 6.0

# folding (direct, reciprocal, complement, shift) searches the table 4x
# over, so charge log10(4) for whichever fold produced the match
FOLD_PENALTY = math.log10(4)

# a near-miss accepts values up to ten units off in the last digit, not just the
# one or two faithful renderings, so a tenth of the evidence is gone
NEAR_MISS_PENALTY = 1.0
SLIP_KINDS = 4  # swapped, wrong, missing, extra


def table_surplus(digits: int, table_size: int) -> float:
    # table entries are enumerated, so their internal complexity is already
    # paid for by the table-size term
    return digits - math.log10(table_size)


def slip_surplus(digits: int, table_size: int, choices: int) -> float:
    # A slip is one of four kinds, at any of the digits, and `choices` is how
    # many of its kind there are at each: a wrong digit can be any of nine, but
    # two digits can only be swapped in one way. And a typo is a rarer thing
    # than a constant, so it takes a digit more to believe in one.
    ways = SLIP_KINDS * digits * choices
    return digits - math.log10(table_size) - math.log10(ways) - NEAR_MISS_PENALTY


def rational_surplus(digits: int, numerator: int, denominator: int) -> float:
    # a random d-digit mantissa lies within 10^-d of some p/q with q <= Q
    # with probability ~ Q^2 * 10^-d, so the denominator is charged twice
    return digits - len(str(abs(numerator))) - 2 * len(str(denominator))


def search_surplus(digits: int, cost: int) -> float:
    return digits - cost - RELATION_SEARCH_DIGITS
