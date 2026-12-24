"""Find the Python files to scan."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from pathlib import Path

EXCLUDED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "build",
    "dist",
    ".tox",
    ".nox",
    ".eggs",
    "site-packages",
    ".ipynb_checkpoints",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


def iter_python_files(paths: Sequence[str]) -> Iterator[Path]:
    """Every file named in `paths`, whatever it is called, and every *.py file
    in the directories named, each file once.

    Only directories *within* a scanned directory are excluded (a nested venv,
    a vendored build dir). Its own ancestors don't count, or scanning a path
    that happens to live inside a venv would find nothing.
    """
    seen: set[Path] = set()
    for raw in paths:
        path = Path(raw)
        for file in _walk(path) if path.is_dir() else [path]:
            resolved = file.resolve()
            if resolved not in seen:
                seen.add(resolved)
                yield file


def _walk(root: Path) -> Iterator[Path]:
    found: list[Path] = []
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if name not in EXCLUDED_DIRS]
        found.extend(Path(directory, name) for name in names if name.endswith(".py"))
    yield from sorted(file for file in found if file.is_file())


def is_test_file(path: Path) -> bool:
    name = path.name
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    return any(part in ("test", "tests") for part in path.parts[:-1])
