# Contributing to exact

Thanks for looking. This project is small, focused, and takes correctness
seriously - a linter that cries wolf is worse than no linter, so the bar for
what fires is deliberately high.

## The two most useful things you can contribute

1. **A real finding in a real package.** If `exact` flagged something in a
   published library and you've confirmed it's a genuine hand-typed constant -
   truncated or wrong - open an issue with the "Finding report" template. Those
   are the whole point of the tool.
2. **A false positive.** If `exact` flagged something that is *not* a magic
   constant, that's a bug in the tool and I want to know. Open an issue with the
   "False positive" template. The confidence gate is tuned to make these rare;
   each one is a chance to make it rarer.

## Development setup

```
git clone https://github.com/keithadler/magic-float-linter
cd magic-float-linter
pip install -e '.[dev]'
```

## Before opening a pull request

```
pytest            # the full suite must pass
ruff check .      # lint clean
mypy              # types check
exact src/        # the tool self-lints its own source; keep it clean
```

New behavior needs a test. The recognition engine is heavily tested by
example (`tests/`), and that's the right place to pin down a new constant, a
new tier, or a fixed false positive: add the literal and assert what `exact`
should say about it.

## Adding a constant to the table

Constants live in the recognition table with a form, a suggestion, and
sometimes a note. Three rules keep the table honest:

- **Put it where it belongs.** Mathematical constants go in `constants.py`
  as an expression mpmath can evaluate; measured ones go in `codata.py`, with
  every revision and its source.
- **Every entry raises the evidence bar for every other entry** (the gate
  charges `log10(table size)` per match), so an entry has to earn its place -
  it should be a constant that genuinely appears hand-typed in real code, not
  every number with a name.
- **Prefer distinctive over merely correct.** A value that collides with common
  unrelated numbers (`[0, 0.5, 0.5, 1]` looks like the nodes of RK4, and turned
  out to be the band edges of a filter)
  will produce misleading matches and should not be added.

If you're not sure whether something belongs, open an issue first and we can
talk it through before you write code.

## Scope

`exact` finds hand-typed exact constants in Python source. Things that are
out of scope (and why) are listed under "Limitations" in the README. Notebooks and
other languages would be welcome, but they are large changes: open an issue to
coordinate before starting.

## Finding your way around

| | |
|---|---|
| `extract.py`, `triage.py` | find the literals, and decide which are worth looking at |
| `recognize.py` | the table and fractions, and the choice between explanations |
| `search.py`, `lattice.py` | the relation searches |
| `confidence.py` | what a claim costs |
| `scan.py` | one file in, findings out; shared by the CLI and flake8 |
| `imports.py`, `idioms.py` | make a suggestion fit the file |
| `fix.py` | rewrite, and prove nothing else changed |
| `expr.py` | the only place that evaluates a suggestion, and only arithmetic |

If you change the engine, run `python scripts/calibration_sweep.py` too: it counts
false matches on random numbers. [How it works](docs/how-it-works.md) has the reasoning.

## Releasing

Set the version in `src/exact_linter/_version.py`, date the changelog entry, and publish
a GitHub release tagged `v` plus the version. The workflow runs every check again before
it uploads to PyPI.

## Conduct

Be kind and assume good faith. This is a side project maintained in spare time;
patience is appreciated in both directions.
