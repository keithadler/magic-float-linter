# Changelog

## 0.4.0 (2026-12-24)

Three fixes that came out of scanning 551 public repositories with 0.3.0.

- **Typos in the middle of a constant are found.** `3.141592563589793` has two digits of
  pi swapped, and used to pass without a word; only a wrong last digit was noticed. Now a
  swapped, wrong, missing or extra digit is reported wherever it is, and the report says
  which: `digits 8 and 9 are swapped: 56 for 65`. JSON has it as `slip`.
- **32-bit floats are no longer called typos.** `6.2831855` is what NumPy prints for a
  32-bit 2π, and every digit of it is as it should be. It is now `truncated`, with `single`
  set in JSON, and a value a few 32-bit steps from a constant isn't reported.
- **Files full of numbers are quick.** The time grew with the square of the size of a list,
  and every number in a dict was searched. A list of 8,000 numbers took 21 seconds and now
  takes 0.1. Numbers in a dict with more than a hundred of them count as data, as those in
  a long list always have. Recognizing any other number takes a third less time.

## 0.3.0 (2026-12-24)

A release about trust: `--fix` that can't break a file, checks that can't pass by
accident, and an engine that is faster and claims less without cause.

### Security

- **Settings in `pyproject.toml` can no longer run code.** With `--fix`, a crafted
  `suggestion` in `[tool.exact.constants]` could execute commands, so fixing an untrusted
  repository was not safe. Suggestions are now evaluated by a small arithmetic
  interpreter that knows numbers, operators and a list of `math` functions, and nothing
  else.

### `--fix`

Every rewrite is now proven before it is written: the new source is parsed, and must be
the old syntax tree with only the intended numbers replaced. These used to leave a file
that was broken or did something else:

- a non-ASCII name before the literal on the same line
- `math` imported under another name, only inside a function, or below the literal; or
  an import on the literal's own line
- a loop variable, function, global or other module called `math`
- a method call on the literal, or a keyword right behind it: `3.14...if x else y`
- a literal inside an f-string, where `f"{x=}"` prints the expression itself

Also:

- More is fixed. When one spelling of a constant is a last digit off, another that
  matches is used, and files in encodings other than UTF-8 are handled.
- `--diff` works on its own, and prints a patch that applies and nothing else.

### Checks that could pass without checking

A path that doesn't exist, a `pyproject.toml` that can't be parsed and a misspelled
setting were all ignored, and the check passed. These, an unusable setting, an unknown git
revision and a damaged baseline now exit with code 2 and say what is wrong.

- A file that can't be parsed or decoded is reported on stderr, not skipped in silence.
- Files named on the command line are checked whatever their extension, and files with a
  byte order mark are checked.
- `--changed-only` sees changes in files with spaces or accents in their name, and works
  before the first commit. With `--since REF` it compares with the branch point, so
  changes others made on `REF` are not reported as yours.
- Baselines record paths relative to the baseline file, so they apply however `exact` is
  started. Existing baselines still work.
- `exclude` patterns are relative to `pyproject.toml` and may name a directory. The
  flake8 plugin honors them, and `exclude_tests`.
- GitHub Action: `fail-on-findings: false` no longer hides a check that could not run.

### Recognition

- **Much faster.** The relation searches use lattice reduction against bases prepared in
  advance, and larger projects are scanned on all cores by default. Scanning SciPy went
  from 404 seconds to 10 on a 12-core Mac.
- **Finds more**: `log2` and `log10` of rationals, powers of e, exponentials of fractions
  of pi, larger multiples, and values where arithmetic left the last digit off, such as
  a computed `math.sqrt(2 * math.pi)`.
- **Every CODATA revision from 1986 to 2022** for 24 physical constants, so an older
  value is named as such and not called truncated.
- **Fewer false positives**: placeholders like `1.23456789`, round-off like
  `1.8200000000000001`, values such as `0.618049` that only resemble a constant minus
  one, and measured constants with digits of no known edition are no longer reported.
- Suggestions read as a person would write them, `350 * math.pi` and not
  `2*5**2*7*math.pi`, and use the names in scope: `np.pi`, `sc.c`.

### Also

- `--version`, and `python -m exact_linter`.
- `exact identify` takes negative numbers and knows the project's constants.
- SARIF: likely typos have their own rule, `mistyped-constant`; columns and paths are
  right for non-ASCII lines and file names with spaces.
- On Windows, a name that the output's code page lacks no longer ends the report with a
  traceback.
- Python 3.15 is supported, and CI covers 3.10 to 3.15 and runs `mypy --strict`.
- The README is shorter; [the guide](docs/guide.md) and
  [how it works](docs/how-it-works.md) have the details.

### Upgrading

- Exit code 2 now covers the problems listed above. If CI starts failing with it, the
  check was not doing what it seemed to.
- `--jobs` now defaults to 0, meaning automatic. Use `--jobs 1` for one process.
- `exact file --diff` without `--fix` used to list findings and now shows the diff.
- In SARIF, the rule for likely typos has changed.

## 0.2.0 (2026-07-07)

Everything since 0.1.0. The engine, the CLI surface, and the constant table
all grew substantially; this is effectively the tool's first "real" release.

### New recognition capabilities

- **Truncation detection**: flags a literal that faithfully names a constant
  but was typed with fewer digits than a double holds (`3.14159` for pi), and
  reports how many digits were lost.
- **Near-miss (typo) detection**: flags a literal that is *close* to a known
  constant but is not its correct rounding or truncation - the signature of a
  transcription error (`2.71827` for e, a wrong digit, not just a short one).
  `--near-miss-only` isolates these.
- **Reciprocal, complement, and shift folding**: recognizes `1/x`, `1-x`, and
  `x+1` for any table entry, without doubling the table's size.
- **Log-space PSLQ tier**: catches multiplicative relations (`8/pi`,
  `2**(1/3)/pi`) the original additive-only search couldn't express. Basis
  widened from `{2,3,5}` to `{2,3,5,7,11}` after the corpus study found a
  real, human-documented constant needing the wider basis.
- **Whole-sequence recognition**: a flat numeric sequence (list/tuple/set)
  where *every* element is independently exact - a Runge-Kutta weight
  vector, a run of reciprocal factorials - is recognized as a unit and named
  from a small library of iconic sequences from numerical methods.
  Informational only: never affects the exit code or `--baseline`.
- **Historical CODATA physical constants**: recognizes older-but-correct
  revisions of physical constants (CODATA 2010/2014/2018), so a codebase
  pinned to an older standard isn't flagged as "truncated" for being
  accurate to its own, older reference value.
- **Context-aware idiomatic suggestions**: `x * 0.017453...` suggests
  `math.radians(x)`, not the bare constant; suggestions are also rewritten
  for the file's existing imports (`from math import pi` renders as `pi`,
  not `math.pi`).
- Constant table roughly tripled: angle conversions, decibels and music
  intervals (including "3 dB"/"6 dB"), statistics (z-scores, the MAD-to-sigma
  factor), CIE Lab color science, astronomy, and exact unit conversions
  (imperial and metric), all mapped to `scipy.constants` where applicable.

### New CLI surface

- `exact identify <number>` - explain a single value directly, no file scan.
- `--fix` - rewrite literals whose exact form is bit-identical (never
  changes program behavior). `--fix-truncated` additionally rewrites
  truncated constants (a real value change, reported as such). `--diff`
  previews either without writing.
- `--changed-only` / `--since REF` - scan only lines changed in git,
  for fast PR checks.
- `--baseline PATH` / `--update-baseline` - snapshot existing findings so a
  legacy codebase can adopt the linter without a big-bang cleanup.
- `--exclude-tests` - skip test files.
- `--jobs N` / `-j N` - parallel scanning across files.
- `--format {text,json,github,sarif}` - GitHub Actions annotations and
  SARIF (for GitHub code scanning) alongside the original text/JSON.
- `[tool.exact]` configuration in `pyproject.toml`, including
  `[tool.exact.constants]` for project-specific named constants.
- `# exact: ignore` inline suppression, with an optional bracketed code list
  (`# exact: ignore[truncated]`) to suppress only specific finding codes.
- `--select`/`--ignore` - every finding now has a stable code (`recognized`,
  `truncated`, `near-miss`, `sequence`); select/ignore filter on it directly,
  the same model ruff and flake8 use. `--truncation-only`/`--near-miss-only`
  still work as sugar for `--select truncated`/`--select near-miss`.
  Configurable via `[tool.exact] select`/`ignore` in `pyproject.toml`.
- **flake8 plugin**: `exact` registers itself under the `flake8.extension`
  entry point automatically on install, prefixed `EXA` (`EXA001` recognized,
  `EXA002` truncated, `EXA003` near-miss). Shares the same `[tool.exact]`
  config, `--select`/`--ignore` composition, and `# exact: ignore[code]`
  suppression as the standalone CLI. Sequence findings are out of scope for
  the plugin - they don't fit flake8's single-location diagnostic model.
- **Near-miss for rationals**: typo detection now also applies to
  repeating-decimal fractions, not just named constants - `0.333331` reads
  as a typo'd `1/3` the same way `2.71827` reads as a typo'd `e`.
- **GitHub Action** (`action.yml`): `uses: keithadler/magic-float-linter@v0.2.0`
  in any workflow, no install step needed. Installs from the pinned ref itself,
  not PyPI - works today and stays version-consistent with whatever ref is
  pinned. Verified in this repo's own CI against planted fixtures (fails on a
  real finding, passes on clean code, `fail-on-findings: false` never fails).

### Validated

- **False-positive audit against ordinary code**: six large, non-scientific
  packages (Django, Flask, requests, click, SQLAlchemy, pydantic) scanned in
  full. Five produced zero findings; the one hit (Django's GIS module) is a
  correct recognition of an exact conversion factor, not a bug. See
  `docs/false-positive-audit.md`.
- **Confidence-surplus calibration**: a 42,000-trial Monte Carlo check of the
  confidence formula itself, not just its effects. Empirical false-positive
  rate came in below the formula's own `10**-surplus` prediction at every
  threshold tested. See `docs/confidence-calibration.md` and
  `scripts/calibration_sweep.py` (reproducible, `--quick` mode for a fast
  sanity check).
- **Large-scale false-positive audit**: 100 popular non-scientific packages
  (frameworks, HTTP clients, ORMs, cloud SDKs, dev tools) - one finding total,
  a correct Django conversion factor. See `docs/false-positive-audit-100.md`.
- **Scientific corpus study**: ~100 astronomy/physics/chemistry/DSP/geospatial/
  finance packages. Established that a hand-typed truncated pi is the most
  common genuine instance of this bug (pymatgen, pandas-ta, imgaug, sympy), and
  surfaced two of the tool's own false-positive sources (older CODATA
  revisions; coefficients of standard fitted approximations). Two findings
  filed upstream: [sympy#30063](https://github.com/sympy/sympy/issues/30063)
  and [pymatgen-core#89](https://github.com/materialsproject/pymatgen-core/issues/89).
  See `docs/scientific-corpus-study.md`.

### Fixed

- A scan-root exclusion bug: scanning a path that happened to live inside a
  `site-packages`/`venv` directory (e.g. an installed package) silently
  excluded everything, because the exclusion list matched *any* path
  component, including ancestors of the scan root itself.
- Short tuples/lists nested inside another container (an RGB triple inside a
  colormap's list of triples) are now correctly treated as data-table
  entries even when the inner tuple alone looks short enough to be "just a
  couple of constants."
- The log-space tier's "no pi term found" check used to assume that meant
  "this is a plain rational in disguise" and bail out - wrong whenever the
  PSLQ coefficient on the literal didn't evenly divide the other exponents,
  which meant a real irrational root of a rational (e.g. a cube root) was
  silently missed.

### Also new

- GitHub Actions CI (Python 3.10-3.14), with the tool self-linting its own
  source as part of the build.
- `.pre-commit-hooks.yaml` for one-line adoption via pre-commit.
- [The corpus study](docs/corpus-study.md): nine popular scientific Python
  packages scanned for real, with three verified upstream precision bugs
  found (sympy, scikit-image, statsmodels) and the false-positive taxonomy
  from everything that looked like a bug but wasn't.
- [An AI/ML corpus study](docs/ai-ml-corpus-study.md): torch, transformers,
  jax, xgboost, keras, onnx and more. Two further verified truncations found
  (Hugging Face Transformers' `1/ln(2)` in the TimesFM/VideoPrism attention
  math, ONNX's reference-classifier `sqrt(2)`), both documented with an honest,
  low-impact assessment rather than overstated.
- The false-positive audit was extended to cryptography libraries (a direct,
  empirical answer to "could a truncated constant be a backdoor?" - no
  float-constant surface exists there) and the most-downloaded PyPI packages;
  ~40 packages total, with no false alarms on non-numerical code.
- CONTRIBUTING.md, SECURITY.md, and issue/PR templates for the repository.

## 0.1.0 (2026-07-06)

Initial release. Table lookup (~140 entries), repeating-decimal rational
detection, and additive PSLQ search, gated by an evidence-surplus confidence
score.
