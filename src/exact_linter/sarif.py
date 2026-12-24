"""SARIF 2.1.0 output for GitHub code scanning."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ._version import __version__
from .report import Finding, SequenceFinding, describe_precision, describe_typo

_HOMEPAGE = "https://github.com/keithadler/magic-float-linter"


def _rule(rule_id: str, name: str, level: str, summary: str, advice: str) -> dict[str, Any]:
    return {
        "id": rule_id,
        "name": name,
        "shortDescription": {"text": summary},
        "fullDescription": {"text": f"{summary}. {advice}"},
        "help": {"text": advice},
        "helpUri": _HOMEPAGE,
        "defaultConfiguration": {"level": level},
    }


# finding code -> rule
_RULES = {
    "recognized": _rule(
        "recognized-constant",
        "RecognizedConstant",
        "note",
        "Float literal is a known exact constant",
        "Write the exact form so that readers can see what the number is.",
    ),
    "truncated": _rule(
        "truncated-constant",
        "TruncatedConstant",
        "warning",
        "Float literal is a known constant typed with fewer digits than a float holds",
        "Write the exact form to get the lost precision back.",
    ),
    "near-miss": _rule(
        "mistyped-constant",
        "MistypedConstant",
        "warning",
        "Float literal is close to a known constant but has a wrong digit",
        "Check the digits against the constant; this looks like a typing error.",
    ),
    "sequence": _rule(
        "recognized-sequence",
        "RecognizedSequence",
        "note",
        "Every element of this sequence is an exact rational or constant",
        "Write the elements in exact form.",
    ),
}


def _uri(file: Path) -> str:
    """Relative to the working directory if possible: code scanning matches
    results to files in the repository by relative path."""
    if file.is_absolute():
        try:
            file = file.relative_to(Path.cwd())
        except ValueError:
            return file.as_uri()
    return quote(file.as_posix())


def _result(code: str, message: str, file: Path, region: dict[str, int]) -> dict[str, Any]:
    return {
        "ruleId": _RULES[code]["id"],
        "ruleIndex": list(_RULES).index(code),
        "level": _RULES[code]["defaultConfiguration"]["level"],
        "message": {"text": message},
        "locations": [
            {"physicalLocation": {"artifactLocation": {"uri": _uri(file)}, "region": region}}
        ],
    }


def render_sarif(
    findings: Sequence[Finding], sequence_findings: Sequence[SequenceFinding] = ()
) -> str:
    results = []
    for finding in findings:
        literal, match = finding.literal, finding.match
        if match.near_miss:
            message = (
                f"{literal.text} is likely a {describe_typo(match)};"
                f" did you mean {finding.constant}?"
            )
        else:
            message = f"{literal.text} is {match.form}; suggest {finding.suggestion}"
        if match.truncated:
            message += f" ({describe_precision(match)})"
        region = {
            "startLine": literal.line,
            "startColumn": literal.col + 1,
            "endColumn": literal.col + 1 + len(literal.text),
        }
        results.append(_result(match.code, message, literal.file, region))
    for item in sequence_findings:
        sequence = item.sequence
        message = f"this sequence is {item.match.name}; suggest {item.suggestion}"
        region = {"startLine": sequence.line, "startColumn": sequence.col + 1}
        results.append(_result(item.match.code, message, sequence.file, region))
    document = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "exact",
                        "informationUri": _HOMEPAGE,
                        "version": __version__,
                        "rules": list(_RULES.values()),
                    }
                },
                "columnKind": "unicodeCodePoints",
                "results": results,
            }
        ],
    }
    return json.dumps(document, indent=2)
