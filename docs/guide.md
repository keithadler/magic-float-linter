# Guide

Everything the `exact` command, its configuration and its integrations can do. For what
the tool is and why, start with the [README](../README.md); for how it decides, see
[how it works](how-it-works.md).

- [Checking files](#checking-files)
- [Choosing what is reported](#choosing-what-is-reported)
- [Suppressing a finding](#suppressing-a-finding)
- [Fixing](#fixing)
- [Identifying one number](#identifying-one-number)
- [Adopting it on an existing codebase](#adopting-it-on-an-existing-codebase)
- [Configuration](#configuration)
- [Output formats](#output-formats)
- [Exit codes](#exit-codes)
- [Integrations](#integrations)

## Checking files

```
exact [paths ...]
```

Directories are searched for `*.py` files, leaving out virtual environments, build
output, caches and the like. A file you name yourself is always checked, whatever it is
called, so scripts without an extension work. The default is the current directory.

| option | effect |
|---|---|
| `--exclude-tests` | skip `test_*.py`, `*_test.py`, and anything under a `test` or `tests` directory |
| `-j N`, `--jobs N` | use N processes. The default, 0, uses every core once there is enough work to be worth it |
| `-v`, `--verbose` | also count what was skipped, and why |

A file that can't be read or parsed is reported on stderr and the rest are still checked.
Files are parsed by the Python that runs `exact`: under 3.10, a file with syntax from 3.12
can't be checked.

## Choosing what is reported

Every finding has one of four codes: `recognized`, `truncated`, `near-miss` or `sequence`.

```
exact mycode/ --select truncated,near-miss     # only these
exact mycode/ --ignore near-miss               # everything but this
```

`--truncation-only` and `--near-miss-only` are short for `--select truncated` and
`--select near-miss`. Any of these on the command line replaces the selection in the
configuration file.

`--min-surplus N` sets how much evidence a match needs; the default is 2. Raise it for
fewer, surer findings. Each step of 1 stands for one more digit of agreement than chance
would explain.

`--no-sequences` leaves out whole-sequence findings. Those are informational: they never
affect the exit code.

## Suppressing a finding

A comment on the literal's line, or alone on the line above it:

```python
TOLERANCE = 3.14159             # exact: ignore
TOLERANCE = 3.14159             # exact: ignore[truncated]

# exact: ignore[near-miss]
EULER = 2.71827
```

With codes in brackets, only those findings are silenced.

## Fixing

```
exact mycode/ --fix --diff          # show what would change
exact mycode/ --fix                 # rewrite files
exact mycode/ --fix-truncated       # also replace truncated constants
```

`--fix` rewrites a literal only if the exact form evaluates to the bit-identical float.
`--fix-truncated` also rewrites truncated constants, which changes values, and lists each
one it changed. Neither touches a likely typo, a literal in a `match` pattern or an
f-string, a superseded physical constant, or anything whose replacement needs SciPy or
NumPy to evaluate.

Rewrites use the names the file already has: `m.pi` after `import math as m`, `np.pi` if
NumPy is imported and `math` is not. `import math` is added only when it's needed, and
never where another `math` would be in the way. Encoding, line endings and byte order
mark are kept. Before a file is written, the result is parsed and compared with the
original: if anything differs besides the intended numbers and the import, the file is
left alone.

`--diff` prints a patch and nothing else on stdout, so
`exact mycode/ --fix --diff > exact.patch` gives you one that applies.

## Identifying one number

```
$ exact identify 0.2068966
0.2068966 = 6/29 - truncated
  suggestion: 6 / 29
  note: repeating decimal
  precision: accurate to only 7 digits; the exact form recovers ~9 lost digits
  confidence: matches all 7 given digits, surplus 2.0
```

It takes `--json` and `--min-surplus`, knows your project's constants, and exits with 1
if nothing matches.

## Adopting it on an existing codebase

**Only what changed.** `--changed-only` reports findings on lines that differ from the
last commit, counting staged, unstaged and untracked files. With `--since REF` it reports
those changed since your branch left `REF`, so what others have merged there in the
meantime is not blamed on you:

```
exact . --changed-only
exact . --changed-only --since origin/main
```

In GitHub Actions, check out with `fetch-depth: 0` so that the branch point is there to
be found.

**Only what is new.** A baseline records today's findings, and later runs report only
others:

```
exact . --baseline .exact-baseline.json --update-baseline
exact . --baseline .exact-baseline.json
```

Entries hold the file, the literal and what it was recognized as, not the line number, so
edits elsewhere in a file don't matter. Files are recorded relative to the baseline file.
Commit it at the top of the repository and it applies however `exact` is started.

## Configuration

Settings go in `pyproject.toml`. The file is looked for next to the first path checked and
then in each directory above it. The command line always wins.

```toml
[tool.exact]
select = ["truncated", "near-miss"]        # default: everything
ignore = []
exclude = ["src/vendored", "*_pb2.py"]     # relative to this file; globs
exclude_tests = false
min_surplus = 2.0
min_digits = 6                             # shorter literals are never looked at
truncation_only = false
near_miss_only = false

# your own constants, recognized like the built-in ones
[tool.exact.constants]
PLASTIC_NUMBER = { value = "1.32471795724474602596" }
R_SPECIFIC = { value = "287.0500676", suggestion = "air.R_SPECIFIC", note = "J/(kg K), dry air" }
```

`exclude` patterns match a file or any directory it is in; `vendored` alone matches a
directory of that name anywhere. `suggestion` is what to write instead of the number, by
default the constant's own name.

A misspelled or unusable setting is an error, not ignored.

## Output formats

`--format text` (the default), `json`, `github` or `sarif`. `--json` is short for
`--format json`.

**json** is an object with two lists, `findings` and `sequences`. Each finding has:

| field | |
|---|---|
| `file`, `line`, `col` | where; both start at 1, and columns count characters |
| `literal` | the number as written |
| `code` | `recognized`, `truncated` or `near-miss` |
| `form` | what it is, in plain notation: `pi/180` |
| `suggestion` | the same in Python: `math.pi / 180` |
| `display_suggestion` | the same, using the file's imports: `np.pi / 180` |
| `idiomatic` | a better rewrite of the whole expression, such as `math.radians(x)`, or null |
| `import_note` | an import the suggestion needs, if any |
| `surplus` | the strength of the evidence |
| `precision_lost` | decimal digits of accuracy lost by not writing the exact form |
| `slip` | for a typo in the middle of a constant, what it is: `digit 4 is missing: 1` |
| `single` | true if the number is the constant rounded to a 32-bit float |

**github** prints workflow commands, which show up as annotations on a pull request.
Truncated constants and likely typos are warnings, the rest are notices.

**sarif** is for GitHub code scanning. The rules are `recognized-constant`,
`truncated-constant`, `mistyped-constant` and `recognized-sequence`:

```yaml
- run: exact src/ --format sarif --exit-zero > exact.sarif
- uses: github/codeql-action/upload-sarif@v4
  with:
    sarif_file: exact.sarif
```

## Exit codes

| code | meaning |
|---|---|
| 0 | no findings (or `--exit-zero`, or fixes were made) |
| 1 | findings were reported |
| 2 | the check could not be carried out: a missing path, a bad setting, an unknown git revision, an unreadable baseline |

`--exit-zero` turns 1 into 0. It doesn't hide a 2.

## Integrations

### GitHub Action

```yaml
- uses: actions/checkout@v7
- uses: keithadler/magic-float-linter@v0.4.0
  with:
    paths: src/                    # default: the whole repository
    format: github                 # or text, json, sarif
    args: --exclude-tests          # any other flags
    fail-on-findings: 'true'       # 'false' to only annotate
    python-version: '3.13'
```

It installs `exact` from the revision you pin, not from PyPI.

### pre-commit

```yaml
- repo: https://github.com/keithadler/magic-float-linter
  rev: v0.4.0
  hooks:
    - id: exact                    # or exact-truncation
```

### flake8

Installed next to flake8, `exact` is available as a plugin:

```
$ flake8 --select=EXA orbit.py
orbit.py:1:7: EXA002 57.2958 is 180/pi, accurate to only 6 digits (~10 lost); suggest 180 / math.pi
orbit.py:2:5: EXA003 2.71827 looks like a typo for e; did you mean math.e?
orbit.py:3:6: EXA001 3.141592653589793 is pi; suggest math.pi
```

It reads the same `[tool.exact]` settings and honors the same comments. Whole sequences
are not reported. `EXA900` means the configuration can't be used.
