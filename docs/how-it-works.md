# How it works

`exact` parses a file, picks out the float literals worth looking at, tries to explain
each as an exact value, and reports an explanation only if the digits support it.

## Choosing what to look at

Most floats in real code are uninteresting, and skipping them is what keeps the output
short. These are never looked at individually:

- **Short literals** such as `0.5` or `1e-6`, with fewer than six significant digits: not
  enough evidence to claim anything.
- **Terminating decimals** such as `0.125`: exact already, and almost always intended.
- **Table data**: numbers in a sequence of more than three, or in a short one nested in
  another container, such as the RGB triples of a colormap. In a dict, where the keys can
  say what each constant is, it takes more than a hundred.
- **Placeholders** such as `1.23456789`.
- **Round-off** such as `0.30000000000000004`: somebody pasted a computed 0.3.

## Recognizing a number

Three methods are tried in turn.

**1. The table.** 145 constants: pi and its common multiples, roots, logarithms, angle and
decibel conversions, statistics (z-scores, the MAD-to-sigma factor), color science,
exactly defined unit conversions and physical constants. Each is also tried as `1/c`, and
mathematical ones of ordinary size as `1 - c` and `c - 1`. Constants you add in
`pyproject.toml` join the table.

**2. Fractions.** Continued fractions find the simplest fraction near the number:
`0.6666666666666666` is `2/3`.

**3. Relation searches.** From 10 digits on, `exact` looks for an integer relation between
the number and a set of constants. Whole numbers a, b, c... with

> a·x + b·1 + c·π + d·ln 2 + ... = 0

give x as a sum, `math.pi / 3 - 1 / 2`. The same search over logarithms turns sums into
products and finds `2 ** (1 / 3) / math.pi` or `7 / (2 ** (1 / 3) * 11 ** (4 / 3))`. There are
searches for:

- simple multiples and fractions of well-known constants
- sums of 1, π, e, ln 2, √2 and √3
- roots of quadratics, `(6 - math.sqrt(6)) / 60`, and square roots of those
- logarithms of rationals and π, in base e, 2 and 10
- products of rational powers of 2, 3, 5, 7, 11, π and e
- exponentials of fractions of π

Each is a lattice problem. The constants never change, so their part of the lattice is
reduced once, with the [LLL algorithm](https://en.wikipedia.org/wiki/Lenstra%E2%80%93Lenstra%E2%80%93Lov%C3%A1sz_lattice_basis_reduction_algorithm),
and reused for every literal. That is what makes the search quick enough to run on whole
codebases.

Of the expressions found, the simplest wins. Of the ways to write it, `exact` prefers one
that evaluates to exactly the float in your file, so that `--fix` can use it.

## Weighing the evidence

There is always *some* fraction or combination near any number. The question is whether
the literal has enough digits to tell a real match from a lucky one:

> surplus = digits that match − cost of the claim

| match | cost |
|---|---|
| table | log₁₀ of the table's size, about 2.4; 0.6 more for `1/c`, `1 - c` or `c - 1` |
| fraction p/q | the digits of p, plus twice the digits of q |
| relation | the digits and names in the expression, plus 6 for the size of the search |
| wrong last digit | 1 more than the above |
| slip in the middle | table, plus 1, plus log₁₀ of the number of possible slips |

A match is reported if the surplus is at least 2. Sixteen digits of `pi/180` have a surplus
of 13.6; there is no doubt. Six digits matching `62/137` have a negative one, and nothing
is said. In a [test on random numbers](confidence-calibration.md) the rate of false
matches stays below what the formula predicts.

A literal that is a printed float counts for at most 16 digits, however many it shows. The
rest is the float's own rounding, not information about the number that was meant.

## Truncated, or mistyped?

If a literal is a constant rounded or cut off at some digit, and that is noticeably less
than a float can hold, it's **truncated**: `3.14159`. How much accuracy that costs is
measured, not assumed.

If it is close to a constant but isn't what you get by shortening it, a written digit must
be wrong, and it's a **near-miss**, likely a typo. There are two kinds:

- **The last digit is off.** e is 2.71828..., so `2.71827` is wrong. That claim is made
  only for short literals, where a person typed the digits.
- **A slip in the middle**: two digits swapped, or one wrong, missing or extra. In
  `3.141592563589793` the 65 of pi became 56. What gives it away is that the digits after
  the mistake are right again, so this works at any length. Digits are counted from the
  first one that isn't zero.

  A swap can only happen in one way at each place, but a wrong digit can be any of nine, so
  that takes a longer literal to believe. Six digits are enough for a swapped or missing
  digit in the constants people type from memory, such as pi and e; it takes seven or more
  for the others. At worst, about one random number in ten thousand looks like a slip.

Both apply only to constants with an exact definition, and the first also to simple
fractions. A measured constant with unexpected digits is more likely a different edition or
source than a mistake, so nothing is said about it.

**32-bit floats** look mistyped and aren't. The one nearest to 2π prints as `6.2831855`,
though 2π is 6.2831853...: that is the closest a 32-bit float can get. Such a number is
reported as truncated, and one a few steps away, as arithmetic leaves behind, not at all.

## Physical constants change

The recommended values of measured constants are revised every few years. `exact` knows
those of 24 constants from CODATA 1986 to 2022, so code pinned to an older set isn't told
that its values are truncated:

```
$ exact identify 8.3144621
8.3144621 = gas constant R (CODATA 2010)
  suggestion: scipy.constants.R
  note: superseded; the current value (CODATA 2018-2022) is 8.31446261815324
  confidence: matches all 8 given digits, surplus 5.6
```

Updating such a value is a decision about your results, so `--fix` leaves it alone.

## Whole sequences

A number in a table is skipped, but a table in which *every* number is exact is worth a
line:

```
rk4.py:2:9  [0.16666666666666666, 0.3333333333333333, 0.3333333333333333, 0.16666666666666666]
    = classic Runge-Kutta (RK4) weights
    suggestion: [1 / 6, 1 / 3, 1 / 3, 1 / 6]
```

One unexplained element is enough to drop it. A few well-known sequences have names; the
rest are reported as an exact sequence. These findings never affect the exit code.

## Suggestions that fit

Suggestions use what a file already imports, and when the expression around the number has
an idiom, they say so: `x * 0.017453292519943295` gets `math.radians(x)`. Only rewrites
that hold for every x are offered. `x * 1.4426950408889634` is `x / ln(2)`, which is
`log2(e**x)` and not `log2(x)`, so there the note explains and the choice is yours.
