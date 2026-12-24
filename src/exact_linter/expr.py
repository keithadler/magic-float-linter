"""Safe helpers for the small Python expressions that suggestions are made of.

A suggestion is not always ours: ``[tool.exact.constants]`` lets a project
supply its own suggestion text, and ``--fix`` needs to know what a suggestion
evaluates to. Handing that text to ``eval()`` would let a pyproject.toml run
arbitrary code on whoever lints the project, so expressions are interpreted
here instead: arithmetic on number literals, plus a short allowlist of ``math``
names. Anything else has no value as far as the linter is concerned.
"""

from __future__ import annotations

import ast
import math
from collections.abc import Callable

_CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e, "tau": math.tau}

_FUNCTIONS: dict[str, Callable[..., float]] = {
    name: getattr(math, name)
    for name in ("sqrt", "log", "log2", "log10", "exp", "gamma", "radians", "degrees")
}

# keeps `10 ** 10 ** 10` from a config file from hanging the linter
_MAX_POWER_BITS = 4096


class _Unsupported(Exception):
    pass


def _power(base: int | float, exponent: int | float) -> int | float:
    if isinstance(base, int) and isinstance(exponent, int):
        if abs(exponent) * max(base.bit_length(), 1) > _MAX_POWER_BITS:
            raise _Unsupported
    result = base**exponent
    if not isinstance(result, (int, float)):  # a complex root of a negative number
        raise _Unsupported
    return result


def _eval(node: ast.expr) -> int | float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = node.value
        assert isinstance(value, (int, float))
        return value
    if isinstance(node, ast.UnaryOp):
        operand = _eval(node.operand)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return _power(left, right)
    if _is_math_name(node):
        assert isinstance(node, ast.Attribute)
        if node.attr in _CONSTANTS:
            return _CONSTANTS[node.attr]
    if isinstance(node, ast.Call) and _is_math_name(node.func) and not node.keywords:
        assert isinstance(node.func, ast.Attribute)
        function = _FUNCTIONS.get(node.func.attr)
        if function is not None:
            return function(*(_eval(arg) for arg in node.args))
    raise _Unsupported


def _is_math_name(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "math"
    )


def parse(expr: str) -> ast.expr | None:
    """The expression's AST, or None if it is not a Python expression."""
    try:
        return ast.parse(expr, mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def evaluate(expr: str) -> float | None:
    """Value of an expression that uses only numbers and ``math``, else None."""
    node = parse(expr)
    if node is None:
        return None
    try:
        value = float(_eval(node))
    except (_Unsupported, ArithmeticError, ValueError, TypeError, RecursionError):
        return None
    return value if math.isfinite(value) else None


def is_atomic(expr: str) -> bool:
    """True if `expr` can be an operand as it stands, without parentheses."""
    node = parse(expr)
    return isinstance(node, (ast.Name, ast.Attribute, ast.Call, ast.Subscript, ast.Constant))


def as_operand(expr: str) -> str:
    return expr if is_atomic(expr) else f"({expr})"
