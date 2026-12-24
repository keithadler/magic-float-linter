"""Reading Python source the way Python itself does.

Encoding declarations, byte-order marks and line endings all matter to a tool
that reports positions and rewrites files: get one wrong and either the file is
skipped or an edit lands in the wrong place.
"""

from __future__ import annotations

import ast
import io
import re
from bisect import bisect_left
import tokenize
import warnings
from dataclasses import dataclass
from pathlib import Path

# Python ends a line at \n, \r\n or a lone \r and nowhere else; str.splitlines
# also splits at form feeds and several Unicode separators.
_LINE_RE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


class SourceError(Exception):
    """A file that cannot be read or parsed; the message says why."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.line = line


@dataclass(frozen=True)
class SourceFile:
    text: str
    encoding: str  # "utf-8-sig" when the file starts with a byte-order mark

    def encode(self, text: str) -> bytes:
        return text.encode(self.encoding)


def read_source(path: Path) -> SourceFile:
    """Read and decode a file, keeping its line endings exactly as they are."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise SourceError(f"cannot read file: {error.strerror or error}") from error
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return SourceFile(data.decode(encoding), encoding)
    except (SyntaxError, UnicodeDecodeError, LookupError) as error:
        raise SourceError(f"cannot decode file: {error}") from error


def parse_module(text: str) -> ast.Module:
    try:
        with warnings.catch_warnings():
            # "invalid escape sequence" and friends are the project's own
            # business, not something to print in the middle of our report
            warnings.simplefilter("ignore")
            return ast.parse(text)
    except SyntaxError as error:
        raise SourceError(f"cannot parse file: {error.msg}", error.lineno) from error
    except (ValueError, RecursionError, MemoryError) as error:
        raise SourceError(f"cannot parse file: {error or type(error).__name__}") from error


def split_lines(text: str) -> list[str]:
    """The lines of `text`, line endings included, numbered as Python does."""
    return _LINE_RE.findall(text)


class Line:
    """A source line that AST columns, which count UTF-8 bytes, can be looked up in.

    A line can be megabytes long and hold every number in the file, so what a
    lookup needs is worked out once and not again for each of them.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self._extra: list[int] | None = None  # offsets of all but the first byte of characters
        if not text.isascii():
            self._extra = [i for i, byte in enumerate(text.encode("utf-8")) if byte & 0xC0 == 0x80]

    def column(self, byte_offset: int) -> int:
        """Index into the text for a byte offset."""
        if self._extra is None:
            return byte_offset
        return byte_offset - bisect_left(self._extra, byte_offset)

    def slice(self, start: int, end: int) -> str:
        """The text between two byte offsets."""
        return self.text[self.column(start) : self.column(end)]
