"""Command line interface: exact <paths>.

Exit codes: 0 when there is nothing to report, 1 when there are findings, and
2 when the check could not be carried out as asked.
"""

from __future__ import annotations

import argparse
import difflib
import io
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from ._version import __version__
from .baseline import BaselineError, load_baseline, write_baseline
from .confidence import DEFAULT_MIN_SURPLUS
from .config import Config, ConfigError, load_config
from .discover import is_test_file, iter_python_files
from .fix import FixResult, fix_source
from .gitutil import GitError, changed_lines, line_is_changed
from .recognize import recognize
from .report import (
    Finding,
    SequenceFinding,
    describe_confidence,
    describe_precision,
    render_github,
    render_json,
    render_text,
)
from .sarif import render_sarif
from .scan import CODES, FileScan, ScanOptions, resolve_allowed_codes, scan_file
from .source import SourceError, SourceFile, read_source

__all__ = ["CODES", "is_test_file", "iter_python_files", "main", "resolve_allowed_codes"]

# below this much source, starting worker processes costs more than it saves
_PARALLEL_MIN_BYTES = 2_000_000


class UsageError(Exception):
    """The command cannot be carried out as given."""


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


# --- exact identify ---------------------------------------------------------


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _run_identify(argv: Sequence[str]) -> int:
    """`exact identify <number>`: explain one value directly, no file scan.

    The one-shot "what is this number" query - the Inverse Symbolic
    Calculator, as a terminal command, for whatever value you're staring at
    right now instead of one buried in a source file.
    """
    parser = argparse.ArgumentParser(
        prog="exact identify",
        description="Identify a single float value as an exact form.",
    )
    parser.add_argument("value", help="the number to identify, e.g. 0.2068966")
    parser.add_argument(
        "--min-surplus",
        type=float,
        default=None,
        help=f"evidence surplus required to report a match (default: {DEFAULT_MIN_SURPLUS})",
    )
    parser.add_argument("--json", action="store_true", help="emit as JSON")
    # argparse takes "-1e-5" for an option; nothing that is a number is one here
    negative = [arg for arg in argv if arg.startswith("-") and _is_number(arg)]
    if len(negative) == 1 and "--" not in argv and "--min-surplus" not in argv:
        argv = [*(arg for arg in argv if arg != negative[0]), "--", negative[0]]
    args = parser.parse_args(argv)

    if not _is_number(args.value):
        raise UsageError(f"{args.value!r} is not a number")
    if not math.isfinite(float(args.value)):
        raise UsageError(f"{args.value!r} is not a finite number")

    config = load_config(Path.cwd())
    if args.min_surplus is not None:
        config = replace(config, min_surplus=args.min_surplus)
    options = config.scan_options()
    match = recognize(args.value.strip(), options.min_surplus, options.extra_entries)

    if args.json:
        print(json.dumps({**asdict(match), "code": match.code} if match else None, indent=2))
        return 0 if match else 1
    if match is None:
        print(f"{args.value}: no confident match")
        return 1
    if match.near_miss:
        print(f"{args.value} ~ {match.form} - LIKELY TYPO")
        if match.slip:
            print(f"  problem: {match.slip}")
    else:
        print(f"{args.value} = {match.form}{' - truncated' if match.truncated else ''}")
    print(f"  suggestion: {match.suggestion}")
    if match.note:
        print(f"  note: {match.note}")
    if match.truncated:
        print(f"  precision: {describe_precision(match)}")
    print(f"  confidence: {describe_confidence(match)}")
    return 0


# --- exact <paths> ----------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="exact",
        description=(
            "Find magic float constants (pi/180, 1/ln 2, 2/3, ...) in Python code"
            " and suggest exact, readable replacements."
            "\n\nTip: `exact identify <number>` explains a single value directly,"
            " without scanning any files."
        ),
        epilog="exit codes: 0 no findings, 1 findings, 2 the check could not be carried out",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"exact {__version__}")
    parser.add_argument(
        "paths",
        nargs="*",
        default=["."],
        help="files or directories to scan (default: the current directory)",
    )

    output = parser.add_argument_group("output")
    output.add_argument(
        "--format",
        choices=["text", "json", "github", "sarif"],
        default="text",
        help=(
            "output format: text, json, github (workflow-command annotations),"
            " or sarif (GitHub code scanning)"
        ),
    )
    output.add_argument("--json", action="store_true", help="shortcut for --format json")
    output.add_argument(
        "-v", "--verbose", action="store_true", help="show counts of skipped literals"
    )
    output.add_argument(
        "--exit-zero", action="store_true", help="exit 0 even when findings are reported"
    )

    choice = parser.add_argument_group("what to report")
    choice.add_argument(
        "--min-surplus",
        type=float,
        default=None,
        help=f"evidence surplus required to report a match (default: {DEFAULT_MIN_SURPLUS})",
    )
    choice.add_argument(
        "--truncation-only",
        action="store_true",
        help="report only truncated constants (magic numbers that also lose precision)",
    )
    choice.add_argument(
        "--near-miss-only",
        action="store_true",
        help="report only near-misses (literals that look like a typo'd known constant)",
    )
    choice.add_argument(
        "--select",
        default=None,
        help=(
            "report only these finding codes, comma-separated"
            f" (choices: {', '.join(CODES)}). Takes precedence over"
            " --truncation-only/--near-miss-only if both are given"
        ),
    )
    choice.add_argument(
        "--ignore",
        default=None,
        help="never report these finding codes, comma-separated (same choices as --select)",
    )
    choice.add_argument(
        "--no-sequences",
        action="store_true",
        help=(
            "skip whole-sequence recognition (e.g. Runge-Kutta weight vectors)."
            " Sequence findings are informational: they never affect the exit code"
        ),
    )
    choice.add_argument(
        "--exclude-tests",
        action="store_true",
        help="skip test files (test_*.py, *_test.py, or anything under a test/tests directory)",
    )
    choice.add_argument(
        "--changed-only",
        action="store_true",
        help=(
            "only report findings on lines changed since --since (default: HEAD,"
            " i.e. uncommitted changes); requires a git repository"
        ),
    )
    choice.add_argument(
        "--since",
        default=None,
        metavar="REF",
        help="with --changed-only, everything since the branch point with this git ref",
    )
    choice.add_argument(
        "--baseline",
        type=Path,
        default=None,
        metavar="FILE",
        help="path to a baseline file; only findings not already in it are reported",
    )
    choice.add_argument(
        "--update-baseline",
        action="store_true",
        help="write current findings to --baseline instead of reporting them",
    )

    fixing = parser.add_argument_group("fixing")
    fixing.add_argument(
        "--fix",
        action="store_true",
        help="rewrite literals whose exact form is bit-identical (safe, no value change)",
    )
    fixing.add_argument(
        "--fix-truncated",
        action="store_true",
        help="also rewrite truncated table constants (CHANGES values to the exact form)",
    )
    fixing.add_argument(
        "--diff",
        action="store_true",
        help="print what --fix (or --fix-truncated) would change as a diff; write nothing",
    )

    parser.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=0,
        metavar="N",
        help="scan files in N parallel processes (default: 0, as many as is worthwhile)",
    )
    return parser


def _code_list(raw: str | None) -> tuple[str, ...]:
    return tuple(code.strip() for code in (raw or "").split(",") if code.strip())


def _effective_config(args: argparse.Namespace) -> Config:
    """[tool.exact] with whatever the command line says taking precedence."""
    config = load_config(Path(args.paths[0]))
    if args.min_surplus is not None:
        config = replace(config, min_surplus=args.min_surplus)
    if args.select or args.truncation_only or args.near_miss_only:
        config = replace(
            config,
            select=_code_list(args.select),
            truncation_only=args.truncation_only,
            near_miss_only=args.near_miss_only,
        )
    if args.ignore:
        config = replace(config, ignore=_code_list(args.ignore))
    if args.exclude_tests:
        config = replace(config, exclude_tests=True)
    return config


def _directories(paths: Sequence[str]) -> list[Path]:
    """The distinct directories to ask git about."""
    found = [Path(raw) if Path(raw).is_dir() else Path(raw).parent for raw in paths]
    return list(dict.fromkeys(found))


def _changed_lines(args: argparse.Namespace) -> dict[Path, frozenset[int]]:
    changed: dict[Path, frozenset[int]] = {}
    for directory in _directories(args.paths):
        if directory.resolve() in changed:
            continue
        lines = changed_lines(args.since, directory)
        if lines is None:
            raise UsageError(
                "--changed-only requires a git repository (git not found,"
                f" or {str(directory)!r} is not inside one)"
            )
        changed.update(lines)
    return changed


def _worker_count(requested: int, files: Sequence[Path]) -> int:
    if requested > 0:
        return min(requested, len(files))
    processors = os.cpu_count() or 1
    if processors == 1 or len(files) < 2:
        return 1
    size = 0
    for file in files:
        try:
            size += file.stat().st_size
        except OSError:
            continue  # reported when the scan gets to it
        if size >= _PARALLEL_MIN_BYTES:
            return min(processors, len(files))
    return 1


def _scan(files: Sequence[Path], options: ScanOptions, jobs: int) -> Iterator[FileScan]:
    worker = partial(scan_file, options=options)
    if jobs <= 1:
        yield from map(worker, files)
        return
    # largest first and one at a time: a few large files dominate the cost, and
    # one picked up last would keep everyone waiting
    order = sorted(files, key=lambda file: -file.stat().st_size if file.exists() else 0)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        yield from pool.map(worker, order, chunksize=1)


def _diff_lines(data: bytes) -> list[bytes]:
    return re.findall(rb"[^\n]*\n|[^\n]+", data)


def _print_diff(file: Path, source: SourceFile, new_text: str) -> None:
    """Print a patch made of the file's own bytes. Text would be re-encoded on
    its way out, and on Windows get other line endings; it would not apply."""
    old, new = _diff_lines(source.encode(source.text)), _diff_lines(source.encode(new_text))
    name = os.fsencode(file.as_posix())
    patch = b"".join(
        line if line.endswith(b"\n") else line + b"\n\\ No newline at end of file\n"
        for line in difflib.diff_bytes(difflib.unified_diff, old, new, name, name)
    )
    sys.stdout.flush()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.buffer.write(patch)
    else:  # something that only takes text has been put in its place
        sys.stdout.write(patch.decode("utf-8", errors="replace"))


def _run_fixes(findings: Sequence[Finding], fix_truncated: bool, diff: bool) -> int:
    by_file: dict[Path, list[Finding]] = defaultdict(list)
    for finding in findings:
        by_file[finding.literal.file].append(finding)

    results: dict[Path, FixResult] = {}
    for file, file_findings in sorted(by_file.items()):
        try:
            source = read_source(file)
            result = fix_source(source.text, file_findings, fix_truncated=fix_truncated)
            if result.applied and diff:
                _print_diff(file, source, result.new_source)
            elif result.applied:
                file.write_bytes(source.encode(result.new_source))
        except (SourceError, OSError) as error:
            raise UsageError(f"{file}: cannot fix file: {error}") from error
        results[file] = result

    # with --diff, stdout is the patch and nothing but the patch
    report = sys.stderr if diff else sys.stdout
    applied = sum(result.applied for result in results.values())
    skipped = sum(result.skipped for result in results.values())
    print(
        f"\n{applied} literal(s) {'would be fixed' if diff else 'fixed'},"
        f" {skipped} left unchanged.",
        file=report,
    )
    value_changes = [
        f"  {file}:{change.line}  {change.old} -> {change.new}"
        for file, result in results.items()
        for change in result.changes
        if change.changes_value
    ]
    if value_changes:
        verb = "would change" if diff else "changed"
        print(f"WARNING: --fix-truncated {verb} these values to their exact form:", file=report)
        print("\n".join(value_changes), file=report)
    return 0


def _run_check(argv: Sequence[str]) -> int:
    args = _build_parser().parse_args(argv)
    if args.update_baseline and args.baseline is None:
        raise UsageError("--update-baseline requires --baseline PATH")
    if args.update_baseline and args.changed_only:
        raise UsageError("--update-baseline needs every finding; drop --changed-only")
    if args.since and not args.changed_only:
        raise UsageError("--since only applies with --changed-only")
    if args.jobs < 0:
        raise UsageError("--jobs must not be negative")
    for raw in args.paths:
        if not Path(raw).exists():
            raise UsageError(f"no such file or directory: {raw}")

    config = _effective_config(args)
    options = config.scan_options(find_sequences=not args.no_sequences)
    changed = _changed_lines(args) if args.changed_only else None

    files: list[Path] = []
    notes: Counter[str] = Counter()
    found_any = False
    for file in iter_python_files(args.paths):
        found_any = True
        if config.exclude_tests and is_test_file(file):
            notes["test file(s) excluded (--exclude-tests)"] += 1
        elif config.excludes(file):
            notes["file(s) excluded by [tool.exact] exclude patterns"] += 1
        elif changed is not None and file.resolve() not in changed:
            notes["file(s) without changes (--changed-only)"] += 1
        else:
            files.append(file)
    if not found_any:
        _warn(f"no Python files found in {', '.join(args.paths)}")

    findings: list[Finding] = []
    sequences: list[SequenceFinding] = []
    skipped: Counter[str] = Counter()
    for scan in sorted(
        _scan(files, options, _worker_count(args.jobs, files)), key=lambda scan: str(scan.file)
    ):
        if scan.error is not None:
            line = f":{scan.error_line}" if scan.error_line else ""
            _warn(f"{scan.file}{line}: not checked: {scan.error}")
        findings.extend(scan.findings)
        sequences.extend(scan.sequences)
        skipped.update(scan.skipped)

    if changed is not None:
        before = len(findings)
        findings = [f for f in findings if line_is_changed(changed, f.literal.file, f.literal.line)]
        sequences = [
            s for s in sequences if line_is_changed(changed, s.sequence.file, s.sequence.line)
        ]
        notes["finding(s) outside changed lines (--changed-only)"] = before - len(findings)

    if args.update_baseline:
        written = write_baseline(args.baseline, findings)
        print(f"baseline written to {args.baseline}: {written} entries.")
        return 0
    if args.baseline is not None:
        baseline = load_baseline(args.baseline, _directories(args.paths)[0])
        before = len(findings)
        findings = [finding for finding in findings if finding not in baseline]
        notes["finding(s) already in the baseline"] = before - len(findings)

    if args.fix or args.fix_truncated or args.diff:
        return _run_fixes(findings, fix_truncated=args.fix_truncated, diff=args.diff)

    output_format = "json" if args.json else args.format
    if output_format == "json":
        print(render_json(findings, sequences))
    elif output_format == "sarif":
        print(render_sarif(findings, sequences))
    elif output_format == "github":
        output = render_github(findings, sequences)
        if output:
            print(output)
    else:
        print(render_text(findings, skipped, args.verbose, sequences))
        if args.verbose and any(notes.values()):
            print()
            for note, count in notes.items():
                if count:
                    print(f"{count} {note}.")
    return 1 if findings and not args.exit_zero else 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        # On Windows, a pipe takes a legacy code page unless told otherwise. A
        # name it has no characters for is no reason to stop with a traceback.
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        if arguments[:1] == ["identify"]:
            code = _run_identify(arguments[1:])
        else:
            code = _run_check(arguments)
        sys.stdout.flush()
        return code
    except (UsageError, ConfigError, BaselineError, GitError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        # `exact . | head`: the reader has seen enough. Point stdout elsewhere,
        # or the interpreter would fail to flush it once more on its way out.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
