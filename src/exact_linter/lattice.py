"""Fast integer-relation finding against a fixed set of constants.

The question "are there small integers r with r0*x + r1*c1 + ... + rn*cn = 0?"
is a short-vector problem, and LLL lattice reduction answers it. A linter asks
it thousands of times with a different x but always the same few constants, so
the constants' part of the lattice is reduced once and kept: each new x then
only has to be folded into an already reduced basis, which takes a few steps
instead of a full search. For a file full of floats that is the difference
between tens of milliseconds a literal and a couple.

Coefficients are exact Python integers throughout; floats only steer the
reduction. A steering error could therefore miss a relation but never invent
one, and callers verify every relation at high precision regardless.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from operator import mul
from typing import Any

import mpmath

_DELTA = 0.99  # Lovasz condition; closer to 1 is slower and finds shorter vectors
_MAX_STEPS = 5000  # far more than any lattice this small needs

Rows = list[list[int]]


class _Basis:
    """Lattice rows plus the Gram-Schmidt data LLL needs, kept in step."""

    def __init__(self, rows: Rows) -> None:
        self.rows = rows
        n = len(rows)
        self.mu = [[0.0] * n for _ in range(n)]
        self.r = [[0.0] * n for _ in range(n)]
        self.norm = [0.0] * n

    def extended(self, row: list[int]) -> _Basis:
        """A copy with one more row, reusing the orthogonalization so far."""
        copy = _Basis([*map(list, self.rows), row])
        for i, (mu, r, norm) in enumerate(zip(self.mu, self.r, self.norm)):
            copy.mu[i][: len(mu)] = mu
            copy.r[i][: len(r)] = r
            copy.norm[i] = norm
        return copy

    def _orthogonalize(self, k: int) -> None:
        rows, mu, r, norm = self.rows, self.mu, self.r, self.norm
        row, mu_k, r_k = rows[k], mu[k], r[k]
        for j in range(k):
            mu_j = mu[j]
            projection = float(sum(map(mul, row, rows[j])))
            for i in range(j):
                projection -= mu_j[i] * r_k[i]
            r_k[j] = projection
            mu_k[j] = projection / norm[j]
        remainder = float(sum(map(mul, row, row)))
        for j in range(k):
            remainder -= mu_k[j] * r_k[j]
        norm[k] = max(remainder, 1e-9)

    def _size_reduce(self, k: int) -> None:
        """Subtract multiples of earlier rows until row k is as short as they
        can make it. Repeats because the first pass, on a long row, is only as
        accurate as a float."""
        rows, mu = self.rows, self.mu
        for _ in range(50):
            self._orthogonalize(k)
            changed = False
            mu_k = mu[k]
            for j in range(k - 1, -1, -1):
                q = round(mu_k[j])
                if q:
                    changed = True
                    rows[k] = [a - q * b for a, b in zip(rows[k], rows[j])]
                    mu_j = mu[j]
                    for i in range(j):
                        mu_k[i] -= q * mu_j[i]
                    mu_k[j] -= q
            if not changed:
                return

    def reduce(self, start: int = 0) -> None:
        """LLL-reduce in place, given that rows before `start` already are."""
        rows, mu, norm = self.rows, self.mu, self.norm
        k = start
        for _ in range(_MAX_STEPS):
            if k >= len(rows):
                return
            self._size_reduce(k)
            if k == 0 or norm[k] >= (_DELTA - mu[k][k - 1] ** 2) * norm[k - 1]:
                k += 1
            else:
                rows[k - 1], rows[k] = rows[k], rows[k - 1]
                k -= 1


@lru_cache(maxsize=256)
def _constants_basis(constants: Callable[[], tuple[Any, ...]], places: int) -> _Basis:
    """The reduced lattice of the constants alone, scaled by 10**places.

    Rows are (coefficient of x, coefficients of the constants..., scaled value
    of the combination). The constants are rounded once, up front, and every
    row's last entry is an exact combination of those integers: folding in x
    multiplies rows by numbers as large as the scale itself, which would blow
    any rounding done row by row up into nonsense. Scaling up a few digits at a
    time keeps numbers small enough for the float side to be accurate.
    """
    with mpmath.workdps(places + 20):
        values = constants()
        n = len(values)
        coefficients = [[int(i == j) for j in range(n)] for i in range(n)]
        for step in (*range(2, places, 3), places):
            scale = mpmath.mpf(10) ** step
            scaled = [int(mpmath.nint(scale * value)) for value in values]
            basis = _Basis(
                [[0, *row, sum(c * v for c, v in zip(row, scaled))] for row in coefficients]
            )
            basis.reduce()
            coefficients = [row[1:-1] for row in basis.rows]
    return basis


def find_relation(
    x: Any, constants: Callable[[], tuple[Any, ...]], places: int, max_coeff: int
) -> list[int] | None:
    """The smallest integers r, r[0] != 0, with r[0]*x + r[1]*c1 + ... ~ 0.

    `constants` is a function (it is evaluated once per precision and used as
    the cache key). `places` is how many decimal places of x are meaningful.
    Returns None when nothing with coefficients up to `max_coeff` turns up;
    anything it does return still has to be checked against x.
    """
    if places < 1:
        return None
    known = _constants_basis(constants, places)
    n = len(known.rows)
    scaled = int(mpmath.nint(x * mpmath.mpf(10) ** places))
    basis = known.extended([1, *([0] * n), scaled])
    basis.reduce(start=n)
    candidates = [row for row in basis.rows if row[0]]
    best = min(candidates, key=lambda row: sum(a * a for a in row))
    relation = best[:-1]
    return relation if max(map(abs, relation)) <= max_coeff else None
