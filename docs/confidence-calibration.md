# Is the confidence score right? A Monte Carlo check

**Date:** 2026-12-23. **Version:** 0.3.0. **Method:** `scripts/calibration_sweep.py`, 240,000
trials, about a minute on 12 cores. (An earlier run in July 2026, with 42,000 trials,
came to the same conclusion; the engine has been replaced since, so it was measured again.)

## The claim under test

Every match `exact` reports carries a **surplus**: the evidence in the literal's digits
minus the cost of the claim, which is how complex the expression is and how many candidates
were searched to find it. The confidence model rests on one claim: a match with surplus S is
a coincidence with a probability of about 10<sup>−S</sup> or less.

This checks the claim directly, by asking how often the engine "recognizes" numbers that
mean nothing.

## Method

20,000 random numbers were generated for each length from 6 to 17 significant digits, with
the decimal point in varying places. Each went through the same `recognize()` the linter
uses, all methods included, with the threshold turned off so that even hopeless matches were
counted. No random number is secretly π, so every match is a coincidence.

## Results

| surplus ≥ | predicted at most | observed | matches of 240,000 |
|---|---|---|---|
| 0 | 1 | 0.0007 | 168 |
| 1 | 0.1 | 0.00011 | 26 |
| **2, the default** | 0.01 | 0.000042 | **10** |
| 3 | 0.001 | 0.0000042 | 1 |
| 4 or more | 0.0001 | 0 | 0 |

At every threshold the rate stays well below the prediction; at the default, about 240
times. The score is cautious, not generous.

Most of the ten are short numbers:

| digits | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| false matches of 20,000 | 5 | 2 | 0 | 1 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 0 |

These are all of them:

```
surplus 3.00  truncated          0.555556 = 5/9
surplus 2.56  near-miss        0.00885641 = 216/24389
surplus 2.56  near-miss         0.0795778 = 1/(4*pi)
surplus 2.00  near-miss          0.428573 = 3/7
surplus 2.00  near-miss          0.555557 = 5/9
surplus 2.00  near-miss          3.111113 = 28/9
surplus 2.00  truncated          98.77778 = 889/9
surplus 2.00  truncated        5.56716418 = 373/67
surplus 2.00  truncated     25.6727748691 = 9807/382
surplus 2.00  truncated   638.44657258069 = 633339/992
```

The fractions account for eight, and the relation searches for none. Several could not be
told from the real thing by anyone: a 0.555556 in real code almost certainly *is* 5/9. The
last two show the other kind, a fraction nobody would have written. They sit exactly at the
default threshold, so `--min-surplus 3` removes them.

## What this doesn't show

Real code isn't random. Measured data, fitted coefficients and tabulated values can
resemble constants for reasons that chance doesn't cover, and a coefficient that *is*
`1/sqrt(2*pi)` may still have to stay as written. The [corpus](scientific-corpus-study.md)
[studies](false-positive-audit.md) look at that.

## Reproducing it

```
python scripts/calibration_sweep.py          # all of it
python scripts/calibration_sweep.py --quick  # a fortieth, in seconds
```

The random numbers are seeded, so the full run gives these same ten.
