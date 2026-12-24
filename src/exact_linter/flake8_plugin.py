"""flake8 plugin entry point: run exact's recognition engine as a flake8 check.

flake8 already handles file discovery, so this plugin's job is narrow: given one file (its AST and/or source lines, however flake8 hands
them over), turn its literals into flake8-style (line, col, message, type)
diagnostics. It runs the same scan with the same [tool.exact] config as the
standalone `exact` CLI - a literal suppressed or filtered one way is
suppressed or filtered the other way too.

Sequence findings (whole-array recognition) are informational-only in the
CLI and can span many elements across several lines - that doesn't fit
flake8's single-location diagnostic model, so they're intentionally out of
scope here. Use the standalone `exact` CLI for those.
"""

from __future__ import annotations

import ast
from collections.abc import Generator
from pathlib import Path

from ._version import __version__
from .config import Config, ConfigError, load_config
from .discover import is_test_file
from .report import Finding, describe_typo
from .scan import scan_source
from .source import SourceError, read_source

_FLAKE8_CODE = {"recognized": "EXA001", "truncated": "EXA002", "near-miss": "EXA003"}
_CONFIG_CODE = "EXA900"

Diagnostic = tuple[int, int, str, type]


def _message(finding: Finding) -> str:
    literal, match = finding.literal, finding.match
    prefix = f"{_FLAKE8_CODE[match.code]} {literal.text}"
    if match.near_miss:
        return f"{prefix} looks like a {describe_typo(match)}; did you mean {finding.constant}?"
    if match.truncated:
        kept = (
            "rounded to 32 bits"
            if match.single
            else f"accurate to only {match.matched_digits} digits"
        )
        return (
            f"{prefix} is {match.form}, {kept}"
            f" (~{match.precision_lost} lost); suggest {finding.constant}"
        )
    return f"{prefix} is {match.form}; suggest {finding.constant}"


class ExactChecker:
    """Registered under the `flake8.extension` entry point as `EXA`."""

    name = "exact"
    version = __version__

    def __init__(
        self, tree: ast.AST | None, filename: str = "", lines: list[str] | None = None
    ) -> None:
        # `tree` isn't used - the scan parses the source itself, to be sure the
        # two agree. Declared anyway because flake8 only passes constructor
        # arguments whose names it recognizes, and `tree` is how it signals
        # "this is an AST-based check" versus a physical/logical-line one.
        self._filename = filename
        self._lines = lines

    def _source(self) -> str | None:
        if self._lines:
            return "".join(self._lines)
        if self._filename and self._filename not in ("stdin", "-"):
            try:
                return read_source(Path(self._filename)).text
            except SourceError:
                return None
        return None

    def _config(self, path: Path) -> Config:
        return load_config(path if path.parent.exists() else Path.cwd())

    def run(self) -> Generator[Diagnostic, None, None]:
        source = self._source()
        if source is None:
            return
        path = Path(self._filename) if self._filename else Path("stdin.py")
        try:
            config = self._config(path)
        except ConfigError as error:
            yield 1, 0, f"{_CONFIG_CODE} {error}", type(self)
            return
        if config.excludes(path) or (config.exclude_tests and is_test_file(path)):
            return
        try:
            scan = scan_source(source, path, config.scan_options(find_sequences=False))
        except SourceError:
            return  # flake8 reports syntax errors itself
        for finding in scan.findings:
            yield finding.literal.line, finding.literal.col, _message(finding), type(self)
