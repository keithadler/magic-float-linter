"""Scan a module and report what was recognized in it.

The one place that decides what counts as a finding, so that the command line
and the flake8 plugin cannot disagree.
"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .confidence import DEFAULT_MIN_SURPLUS
from .constants import ConstantEntry
from .extract import FloatLiteral, extract_source_info, parent_map
from .idioms import idiom_template
from .imports import ImportMap, Rendered
from .recognize import Match, recognize
from .report import Finding, SequenceFinding
from .sequences import CODE as SEQUENCE_CODE
from .sequences import MIN_SEQUENCE_LENGTH, identify_sequence
from .source import SourceError, read_source
from .triage import MIN_DIGITS, skip_reason

# stable finding categories for --select/--ignore and per-line
# "# exact: ignore[code]" suppression (see recognize.Match.code / sequences.CODE)
CODES = ("recognized", "truncated", "near-miss", SEQUENCE_CODE)


@dataclass(frozen=True)
class ScanOptions:
    min_surplus: float = DEFAULT_MIN_SURPLUS
    min_digits: int = MIN_DIGITS
    allowed_codes: frozenset[str] | None = None  # None means every code
    extra_entries: tuple[ConstantEntry, ...] = ()
    find_sequences: bool = True


@dataclass
class FileScan:
    """The outcome of scanning one file."""

    file: Path
    findings: list[Finding] = field(default_factory=list)
    sequences: list[SequenceFinding] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)
    error: str | None = None  # why the file could not be scanned
    error_line: int | None = None


def resolve_allowed_codes(
    select: Iterable[str],
    ignore: Iterable[str],
    truncation_only: bool = False,
    near_miss_only: bool = False,
) -> tuple[frozenset[str] | None, str | None]:
    """Resolve --select/--ignore - plus --truncation-only/--near-miss-only,
    which are sugar for --select - into the codes a scan should report.

    Returns (allowed_codes, error_message); allowed_codes is None when every
    code is allowed. error_message is set only when an unknown code was
    given, in which case allowed_codes is meaningless and the caller should
    print the error and exit.
    """
    select, ignore = tuple(select), tuple(ignore)
    for code in (*select, *ignore):
        if code not in CODES:
            return None, f"unknown finding code {code!r} (choices: {', '.join(CODES)})"

    allowed: frozenset[str] | None = None
    if select:
        allowed = frozenset(select)
    elif truncation_only or near_miss_only:
        shortcuts = {"truncated": truncation_only, "near-miss": near_miss_only}
        allowed = frozenset(code for code, wanted in shortcuts.items() if wanted)
    if ignore:
        allowed = frozenset(CODES if allowed is None else allowed) - frozenset(ignore)
    return allowed, None


def _suppresses(suppressed: bool, codes: frozenset[str] | None, code: str) -> bool:
    return suppressed and (codes is None or code in codes)


def scan_source(source: str, file: Path, options: ScanOptions = ScanOptions()) -> FileScan:
    """Scan a module's source. Raises SourceError if it cannot be parsed."""
    info = extract_source_info(source, file)
    result = FileScan(file)
    imports: ImportMap | None = None

    def import_map() -> ImportMap:
        nonlocal imports
        if imports is None:
            assert info.tree is not None
            imports = ImportMap(info.tree, parent_map(info.tree))
        return imports

    for literal, node in zip(info.literals, info.literal_nodes):
        # a bare "ignore" comment is checked before the search, which is not
        # free; one that names codes has to wait until there is a match
        if literal.suppressed and literal.suppressed_codes is None:
            result.skipped["suppressed by comment"] += 1
            continue
        reason = skip_reason(literal, min_digits=options.min_digits)
        if reason is not None:
            result.skipped[reason] += 1
            continue
        match = recognize(literal.text, options.min_surplus, options.extra_entries)
        if match is None:
            result.skipped["no confident match"] += 1
        elif _suppresses(literal.suppressed, literal.suppressed_codes, match.code):
            result.skipped["suppressed by comment"] += 1
        elif options.allowed_codes is not None and match.code not in options.allowed_codes:
            result.skipped[f"excluded by --select/--ignore ({match.code})"] += 1
        else:
            constant = import_map().render(match.suggestion, node)
            idiom = _render_idiom(match, literal, import_map(), node)
            result.findings.append(
                Finding(
                    literal,
                    match,
                    idiomatic=idiom.text if idiom else None,
                    display_suggestion=constant.text,
                    import_note=(idiom or constant).note,
                )
            )

    if options.find_sequences and (
        options.allowed_codes is None or SEQUENCE_CODE in options.allowed_codes
    ):
        for sequence, node in zip(info.sequences, info.sequence_nodes):
            if len(sequence.elements) < MIN_SEQUENCE_LENGTH:
                continue
            if _suppresses(sequence.suppressed, sequence.suppressed_codes, SEQUENCE_CODE):
                continue
            named = identify_sequence(sequence, options.min_surplus, options.extra_entries)
            if named is not None:
                rendered = import_map().render(named.suggestion, node)
                result.sequences.append(
                    SequenceFinding(sequence, named, rendered.text, rendered.note)
                )

    result.findings.sort(key=lambda f: (f.literal.line, f.literal.col))
    result.sequences.sort(key=lambda f: (f.sequence.line, f.sequence.col))
    return result


def _render_idiom(
    match: Match, literal: FloatLiteral, imports: ImportMap, node: ast.AST
) -> Rendered | None:
    template = idiom_template(match, literal)
    if template is None:
        return None
    # the operand is the user's own code: only the template needs rendering
    rendered = imports.render(template.format(other="__other__"), node)
    text = rendered.text.replace("__other__", literal.other_operand)
    return Rendered(text, rendered.missing)


def scan_file(file: Path, options: ScanOptions = ScanOptions()) -> FileScan:
    """Scan one file. A file that cannot be scanned is reported as such in the
    result, never silently passed. Top-level so worker processes can run it."""
    try:
        return scan_source(read_source(file).text, file, options)
    except SourceError as error:
        return FileScan(file, error=str(error), error_line=error.line)
