"""Typing slips: a known constant with two digits swapped, or one digit wrong,
missing or extra, somewhere in the middle.

3.141592563589793 is off by a hundred-millionth, far too much for it to pass as
pi and far too little for anybody to see. What gives it away is not that it is
close to pi, as many numbers are, but that the digits after the mistake are
right again. The evidence is therefore counted from the first wrong digit on: a
number that merely comes close to a constant goes its own way from there.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

SWAPPED, WRONG, MISSING, EXTRA = "swapped", "wrong", "missing", "extra"

# Digits of a literal, from the first wrong one on, that have to be explained by
# the slip: a swap at the very end, or two right digits after a wrong one. With
# fewer, too many numbers that are only close to a constant look like a slip.
MIN_TAIL_EVIDENCE = 2.0

# A literal this long is a printed float, and its last digits may be the rounding
# errors of whatever computed it. Those take another digit to rule out.
PRINTED_DIGITS = 16

# A swapped or a missing digit leaves no choice; a wrong or an extra one can be
# any of nine.
_CHOICES = {SWAPPED: 1, MISSING: 1, WRONG: 9, EXTRA: 9}


@dataclass(frozen=True)
class Slip:
    kind: str
    position: int  # of the first wrong digit, counting from 1
    written: str  # the digits that are wrong; empty if one is missing
    meant: str  # what they should be; empty if there is one too many

    @property
    def choices(self) -> int:
        """How many slips of this kind there can be at one position."""
        return _CHOICES[self.kind]

    @property
    def cost(self) -> float:
        """The digits of evidence it takes to tell those apart."""
        return math.log10(self.choices)

    @property
    def description(self) -> str:
        at = self.position
        return {
            SWAPPED: f"digits {at} and {at + 1} are swapped: {self.written} for {self.meant}",
            WRONG: f"digit {at} is wrong: {self.written} for {self.meant}",
            MISSING: f"digit {at} is missing: {self.meant}",
            EXTRA: f"digit {at} is one too many: {self.written}",
        }[self.kind]


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _renderings(exact: str, printed: str, length: int) -> Iterator[str]:
    """The ways to write a constant with `length` digits: cut off, rounded, or
    as the float nearest to it is printed."""
    if length < 1:
        return
    yield exact[:length]
    rounded = str(int(exact[:length]) + (exact[length] >= "5"))
    if len(rounded) == length:
        yield rounded
    if len(printed) == length:
        yield printed


def find_slip(written: str, exact: str, printed: str) -> Slip | None:
    """The slip that turns a constant into what was written, if one does.

    All three are strings of significant digits: `exact` has more than anybody
    would write, `printed` is the repr of the nearest float. The first digit is
    taken to be right.
    """
    n = len(written)
    needed = MIN_TAIL_EVIDENCE + (n >= PRINTED_DIGITS)
    best: Slip | None = None
    for kind, length in ((SWAPPED, n), (MISSING, n + 1), (WRONG, n), (EXTRA, n - 1)):
        for meant in _renderings(exact, printed, length):
            p = _common_prefix(written, meant)
            if p == 0 or p >= min(n, length):
                continue
            if kind == SWAPPED:
                explained = written[p : p + 2] == meant[p : p + 2][::-1] and (
                    written[p + 2 :] == meant[p + 2 :]
                )
            elif kind == MISSING:
                explained = written[p:] == meant[p + 1 :]
            elif kind == WRONG:
                explained = written[p + 1 :] == meant[p + 1 :]
            else:
                explained = written[p + 1 :] == meant[p:]
            if not explained:
                continue
            wide = 2 if kind == SWAPPED else 1
            slip = Slip(
                kind,
                p + 1,
                written="" if kind == MISSING else written[p : p + wide],
                meant="" if kind == EXTRA else meant[p : p + wide],
            )
            if n - p - slip.cost < needed:
                continue
            if best is None or slip.cost < best.cost:
                best = slip
    return best
