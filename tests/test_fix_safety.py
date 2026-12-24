"""--fix must never change what a program does, whatever the file looks like.

Every case here broke a file, or could have, in some version of the fixer.
"""

import ast
import sys
from pathlib import Path

import pytest

from exact_linter.cli import main
from exact_linter.fix import fix_source
from exact_linter.scan import scan_source

DEG = "0.017453292519943295"
PI = "3.141592653589793"
SQRT2 = "1.4142135623730951"


def fix(source: str, **options) -> str:
    return fix_source(source, scan_source(source, Path("m.py")).findings, **options).new_source


def run(source: str) -> dict:
    namespace: dict = {"__name__": "m"}
    exec(compile(source, "m.py", "exec"), namespace)
    return {k: v for k, v in namespace.items() if isinstance(v, (int, float, str, list, tuple))}


# --- the file changes, and still does the same thing ------------------------

REWRITTEN = {
    "non-ascii before the literal": (
        f"θ = {DEG}\nx = 1\n",
        "import math\nθ = math.pi / 180\nx = 1\n",
    ),
    "non-ascii string before the literal": (
        f'x = ("né 😀", {PI})\n',
        'import math\nx = ("né 😀", math.pi)\n',
    ),
    "math imported under another name": (
        f"import math as m\nR = {DEG}\n",
        "import math as m\nR = m.pi / 180\n",
    ),
    "math imported only inside a function": (
        f"def f():\n    import math\n    return math.e\nR = {DEG}\n",
        "import math\ndef f():\n    import math\n    return math.e\nR = math.pi / 180\n",
    ),
    "math imported after the literal": (
        f"R = {DEG}\nimport math\n",
        "import math\nR = math.pi / 180\nimport math\n",
    ),
    "local import used where it applies": (
        f"def f():\n    import math\n    return {PI}\nR = f()\n",
        "def f():\n    import math\n    return math.pi\nR = f()\n",
    ),
    "import and literal on one line": (
        f"import os; R = {DEG}\n",
        "import math\nimport os; R = math.pi / 180\n",
    ),
    "name imported from math": (
        f"from math import pi\nR = {DEG}\n",
        "from math import pi\nR = pi / 180\n",
    ),
    "math-like name for another module": (
        f"import cmath as m\nR = {PI}\n",
        "import cmath as m\nimport math\nR = math.pi\n",
    ),
    "method call on the literal": (
        f"R = {DEG}.hex()\n",
        "import math\nR = (math.pi / 180).hex()\n",
    ),
    "already in parentheses": (
        f"R = 2 / ({DEG})\n",
        "import math\nR = 2 / (math.pi / 180)\n",
    ),
    "keyword right after the literal": (
        f"y = 1\nx = {PI}if y else 0\n",
        "import math\ny = 1\nx = math.pi if y else 0\n",
    ),
    "power": (
        f"x = {SQRT2} ** 2\n",
        "import math\nx = math.sqrt(2) ** 2\n",
    ),
    "negative": (
        f"x = -{DEG}\n",
        "import math\nx = -(math.pi / 180)\n",
    ),
    "shebang and encoding": (
        f"#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n\n# Degrees.\nR = {DEG}\n",
        "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n\nimport math\n# Degrees.\nR = math.pi / 180\n",
    ),
    "future import": (
        f"from __future__ import annotations\nR = {DEG}\n",
        "from __future__ import annotations\nimport math\nR = math.pi / 180\n",
    ),
    "imports stay sorted": (
        f"import json\nimport os\n\nimport ast as third\nR = {PI}\n",
        "import json\nimport math\nimport os\n\nimport ast as third\nR = math.pi\n",
    ),
    "form feed": (
        f"import json\n\f\nR = {PI}\n",
        "import json\nimport math\n\f\nR = math.pi\n",
    ),
    "unicode line separator in a string": (
        f"s = 'a\u2028b\x85c'\nR = {PI}\n",
        "import math\ns = 'a\u2028b\x85c'\nR = math.pi\n",
    ),
    "windows line endings": (
        f"x = 1\r\nR = {PI}\r\n",
        "import math\r\nx = 1\r\nR = math.pi\r\n",
    ),
    "no newline at the end": (f"R = {PI}", "import math\nR = math.pi"),
    "several on one line": (
        f"R = [{PI}, {DEG} * 2, 'π', {SQRT2}]\n",
        "import math\nR = [math.pi, (math.pi / 180) * 2, 'π', math.sqrt(2)]\n",
    ),
    "default argument": (
        f"def f(x={PI}):\n    return x\nR = f()\n",
        "import math\ndef f(x=math.pi):\n    return x\nR = f()\n",
    ),
}


@pytest.mark.parametrize("name", REWRITTEN)
def test_rewrite_keeps_the_program_the_same(name):
    source, expected = REWRITTEN[name]
    fixed = fix(source)
    assert fixed == expected
    assert run(fixed) == run(source)
    assert fix(fixed) == fixed  # nothing left to do


# --- the file must be left exactly as it is ---------------------------------

LEFT_ALONE = {
    "parameter called math": f"def f(math):\n    return math * {DEG}\n",
    "lambda parameter called math": f"f = lambda math: math * {DEG}\n",
    "local variable called math": f"def f():\n    math = 2\n    return math * {DEG}\n",
    "loop variable called math": f"R = [math * {DEG} for math in range(3)]\n",
    "global called math": f"math = 5\nR = math * {DEG}\n",
    "function called math": f"def math():\n    return 1\nR = {DEG}\n",
    "math that may be missing": (
        f"try:\n    import math\nexcept ImportError:\n    math = None\nR = {DEG}\n"
    ),
    "a different module called math": f"from numpy import linalg as math\nR = {DEG}\n",
    "relative import called math": f"from . import math\nR = {DEG}\n",
    "match pattern": f"def f(x):\n    match x:\n        case {PI}:\n            return 1\n",
    "f-string": f"s = f'{{{PI}=}}'\n",
    "docstring on the same line": f'"""Doc."""; R = {PI}\n',
    "digits in a string": f"s = '{PI}'\n",
}


@pytest.mark.parametrize("name", LEFT_ALONE)
def test_left_alone_when_unsure(name):
    assert fix(LEFT_ALONE[name]) == LEFT_ALONE[name]


def test_shadowed_in_one_place_fixed_in_another():
    source = f"import math\ndef f(math):\n    return {PI}\nR = {PI}\n"
    assert fix(source) == f"import math\ndef f(math):\n    return {PI}\nR = math.pi\n"


def test_rebound_from_import_is_not_trusted():
    source = f"from math import pi\npi = 3\nR = {PI}\n"
    assert fix(source) == "import math\nfrom math import pi\npi = 3\nR = math.pi\n"


def test_numpy_constant_needs_no_new_import():
    assert fix(f"import numpy as np\nR = {DEG}\n") == "import numpy as np\nR = np.pi / 180\n"
    # np.sqrt(2) is a numpy scalar, not the float the program had
    assert fix(f"import numpy as np\nR = {SQRT2}\n") == (
        "import math\nimport numpy as np\nR = math.sqrt(2)\n"
    )


def test_near_miss_is_never_fixed():
    source = "E = 2.71827\n"
    assert fix(source, fix_truncated=True) == source


def test_superseded_physical_constant_is_never_fixed():
    source = "R = 8.3144621\n"
    assert fix(source, fix_truncated=True) == source


def test_unparseable_result_is_discarded(monkeypatch):
    # whatever goes wrong in producing the text, the check at the end catches it
    monkeypatch.setattr("exact_linter.fix._is_word", lambda character: False)
    source = f"y = 1\nx = {PI}if y else 0\n"
    assert fix(source) == source


@pytest.mark.parametrize("encoding", ["utf-8-sig", "latin-1", "cp1252"])
def test_encoding_is_preserved(tmp_path, encoding, capsys):
    header = "" if encoding == "utf-8-sig" else f"# coding: {encoding}\n"
    file = tmp_path / "m.py"
    file.write_bytes(f"{header}s = 'café'; R = {PI}\n".encode(encoding))
    main([str(file), "--fix"])
    data = file.read_bytes()
    assert data == f"{header}import math\ns = 'café'; R = math.pi\n".encode(encoding)
    ast.parse(data)


def test_config_cannot_run_code(tmp_path, capsys):
    # [tool.exact.constants] suggestions used to reach eval(), so fixing a
    # project meant running whatever its pyproject.toml said. Taking away the
    # builtins did not help: this gets them back, and worked in 0.2.0.
    marker = tmp_path / "ran"
    attack = (
        "[c for c in ().__class__.__base__.__subclasses__()"
        " if c.__name__ == 'BuiltinImporter'][0]"
        f".load_module('io').open('{marker.as_posix()}', 'w')"
    )
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.exact.constants]\nk = {{ value = "1.3247179", suggestion = "{attack}" }}\n'
    )
    (tmp_path / "m.py").write_text("x = 1.3247179\n")
    assert main([str(tmp_path)]) == 1  # the setting is in use
    for flags in (["--fix"], ["--fix-truncated"], ["--fix", "--diff"]):
        main([str(tmp_path), *flags])
        assert not marker.exists(), flags
    assert (tmp_path / "m.py").read_text() == "x = 1.3247179\n"


@pytest.mark.skipif(sys.version_info < (3, 15), reason="lazy imports are new in Python 3.15")
def test_lazy_import_is_used_like_any_other():
    source = "lazy import math\nlazy import os\nR = 3.141592653589793\n"
    assert fix(source) == "lazy import math\nlazy import os\nR = math.pi\n"
