"""Baseline snapshots: adopt the linter on a legacy codebase without a
one-time cleanup. Freeze existing findings, then only new ones are reported.

A finding is identified by file and literal text - not by line number. Line
numbers drift with unrelated edits elsewhere in the file; keying on them would
re-flag baselined debt every time someone touches an adjacent line. The
trade-off: if the same literal text appears twice in one file, both are treated
as already-baselined once either one is. That's the right default for a
coarse-grained "stop the bleeding" tool - precision takes a back seat to not
re-triggering on unrelated changes. What the literal was recognized as is
recorded for whoever reads the file, but does not matter for matching, so a
release that words a suggestion better does not resurrect old findings.

Paths are relative to the baseline file, so the same baseline works whether
the linter is given a directory or, as pre-commit does, a handful of files.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path

from .report import Finding

BASELINE_VERSION = 2  # version 1 had paths relative to the first scanned directory

Key = tuple[str, str]  # (file, literal text)


class BaselineError(Exception):
    """A baseline file that cannot be used."""


def _relative(file: Path, root: Path) -> str:
    try:
        return Path(os.path.relpath(file.resolve(), root.resolve())).as_posix()
    except ValueError:  # another drive, on Windows
        return file.resolve().as_posix()


class Baseline:
    def __init__(self, keys: set[Key], root: Path) -> None:
        self._keys = keys
        self._root = root

    def __contains__(self, finding: Finding) -> bool:
        return (_relative(finding.literal.file, self._root), finding.literal.text) in self._keys


def load_baseline(path: Path, scan_root: Path) -> Baseline:
    """`scan_root` is what paths in a version 1 file are relative to. A file
    that does not exist (yet) is an empty baseline."""
    if not path.exists():
        return Baseline(set(), scan_root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        version = data["version"]
        keys = {(entry["file"], entry["literal"]) for entry in data["entries"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BaselineError(f"{path} is not a baseline file: {error!r}") from error
    if version not in (1, BASELINE_VERSION):
        raise BaselineError(f"{path} was written by a newer version of exact")
    return Baseline(keys, scan_root if version == 1 else path.parent)


def write_baseline(path: Path, findings: Iterable[Finding]) -> int:
    """Snapshot `findings` as the new baseline, replacing any existing file.
    Returns the number of unique entries written."""
    entries = {
        (_relative(finding.literal.file, path.parent), finding.literal.text): finding.match.form
        for finding in findings
    }
    document = {
        "version": BASELINE_VERSION,
        "entries": [
            {"file": file, "literal": literal, "form": form}
            for (file, literal), form in sorted(entries.items())
        ],
    }
    try:
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        raise BaselineError(f"cannot write {path}: {error.strerror or error}") from error
    return len(entries)
