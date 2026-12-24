"""Render findings for humans and machines."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .extract import FloatLiteral, NumericSequence
from .recognize import Match
from .sequences import SequenceMatch
from .triage import FLOAT_DIGITS


@dataclass
class SequenceFinding:
    sequence: NumericSequence
    match: SequenceMatch
    # match.suggestion rewritten for the file's imports ("" = use as-is)
    display_suggestion: str = ""
    import_note: str = ""

    @property
    def suggestion(self) -> str:
        return self.display_suggestion or self.match.suggestion


@dataclass
class Finding:
    literal: FloatLiteral
    match: Match
    # idiomatic rewrite of the literal's whole enclosing expression
    # (e.g. "math.radians(deg)"), when a context rule applies
    idiomatic: str | None = None
    # match.suggestion rewritten for the file's imports ("" = use as-is)
    display_suggestion: str = ""
    # e.g. "add: import math" when the suggestion needs an absent import
    import_note: str = ""

    @property
    def constant(self) -> str:
        """What to write in place of the literal itself."""
        return self.display_suggestion or self.match.suggestion

    @property
    def suggestion(self) -> str:
        return self.idiomatic or self.constant


def describe_typo(match: Match) -> str:
    return f"typo for {match.form}{f' ({match.slip})' if match.slip else ''}"


def describe_precision(match: Match) -> str:
    if match.single:
        return (
            "rounded to a 32-bit float;"
            f" the exact form recovers ~{match.precision_lost} lost digits"
        )
    return (
        f"accurate to only {match.matched_digits} digits;"
        f" the exact form recovers ~{match.precision_lost} lost digits"
    )


def describe_confidence(match: Match) -> str:
    if match.slip:
        return f"all other digits are those of {match.form}, surplus {match.surplus:.1f}"
    if match.near_miss:
        return (
            f"agrees with {match.form} to ~{match.matched_digits - 1} of"
            f" {match.matched_digits} digits, then diverges"
        )
    if match.single:
        return f"matches as closely as a 32-bit float can, surplus {match.surplus:.1f}"
    # past that, the literal may have more digits than carry information
    extent = "to" if match.matched_digits >= FLOAT_DIGITS else "all"
    noun = "digits" if extent == "to" else "given digits"
    return f"matches {extent} {match.matched_digits} {noun}, surplus {match.surplus:.1f}"


def _text_finding(finding: Finding) -> list[str]:
    literal, match = finding.literal, finding.match
    marker = "  LIKELY TYPO" if match.near_miss else "  TRUNCATED" if match.truncated else ""
    context = f"  ({literal.context})" if literal.context else ""
    note = f"  [{match.note}]" if match.note else ""
    hint = f"  ({finding.import_note})" if finding.import_note else ""
    lines = [f"{literal.file}:{literal.line}:{literal.col + 1}  {literal.text}{context}{marker}"]
    if match.near_miss:
        problem = match.slip or "a written digit is wrong (not just short)"
        lines.append(f"    ~ {match.form}: close to it, but {problem}")
        lines.append(f"    suggestion: {finding.suggestion}{hint}  (did you mean this?)")
    else:
        lines.append(f"    = {match.form}{note}")
        if finding.idiomatic:
            hint += f"  (replaces the whole expression; the constant alone is {finding.constant})"
        lines.append(f"    suggestion: {finding.suggestion}{hint}")
    if match.truncated:
        lines.append(f"    precision: {describe_precision(match)}")
    lines.append(f"    confidence: {describe_confidence(match)}")
    return lines


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def render_text(
    findings: Sequence[Finding],
    skipped: Mapping[str, int] | None = None,
    verbose: bool = False,
    sequence_findings: Sequence[SequenceFinding] = (),
) -> str:
    lines: list[str] = []
    for finding in findings:
        lines += [*_text_finding(finding), ""]
    truncated = sum(finding.match.truncated for finding in findings)
    near_misses = sum(finding.match.near_miss for finding in findings)
    qualifiers = []
    if truncated:
        qualifiers.append(f"{truncated} truncated, losing precision")
    if near_misses:
        qualifiers.append(_count(near_misses, "likely typo"))
    summary = f"{_count(len(findings), 'recognized constant')} found"
    lines.append(f"{summary} ({'; '.join(qualifiers)})." if qualifiers else f"{summary}.")
    if sequence_findings:
        lines += [
            "",
            f"{_count(len(sequence_findings), 'exact sequence')} found"
            " (informational - not counted toward pass/fail):",
            "",
        ]
        for item in sequence_findings:
            sequence = item.sequence
            hint = f"  ({item.import_note})" if item.import_note else ""
            lines += [
                f"{sequence.file}:{sequence.line}:{sequence.col + 1}"
                f"  [{', '.join(sequence.elements)}]",
                f"    = {item.match.name}",
                f"    suggestion: {item.suggestion}{hint}",
                "",
            ]
    if verbose and skipped:
        lines += ["", "skipped literals:"]
        for reason, count in sorted(skipped.items(), key=lambda item: -item[1]):
            lines.append(f"  {count:6d}  {reason}")
    return "\n".join(lines)


def _escape_message(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: object) -> str:
    return _escape_message(str(value)).replace(":", "%3A").replace(",", "%2C")


def _annotation(level: str, place: FloatLiteral | NumericSequence, message: str) -> str:
    return (
        f"::{level} file={_escape_property(place.file)},line={place.line},col={place.col + 1}"
        f"::{_escape_message(message)}"
    )


def render_github(
    findings: Sequence[Finding], sequence_findings: Sequence[SequenceFinding] = ()
) -> str:
    """Render as GitHub Actions workflow commands, so findings show up as
    inline PR annotations without any code-scanning setup."""
    lines = []
    for finding in findings:
        literal, match = finding.literal, finding.match
        level = "warning" if match.near_miss or match.truncated else "notice"
        if match.near_miss:
            message = (
                f"{literal.text} is likely a {describe_typo(match)};"
                f" did you mean {finding.constant}?"
            )
        else:
            message = f"{literal.text} is {match.form}; suggest {finding.constant}"
        lines.append(_annotation(level, literal, message))
    for item in sequence_findings:
        message = f"this sequence is {item.match.name}; suggest {item.suggestion}"
        lines.append(_annotation("notice", item.sequence, message))
    return "\n".join(lines)


def render_json(
    findings: Sequence[Finding], sequence_findings: Sequence[SequenceFinding] = ()
) -> str:
    found: list[dict[str, Any]] = [
        {
            **asdict(finding.match),
            "truncated": finding.match.truncated,
            "code": finding.match.code,
            "idiomatic": finding.idiomatic,
            "display_suggestion": finding.suggestion,
            "import_note": finding.import_note,
            "file": str(finding.literal.file),
            "line": finding.literal.line,
            "col": finding.literal.col + 1,
            "literal": finding.literal.text,
            "context": finding.literal.context,
        }
        for finding in findings
    ]
    sequences: list[dict[str, Any]] = [
        {
            "file": str(item.sequence.file),
            "line": item.sequence.line,
            "col": item.sequence.col + 1,
            "elements": item.sequence.elements,
            "name": item.match.name,
            "suggestion": item.suggestion,
            "import_note": item.import_note,
            "code": item.match.code,
        }
        for item in sequence_findings
    ]
    return json.dumps({"findings": found, "sequences": sequences}, indent=2)
