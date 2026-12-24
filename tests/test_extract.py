from pathlib import Path

import pytest

from exact_linter import extract
from exact_linter.extract import extract_source

SOURCE = """\
DEG = 57.29577951308232


def f(x, scale=0.017453292519943295):
    data = [1.1, 2.2, 3.3, 4.4, 5.5]
    return x * scale


area = compute(radius=3.141592653589793)
TAU = 6.283185307179586
"""


def test_extract_literals_with_context():
    literals = extract_source(SOURCE, Path("sample.py"))
    by_text = {lit.text: lit for lit in literals}

    assert by_text["57.29577951308232"].context == "DEG"
    assert by_text["57.29577951308232"].line == 1

    assert by_text["0.017453292519943295"].context == "scale"
    assert by_text["3.141592653589793"].context == "radius"
    assert by_text["6.283185307179586"].context == "TAU"

    assert by_text["1.1"].sequence_size == 5
    assert by_text["57.29577951308232"].sequence_size == 0


def test_syntax_error_returns_empty():
    assert extract_source("def broken(:", Path("bad.py")) == []


def test_trailing_comment_suppresses():
    src = "x = 3.141592653589793  # exact: ignore\ny = 2.718281828459045\n"
    literals = extract_source(src, Path("s.py"))
    by_text = {lit.text: lit for lit in literals}
    assert by_text["3.141592653589793"].suppressed is True
    assert by_text["2.718281828459045"].suppressed is False


def test_comment_above_suppresses():
    src = "# exact: ignore\nx = 3.141592653589793\n"
    literals = extract_source(src, Path("s.py"))
    assert literals[0].suppressed is True


def test_comment_above_does_not_leak_to_next_literal():
    src = "# exact: ignore\nx = 3.141592653589793\ny = 2.718281828459045\n"
    literals = extract_source(src, Path("s.py"))
    by_text = {lit.text: lit for lit in literals}
    assert by_text["3.141592653589793"].suppressed is True
    assert by_text["2.718281828459045"].suppressed is False


def test_unrelated_comment_does_not_suppress():
    src = "x = 3.141592653589793  # just a comment\n"
    assert extract_source(src, Path("s.py"))[0].suppressed is False


def test_bare_ignore_has_no_codes():
    src = "x = 3.141592653589793  # exact: ignore\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.suppressed is True
    assert lit.suppressed_codes is None  # None = every code


def test_bracketed_ignore_single_code():
    src = "x = 3.14159  # exact: ignore[truncated]\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.suppressed is True
    assert lit.suppressed_codes == frozenset({"truncated"})


def test_bracketed_ignore_multiple_codes():
    src = "x = 3.14159  # exact: ignore[truncated, near-miss]\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.suppressed_codes == frozenset({"truncated", "near-miss"})


def test_bracketed_ignore_above_line():
    src = "# exact: ignore[near-miss]\nx = 2.71827\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.suppressed is True
    assert lit.suppressed_codes == frozenset({"near-miss"})


def test_empty_brackets_behaves_like_bare_ignore():
    src = "x = 3.14159  # exact: ignore[]\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.suppressed is True
    assert lit.suppressed_codes is None


def test_list_of_short_tuples_is_nested_data():
    # matplotlib-style colormap table: a list of 3-element RGB triples.
    # Each inner tuple is short (3 < the plain sequence threshold) but the
    # whole thing is clearly a data table, not a handful of constants.
    src = "_Blues_data = [\n    [0.96862745098039216, 0.98431372549019602, 1.0],\n    [0.87058823529411766, 0.92156862745098034, 0.96862745098039216],\n]\n"
    literals = extract_source(src, Path("cm.py"))
    by_text = {lit.text: lit for lit in literals}
    assert by_text["0.96862745098039216"].sequence_size > 3


def test_dict_of_tuples_is_nested_data():
    # named-color-table style: dict mapping name -> RGB tuple
    src = "COLORS = {'aliceblue': (0.941, 0.973, 1.0), 'azure': (0.941, 1.0, 1.0)}\n"
    literals = extract_source(src, Path("colors.py"))
    assert all(lit.sequence_size > 3 for lit in literals)


def test_operation_capture_multiplication():
    src = "rad = deg * 0.017453292519943295\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == "mul"
    assert lit.other_operand == "deg"


def test_operation_capture_division_denominator():
    src = "half_lives = t / 2.302585092994046\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == "div-den"
    assert lit.other_operand == "t"


def test_operation_capture_division_numerator():
    src = "y = 57.29577951308232 / x\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == "div-num"
    assert lit.other_operand == "x"


def test_operation_capture_attribute_operand():
    src = "rad = obj.angle * 0.017453292519943295\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == "mul"
    assert lit.other_operand == "obj.angle"


def test_operation_complex_operand_not_captured():
    # the other operand is an expression, not a simple name: op is still
    # known but there's nothing safe to substitute into an idiom
    src = "rad = (a + b) * 0.017453292519943295\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == "mul"
    assert lit.other_operand == ""


def test_bare_assignment_has_no_operation():
    src = "RAD = 0.017453292519943295\n"
    lit = extract_source(src, Path("s.py"))[0]
    assert lit.op == ""
    assert lit.other_operand == ""


def test_standalone_short_tuple_is_not_nested_data():
    # a plain coordinate pair, not nested in another container, should be
    # unaffected by the nested-container rule: sequence_size is just the
    # element count (2), nowhere near the nested-data sentinel
    src = "point = (3.14159265358979, 2.71828182845905)\n"
    literals = extract_source(src, Path("s.py"))
    assert all(lit.sequence_size == 2 for lit in literals)


def test_line_numbers_match_python():
    # str.splitlines would count a form feed and U+2028 as line ends
    src = "s = 'a\u2028b'\n\f\nx = 3.141592653589793  # exact: ignore\ny = 2.718281828459045\n"
    literals = {lit.text: lit for lit in extract_source(src, Path("s.py"))}
    assert literals["3.141592653589793"].line == 3
    assert literals["3.141592653589793"].suppressed is True
    assert literals["2.718281828459045"].suppressed is False


def test_literal_inside_an_fstring():
    src = 'π = f"é {x * 3.141592653589793} {y}"\n'
    (lit,) = extract_source(src, Path("s.py"))
    assert lit.text == "3.141592653589793"


def test_other_operand_after_non_ascii_text():
    src = "ψ = (é, deg * 0.017453292519943295)\n"
    (lit,) = extract_source(src, Path("s.py"))
    assert (lit.other_operand, lit.col) == ("deg", 14)


def test_mapping_size_counts_numeric_keys_or_values():
    src = 'a = {"x": 1.5, "y": -2.5, "z": "text"}\nb = {1.25: "p", 2.25: "q"}\nc = 3.5\n'
    sizes = {literal.text: literal.mapping_size for literal in extract_source(src, Path("m.py"))}
    assert sizes == {"1.5": 2, "2.5": 2, "1.25": 2, "2.25": 2, "3.5": 0}


@pytest.mark.parametrize("opening, closing", [("[", "]"), ("{", "}"), ("{'a': ", "}")])
def test_what_numbers_share_is_looked_up_once(opening, closing, monkeypatch):
    # a generated file has them all in one list on one line; looking at all of it for
    # each of them took 20 s for 8,000 numbers
    calls = []
    count, line = extract._numeric_elements, extract.Line
    monkeypatch.setattr(extract, "_numeric_elements", lambda c: calls.append("count") or count(c))
    monkeypatch.setattr(extract, "Line", lambda text: calls.append("line") or line(text))
    separator = ", " if "a" not in opening else ", 'a': "
    source = f"é = {opening}{separator.join(f'1.{i:07d}' for i in range(500))}{closing}\n"
    assert len(extract_source(source, Path("m.py"))) == 500
    assert sorted(calls) == ["count", "line"]


def test_columns_after_wide_characters():
    src = 'x = ("é€😀", 1.25, "é", 2.5)\n'
    for literal in extract_source(src, Path("m.py")):
        assert src[literal.col :].startswith(literal.text)
