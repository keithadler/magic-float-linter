"""Rewrite recognized literals in place - safely.

The overriding rule is: never corrupt a file. Three things enforce it.

- A literal is only rewritten where the replacement is sure to mean what it
  says: not in a ``case`` pattern (which allows no expressions) or an f-string
  (where ``{x=}`` prints source text), and not where the name ``math`` is, or
  might be, something else.
- An edit is located from the syntax tree and checked against the source text.
- The result is parsed again and compared with the original tree, edited the
  same way. Unless the two agree exactly, the file is left alone.

Two levels of fix:

- Safe (``--fix``): only literals whose suggestion evaluates, using ``math``
  alone, to a float bit-identical to the literal. These rewrites cannot change
  the program's numeric behavior; they only make an exact value readable.
- Truncated (``--fix-truncated``): table-tier truncated constants, where the
  rewrite deliberately *changes* the value to the more accurate exact form.
  Opt-in and reported as value changes.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import lru_cache

from .expr import evaluate, is_atomic, parse
from .extract import is_float_node, parent_map
from .imports import ImportMap
from .report import Finding
from .source import Line, SourceError, parse_module, split_lines

_TRUNCATED_MAX_REL_ERROR = 1e-2  # sanity bound; the recognizer already matched


@dataclass
class Change:
    line: int
    old: str
    new: str
    changes_value: bool


@dataclass
class FixResult:
    new_source: str
    changes: list[Change]
    skipped: int

    @property
    def applied(self) -> int:
        return len(self.changes)


@dataclass
class _Edit:
    node: ast.Constant
    start: int  # character columns within the line
    end: int
    replacement: str
    needs_import: bool
    change: Change


def fix_source(source: str, findings: list[Finding], fix_truncated: bool = False) -> FixResult:
    """Apply fixes to one file's source. `findings` must all be for this file."""
    unchanged = FixResult(source, [], len(findings))
    try:
        tree = parse_module(source)
    except SourceError:
        return unchanged

    planner = _Planner(source, tree, fix_truncated)
    edits = [edit for finding in findings if (edit := planner.plan(finding)) is not None]
    insertion = None
    if any(edit.needs_import for edit in edits):
        insertion = _import_position(tree, planner.lines)
        if insertion is None:
            edits = [edit for edit in edits if not edit.needs_import]
    if not edits:
        return unchanged

    lines = list(planner.lines)
    for edit in sorted(edits, key=lambda e: (e.node.lineno, e.start), reverse=True):
        index = edit.node.lineno - 1
        lines[index] = lines[index][: edit.start] + edit.replacement + lines[index][edit.end :]
    if insertion is not None:
        lines.insert(insertion[0], f"import math{_newline(planner.lines)}")
    new_source = "".join(lines)
    if not _is_what_was_meant(source, new_source, edits, insertion):
        return unchanged
    changes = sorted((edit.change for edit in edits), key=lambda change: change.line)
    return FixResult(new_source, changes, len(findings) - len(edits))


class _Planner:
    def __init__(self, source: str, tree: ast.Module, fix_truncated: bool) -> None:
        self.lines = split_lines(source)
        self.fix_truncated = fix_truncated
        self.parents = parent_map(tree)
        self.imports = ImportMap(tree, self.parents)
        self.line = lru_cache(maxsize=64)(lambda lineno: Line(self.lines[lineno - 1]))
        self.nodes: dict[tuple[int, int], ast.Constant] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and is_float_node(node):
                if 0 < node.lineno <= len(self.lines) and node.lineno == node.end_lineno:
                    column = self.line(node.lineno).column(node.col_offset)
                    self.nodes[node.lineno, column] = node

    def plan(self, finding: Finding) -> _Edit | None:
        """How to rewrite one finding, or None if it must be left alone."""
        literal, suggestion = finding.literal, finding.match.suggestion
        node = self.nodes.get((literal.line, literal.col))
        if node is None or self._is_untouchable(node):
            return None
        line = self.lines[node.lineno - 1]
        start, end = literal.col, self.line(node.lineno).column(node.end_col_offset or 0)
        old = line[start:end]
        value = evaluate(suggestion)
        if old != literal.text or value is None or not self._is_allowed(finding, value):
            return None

        rendered = self.imports.render(suggestion, node)
        if rendered.missing and not (
            rendered.missing == ("math",) and self.imports.can_import("math", node)
        ):
            return None
        new = rendered.text
        if not is_atomic(new) and self._binds_tighter(node):
            if not (line[:start].endswith("(") and line[end:].startswith(")")):
                new = f"({new})"
        # "0.5if x else y" is legal; "math.piif x else y" is not what was meant
        before = " " if _is_word(line[start - 1 : start]) and _is_word(new[:1]) else ""
        after = " " if _is_word(new[-1:]) and _is_word(line[end : end + 1]) else ""
        return _Edit(
            node=node,
            start=start,
            end=end,
            replacement=f"{before}{new}{after}",
            needs_import=bool(rendered.missing),
            change=Change(node.lineno, old, new, changes_value=value != node.value),
        )

    def _is_allowed(self, finding: Finding, value: float) -> bool:
        literal_value = float(finding.literal.text)
        if value == literal_value:
            return True
        match = finding.match
        return (
            self.fix_truncated
            and match.truncated
            and match.tier == "table"
            and value != 0
            and abs(value - literal_value) / abs(value) <= _TRUNCATED_MAX_REL_ERROR
        )

    def _is_untouchable(self, node: ast.AST) -> bool:
        parent = self.parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.pattern, ast.JoinedStr)):
                return True
            if type(parent).__name__ == "TemplateStr":  # Python 3.14
                return True
            parent = self.parents.get(parent)
        return False

    def _binds_tighter(self, node: ast.Constant) -> bool:
        """Whether an operator put in place of `node` would be torn apart."""
        parent = self.parents.get(node)
        return (
            isinstance(parent, (ast.BinOp, ast.UnaryOp, ast.Attribute, ast.Await))
            or (isinstance(parent, ast.Subscript) and parent.value is node)
            or (isinstance(parent, ast.Call) and parent.func is node)
        )


def _is_word(character: str) -> bool:
    return character == "_" or character.isalnum()


def _newline(lines: list[str]) -> str:
    first = lines[0] if lines else ""
    return "\r\n" if first.endswith("\r\n") else "\r" if first.endswith("\r") else "\n"


def _import_position(tree: ast.Module, lines: list[str]) -> tuple[int, int] | None:
    """Where `import math` goes, as (index into lines, index into tree.body):
    among the imports that open the module, or else before its first statement.
    None if there is no line to put it on."""
    body = tree.body
    first = 0
    if first < len(body) and _is_docstring(body[first]):
        first += 1
    while first < len(body) and _is_future_import(body[first]):
        first += 1

    # the first block of imports, up to a blank line or anything else
    block_end = first
    while block_end < len(body) and isinstance(body[block_end], (ast.Import, ast.ImportFrom)):
        if block_end > first and body[block_end].lineno > _last_line(body[block_end - 1]) + 1:
            break
        block_end += 1

    # after the plain imports that sort before it, as formatters like it
    position = first
    for index in range(first, block_end):
        statement = body[index]
        if isinstance(statement, ast.Import) and statement.names[0].name < "math":
            position = index + 1
    if first < position < len(body) and _first_line(body[position]) > _last_line(
        body[position - 1]
    ):
        return _last_line(body[position - 1]), position

    if position >= len(body):
        return None
    position = first
    line = _first_line(body[position])
    if position > 0:
        previous = _last_line(body[position - 1])
        return (previous, position) if line > previous else None
    # Nothing above but comments. The first block of them belongs to the file (a
    # shebang, an encoding, a license); any after that, to the first statement.
    header = 0
    while header < line - 1 and lines[header].lstrip().startswith("#"):
        header += 1
    if header < line - 1 and not lines[header].strip():
        header += header > 0  # keep the blank line that ends the header
    return header, position


def _first_line(statement: ast.stmt) -> int:
    decorators: list[ast.expr] = getattr(statement, "decorator_list", [])
    return min([statement.lineno, *(decorator.lineno for decorator in decorators)])


def _last_line(statement: ast.stmt) -> int:
    return statement.end_lineno or statement.lineno


def _is_docstring(statement: ast.stmt) -> bool:
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _is_future_import(statement: ast.stmt) -> bool:
    return isinstance(statement, ast.ImportFrom) and statement.module == "__future__"


def _is_what_was_meant(
    source: str, new_source: str, edits: list[_Edit], insertion: tuple[int, int] | None
) -> bool:
    """Whether the edited text parses to the original tree with exactly the
    intended nodes replaced, and nothing else different."""
    replacements = {
        (edit.node.lineno, edit.node.col_offset): parse(edit.change.new) for edit in edits
    }

    class Replace(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.expr:
            if is_float_node(node):
                return replacements.get((node.lineno, node.col_offset)) or node
            return node

    try:
        expected = Replace().visit(parse_module(source))
        if insertion is not None:
            # parsed, not put together: Python 3.15 gave import nodes a new field
            expected.body[insertion[1] : insertion[1]] = ast.parse("import math").body
        return ast.dump(expected) == ast.dump(parse_module(new_source))
    except (SourceError, RecursionError):
        return False
