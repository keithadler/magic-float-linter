"""Typing slips in the middle of a constant, and single-precision look-alikes."""

import json
import math
import random
import struct

import pytest

from exact_linter.cli import main
from exact_linter.recognize import recognize

SLIPS = [
    ("3.141592563589793", "pi", "digits 8 and 9 are swapped: 56 for 65"),
    ("3.141592643589793", "pi", "digit 9 is wrong: 4 for 5"),
    ("3.1415927535", "pi", "digit 8 is wrong: 7 for 6"),
    ("3.14159625", "pi", "digits 7 and 8 are swapped: 62 for 26"),
    ("3.14195", "pi", "digits 5 and 6 are swapped: 95 for 59"),
    ("2.7128182845", "e", "digit 4 is missing: 8"),
    ("3.14592", "pi", "digit 4 is missing: 1"),
    ("1.41412135", "sqrt(2)", "digit 5 is one too many: 1"),
    ("0.017453292519943925", "pi/180", "digits 15 and 16 are swapped: 92 for 29"),
    ("0.0174533925", "pi/180", "digit 6 is wrong: 3 for 2"),
    ("57.2957759", "180/pi", "digits 8 and 9 are swapped: 59 for 95"),
    ("57.295879513", "180/pi", "digit 6 is wrong: 8 for 7"),
    ("299729458.0", "speed of light c", "digits 5 and 6 are swapped: 29 for 92"),
]


@pytest.mark.parametrize("text, form, slip", SLIPS)
def test_slip_is_caught_and_explained(text, form, slip):
    match = recognize(text)
    assert match is not None
    assert (match.form, match.code, match.slip) == (form, "near-miss", slip)


def test_a_slip_keeps_the_sign():
    match = recognize("-3.141592563589793")
    assert match is not None
    assert (match.form, match.suggestion, match.near_miss) == ("-pi", "-math.pi", True)


@pytest.mark.parametrize(
    "text",
    [
        "3.14129",  # nothing after the first wrong digit is right again
        "3.14716",  # 3.1416 with a 7 in it, and six digits are no proof of that
        "1.609344",  # km in a mile, not ln(5) = 1.6094379
        "1.60934",
        "8.3144261",  # a measured constant: could be another edition
        "6.62607051e-34",
        "31.41592563589793",  # the power of ten has to be right
    ],
)
def test_not_a_slip(text):
    match = recognize(text)
    assert match is None or not match.near_miss


@pytest.mark.parametrize("digits", [6, 7, 8, 10, 12, 15])
def test_random_numbers_are_not_slips(digits):
    rng = random.Random(digits)
    texts = [f"{rng.uniform(1, 10):.{digits - 1}f}" for _ in range(1500)]
    slips = [text for text in texts if (m := recognize(text)) is not None and m.slip]
    assert len(slips) <= 1, slips


def test_rounding_errors_are_rarely_slips():
    rng = random.Random(1)
    slips = 0
    for value in (math.pi, math.e, math.tau, math.sqrt(2), math.pi / 180):
        for _ in range(400):
            match = recognize(repr(value + rng.randint(-200, 200) * math.ulp(value)))
            slips += match is not None and match.near_miss
    assert slips <= 20  # of 2000


# --- 32-bit floats ----------------------------------------------------------


def single(value: float, steps: int = 0) -> str:
    """The way NumPy prints the 32-bit float nearest to value, or one near that."""
    bits = struct.unpack("<i", struct.pack("<f", value))[0] + steps
    nearest = struct.unpack("<f", struct.pack("<i", bits))[0]
    for digits in range(1, 10):
        text = f"{nearest:.{digits}g}"
        if struct.pack("<f", float(text)) == struct.pack("<f", nearest):
            return text
    raise AssertionError


@pytest.mark.parametrize(
    "text, form",
    [
        ("6.2831855", "2*pi"),
        ("0.70710677", "sqrt(2)/2"),
        ("0.33333334", "1/3"),
        ("0.44444445", "4/9"),
    ],
)
def test_a_32_bit_float_is_not_a_typo(text, form):
    match = recognize(text)
    assert match is not None
    assert (match.form, match.code, match.single) == (form, "truncated", True)


@pytest.mark.parametrize(
    "value", [math.pi, math.tau, math.e, math.sqrt(2) / 2, math.sqrt(3), 1 / 3]
)
@pytest.mark.parametrize("steps", [-4, -3, -2, -1, 0, 1, 2, 3, 4])
def test_the_result_of_32_bit_arithmetic_is_not_a_typo(value, steps):
    text = single(value, steps)
    if len(text.replace(".", "").lstrip("0")) >= 7:
        match = recognize(text)
        assert match is None or not match.near_miss, text


def test_short_typos_are_still_typos():
    # too short to have been printed from a 32-bit float
    for text in ("2.71827", "3.14158", "0.866026", "0.833334"):
        match = recognize(text)
        assert match is not None and match.near_miss, text


# --- reports ----------------------------------------------------------------


def test_reports_say_what_is_wrong(tmp_path, capsys):
    path = tmp_path / "m.py"
    path.write_text("a = 3.141592563589793\nb = 6.2831855\n")
    main([str(path), "--exit-zero"])
    out = capsys.readouterr().out
    assert "~ pi: close to it, but digits 8 and 9 are swapped: 56 for 65" in out
    assert "all other digits are those of pi" in out
    assert "rounded to a 32-bit float" in out

    main([str(path), "--exit-zero", "--format", "github"])
    out = capsys.readouterr().out
    assert "likely a typo for pi (digits 8 and 9 are swapped: 56 for 65); did you mean" in out

    main([str(path), "--exit-zero", "--json"])
    found = json.loads(capsys.readouterr().out)
    found = found["findings"] if isinstance(found, dict) else found
    assert [(item["slip"] != "", item["single"]) for item in found] == [
        (True, False),
        (False, True),
    ]


def test_identify_says_what_is_wrong(capsys):
    main(["identify", "3.141592563589793"])
    out = capsys.readouterr().out
    assert "~ pi - LIKELY TYPO\n  problem: digits 8 and 9 are swapped: 56 for 65" in out
    main(["identify", "6.2831855"])
    assert "as closely as a 32-bit float can" in capsys.readouterr().out


def test_a_slip_is_never_fixed(tmp_path):
    path = tmp_path / "m.py"
    path.write_text("a = 3.141592563589793\n")
    main([str(path), "--exit-zero", "--fix", "--fix-truncated"])
    assert path.read_text() == "a = 3.141592563589793\n"
