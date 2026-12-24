from pathlib import Path

from exact_linter.extract import FloatLiteral
from exact_linter.triage import significant_digits, skip_reason


def lit(text: str, **kwargs) -> FloatLiteral:
    return FloatLiteral(text=text, file=Path("x.py"), line=1, col=0, **kwargs)


def test_significant_digits():
    assert significant_digits("3.141592653589793") == 16
    assert significant_digits("0.001") == 1
    assert significant_digits("1e-6") == 1
    assert significant_digits("6.02214076e23") == 9
    assert significant_digits("0.500000") == 6
    assert significant_digits("1_000.25") == 6
    assert significant_digits("-0.017453292519943295") == 17


def test_skips_boring_literals():
    assert skip_reason(lit("0.5")) is not None
    assert skip_reason(lit("2.0")) is not None
    assert skip_reason(lit("1e-6")) is not None
    assert skip_reason(lit("0.0")) == "zero"
    assert skip_reason(lit("1e400")) == "non-finite"
    assert skip_reason(lit("100000.0")) == "small integral value"
    assert skip_reason(lit("0.123456789", sequence_size=6)) == "inside a numeric data sequence"


def test_keeps_candidates():
    assert skip_reason(lit("3.14159265")) is None
    assert skip_reason(lit("6.02214076e23")) is None
    assert skip_reason(lit("0.017453292519943295")) is None
    assert skip_reason(lit("0.123456788", sequence_size=2)) is None


def test_skips_placeholder_digits():
    for text in ("0.123456789", "1.23456789", "0.0123456789", "5.12345678", "12345.6789"):
        assert skip_reason(lit(text)) == "placeholder digits", text
    for text in ("3.14159", "0.890129", "2.718281828459045", "1.4142135623730951"):
        assert skip_reason(lit(text)) is None, text


def test_skips_round_off_of_a_short_decimal():
    for text in ("0.30000000000000004", "1.8200000000000001", "5.300000000000001"):
        assert skip_reason(lit(text)) == "round-off of a short decimal", text
    for text in ("0.3333333333333333", "0.6931471805599453", "0.45359237"):
        assert skip_reason(lit(text)) is None, text


def test_numbers_in_a_large_dict_are_data():
    assert skip_reason(lit("0.123456788", mapping_size=101)) == "inside a large numeric dict"
    # a table of units or constants is not
    assert skip_reason(lit("0.123456788", mapping_size=100)) is None
