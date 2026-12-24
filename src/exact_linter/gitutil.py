"""Map which lines are new/changed, from git, for --changed-only mode."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

_HUNK_RE = re.compile(rb"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ESCAPE_RE = re.compile(rb'\\([0-7]{3}|[abtnvfr"\\])')
_ESCAPES = {
    b"a": b"\a",
    b"b": b"\b",
    b"t": b"\t",
    b"n": b"\n",
    b"v": b"\v",
    b"f": b"\f",
    b"r": b"\r",
    b'"': b'"',
    b"\\": b"\\",
}

ALL_LINES: frozenset[int] = frozenset()  # sentinel meaning "every line in this file is new"


class GitError(Exception):
    """git ran, but could not answer; the message says why."""


def _git(*args: str, cwd: Path) -> bytes:
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, check=False
        )
    except OSError as error:
        raise GitError(f"cannot run git: {error.strerror or error}") from error
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(message.splitlines()[0] if message else f"git {args[0]} failed")
    return result.stdout


def _path(raw: bytes) -> str:
    # what the filesystem layer does with names that are not valid UTF-8
    return raw.decode("utf-8", errors="surrogateescape")


def _repo_root(cwd: Path) -> Path | None:
    try:
        return Path(_path(_git("rev-parse", "--show-toplevel", cwd=cwd).rstrip(b"\r\n")))
    except GitError:
        return None


def _unquote(raw: bytes) -> bytes:
    """A path from a diff header: git C-quotes unusual names, and marks the
    end of names containing spaces with a tab."""
    raw = raw.rstrip(b"\r").removesuffix(b"\t")
    if not (raw.startswith(b'"') and raw.endswith(b'"')):
        return raw

    def replace(match: re.Match[bytes]) -> bytes:
        escape = match.group(1)
        return _ESCAPES[escape] if escape in _ESCAPES else bytes([int(escape, 8)])

    return _ESCAPE_RE.sub(replace, raw[1:-1])


def _parse_unified_diff(diff: bytes) -> dict[str, set[int]]:
    """Map relative-path -> set of added/changed line numbers in the new file.

    Only '+' lines count (an edited line shows as '-old'/'+new'; only the
    '+' side has a line number in the file as it exists now). The line counts
    in each hunk header say how much content follows, which is the only way to
    tell a header like '+++ b/x.py' from an added line that reads '++ b/x.py'.
    """
    changed: dict[str, set[int]] = {}
    current: set[int] = set()
    removed_left = added_left = next_line = 0
    for line in diff.split(b"\n"):
        if added_left and line.startswith(b"+"):
            current.add(next_line)
            next_line += 1
            added_left -= 1
        elif removed_left and line.startswith(b"-"):
            removed_left -= 1
        elif line.startswith(b"+++ "):
            path = _unquote(line[4:])
            current = set()
            if path != b"/dev/null":
                current = changed.setdefault(_path(path.removeprefix(b"b/")), set())
        elif match := _HUNK_RE.match(line):
            removed, start, added = match.groups()
            removed_left = 1 if removed is None else int(removed)
            added_left = 1 if added is None else int(added)
            next_line = int(start)
    return changed


def _base_revision(since: str | None, root: Path) -> str:
    """The commit to compare the working tree with."""
    if since is None:
        try:
            _git("rev-parse", "--verify", "--quiet", "HEAD^{commit}", cwd=root)
            return "HEAD"
        except GitError:  # no commits yet: compare with an empty tree
            return _path(_git("hash-object", "-t", "tree", "--stdin", cwd=root).strip())
    try:
        _git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{since}^{{commit}}", cwd=root)
    except GitError as error:
        raise GitError(f"unknown git revision {since!r}") from error
    # "Since main" means since this branch left main. Comparing with main as it
    # is now would blame this branch for everything main has changed meanwhile.
    try:
        return _path(_git("merge-base", since, "HEAD", cwd=root).strip())
    except GitError:  # unrelated histories, or a shallow clone
        return since


def changed_lines(since: str | None, cwd: Path) -> dict[Path, frozenset[int]] | None:
    """Map absolute file path -> set of line numbers changed since the branch
    point with `since` (or, if `since` is None, since HEAD - i.e. all
    uncommitted changes).

    A file's value is `ALL_LINES` (empty frozenset, checked by identity) if
    the file is untracked - new files count as entirely new. Returns None if
    this isn't a git repository or git isn't available; the caller decides
    how to handle that rather than silently scanning everything. Raises
    GitError if `since` does not name a commit.
    """
    root = _repo_root(cwd)
    if root is None:
        return None
    # Against a commit, not a bare `git diff`: that only shows unstaged changes
    # vs the index, missing anything already `git add`-ed. The options pin down
    # everything about the format that a user's git configuration can change.
    diff = _git(
        "-c",
        "core.quotePath=false",
        "diff",
        "--unified=0",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--find-renames",
        "--ignore-submodules",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        _base_revision(since, root),
        "--",
        cwd=root,
    )
    untracked = _git("ls-files", "--others", "--exclude-standard", "-z", cwd=root)

    result = {
        (root / name).resolve(): frozenset(lines)
        for name, lines in _parse_unified_diff(diff).items()
        if lines  # a file that only lost lines has nothing new in it
    }
    for name in untracked.split(b"\0"):
        if name:
            result[(root / _path(name)).resolve()] = ALL_LINES
    return result


def line_is_changed(changed: dict[Path, frozenset[int]], file: Path, line: int) -> bool:
    lines = changed.get(file.resolve())
    if lines is None:
        return False
    return lines is ALL_LINES or line in lines
