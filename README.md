# exact

[![CI](https://github.com/keithadler/magic-float-linter/actions/workflows/ci.yml/badge.svg)](https://github.com/keithadler/magic-float-linter/actions/workflows/ci.yml)

**A linter that finds hardcoded numbers that are secretly exact mathematical
constants - typed by hand, and sometimes typed wrong.**

Here's a real one. [SymPy](https://github.com/sympy/sympy), one of the
most-downloaded packages on PyPI, converts degrees to radians like this in its
AutoLev parser:

```python
factor = 0.0174533
```

That is `pi/180`, accurate to 6 digits instead of the 16 a Python float holds: a
silent 4×10⁻⁷ relative error in a widely used library
([reported](https://github.com/sympy/sympy/issues/30063)). `exact` finds it:

```
$ exact sympy/
sympy/parsing/autolev/_listener_autolev_antlr.py:1167:30  0.0174533  (factor)  TRUNCATED
    = pi/180  [use math.radians(x) to convert degrees to radians]
    suggestion: math.pi / 180  (add: import math)
    precision: accurate to only 6 digits; the exact form recovers ~10 lost digits
    confidence: matches all 6 given digits, surplus 3.6
```

Leaving digits off a constant buys nothing. Python parses a float literal once, into
the same 64-bit double however many digits you type, so `0.0174533` runs no faster
than `math.pi / 180`. It is only less accurate.

## Install

```
pip install exact-linter
```

Python 3.10 or later. The only runtime dependency is
[mpmath](https://mpmath.org) (and `tomli` on Python 3.10). The package is called
`exact-linter`, the command `exact`.

## Use

```
exact mycode/                    # what's in there?
exact mycode/ --fix --diff       # preview the safe rewrites
exact mycode/ --fix              # apply them
exact identify 0.2068966         # what is this number?
```

`exact` reports four kinds of finding, each with a stable code:

| code | example | meaning |
|---|---|---|
| `recognized` | `3.141592653589793` | fully accurate, but more readable as `math.pi` |
| `truncated` | `3.14159` | right as far as it goes, and it stops early: precision is lost |
| `near-miss` | `3.141592563589793` | close to `pi` (3.14159265...), but two digits are swapped: likely a typo |
| `sequence` | `[0.16666666666666666, 0.3333333333333333, ...]` | a whole table of exact values, such as Runge-Kutta weights; informational |

Only `truncated` and `near-miss` point at possible defects. To see just those:

```
exact mycode/ --select truncated,near-miss --exclude-tests
```

### Fixing

`--fix` only makes a change when the replacement evaluates to the *bit-identical* float,
so your program computes exactly what it did before. It uses the names your file already
imports, adds `import math` where needed, parenthesizes where needed, and checks the
result against the original syntax tree before writing anything:

```diff
-    return radius * deg * 0.017453292519943295
+    return radius * deg * (math.pi / 180)
```

`--fix-truncated` also replaces truncated constants. That *does* change values, to more
accurate ones, and it lists every change it makes. Likely typos are never fixed
automatically: only you know which number was meant.

### Not a constant?

```python
TOLERANCE = 3.14159             # exact: ignore
TOLERANCE = 3.14159             # exact: ignore[truncated]
```

## In CI

The exit code is 0 when there are no findings, 1 when there are, and 2 when the check
could not be carried out: a path that doesn't exist, an unknown setting, a bad git
revision. A mistake in the setup never looks like a pass.

**GitHub Actions**, with findings shown inline on the pull request:

```yaml
- uses: actions/checkout@v7
- uses: keithadler/magic-float-linter@v0.4.0
  with:
    paths: src/
    args: --select truncated,near-miss    # optional: any flags
```

**pre-commit**:

```yaml
- repo: https://github.com/keithadler/magic-float-linter
  rev: v0.4.0
  hooks:
    - id: exact              # or exact-truncation, for precision loss only
```

**flake8** picks `exact` up as a plugin once both are installed (`EXA001` recognized,
`EXA002` truncated, `EXA003` near-miss).

**An existing codebase** doesn't need a big cleanup first. Report only what a branch
touches, or freeze today's findings and report only new ones:

```
exact . --changed-only --since origin/main
exact . --baseline .exact-baseline.json --update-baseline     # once; commit the file
exact . --baseline .exact-baseline.json                       # from then on
```

SARIF output, configuration, project-specific constants and every flag are covered in
[the guide](https://github.com/keithadler/magic-float-linter/blob/main/docs/guide.md).

## How it can be sure

A few matching digits prove nothing: there is always *some* fraction near any number.
So every match has to pay its way. The digits in the literal are the evidence, and
from that `exact` subtracts what the claimed expression costs to write down and how
many candidates were searched to find it. What is left, the *surplus*, is roughly how
many digits of agreement can't be put down to chance. The default threshold is 2.

That is tested, not only argued. On 240,000 random numbers of 6 to 17 digits, `exact`
reported 10, eight of them with 9 digits or fewer
([method and results](https://github.com/keithadler/magic-float-linter/blob/main/docs/confidence-calibration.md)). On
[100 popular non-numerical packages](https://github.com/keithadler/magic-float-linter/blob/main/docs/false-positive-audit-100.md), version 0.2
reported one number, a correct conversion factor in Django.

[How it works](https://github.com/keithadler/magic-float-linter/blob/main/docs/how-it-works.md) explains the recognition engine: a table of
constants, continued fractions, and integer-relation searches that find things like
`math.sqrt((5 + math.sqrt(5)) / 10)`.

## What it has found

Surveys of 200+ packages with version 0.2 ([scientific](https://github.com/keithadler/magic-float-linter/blob/main/docs/corpus-study.md),
[more scientific](https://github.com/keithadler/magic-float-linter/blob/main/docs/scientific-corpus-study.md), [AI/ML](https://github.com/keithadler/magic-float-linter/blob/main/docs/ai-ml-corpus-study.md))
turned up about a dozen genuine truncated constants, among them:

- **SymPy**: `pi/180` as `0.0174533` in the AutoLev parser
- **scikit-image**: the CIE Lab threshold `6/29` as `0.2068966`
- **statsmodels**: the tricube kernel's `70/81` as `0.864197530864`
- **Pillow**: inches per meter as `39.3701` when reading and writing BMP resolution
- **Transformers**: `1/ln(2)` as `1.442695041` in attention code
- **pymatgen**, **pandas-ta**, **imgaug**: `pi` as `3.14159` or similar

**The honest bottom line:** the bug is common, the bug *mattering* is rare. Of those,
only the one in SymPy was clearly consequential. In most, the error is far below the
precision of the calculation around it.

## Limitations

- **It doesn't rank severity.** It reports that precision was lost. Whether that
  matters is your call.
- **Some short constants are right as written.** A coefficient of a published
  approximation, or a value fixed by a reference algorithm, has to stay as it is, even
  when it equals `1/sqrt(2*pi)` to eight digits. `exact` can't tell from the number
  alone; in physics and statistics code, expect to suppress a few of these.
- **A number can be a fraction by chance.** A tabulated `18.44444` is reported as
  `166/9`, whether or not that's where it came from.
- **It reads literals in Python source,** not values computed or loaded at run time, and
  not (yet) notebooks or other languages. Files are parsed by the Python that runs
  `exact`, so use one at least as new as your code needs. A file it can't parse is
  reported on stderr, not skipped in silence.
- **It is most useful where constants are typed by hand:** scientific, numerical,
  graphics and ML code. Elsewhere it is, correctly, almost silent.

## Contributing

Real findings and false positives are both very welcome; see
[CONTRIBUTING.md](https://github.com/keithadler/magic-float-linter/blob/main/CONTRIBUTING.md). Changes are listed in the
[changelog](https://github.com/keithadler/magic-float-linter/blob/main/CHANGELOG.md). Security reports: [SECURITY.md](https://github.com/keithadler/magic-float-linter/blob/main/SECURITY.md).

MIT license.
