import ast

import pytest

from exact_linter.extract import is_float_node, parent_map
from exact_linter.imports import ImportMap

DEG = "0.017453292519943295"


def render(source: str, expression: str = "math.pi / 180"):
    tree = ast.parse(source)
    node = next(node for node in ast.walk(tree) if is_float_node(node))
    rendered = ImportMap(tree, parent_map(tree)).render(expression, node)
    return rendered.text, rendered.note


@pytest.mark.parametrize(
    ("imports", "expression", "expected"),
    [
        ("import math", "math.pi / 180", "math.pi / 180"),
        ("import math as m", "math.sqrt(math.pi)", "m.sqrt(m.pi)"),
        ("from math import pi as PI", "math.pi / 180", "PI / 180"),
        ("from math import pi\nimport math", "math.sqrt(math.pi)", "math.sqrt(pi)"),
        ("import numpy as np", "math.pi / 180", "np.pi / 180"),
        ("from numpy import pi", "math.pi / 180", "pi / 180"),
        ("import numpy as np\nimport math", "math.pi / 180", "math.pi / 180"),
        ("import scipy", "scipy.constants.c", "scipy.constants.c"),
        ("import scipy.constants as sc", "scipy.constants.c", "sc.c"),
        ("from scipy import constants", "scipy.constants.c", "constants.c"),
        ("from scipy.constants import c", "scipy.constants.c", "c"),
        ("from scipy import stats", "1 / scipy.stats.norm.ppf(0.75)", "1 / stats.norm.ppf(0.75)"),
        (
            "from scipy import constants as C",
            'scipy.constants.physical_constants["Bohr radius"][0]',
            'C.physical_constants["Bohr radius"][0]',
        ),
    ],
)
def test_uses_what_is_imported(imports, expression, expected):
    assert render(f"{imports}\nR = {DEG}\n", expression) == (expected, "")


@pytest.mark.parametrize(
    ("source", "expression", "note"),
    [
        (f"R = {DEG}\n", "math.pi", "add: import math"),
        (f"import numpy as np\nR = {DEG}\n", "math.sqrt(2)", "add: import math"),
        (f"R = {DEG}\n", "scipy.stats.norm.ppf(0.75)", "add: import scipy.stats"),
        (f"R = {DEG}\n", "scipy.constants.c", "add: import scipy.constants"),
        (f"def f(math):\n    return {DEG}\n", "math.pi", "add: import math"),
        (f"if x:\n    import math\nR = {DEG}\n", "math.pi", "add: import math"),
        (f"R = {DEG}\nimport math\n", "math.pi", "add: import math"),
    ],
)
def test_says_what_is_missing(source, expression, note):
    assert render(source, expression) == (expression, note)


def test_prose_is_left_alone():
    prose = "define a named constant APERY"
    assert render(f"import math as m\nR = {DEG}\n", prose) == (prose, "")


@pytest.mark.parametrize(
    "scope",
    [
        "def f(math): return {}",
        "def f(*math): return {}",
        "def f(**math): return {}",
        "async def f(math): return {}",
        "lambda math: {}",
        "[{} for math in y]",
        "{{math: {} for math in y}}",
        "class C:\n    math = 1\n    x = {}",
        "def f():\n    for math in y: return {}",
        "def f():\n    with y as math: return {}",
        "def f():\n    try: pass\n    except E as math: return {}",
        "def f():\n    (math := 1)\n    return {}",
        "def f():\n    global math\n    return {}",
        "def f():\n    del math\n    return {}",
        "def f():\n    def math(): pass\n    return {}",
        "def f():\n    class math: pass\n    return {}",
        "def f(y):\n    match y:\n        case math: return {}",
        "def f(y):\n    match y:\n        case [*math]: return {}",
        "def f(y):\n    match y:\n        case {{**math}}: return {}",
    ],
)
def test_every_way_to_shadow_a_name(scope):
    source = f"import math\n{scope.format(DEG)}\n"
    tree = ast.parse(source)
    node = next(node for node in ast.walk(tree) if is_float_node(node))
    imports = ImportMap(tree, parent_map(tree))
    assert imports.render("math.pi", node).missing == ("math",)
    assert not imports.can_import("math", node)
