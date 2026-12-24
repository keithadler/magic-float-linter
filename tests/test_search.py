"""The relation searches: they find what is there, say it readably, and keep
quiet about noise."""

import math
import random

import mpmath
import pytest

from exact_linter.expr import evaluate
from exact_linter.lattice import find_relation
from exact_linter.recognize import recognize

# what a person would write -> what the linter should suggest, given 17 digits
EXPRESSIONS = {
    "5 * math.pi / 2": "5 * math.pi / 2",
    "350 * math.pi": "350 * math.pi",
    "math.pi + 1": "math.pi + 1",
    "2 * math.e / 3": "2 * math.e / 3",
    "3 * math.sqrt(3) / 4": "3 * math.sqrt(3) / 4",
    "math.sqrt(17)": "math.sqrt(17)",
    "1 / math.sqrt(11)": "1 / math.sqrt(11)",
    "(6 - math.sqrt(6)) / 60": "(6 - math.sqrt(6)) / 60",
    "math.sqrt((5 + math.sqrt(5)) / 10)": "math.sqrt((5 + math.sqrt(5)) / 10)",
    "3 + 2 * math.sqrt(2)": "2 * math.sqrt(2) + 3",
    "math.log(4 / math.pi)": "math.log(4 / math.pi)",
    "math.log(5) / 2": "math.log(5) / 2",
    "math.log2(3)": "math.log2(3)",
    "math.log10(3)": "math.log10(3)",
    "math.exp(3 / 10)": "math.exp(3 / 10)",
    "math.exp(-3 * math.pi)": "math.exp(-3 * math.pi)",
    "math.sqrt(math.pi / 2) / math.e": "math.sqrt(math.pi / 2) / math.e",
    "2 ** (1 / 3) / math.pi": "2 ** (1 / 3) / math.pi",
    "10 ** (3 / 10)": "10 ** (3 / 10)",
    "8 * math.sqrt(math.pi) / 15": "8 * math.sqrt(math.pi) / 15",
    "2e20 * math.pi": "2e20 * math.pi",
}


@pytest.mark.parametrize("expression", EXPRESSIONS)
def test_finds_and_spells(expression):
    value = evaluate(expression)
    match = recognize(f"{value:.17g}")
    assert match is not None
    assert match.suggestion == EXPRESSIONS[expression]
    assert match.code == "recognized"
    assert evaluate(match.suggestion) == pytest.approx(value, rel=1e-15)


def test_prefers_a_spelling_that_is_the_same_float():
    # 7 * pi / 10 and 0.7 * pi can differ in the last bit; --fix needs the
    # spelling that does not
    for p in range(1, 40):
        for q in (3, 7, 9, 11, 13):
            if math.gcd(p, q) != 1:
                continue
            for value in (p * math.pi / q, p / q * math.pi, math.pi * p / q):
                match = recognize(repr(value))
                assert match is not None, value
                assert evaluate(match.suggestion) == value, (value, match.suggestion)


@pytest.mark.parametrize(
    "text",
    [
        "1.8200000000000001",  # was (191 - sqrt(81)) / 100
        "5.300000000000001",  # was ((53/10)*pi)/pi
        "0.30000000000000004",
    ],
)
def test_a_rational_in_disguise_is_not_a_relation(text):
    match = recognize(text)
    assert match is None or "math." not in match.suggestion


def test_noise_is_not_recognized():
    rng = random.Random(20261223)
    texts = [f"{rng.uniform(0.01, 100):.{digits}g}" for digits in (11, 13, 15, 17) for _ in range(300)]
    assert [text for text in texts if recognize(text)] == []


def test_suggestions_are_always_valid_python():
    rng = random.Random(7)
    for _ in range(300):
        a, b, c = (rng.randint(1, 12) for _ in range(3))
        value = rng.choice(
            [
                a * math.sqrt(b) / c,
                math.pi ** (a % 3) * b / c,
                math.log(a + 1) * b / c,
                (a + math.sqrt(b)) / c,
                a ** (b / 6) / c,
            ]
        )
        match = recognize(repr(value))
        if match is not None:
            assert evaluate(match.suggestion) == pytest.approx(value, rel=1e-14), match


# --- the lattice underneath ---


def _logs():
    return tuple(mpmath.log(n) for n in (2, 3, 5, 7))


def test_lattice_agrees_with_pslq():
    rng = random.Random(3)
    with mpmath.workdps(40):
        for _ in range(60):
            coefficients = [rng.randint(-9, 9) for _ in range(4)]
            divisor = rng.randint(1, 6)
            shared = math.gcd(divisor, *coefficients)
            x = mpmath.fdot(coefficients, _logs()) / divisor
            if x == 0:
                continue
            found = find_relation(x, _logs, 20, 64)
            expected = [divisor // shared, *(-c // shared for c in coefficients)]
            assert found in (expected, [-n for n in expected])


def test_lattice_reports_nothing_without_evidence():
    with mpmath.workdps(40):
        assert find_relation(mpmath.zeta(3), _logs, 20, 64) is None
        assert find_relation(mpmath.zeta(3), _logs, 0, 64) is None
