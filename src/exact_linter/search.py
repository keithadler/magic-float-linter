"""Integer-relation searches for constants the lookup table does not list.

Each search asks one narrow question ("is x a rational combination of
pi, e, ln 2, sqrt 2 and sqrt 3?", "is x a root of a small quadratic?") and
turns a yes into a readable Python expression. Asking a handful of specific
questions, rather than handing the number to a general-purpose identifier such
as ``mpmath.identify``, is what keeps this fast, keeps the answers in the form
a person would write (``1 / math.sqrt(11)``, not ``sqrt(44)/22``), and makes
the size of the space being searched - and so the evidence a match needs -
something that can be reasoned about.

Everything here works on positive numbers; the caller deals with signs.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from typing import Any

import mpmath

from .expr import as_operand, evaluate
from .lattice import find_relation

# coefficients larger than these would cost more evidence than a literal has
MAX_LINEAR_COEFF = 1000
MAX_EXPONENT_COEFF = 64
MAX_LOG_ARGUMENT = 10_000

LINEAR_RANGE = (1e-3, 1e5)  # outside it, a sum of small constants is implausible

# digits beyond this many add no evidence worth having, only work
MAX_SEARCH_DIGITS = 30

LINEAR_ATOMS = ("math.pi", "math.e", "math.log(2)", "math.sqrt(2)", "math.sqrt(3)")

# Independent primes plus pi. Deliberately excludes 10 (= 2*5): including it
# creates a built-in linear dependency (ln10 - ln2 - ln5 = 0) that gets
# found instead of any relation involving x. 7 and 11 are there for constants like
# astropy's neutrino correction, 7/8 * (4/11)**(4/3). Powers of e get their own,
# smaller basis: adding e to the full one makes short noise relations likelier.
Bases = tuple[int | str, ...]
MONOMIAL_BASES: tuple[Bases, ...] = ((2, 3, 5, 7, 11, "pi"), (2, 3, 5, "pi", "e"))
LOG_BASES: Bases = (2, 3, 5, 7, "pi")
RATIONAL_LOG_BASES: Bases = (2, 3, 5, 7)


# Constants worth trying small multiples and fractions of. The general searches
# below cover them in theory, but among six unknowns 350*pi drowns: noise offers
# relations with smaller numbers in them.
MULTIPLES_OF: tuple[str, ...] = (
    "math.pi",
    "math.e",
    "math.log(2)",
    "math.log(3)",
    "math.log(10)",
    "math.sqrt(2)",
    "math.sqrt(3)",
    "math.sqrt(5)",
    "math.sqrt(6)",
    "math.sqrt(math.pi)",
    "math.sqrt(2 * math.pi)",
    "math.pi ** 2",
    "math.pi * math.log(2)",
)

# what an expression costs to write down: its digits, and one for each name
_SYMBOL_RE = re.compile(r"\bmath\.\w+|\d")


@dataclass(frozen=True)
class Relation:
    """An exact expression that a search found for a number."""

    # Python source, most natural first: ("2 ** (1 / 3) / math.pi",)
    spellings: tuple[str, ...]
    value: Any  # mpmath number, at the caller's working precision
    tier: str  # "pslq" (sums, roots, logs) or "logspace" (products of powers)

    @property
    def cost(self) -> int:
        """Digits of evidence it takes to pick this expression out from all
        those that are no longer: about one for each symbol in it."""
        return len(_SYMBOL_RE.findall(self.spellings[0]))

    def suggestion_for(self, x: Any) -> str:
        """The first spelling that evaluates to exactly the double x is, so that
        --fix can use it without changing the program; or else just the first."""
        target = float(x)
        return next((s for s in self.spellings if evaluate(s) == target), self.spellings[0])


def notation(suggestion: str) -> str:
    """An expression in plain mathematical notation: "2**(1/3)/pi"."""
    form = re.sub(r"\bmath\.log\(", "ln(", suggestion)
    return form.replace("math.", "").replace(" ", "")


def _constant(base: int | str) -> Any:
    return getattr(mpmath, base) + 0 if isinstance(base, str) else mpmath.mpf(base)


def _name(base: int | str) -> str:
    return f"math.{base}" if isinstance(base, str) else str(base)


def _linear_constants() -> tuple[Any, ...]:
    return (
        mpmath.mpf(1),
        mpmath.pi + 0,
        mpmath.e + 0,
        mpmath.log(2),
        mpmath.sqrt(2),
        mpmath.sqrt(3),
    )


@lru_cache(maxsize=None)
def _logs_of(bases: Bases) -> Callable[[], tuple[Any, ...]]:
    return lambda: tuple(mpmath.log(_constant(base)) for base in bases)


def _decimal_places(x: Any, digits: int) -> int:
    """How many decimal places x is known to, given its significant digits."""
    exponent = int(mpmath.floor(mpmath.log10(abs(x))))
    return min(digits, MAX_SEARCH_DIGITS) - 1 - exponent


def _scaled(coefficient: Fraction, atom: str) -> tuple[str, ...]:
    """Spellings of coefficient * atom, most natural first."""
    p = _integer_source(abs(coefficient.numerator))
    q = _integer_source(coefficient.denominator)
    numerator = atom if p == "1" else f"{p} * {atom}"
    if q == "1":
        return (numerator,)
    return (f"{numerator} / {q}", f"{p} / {q} * {atom}", f"{atom} * {p} / {q}")


def _square_part(n: int) -> tuple[int, int]:
    """(s, r) with n = s*s*r and r free of square factors."""
    s, r, factor = 1, n, 2
    while factor * factor <= r:
        while r % (factor * factor) == 0:
            r //= factor * factor
            s *= factor
        factor += 1
    return s, r


# --- multiples: x = p/q * c or p/(q*c), with c a well-known constant ---------


@lru_cache(maxsize=16)
def _multiples_of(precision: int) -> tuple[tuple[str, Any], ...]:
    names = {name: getattr(mpmath, name) for name in ("pi", "e", "log", "sqrt")}
    with mpmath.workprec(precision):
        return tuple(
            # source text from the list above, not from anywhere else
            (atom, eval(atom.replace("math.", ""), {"__builtins__": {}}, names) + 0)
            for atom in MULTIPLES_OF
        )


def _multiples(x: Any, digits: int) -> Iterator[Relation]:
    tolerance = mpmath.mpf(10) ** (1 - digits)
    for atom, value in _multiples_of(mpmath.mp.prec):
        for inverse in (False, True):
            ratio = x * value if inverse else x / value
            shift = int(mpmath.floor(mpmath.log10(ratio)))
            if abs(shift) < 6:
                shift = 0  # only powers of ten that would be written as such
            ratio /= mpmath.mpf(10) ** shift
            fraction = Fraction(float(ratio)).limit_denominator(1000)
            if fraction == 0 or abs(_as_mpf(fraction) - ratio) > ratio * tolerance:
                continue
            coefficient = fraction * Fraction(10) ** shift
            if not inverse:
                yield Relation(_scaled(coefficient, atom), _as_mpf(coefficient) * value, "pslq")
                continue
            p, q = _integer_source(coefficient.numerator), coefficient.denominator
            divisor = as_operand(atom) if q == 1 else f"({_integer_source(q)} * {atom})"
            yield Relation((f"{p} / {divisor}",), _as_mpf(coefficient) / value, "pslq")


# --- sums: x = a + b*pi + c*e + d*ln 2 + ... --------------------------------


def _linear(x: Any, digits: int) -> Relation | None:
    relation = find_relation(
        x, _linear_constants, _decimal_places(x, digits), MAX_LINEAR_COEFF
    )
    if relation is None or not any(relation[2:]):
        return None  # a plain rational is the rational tier's business
    constant = Fraction(-relation[1], relation[0])
    terms = [
        (Fraction(-c, relation[0]), atom, value)
        for c, atom, value in zip(relation[2:], LINEAR_ATOMS, _linear_constants()[1:])
        if c
    ]
    total = _as_mpf(constant) + sum(_as_mpf(c) * value for c, _, value in terms)
    if len(terms) == 1 and constant == 0:
        return Relation(_scaled(terms[0][0], terms[0][1]), total, "pslq")
    parts = [(c, _scaled(c, atom)[0]) for c, atom, _ in terms]
    if constant:
        p, q = abs(constant.numerator), constant.denominator
        parts.append((constant, str(p) if q == 1 else f"{p} / {q}"))
    return Relation((_join_sum(parts),), total, "pslq")


def _as_mpf(fraction: Fraction) -> Any:
    return mpmath.mpf(fraction.numerator) / fraction.denominator


def _join_sum(parts: list[tuple[Fraction, str]]) -> str:
    # x is positive, so some term is: leading with it avoids a leading minus
    ordered = sorted(parts, key=lambda part: part[0] < 0)
    out = ordered[0][1]
    for coefficient, text in ordered[1:]:
        out += f" {'-' if coefficient < 0 else '+'} {text}"
    return out


# --- roots of small quadratics, and square roots of them --------------------


def _quadratic(x: Any, digits: int, nested: bool) -> Relation | None:
    """x (or, when nested, x squared) as (p + s*sqrt(r)) / q."""
    root = x * x if nested else x
    try:
        # nothing fixed to reuse here - every entry depends on x - and with only
        # three of them a direct search is quick anyway
        relation = mpmath.pslq(
            [root * root, root, mpmath.mpf(1)],
            tol=mpmath.mpf(10) ** (2 - digits),
            maxcoeff=MAX_LINEAR_COEFF,
        )
    except ValueError:
        return None  # an entry too small to tell from zero
    if relation is None or relation[0] == 0 or max(map(abs, relation)) > MAX_LINEAR_COEFF:
        return None
    a, b, c = map(int, relation)
    discriminant = b * b - 4 * a * c
    if discriminant <= 0:
        return None
    s, r = _square_part(discriminant)
    if r == 1:
        return None  # rational roots: 1.8200000000000001 is not (191-sqrt(81))/100
    p, q = -b, 2 * a
    if q < 0:
        p, q = -p, -q
    if abs((p + s * mpmath.sqrt(r)) / q - root) > abs((p - s * mpmath.sqrt(r)) / q - root):
        s = -s
    shared = math.gcd(p, s, q)
    p, s, q = p // shared, s // shared, q // shared
    value = (p + s * mpmath.sqrt(r)) / q
    if p == 0:
        if nested or s < 0:
            return None  # a fourth root; the product search spells those better
        spellings = _scaled(Fraction(s, q), f"math.sqrt({r})")
        if q % r == 0:
            denominator = f"math.sqrt({r})" if q == r else f"({q // r} * math.sqrt({r}))"
            spellings = (f"{s} / {denominator}", *spellings)
        return Relation(spellings, value, "pslq")
    radical = _scaled(Fraction(abs(s)), f"math.sqrt({r})")[0]
    if p > 0:
        top = f"{p} {'-' if s < 0 else '+'} {radical}"
    else:
        top = f"{radical} - {-p}"
    suggestion = top if q == 1 else f"({top}) / {q}"
    if nested:
        return Relation((f"math.sqrt({suggestion})",), mpmath.sqrt(value), "pslq")
    return Relation((suggestion,), value, "pslq")


# --- logarithms: x = (p/q) * ln(rational * pi**k), and log2/log10 of a rational


def _logarithm(x: Any, digits: int, function: str) -> Relation | None:
    scale = {"math.log": mpmath.mpf(1), "math.log2": mpmath.log(2), "math.log10": mpmath.log(10)}
    bases = LOG_BASES if function == "math.log" else RATIONAL_LOG_BASES
    logs = _logs_of(bases)
    relation = find_relation(
        x * scale[function], logs, _decimal_places(x, digits), MAX_EXPONENT_COEFF
    )
    if relation is None or not any(relation[1:]):
        return None
    exponents = [Fraction(-r, relation[0]) for r in relation[1:]]
    common = math.lcm(*(e.denominator for e in exponents))
    integers = [int(e * common) for e in exponents]
    shared = math.gcd(*integers)
    integers = [n // shared for n in integers]
    coefficient = Fraction(shared, common)
    if (function, integers) in (("math.log2", [1, 0, 0, 0]), ("math.log10", [1, 0, 1, 0])):
        return None  # log2(2) and log10(10) are 1: x is a plain rational
    if mpmath.fdot(integers, logs()) < 0:
        return None  # cannot happen for x > 0, short of a spurious relation
    if coefficient.denominator == 1:  # 2*ln(2) reads better as ln(4)
        integers = [n * coefficient.numerator for n in integers]
        coefficient = Fraction(1)
    argument, argument_value = _product(dict(zip(bases, integers)))
    if argument is None:
        return None
    value = _as_mpf(coefficient) * mpmath.log(argument_value) / scale[function]
    return Relation(_scaled(coefficient, f"{function}({argument})"), value, "pslq")


def _product(exponents: dict[int | str, int]) -> tuple[str | None, Any]:
    """Source and value of a product of integer powers, e.g. "4 / math.pi"."""
    value = mpmath.mpf(1)
    for base, exponent in exponents.items():
        value *= _constant(base) ** exponent
    top, bottom, over, under = _split(exponents)
    if max(top, bottom) > MAX_LOG_ARGUMENT:
        return None, value
    return _fraction_source(top, bottom, over, under), value


def _integer_source(n: int) -> str:
    """The integer as a person would write it: 3.5e23 rather than 24 digits."""
    text = str(n)
    mantissa = text.rstrip("0")
    if len(text) - len(mantissa) < 6:
        return text
    return f"{mantissa[0]}{'.' if mantissa[1:] else ''}{mantissa[1:]}e{len(text) - 1}"


def _fraction_source(top: int, bottom: int, over: list[str], under: list[str]) -> str:
    def side(number: int, names: list[str]) -> list[str]:
        return names if number == 1 and names else [_integer_source(number), *names]

    numerator = " * ".join(side(top, over))
    if bottom == 1 and not under:
        return numerator
    denominator = side(bottom, under)
    if len(denominator) == 1 and "**" not in denominator[0]:
        return f"{numerator} / {denominator[0]}"
    joined = " * ".join(denominator)
    return f"{numerator} / {joined if len(denominator) == 1 else f'({joined})'}"


# --- products of powers: x = 2**a * 3**b * ... * pi**k ----------------------


def _monomial(x: Any, digits: int, bases: Bases) -> Relation | None:
    # an error of one part in 10**n in x is an error of 10**-n in its log
    places = min(digits, MAX_SEARCH_DIGITS) - 1
    relation = find_relation(mpmath.log(x), _logs_of(bases), places, MAX_EXPONENT_COEFF)
    if relation is None:
        return None
    exponents = {b: Fraction(-r, relation[0]) for b, r in zip(bases, relation[1:]) if r}
    if not exponents:
        return None  # x is 1
    if all(isinstance(b, int) and e.denominator == 1 for b, e in exponents.items()):
        # An exact rational in disguise: the rational tier's territory, which
        # already declined. A missing pi alone does not mean that - x can still
        # be an irrational root of a rational, such as a cube root of 343/29282.
        return None
    value = mpmath.mpf(1)
    for base, e in exponents.items():
        value *= _constant(base) ** _as_mpf(e)
    return Relation(_power_spellings(exponents), value, "logspace")


def _power_spellings(exponents: dict[int | str, Fraction]) -> tuple[str, ...]:
    exponents = dict(exponents)
    growth = exponents.pop("e", Fraction(0))
    index = math.lcm(*(e.denominator for e in exponents.values())) if exponents else 1
    if index == 2:
        spellings = _square_root_spellings(exponents)
    else:
        spellings = (_general_spelling(exponents) if exponents else "",)
    if growth == 0:
        return spellings
    spelled = spellings[0]
    if growth == 1:
        factor = "math.e"
    else:
        p, q = growth.numerator, growth.denominator
        factor = f"math.exp({p})" if q == 1 else f"math.exp({p} / {q})"
    if not spelled:
        return (factor,)
    if growth == -1:
        return (f"{spelled} / math.e", f"{as_operand(spelled)} * math.exp(-1)")
    # "math.sqrt(math.pi / 2) * math.exp(-1 / 2)"
    return (f"{spelled} * {factor}",)


def _square_root_spellings(exponents: dict[int | str, Fraction]) -> tuple[str, ...]:
    """Half-integer powers, with whole squares pulled out: 3 * sqrt(5*pi) / 4."""
    # rounding toward zero makes 2**(-3/2) be 2**-1 * 2**(-1/2), not 2**-2 * 2**(1/2)
    outer = {base: int(e) for base, e in exponents.items()}
    inner = {base: 1 if e > 0 else -1 for base, e in exponents.items() if e.denominator == 2}
    top, bottom, over, under = _split(outer)
    root_top, root_bottom, root_over, root_under = _split(inner)

    root = f"math.sqrt({_fraction_source(root_top, root_bottom, root_over, root_under)})"
    lead = [] if top == 1 and not over else [_fraction_source(top, 1, over, [])]
    numerator = " * ".join([*lead, root])
    if bottom == 1 and not under:
        spelling = numerator
    else:
        spelling = f"{numerator} / {as_operand(_fraction_source(bottom, 1, under, []))}"
    if root_top > 1 or root_over:
        return (spelling,)
    # nothing but a denominator under the root: 1 / sqrt(10) beats sqrt(1 / 10)
    root = f"math.sqrt({_fraction_source(root_bottom, 1, root_under, [])})"
    return (_fraction_source(top, bottom, over, [*under, root]), spelling)


def _split(powers: dict[int | str, int]) -> tuple[int, int, list[str], list[str]]:
    top = bottom = 1
    over: list[str] = []
    under: list[str] = []
    for base, e in powers.items():
        if e == 0:
            continue
        if isinstance(base, int):
            if e > 0:
                top *= base**e
            else:
                bottom *= base**-e
        else:
            power = _name(base) if abs(e) == 1 else f"{_name(base)} ** {abs(e)}"
            (over if e > 0 else under).append(power)
    return top, bottom, over, under


def _general_spelling(exponents: dict[int | str, Fraction]) -> str:
    """Any other powers: 7 / (2 ** (1 / 3) * 11 ** (4 / 3))."""
    whole = {b: int(e) for b, e in exponents.items() if e.denominator == 1}
    top, bottom, over, under = _split(whole)
    grouped: dict[Fraction, int] = {}  # 2**(3/10) * 5**(3/10) is 10**(3/10)
    for base, e in exponents.items():
        if e.denominator == 1:
            continue
        if isinstance(base, int):
            grouped[e] = grouped.get(e, 1) * base
        else:
            (over if e > 0 else under).append(_root_source(_name(base), abs(e)))
    for e, number in sorted(grouped.items(), key=lambda item: -abs(item[0])):
        (over if e > 0 else under).insert(0, _root_source(str(number), abs(e)))
    return _fraction_source(top, bottom, over, under)


def _root_source(base: str, exponent: Fraction) -> str:
    if exponent == Fraction(1, 2):
        return f"math.sqrt({base})"
    return f"{base} ** ({exponent.numerator} / {exponent.denominator})"


def _exponential_of_pi(x: Any, digits: int) -> Relation | None:
    """x = exp(p*pi/q), the one family of exponentials the products miss."""
    ratio = mpmath.log(x) / mpmath.pi
    if abs(ratio) > 100 or abs(ratio) < mpmath.mpf("1e-2"):
        return None
    fraction = Fraction(float(ratio)).limit_denominator(24)
    value = mpmath.exp(_as_mpf(fraction) * mpmath.pi)
    if fraction == 0 or abs(value - x) > abs(value) * mpmath.mpf(10) ** (1 - digits):
        return None
    spelled = _scaled(fraction, "math.pi")[0]
    sign = "-" if fraction < 0 else ""
    return Relation((f"math.exp({sign}{spelled})",), value, "pslq")


def relations(x: Any, digits: int, products: bool) -> Iterator[Relation]:
    """Every exact expression the searches find for x > 0, unverified and
    ungated: the caller checks each against the literal and its evidence.

    `products` turns on the logarithmic-space search, which needs slightly
    more digits than the others to mean anything.
    """
    found: list[Relation | None] = [*_multiples(x, digits)]
    if LINEAR_RANGE[0] < x < LINEAR_RANGE[1]:
        found.append(_linear(x, digits))
        found.append(_quadratic(x, digits, nested=False))
        found.append(_quadratic(x, digits, nested=True))
        for function in ("math.log", "math.log2", "math.log10"):
            found.append(_logarithm(x, digits, function))
    found.append(_exponential_of_pi(x, digits))
    if products:
        found.extend(_monomial(x, digits, bases) for bases in MONOMIAL_BASES)
    yield from (relation for relation in found if relation is not None)
