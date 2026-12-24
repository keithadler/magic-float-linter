import math

import pytest

from exact_linter.expr import evaluate, is_atomic


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("math.pi / 180", math.pi / 180),
        ("-(2 ** (1 / 3)) + 1", -(2 ** (1 / 3)) + 1),
        ("math.log(2, 10)", math.log(2, 10)),
        ("1 - math.exp(-1)", 1 - math.exp(-1)),
        ("+3", 3.0),
    ],
)
def test_evaluates_arithmetic(expression, value):
    assert evaluate(expression) == value


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('true')",
        "().__class__",
        "math.__loader__",
        "math.factorial(10)",  # not on the list
        "[1.5][0]",
        "(lambda: 1.5)()",
        "PLASTIC_NUMBER",
        "scipy.constants.c",
        "'1.5'",
        "True",
        "1.5 if 1 else 2",
        "1 / 0",
        "math.log(-1)",
        "(-8) ** (1 / 3)",  # complex
        "math.exp(1000)",
        "10 ** 10 ** 10",  # would take forever
        "define a named constant APERY",
        "math.sqrt(x=2)",
        "",
        "(" * 1000,
    ],
)
def test_everything_else_has_no_value(expression):
    assert evaluate(expression) is None


def test_is_atomic():
    assert all(map(is_atomic, ["math.pi", "math.sqrt(2 / 3)", "x", "2", 'c["m"][0]']))
    assert not any(map(is_atomic, ["2 / 3", "-x", "2 ** x", "(1) + (2)"]))
