"""Extract float literals, with context, from Python source files."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .source import Line, SourceError, parse_module, read_source, split_lines

_NUMERIC = (int, float)
_CONTAINERS = (ast.List, ast.Tuple, ast.Set, ast.Dict)
_NESTED_SEQUENCE_SIZE = 1_000_000  # sentinel: always over the data-sequence threshold
# "# exact: ignore" suppresses every finding code on the line; an optional
# bracketed list ("# exact: ignore[truncated,near-miss]") narrows that to
# specific codes only - see recognize.Match.code for the vocabulary.
_SUPPRESS_RE = re.compile(r"#\s*exact:\s*ignore\b(?:\[([a-z][a-z,\s-]*)\])?")


@dataclass
class NumericSequence:
    """A flat list/tuple/set literal of pure numeric elements - a candidate
    for whole-sequence recognition (see sequences.py: is every element an
    exact rational or known constant, e.g. a Runge-Kutta weight vector?).

    Individual elements inside a long sequence are also still extracted as
    ordinary FloatLiteral objects and skipped by triage ("inside a numeric
    data sequence") - this is a second, independent view of the same source
    for a different kind of check, not a replacement for that skip.
    """

    elements: list[str]  # source text of each element, in order
    file: Path
    line: int
    col: int  # 0-based, in characters
    suppressed: bool = False
    suppressed_codes: frozenset[str] | None = None


@dataclass
class FloatLiteral:
    """A float literal as it appears in source, before any interpretation."""

    text: str  # exact source text, e.g. "0.017453292519943295"
    file: Path
    line: int
    col: int  # 0-based, in characters
    context: str = ""  # nearest name binding (variable, keyword, default arg), if any
    sequence_size: int = field(default=0)  # numeric elements in the enclosing list/tuple/set
    mapping_size: int = 0  # numeric values (or keys) in the enclosing dict
    suppressed: bool = False  # silenced by a "# exact: ignore" comment
    # None = suppress every finding code (bare "# exact: ignore"); a
    # non-None frozenset = suppress only these specific codes
    # ("# exact: ignore[truncated]"). Meaningless when suppressed is False.
    suppressed_codes: frozenset[str] | None = None
    op: str = ""  # enclosing binary operation: "mul", "div-num", "div-den", "add", "sub"
    other_operand: str = ""  # source text of the other operand, when it is a simple name


@dataclass
class FileInfo:
    """Everything the scanner wants to know about one file."""

    literals: list[FloatLiteral]
    sequences: list[NumericSequence] = field(default_factory=list)
    tree: ast.Module | None = None
    # the AST node of each literal and sequence, in the same order
    literal_nodes: list[ast.AST] = field(default_factory=list)
    sequence_nodes: list[ast.AST] = field(default_factory=list)


def parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def is_float_node(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is float


class _Extractor:
    def __init__(self, source: str, tree: ast.Module, file: Path) -> None:
        self.file = file
        self.tree = tree
        self.lines = split_lines(source)
        self.parents = parent_map(tree)
        # A generated file can have a hundred thousand numbers in one list, on one
        # line. What they share is looked up once, or the time would grow with the
        # square of their number.
        self._line = lru_cache(maxsize=64)(lambda lineno: Line(self.lines[lineno - 1]))
        self.numeric_elements = lru_cache(maxsize=None)(_numeric_elements)
        self.suppression = lru_cache(maxsize=None)(self._suppression)

    # --- positions and text ---

    def segment(self, node: ast.expr) -> str | None:
        """Source text of a node that sits on a single line, else None."""
        if node.end_lineno != node.lineno or node.end_col_offset is None:
            return None
        if not 0 < node.lineno <= len(self.lines):
            return None
        return self._line(node.lineno).slice(node.col_offset, node.end_col_offset)

    def column(self, node: ast.expr) -> int:
        if not 0 < node.lineno <= len(self.lines):
            return node.col_offset
        return self._line(node.lineno).column(node.col_offset)

    # --- literals ---

    def literals(self) -> Iterator[tuple[ast.AST, FloatLiteral]]:
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Constant) and type(node.value) is float):
                continue
            text = self.segment(node)
            if text is None or not _spells(text, node.value):
                # before Python 3.12, nodes inside f-strings have made-up positions
                text = repr(node.value)
            op, other_operand = self.operation(node)
            suppressed, codes = self.suppression(node.lineno)
            yield (
                node,
                FloatLiteral(
                    text=text,
                    file=self.file,
                    line=node.lineno,
                    col=self.column(node),
                    context=self.context(node),
                    sequence_size=self.sequence_size(node),
                    mapping_size=self.mapping_size(node),
                    suppressed=suppressed,
                    suppressed_codes=codes,
                    op=op,
                    other_operand=other_operand,
                ),
            )

    def context(self, node: ast.AST) -> str:
        cur = node
        for _ in range(6):
            parent = self.parents.get(cur)
            if parent is None:
                return ""
            if isinstance(parent, ast.keyword) and parent.arg:
                return parent.arg
            if (
                isinstance(parent, ast.Assign)
                and len(parent.targets) == 1
                and isinstance(parent.targets[0], ast.Name)
            ):
                return parent.targets[0].id
            if isinstance(parent, ast.AnnAssign) and isinstance(parent.target, ast.Name):
                return parent.target.id
            if isinstance(parent, ast.arguments):
                positional = parent.posonlyargs + parent.args
                for default, arg in zip(reversed(parent.defaults), reversed(positional)):
                    if default is cur:
                        return arg.arg
                for kw_default, arg in zip(parent.kw_defaults, parent.kwonlyargs):
                    if kw_default is cur:
                        return arg.arg
                return ""
            if isinstance(
                parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)
            ):
                return ""
            cur = parent
        return ""

    def _signed(self, node: ast.AST) -> tuple[ast.AST, ast.AST | None]:
        """The node and its parent, looking through a leading minus."""
        parent = self.parents.get(node)
        if isinstance(parent, ast.UnaryOp):
            return parent, self.parents.get(parent)
        return node, parent

    def sequence_size(self, node: ast.AST) -> int:
        _, parent = self._signed(node)
        if not isinstance(parent, (ast.List, ast.Tuple, ast.Set)):
            return 0
        # A short tuple/list nested inside another container (a list of RGB
        # triples, a dict of coordinate pairs) is a data table entry even though
        # it's short itself - e.g. matplotlib's colormap tables are lists of
        # 3-element lists, well under the plain short-sequence threshold alone.
        if isinstance(self.parents.get(parent), _CONTAINERS):
            return _NESTED_SEQUENCE_SIZE
        return self.numeric_elements(parent)

    def mapping_size(self, node: ast.AST) -> int:
        _, parent = self._signed(node)
        return self.numeric_elements(parent) if isinstance(parent, ast.Dict) else 0

    def operation(self, node: ast.AST) -> tuple[str, str]:
        """The binary operation enclosing the literal, and the other operand's
        source text when that operand is a simple name or attribute."""
        node, parent = self._signed(node)
        if not isinstance(parent, ast.BinOp):
            return "", ""
        if isinstance(parent.op, ast.Div):
            op = "div-num" if parent.left is node else "div-den"
        elif isinstance(parent.op, ast.Mult):
            op = "mul"
        elif isinstance(parent.op, ast.Add):
            op = "add"
        elif isinstance(parent.op, ast.Sub):
            op = "sub"
        else:
            return "", ""
        other = parent.right if parent.left is node else parent.left
        if isinstance(other, (ast.Name, ast.Attribute)):
            return op, self.segment(other) or ""
        return op, ""

    # --- sequences ---

    def sequences(self) -> Iterator[tuple[ast.AST, NumericSequence]]:
        for node in ast.walk(self.tree):
            if not isinstance(node, (ast.List, ast.Tuple, ast.Set)) or not node.elts:
                continue
            # a short list/tuple nested inside another container (a list of RGB
            # triples, a dict of coordinate pairs) is a data-table row, not a
            # coefficient vector to name as a unit - same exclusion as
            # sequence_size uses for the per-element "inside a data sequence" skip
            if isinstance(self.parents.get(node), _CONTAINERS):
                continue
            elements: list[str] = []
            for element in node.elts:
                text = self.element_text(element)
                if text is None:
                    break
                elements.append(text)
            else:
                suppressed, codes = self.suppression(node.lineno)
                yield (
                    node,
                    NumericSequence(
                        elements=elements,
                        file=self.file,
                        line=node.lineno,
                        col=self.column(node),
                        suppressed=suppressed,
                        suppressed_codes=codes,
                    ),
                )

    def element_text(self, element: ast.expr) -> str | None:
        """Source text of `element` if it is a plain, optionally signed number
        that float() can parse, else None - "not a pure numeric sequence".

        The float() check matters: an int element can be written in hex, octal
        or binary ("0x3c00", a float16 bit pattern in a lookup table), which
        everything downstream would choke on.
        """
        number = element
        if isinstance(element, ast.UnaryOp) and isinstance(element.op, (ast.USub, ast.UAdd)):
            number = element.operand
        if not (isinstance(number, ast.Constant) and type(number.value) in _NUMERIC):
            return None
        text = self.segment(element)
        if text is None:
            return None
        try:
            float(text)
        except ValueError:
            return None
        return text

    # --- suppression comments ---

    def _suppression(self, lineno: int) -> tuple[bool, frozenset[str] | None]:
        """(is_suppressed, codes) for something on this line: suppressed by a
        trailing comment on its own line, or by a comment-only line directly
        above it. `codes` is None when every finding code is suppressed."""
        own_line = self.lines[lineno - 1] if 0 < lineno <= len(self.lines) else ""
        match = _SUPPRESS_RE.search(own_line)
        if match is None and lineno >= 2:
            above = self.lines[lineno - 2].strip()
            if above.startswith("#"):
                match = _SUPPRESS_RE.search(above)
        if match is None:
            return False, None
        listed = match.group(1)
        if listed is None:
            return True, None  # bare "ignore": suppress every code
        codes = frozenset(code.strip() for code in listed.split(",") if code.strip())
        return True, codes or None  # "ignore[ , ]": treat like bare ignore


def _numeric_elements(container: ast.List | ast.Tuple | ast.Set | ast.Dict) -> int:
    if isinstance(container, ast.Dict):
        return max(_count_numeric(container.keys), _count_numeric(container.values))
    return _count_numeric(container.elts)


def _count_numeric(elements: Iterable[ast.expr | None]) -> int:
    count = 0
    for element in elements:
        if isinstance(element, ast.UnaryOp):
            element = element.operand
        if isinstance(element, ast.Constant) and type(element.value) in _NUMERIC:
            count += 1
    return count


def _spells(text: str, value: float) -> bool:
    try:
        return float(text) == value
    except ValueError:
        return False


def extract_source_info(source: str, file: Path) -> FileInfo:
    """Literals, numeric sequences and the parsed tree of a module.

    Raises SourceError if the source cannot be parsed.
    """
    tree = parse_module(source)
    extractor = _Extractor(source, tree, file)
    literals = list(extractor.literals())
    sequences = list(extractor.sequences())
    return FileInfo(
        literals=[literal for _, literal in literals],
        sequences=[sequence for _, sequence in sequences],
        tree=tree,
        literal_nodes=[node for node, _ in literals],
        sequence_nodes=[node for node, _ in sequences],
    )


def extract_source(source: str, file: Path) -> list[FloatLiteral]:
    """The float literals in a module; none if it cannot be parsed."""
    try:
        return extract_source_info(source, file).literals
    except SourceError:
        return []


def extract_file(path: Path) -> list[FloatLiteral]:
    """The float literals in a file; none if it cannot be read or parsed."""
    try:
        return extract_source_info(read_source(path).text, path).literals
    except SourceError:
        return []
