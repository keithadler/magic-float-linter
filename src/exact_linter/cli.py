"""Command line interface: exact <paths>."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from fnmatch import fnmatch
from functools import partial
from pathlib import Path

from .baseline import BaselineError, load_baseline, write_baseline
from .confidence import DEFAULT_MIN_SURPLUS
from .config import load_config
from .discover import is_test_file, iter_python_files
from .expr import evaluate
from .gitutil import GitError, changed_lines, line_is_changed
from .recognize import recognize
from .report import (
    Finding,
    SequenceFinding,
    render_github,
    render_json,
    render_text,
)
from .scan import CODES, FileScan, ScanOptions, resolve_allowed_codes, scan_file
from .triage import MIN_DIGITS

__all__ = ["CODES", "is_test_file", "iter_python_files", "main", "resolve_allowed_codes"]


def _run_fixes(findings: list[Finding], fix_truncated: bool, diff: bool) -> int:
    import difflib
    from collections import defaultdict as _dd

    from .fix import fix_source

    by_file: dict[Path, list[Finding]] = _dd(list)
    for finding in findings:
        by_file[finding.literal.file].append(finding)

    total_applied = total_skipped = 0
    value_changes: list[tuple[Path, int, str, str]] = []
    for file, file_findings in sorted(by_file.items(), key=lambda kv: str(kv[0])):
        try:
            # bytes, not read_text: preserve CRLF exactly (no newline translation)
            source = file.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        result = fix_source(source, file_findings, fix_truncated=fix_truncated)
        total_applied += result.applied
        total_skipped += result.skipped
        if result.applied == 0:
            continue
        if fix_truncated:
            for line, old, new in result.changes:
                if float(old) != evaluate(new):
                    value_changes.append((file, line, old, new))
        if diff:
            sys.stdout.writelines(
                difflib.unified_diff(
                    source.splitlines(keepends=True),
                    result.new_source.splitlines(keepends=True),
                    fromfile=str(file),
                    tofile=str(file),
                )
            )
        else:
            file.write_bytes(result.new_source.encode("utf-8"))

    verb = "would fix" if diff else "fixed"
    print(f"\n{total_applied} literal(s) {verb}, {total_skipped} left unchanged.")
    if value_changes and not diff:
        print("WARNING: --fix-truncated changed these values to their exact form:")
        for file, line, old, new in value_changes:
            print(f"  {file}:{line}  {old} -> {new}")
    return 0


def _parse_code_list(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(c.strip() for c in raw.split(",") if c.strip())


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
    args = parser.parse_args(argv)

    try:
        float(args.value)
    except ValueError:
        print(f"error: {args.value!r} is not a number", file=sys.stderr)
        return 2

    min_surplus = args.min_surplus if args.min_surplus is not None else DEFAULT_MIN_SURPLUS
    match = recognize(args.value, min_surplus=min_surplus)

    if args.json:
        print(json.dumps(asdict(match) if match else None, indent=2))
        return 0 if match else 1

    if match is None:
        print(f"{args.value}: no confident match")
        return 1

    tag = " - LIKELY TYPO" if match.near_miss else (" - truncated" if match.truncated else "")
    print(f"{args.value} = {match.form}{tag}")
    print(f"  suggestion: {match.suggestion}")
    if match.note:
        print(f"  note: {match.note}")
    if match.truncated:
        print(
            f"  precision: accurate to only {match.matched_digits} digits;"
            f" the exact form recovers ~{match.precision_lost} lost digits"
        )
    print(f"  confidence: matches all {match.matched_digits} given digits, surplus {match.surplus:.1f}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    if raw_argv[:1] == ["identify"]:
        return _run_identify(raw_argv[1:])

    parser = argparse.ArgumentParser(
        prog="exact",
        description=(
            "Find magic float constants (pi/180, 1/ln 2, 2/3, ...) in Python code"
            " and suggest exact, readable replacements."
            "\n\nTip: `exact identify <number>` explains a single value directly,"
            " without scanning any files."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("paths", nargs="*", default=["."], help="files or directories to scan")
    parser.add_argument(
        "--format",
        choices=["text", "json", "github", "sarif"],
        default="text",
        help=(
            "output format: text, json, github (workflow-command annotations),"
            " or sarif (GitHub code scanning)"
        ),
    )
    parser.add_argument("--json", action="store_true", help="shortcut for --format json")
    parser.add_argument(
        "--min-surplus",
        type=float,
        default=None,
        help=f"evidence surplus required to report a match (default: {DEFAULT_MIN_SURPLUS})",
    )
    parser.add_argument(
        "--truncation-only",
        action="store_true",
        help="report only truncated constants (magic numbers that also lose precision)",
    )
    parser.add_argument(
        "--near-miss-only",
        action="store_true",
        help="report only near-misses (literals that look like a typo'd known constant)",
    )
    parser.add_argument(
        "--select",
        default=None,
        help=(
            "report only these finding codes, comma-separated"
            f" (choices: {', '.join(CODES)}). Takes precedence over"
            " --truncation-only/--near-miss-only if both are given"
        ),
    )
    parser.add_argument(
        "--ignore",
        default=None,
        help="never report these finding codes, comma-separated (same choices as --select)",
    )
    parser.add_argument(
        "--exclude-tests",
        action="store_true",
        help="skip test files (test_*.py, *_test.py, or anything under a test/tests directory)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="rewrite literals whose exact form is bit-identical (safe, no value change)",
    )
    parser.add_argument(
        "--fix-truncated",
        action="store_true",
        help="also rewrite truncated table constants (CHANGES values to the exact form)",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="with --fix/--fix-truncated, print a unified diff instead of writing files",
    )
    parser.add_argument(
        "--changed-only",
        action="store_true",
        help=(
            "only report findings on lines changed since --since (default: HEAD,"
            " i.e. uncommitted changes); requires a git repository"
        ),
    )
    parser.add_argument(
        "--since",
        default=None,
        help="git ref to diff against for --changed-only (default: HEAD)",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="path to a baseline file; only findings not already in it are reported",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="write current findings to --baseline instead of reporting them",
    )
    parser.add_argument(
        "--no-sequences",
        action="store_true",
        help=(
            "skip whole-sequence recognition (e.g. Runge-Kutta weight vectors)."
            " Sequence findings are informational: they never affect the exit code"
        ),
    )
    parser.add_argument(
        "--exit-zero", action="store_true", help="exit 0 even when findings are reported"
    )
    parser.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=1,
        help="scan files in N parallel processes (default: 1)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="show counts of skipped literals"
    )
    args = parser.parse_args(argv)
    if args.update_baseline and args.baseline is None:
        print("error: --update-baseline requires --baseline PATH", file=sys.stderr)
        return 2
    if args.since and not args.changed_only:
        print("error: --since only applies with --changed-only", file=sys.stderr)
        return 2

    # CLI flags override [tool.exact] in pyproject.toml; config overrides defaults
    config = load_config(Path(args.paths[0]))
    min_surplus = (
        args.min_surplus
        if args.min_surplus is not None
        else (config.min_surplus if config.min_surplus is not None else DEFAULT_MIN_SURPLUS)
    )
    min_digits = config.min_digits if config.min_digits is not None else MIN_DIGITS
    truncation_only = args.truncation_only or config.truncation_only
    near_miss_only = args.near_miss_only or config.near_miss_only
    select = _parse_code_list(args.select) or config.select
    ignore = _parse_code_list(args.ignore) or config.ignore
    allowed_codes, code_error = resolve_allowed_codes(
        select, ignore, truncation_only, near_miss_only
    )
    if code_error:
        print(f"error: {code_error}", file=sys.stderr)
        return 2
    exclude_tests = args.exclude_tests or config.exclude_tests

    files: list[Path] = []
    excluded_test_files = 0
    excluded_by_pattern = 0
    for file in iter_python_files(args.paths):
        if exclude_tests and is_test_file(file):
            excluded_test_files += 1
        elif any(
            fnmatch(file.as_posix(), pat) or fnmatch(file.as_posix(), f"*/{pat}")
            for pat in config.exclude
        ):
            excluded_by_pattern += 1
        else:
            files.append(file)

    options = ScanOptions(
        min_surplus=min_surplus,
        min_digits=min_digits,
        allowed_codes=allowed_codes,
        extra_entries=config.constants,
        find_sequences=not args.no_sequences,
    )
    worker = partial(scan_file, options=options)
    scans: list[FileScan]
    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            # chunksize=1: scan cost is dominated by a few large files, so
            # batching files into chunks starves workers at the tail
            scans = list(pool.map(worker, files, chunksize=1))
    else:
        scans = [worker(file) for file in files]
    findings: list[Finding] = []
    sequence_findings: list[SequenceFinding] = []
    skipped: Counter[str] = Counter()
    for scan in scans:
        if scan.error is not None:
            print(f"warning: {scan.file}: not checked: {scan.error}", file=sys.stderr)
        findings.extend(scan.findings)
        sequence_findings.extend(scan.sequences)
        skipped.update(scan.skipped)

    findings.sort(key=lambda f: (str(f.literal.file), f.literal.line, f.literal.col))
    sequence_findings.sort(key=lambda f: (str(f.sequence.file), f.sequence.line, f.sequence.col))

    # the directory --changed-only and --baseline resolve paths relative to:
    # the scanned path, not the process's cwd, which differ whenever exact is
    # invoked with an explicit path (or, in tests, when the test process's cwd
    # is this repo but the scan target is an unrelated tmp_path)
    scan_root = Path(args.paths[0])
    scan_root = scan_root if scan_root.is_dir() else scan_root.parent

    excluded_unchanged = 0
    if args.changed_only:
        try:
            changed = changed_lines(args.since, scan_root)
        except GitError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        if changed is None:
            print(
                "error: --changed-only requires a git repository (git not found,"
                " or not run inside one)",
                file=sys.stderr,
            )
            return 2
        kept = []
        for finding in findings:
            if line_is_changed(changed, finding.literal.file, finding.literal.line):
                kept.append(finding)
            else:
                excluded_unchanged += 1
        findings = kept
        sequence_findings = [
            sf
            for sf in sequence_findings
            if line_is_changed(changed, sf.sequence.file, sf.sequence.line)
        ]

    excluded_baselined = 0
    if args.update_baseline:
        try:
            written = write_baseline(args.baseline, findings)
        except BaselineError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        print(f"baseline written to {args.baseline}: {written} entries.")
        return 0
    if args.baseline is not None:
        try:
            known = load_baseline(args.baseline, scan_root)
        except BaselineError as error:
            print(f"error: {error}", file=sys.stderr)
            return 2
        kept = []
        for finding in findings:
            if finding in known:
                excluded_baselined += 1
            else:
                kept.append(finding)
        findings = kept

    if args.fix or args.fix_truncated:
        return _run_fixes(findings, fix_truncated=args.fix_truncated, diff=args.diff)

    output_format = "json" if args.json else args.format
    if output_format == "json":
        print(render_json(findings, sequence_findings))
    elif output_format == "sarif":
        from .sarif import render_sarif

        print(render_sarif(findings, sequence_findings))
    elif output_format == "github":
        output = render_github(findings, sequence_findings)
        if output:
            print(output)
    else:
        print(
            render_text(
                findings, dict(skipped), verbose=args.verbose, sequence_findings=sequence_findings
            )
        )
        if args.verbose and excluded_test_files:
            print(f"\n{excluded_test_files} test file(s) excluded (--exclude-tests).")
        if args.verbose and excluded_by_pattern:
            print(f"{excluded_by_pattern} file(s) excluded by [tool.exact] exclude patterns.")
        if args.verbose and excluded_unchanged:
            print(f"{excluded_unchanged} finding(s) outside changed lines (--changed-only).")
        if args.verbose and excluded_baselined:
            print(f"{excluded_baselined} finding(s) already in the baseline.")
    return 1 if findings and not args.exit_zero else 0


if __name__ == "__main__":
    sys.exit(main())
