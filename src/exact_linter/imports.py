"""Write suggestions in terms of what a file has already imported.

A suggestion says ``math.pi``. In a file that did ``import numpy as np`` the
natural spelling is ``np.pi``; after ``from math import pi`` it is ``pi``; and
inside a function whose parameter is called ``math`` it cannot be written at
all. Working that out needs Python's scoping rules, applied conservatively:
when it is not certain what a name means at the literal, the name is not used.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass

from .expr import parse

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPES = (ast.Module, ast.ClassDef, *_FUNCTIONS, *_COMPREHENSIONS)

# numpy's versions of these are the very same floats
_NUMPY_CONSTANTS = {"math.pi": "numpy.pi", "math.e": "numpy.e"}

_MODULES = ("math", "numpy", "scipy")  # that suggestions refer to


@dataclass(frozen=True)
class _Binding:
    target: str  # the dotted path an import gives the name, "" for anything else
    # the import statement, if it is unconditional in the scope that binds the
    # name; an import under `if` or `try` may never run
    statement: ast.stmt | None = None


@dataclass(frozen=True)
class Rendered:
    text: str
    missing: tuple[str, ...] = ()  # modules the file would have to import

    @property
    def note(self) -> str:
        return f"add: import {', '.join(self.missing)}" if self.missing else ""


class ImportMap:
    """What names mean at each point of a module."""

    def __init__(self, tree: ast.Module, parents: dict[ast.AST, ast.AST]) -> None:
        self._parents = parents
        self._tree = tree
        self._scopes: dict[ast.AST, dict[str, list[_Binding]]] = {}
        self._collect()

    # --- what each scope binds ---

    def _collect(self) -> None:
        self._scopes = defaultdict(lambda: defaultdict(list))
        for node in ast.walk(self._tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    self._bind(node, name, alias.name if alias.asname else name, node)
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    target = "" if node.level else f"{node.module}.{alias.name}"
                    self._bind(node, alias.asname or alias.name, target, node)
            elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                self._bind(node, node.id)
            elif isinstance(node, ast.arg):
                self._bind(node, node.arg)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self._bind(node, node.name)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                self._bind(node, node.name)
            elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
                self._bind(node, node.name)
            elif isinstance(node, ast.MatchMapping) and node.rest:
                self._bind(node, node.rest)
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                for name in node.names:
                    self._bind(node, name)
                    self._scopes[self._tree][name].append(_Binding(""))
            elif type(node).__name__ in ("TypeVar", "ParamSpec", "TypeVarTuple"):
                self._bind(node, getattr(node, "name"))

    def _bind(
        self, node: ast.AST, name: str, target: str = "", statement: ast.stmt | None = None
    ) -> None:
        scope = self._parents.get(node)
        while scope is not None and not isinstance(scope, _SCOPES):
            scope = self._parents.get(scope)
        if scope is None:
            return
        if statement is not None and statement not in getattr(scope, "body", ()):
            statement = None
        self._scopes[scope][name].append(_Binding(target, statement))

    # --- what a name means somewhere ---

    def _scopes_around(self, node: ast.AST) -> list[ast.AST]:
        scopes: list[ast.AST] = []
        current = self._parents.get(node)
        while current is not None:
            if isinstance(current, _SCOPES):
                scopes.append(current)
            current = self._parents.get(current)
        return scopes

    def _names_at(self, node: ast.AST) -> dict[str, str]:
        """{dotted path: name} for each import that is sure to be usable."""
        usable: dict[str, str] = {}
        seen: set[str] = set()
        line = getattr(node, "lineno", 0)
        for scope in self._scopes_around(node):
            for name, bindings in self._scopes.get(scope, {}).items():
                if name in seen:
                    continue  # an inner scope has the last word
                seen.add(name)
                targets = {binding.target for binding in bindings}
                if len(targets) != 1 or "" in targets or isinstance(scope, ast.ClassDef):
                    continue
                if any(
                    binding.statement is not None and (binding.statement.end_lineno or 0) < line
                    for binding in bindings
                ):
                    usable.setdefault(targets.pop(), name)
        return usable

    def can_import(self, module: str, node: ast.AST) -> bool:
        """Whether adding `import <module>` at the top would make that name
        mean the module at `node`, without disturbing any other use of it."""
        for scope in self._scopes_around(node):
            for binding in self._scopes.get(scope, {}).get(module, ()):
                if scope is not self._tree or binding.target != module:
                    return False
        return True

    # --- rendering ---

    def render(self, expression: str, node: ast.AST) -> Rendered:
        """`expression` (Python source, or prose, which is left alone) as it
        should be written at `node`."""
        tree = parse(expression)
        if tree is None or not expression.isascii() or "\n" in expression:
            return Rendered(expression)
        names = self._names_at(node)
        references = _references(tree)
        paths = {path for _, path in references}
        if (
            paths <= _NUMPY_CONSTANTS.keys()
            and not any(_spelling(path, names) for path in paths)
            and _spelling("numpy.pi", names)
        ):
            references = [(ref, _NUMPY_CONSTANTS[path]) for ref, path in references]
        text = expression
        missing = []
        for reference, path in sorted(references, key=lambda r: -r[0].col_offset):
            spelling = _spelling(path, names)
            if spelling is None:
                missing.append(_module_of(path))
                spelling = path
            text = text[: reference.col_offset] + spelling + text[reference.end_col_offset :]
        return Rendered(text, tuple(sorted(set(missing))))


def _module_of(path: str) -> str:
    """The module to import for a dotted path: scipy's live one level down."""
    return ".".join(path.split(".")[: 2 if path.startswith("scipy.") else 1])


def _spelling(path: str, names: dict[str, str]) -> str | None:
    """The shortest way to write a dotted path with the names available."""
    parts = path.split(".")
    for cut in range(len(parts), 0, -1):
        name = names.get(".".join(parts[:cut]))
        if name is not None:
            return ".".join([name, *parts[cut:]])
    return None


def _references(tree: ast.expr) -> list[tuple[ast.Attribute, str]]:
    """Every outermost `math.…`, `numpy.…` or `scipy.…` in an expression."""
    found: list[tuple[ast.Attribute, str]] = []

    def visit(node: ast.AST) -> None:
        path = _dotted(node)
        if isinstance(node, ast.Attribute) and path and path.split(".")[0] in _MODULES:
            found.append((node, path))
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return base and f"{base}.{node.attr}"
    return None
