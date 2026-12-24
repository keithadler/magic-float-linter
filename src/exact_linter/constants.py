"""Curated library of constants the linter can recognize by direct lookup.

Math entries are written as mpmath-evaluable expressions and computed at
60 digits, so a match can be checked at whatever precision the source
literal provides. Physical and unit-conversion entries are exact decimal
strings (SI-defined values, exact conversion definitions, and the CODATA
recommended values listed, revision by revision, in codata.py).

Growing this table is cheap but not free: the confidence score charges
log10(table size) against every match, so each entry should plausibly
appear as a magic float in real code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from typing import Any

import mpmath

from .codata import CODATA
from .expr import as_operand, parse


@dataclass(frozen=True)
class ConstantEntry:
    form: str  # human-readable exact form; mpmath-evaluable for math entries
    suggestion: str  # suggested replacement code
    note: str = ""
    decimal: str | None = None  # exact decimal string, for physical constants
    superseded: bool = False  # was the recommended value once; no longer is
    defined: bool = False  # the decimal is a definition, not a measurement

    @property
    def label(self) -> str:
        """The form as shown to people: mpf(1)/20 is only there for mpmath."""
        return re.sub(r"mpf\('?([\d.]+)'?\)", r"\1", self.form)


MATH_ENTRIES: tuple[ConstantEntry, ...] = (
    # pi family
    ConstantEntry("pi", "math.pi"),
    ConstantEntry("2*pi", "math.tau", "one full turn"),
    ConstantEntry("3*pi", "3 * math.pi"),
    ConstantEntry("4*pi", "4 * math.pi"),
    ConstantEntry("pi/2", "math.pi / 2"),
    ConstantEntry("pi/3", "math.pi / 3"),
    ConstantEntry("pi/4", "math.pi / 4"),
    ConstantEntry("pi/5", "math.pi / 5"),
    ConstantEntry("pi/6", "math.pi / 6"),
    ConstantEntry("pi/8", "math.pi / 8"),
    ConstantEntry("pi/12", "math.pi / 12"),
    ConstantEntry("pi/16", "math.pi / 16"),
    ConstantEntry("2*pi/3", "2 * math.pi / 3"),
    ConstantEntry("3*pi/2", "3 * math.pi / 2"),
    ConstantEntry("3*pi/4", "3 * math.pi / 4"),
    ConstantEntry("5*pi/6", "5 * math.pi / 6"),
    ConstantEntry("1/pi", "1 / math.pi"),
    ConstantEntry("2/pi", "2 / math.pi"),
    ConstantEntry("4/pi", "4 / math.pi"),
    ConstantEntry("1/(2*pi)", "1 / math.tau"),
    ConstantEntry("1/(4*pi)", "1 / (4 * math.pi)", "Gauss law / solid angle normalization"),
    ConstantEntry("4*pi/3", "4 * math.pi / 3", "sphere volume coefficient"),
    ConstantEntry("3/(4*pi)", "3 / (4 * math.pi)", "inverse sphere volume coefficient"),
    ConstantEntry("pi**2", "math.pi ** 2"),
    ConstantEntry("pi**3", "math.pi ** 3"),
    ConstantEntry("1/pi**2", "1 / math.pi ** 2"),
    ConstantEntry("pi**2/6", "math.pi ** 2 / 6", "zeta(2), the Basel problem"),
    ConstantEntry("pi**2/8", "math.pi ** 2 / 8"),
    ConstantEntry("pi**2/12", "math.pi ** 2 / 12"),
    ConstantEntry("sqrt(pi)", "math.sqrt(math.pi)"),
    ConstantEntry("sqrt(pi)/2", "math.sqrt(math.pi) / 2", "gamma(3/2)"),
    ConstantEntry("1/sqrt(pi)", "1 / math.sqrt(math.pi)"),
    ConstantEntry("sqrt(2*pi)", "math.sqrt(math.tau)", "Gaussian normalization"),
    ConstantEntry("1/sqrt(2*pi)", "1 / math.sqrt(math.tau)", "Gaussian PDF normalization"),
    ConstantEntry("sqrt(pi/2)", "math.sqrt(math.pi / 2)"),
    ConstantEntry(
        "sqrt(2/pi)",
        "math.sqrt(2 / math.pi)",
        "half-normal mean factor; GELU tanh approximation coefficient",
    ),
    ConstantEntry("2/sqrt(pi)", "2 / math.sqrt(math.pi)", "erf normalization"),
    ConstantEntry("ln(pi)", "math.log(math.pi)"),
    ConstantEntry("ln(2*pi)", "math.log(math.tau)"),
    ConstantEntry(
        "ln(2*pi)/2", "math.log(math.tau) / 2", "Stirling / Gaussian log-likelihood constant"
    ),
    # angle conversions
    ConstantEntry("pi/180", "math.pi / 180", "use math.radians(x) to convert degrees to radians"),
    ConstantEntry("180/pi", "180 / math.pi", "use math.degrees(x) to convert radians to degrees"),
    ConstantEntry("pi/360", "math.pi / 360", "radians per half-degree"),
    ConstantEntry("pi/200", "math.pi / 200", "radians per gradian"),
    ConstantEntry("200/pi", "200 / math.pi", "gradians per radian"),
    ConstantEntry("pi/10800", "math.pi / 10800", "radians per arcminute"),
    ConstantEntry("pi/648000", "math.pi / 648000", "radians per arcsecond"),
    ConstantEntry("648000/pi", "648000 / math.pi", "arcseconds per radian"),
    ConstantEntry("pi*(3-sqrt(5))", "math.pi * (3 - math.sqrt(5))", "golden angle, radians"),
    ConstantEntry("180*(3-sqrt(5))", "180 * (3 - math.sqrt(5))", "golden angle, degrees"),
    # e and logarithms
    ConstantEntry("e", "math.e"),
    ConstantEntry("1/e", "1 / math.e"),
    ConstantEntry("e**2", "math.e ** 2"),
    ConstantEntry("sqrt(e)", "math.sqrt(math.e)"),
    ConstantEntry("ln(2)", "math.log(2)"),
    ConstantEntry("1/ln(2)", "1 / math.log(2)", "log base-2 conversion: prefer math.log2(x)"),
    ConstantEntry("ln(3)", "math.log(3)"),
    ConstantEntry("ln(5)", "math.log(5)"),
    ConstantEntry("ln(10)", "math.log(10)"),
    ConstantEntry("1/ln(10)", "1 / math.log(10)", "log base-10 conversion: prefer math.log10(x)"),
    ConstantEntry("ln(2)/ln(10)", "math.log10(2)"),
    ConstantEntry("ln(10)/ln(2)", "math.log2(10)"),
    # decibels and music
    ConstantEntry("ln(10)/20", "math.log(10) / 20", "nepers per dB (amplitude)"),
    ConstantEntry("20/ln(10)", "20 / math.log(10)", "dB per neper (amplitude)"),
    ConstantEntry("ln(10)/10", "math.log(10) / 10", "dB power to natural log"),
    ConstantEntry("10/ln(10)", "10 / math.log(10)", "natural log to dB power"),
    ConstantEntry("10**(mpf(1)/20)", "10 ** (1 / 20)", "amplitude ratio for 1 dB"),
    ConstantEntry("10**(mpf(1)/10)", "10 ** (1 / 10)", "power ratio for 1 dB"),
    ConstantEntry(
        "10*ln(2)/ln(10)", "10 * math.log10(2)", "the famous 3 dB: the half/double-power point"
    ),
    ConstantEntry(
        "20*ln(2)/ln(10)", "20 * math.log10(2)", "6 dB: amplitude doubling per octave"
    ),
    ConstantEntry("2**(mpf(1)/12)", "2 ** (1 / 12)", "equal-temperament semitone ratio"),
    ConstantEntry("ln(2)/1200", "math.log(2) / 1200", "natural log per music cent"),
    ConstantEntry("1200/ln(2)", "1200 / math.log(2)", "music cents per natural log"),
    # roots
    ConstantEntry("sqrt(2)", "math.sqrt(2)"),
    ConstantEntry("sqrt(2)/2", "math.sqrt(2) / 2", "equals 1/sqrt(2)"),
    ConstantEntry("sqrt(3)", "math.sqrt(3)"),
    ConstantEntry("sqrt(3)/2", "math.sqrt(3) / 2"),
    ConstantEntry("1/sqrt(3)", "1 / math.sqrt(3)"),
    ConstantEntry("sqrt(5)", "math.sqrt(5)"),
    ConstantEntry("sqrt(6)", "math.sqrt(6)"),
    ConstantEntry("sqrt(7)", "math.sqrt(7)"),
    ConstantEntry("sqrt(10)", "math.sqrt(10)"),
    ConstantEntry("cbrt(2)", "2 ** (1 / 3)"),
    ConstantEntry("cbrt(3)", "3 ** (1 / 3)"),
    ConstantEntry("sqrt(2)+1", "math.sqrt(2) + 1", "silver ratio"),
    ConstantEntry("sqrt(2)-1", "math.sqrt(2) - 1", "silver ratio conjugate; tan(pi/8)"),
    # color science (CIE 1976 L*a*b*/L*u*v*). Written as mpf(n)/d rather than a
    # bare n/d: two plain Python ints divide in float64 before mpf() ever sees
    # the result, silently truncating a repeating decimal at double precision
    # instead of the 60-digit precision every other entry here gets.
    ConstantEntry(
        "mpf(24389)/27",
        "24389 / 27",
        "CIE Lab kappa: linear-segment slope constant in CIELAB/CIELUV",
    ),
    ConstantEntry(
        "mpf(216)/24389",
        "216 / 24389",
        "CIE Lab epsilon: linear/nonlinear threshold; equals (6/29)**3",
    ),
    # statistics
    ConstantEntry(
        "sqrt(2)*erfinv(mpf('0.5'))",
        "scipy.stats.norm.ppf(0.75)",
        "standard normal upper quartile",
    ),
    ConstantEntry(
        "1/(sqrt(2)*erfinv(mpf('0.5')))",
        "1 / scipy.stats.norm.ppf(0.75)",
        "MAD-to-sigma consistency factor (1.4826...)",
    ),
    ConstantEntry(
        "sqrt(2)*erfinv(mpf('0.8'))",
        "scipy.stats.norm.ppf(0.90)",
        "z-score, 90th percentile",
    ),
    ConstantEntry(
        "sqrt(2)*erfinv(mpf('0.9'))",
        "scipy.stats.norm.ppf(0.95)",
        "z-score, 95th percentile (one-sided 5%)",
    ),
    ConstantEntry(
        "sqrt(2)*erfinv(mpf('0.95'))",
        "scipy.stats.norm.ppf(0.975)",
        "z-score, 97.5th percentile (two-sided 5%, the 1.96 rule)",
    ),
    ConstantEntry(
        "sqrt(2)*erfinv(mpf('0.99'))",
        "scipy.stats.norm.ppf(0.995)",
        "z-score, 99.5th percentile (two-sided 1%)",
    ),
    # named constants
    ConstantEntry("phi", "(1 + math.sqrt(5)) / 2", "golden ratio"),
    ConstantEntry("1/phi", "2 / (1 + math.sqrt(5))", "golden ratio conjugate, phi - 1"),
    ConstantEntry("euler", "numpy.euler_gamma", "Euler-Mascheroni constant (no stdlib name)"),
    ConstantEntry("catalan", "define a named constant CATALAN", "Catalan's constant"),
    ConstantEntry("zeta(3)", "define a named constant APERY", "Apery's constant, zeta(3)"),
    ConstantEntry("khinchin", "define a named constant KHINCHIN", "Khinchin's constant"),
    ConstantEntry("glaisher", "define a named constant GLAISHER", "Glaisher-Kinkelin constant"),
    ConstantEntry("gamma(mpf(1)/3)", "math.gamma(1 / 3)"),
    ConstantEntry("gamma(mpf(1)/4)", "math.gamma(1 / 4)"),
)

def _codata_entries() -> tuple[ConstantEntry, ...]:
    entries = []
    for constant in CODATA:
        current_years, current = constant.revisions[-1]
        entries.append(
            ConstantEntry(constant.name, constant.suggestion, constant.unit, decimal=current)
        )
        for years, value in constant.revisions[:-1]:
            entries.append(
                ConstantEntry(
                    f"{constant.name} (CODATA {years})",
                    constant.suggestion,
                    f"superseded; the current value (CODATA {current_years}) is {current}",
                    decimal=value,
                    superseded=True,
                )
            )
    return tuple(entries)


# Values that are exact by definition or known only as decimals; matched digit
# strings rather than computed. The suggestion points at scipy.constants.
PHYSICAL_ENTRIES: tuple[ConstantEntry, ...] = (
    ConstantEntry(
        "speed of light c", "scipy.constants.c", "m/s, SI-defined", "299792458", defined=True
    ),
    ConstantEntry("standard gravity g", "scipy.constants.g", "m/s^2, SI-defined", "9.80665"),
    # astronomy
    ConstantEntry("astronomical unit", "scipy.constants.au", "m, exact", "1.495978707e11", defined=True),
    ConstantEntry(
        "parsec", "scipy.constants.parsec", "m, exact (au * 648000 / pi)", "3.0856775814913673e16"
    ),
    ConstantEntry("light year", "scipy.constants.light_year", "m, exact", "9460730472580800"),
    # exactly-defined unit conversions
    ConstantEntry("pound to kg", "scipy.constants.pound", "exact", "0.45359237", defined=True),
    ConstantEntry("inch to m", "scipy.constants.inch", "exact", "0.0254"),
    ConstantEntry("foot to m", "scipy.constants.foot", "exact", "0.3048"),
    ConstantEntry("yard to m", "scipy.constants.yard", "exact", "0.9144"),
    ConstantEntry("mile to m", "scipy.constants.mile", "exact", "1609.344"),
    ConstantEntry("acre to m^2", "scipy.constants.acre", "exact", "4046.8564224", defined=True),
    ConstantEntry(
        "US gallon to liters",
        "1000 * scipy.constants.gallon",
        "exact",
        "3.785411784",
        defined=True,
    ),
    ConstantEntry("psi to Pa", "scipy.constants.psi", "exact", "6894.757293168361"),
    ConstantEntry("mmHg/torr to Pa", "scipy.constants.mmHg", "101325/760", "133.32236842105263"),
    ConstantEntry("horsepower to W", "scipy.constants.hp", "exact", "745.6998715822702"),
    ConstantEntry("BTU to J", "scipy.constants.Btu", "exact (IT)", "1055.05585262"),
    # dynamical systems (not exactly known; matched to their known digits)
    ConstantEntry(
        "Feigenbaum delta",
        "define a named constant FEIGENBAUM_DELTA",
        "period-doubling bifurcation ratio",
        "4.669201609102990",
    ),
    ConstantEntry(
        "Feigenbaum alpha",
        "define a named constant FEIGENBAUM_ALPHA",
        "period-doubling width ratio",
        "2.502907875095892",
    ),
)

_NAMESPACE_NAMES = (
    "pi",
    "e",
    "sqrt",
    "cbrt",
    "ln",
    "exp",
    "euler",
    "catalan",
    "phi",
    "zeta",
    "gamma",
    "erfinv",
    "khinchin",
    "glaisher",
    "mpf",
)


@dataclass(frozen=True)
class Row:
    value: Any  # mpmath number, at 60 digits
    approx: float  # the same value as a float, for a fast first comparison
    entry: ConstantEntry

    @cached_property
    def operand(self) -> str | None:
        """The suggestion as part of a larger expression, or None if it is not
        an expression but advice: "define a named constant ..."."""
        suggestion = self.entry.suggestion
        return None if parse(suggestion) is None else as_operand(suggestion)


@lru_cache(maxsize=1)
def _built_in_rows() -> tuple[Row, ...]:
    rows = []
    with mpmath.workdps(60):
        namespace = {name: getattr(mpmath, name) for name in _NAMESPACE_NAMES}
        for entry in MATH_ENTRIES:
            # these forms are the literals above, never anything a user supplies
            value = mpmath.mpf(eval(entry.form, {"__builtins__": {}}, namespace))
            rows.append(Row(value, float(value), entry))
    return tuple(rows) + _decimal_rows(PHYSICAL_ENTRIES + _codata_entries())


def _decimal_rows(entries: tuple[ConstantEntry, ...]) -> tuple[Row, ...]:
    rows = []
    with mpmath.workdps(60):
        for entry in entries:
            if entry.decimal is not None:
                value = mpmath.mpf(entry.decimal)
                rows.append(Row(value, float(value), entry))
    return tuple(rows)


@lru_cache(maxsize=16)
def table(extra: tuple[ConstantEntry, ...] = ()) -> tuple[Row, ...]:
    """The full lookup table.

    `extra` adds project-specific entries (from [tool.exact.constants]); they
    must carry a decimal value string.
    """
    return _built_in_rows() + _decimal_rows(extra)
