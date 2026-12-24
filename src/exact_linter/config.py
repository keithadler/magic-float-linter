"""Project configuration from pyproject.toml's [tool.exact] section.

Discovery walks up from the first scanned path until a pyproject.toml with a
[tool.exact] section is found (a pyproject.toml without the section does not
stop the walk). CLI flags always override config values; config overrides
built-in defaults.

A setting that cannot be used is an error, not something to shrug off: a
linter that quietly ignores a misspelled option reports success on checks it
never ran.
"""

from __future__ import annotations

import difflib
import math
import sys
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from .confidence import DEFAULT_MIN_SURPLUS
from .constants import ConstantEntry
from .scan import CODES, ScanOptions, resolve_allowed_codes
from .triage import MIN_DIGITS

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on Python 3.10
    import tomli as tomllib


class ConfigError(Exception):
    """A pyproject.toml whose [tool.exact] section cannot be used."""


@dataclass(frozen=True)
class Config:
    min_surplus: float | None = None
    min_digits: int | None = None
    exclude: tuple[str, ...] = ()  # fnmatch globs against the file path
    truncation_only: bool = False
    near_miss_only: bool = False
    select: tuple[str, ...] = ()  # finding codes to report exclusively
    ignore: tuple[str, ...] = ()  # finding codes to never report
    exclude_tests: bool = False
    constants: tuple[ConstantEntry, ...] = ()  # project-specific table entries
    source: Path | None = None  # the pyproject.toml the config came from

    def scan_options(self, find_sequences: bool = True) -> ScanOptions:
        allowed_codes, error = resolve_allowed_codes(
            self.select, self.ignore, self.truncation_only, self.near_miss_only
        )
        if error:
            raise ConfigError(error)
        return ScanOptions(
            min_surplus=DEFAULT_MIN_SURPLUS if self.min_surplus is None else self.min_surplus,
            min_digits=MIN_DIGITS if self.min_digits is None else self.min_digits,
            allowed_codes=allowed_codes,
            extra_entries=self.constants,
            find_sequences=find_sequences,
        )

    def excludes(self, file: Path) -> bool:
        """Whether an `exclude` glob matches the file, or a directory it is in.

        Paths are taken relative to the pyproject.toml, so that a pattern means
        the same wherever the linter is started from.
        """
        if not self.exclude:
            return False
        paths = [file]
        if self.source is not None:
            try:
                relative = file.resolve().relative_to(self.source.parent.resolve())
                paths = [relative, *relative.parents[:-1]]
            except ValueError:
                pass  # a file outside the project
        return any(
            fnmatch(path.as_posix(), pattern) or fnmatch(path.as_posix(), f"*/{pattern}")
            for path in paths
            for pattern in (raw.rstrip("/") for raw in self.exclude)
        )


class _Section:
    """Typed access to [tool.exact], with errors that name the setting."""

    def __init__(self, values: dict[str, Any], source: Path) -> None:
        self.source = source
        # accept both snake_case and kebab-case keys
        self.values = {key.replace("-", "_"): value for key, value in values.items()}

    def error(self, message: str) -> ConfigError:
        return ConfigError(f"{self.source}: [tool.exact] {message}")

    def reject_unknown(self, known: tuple[str, ...]) -> None:
        for key in self.values:
            if key not in known:
                close = difflib.get_close_matches(key, known, n=1)
                hint = f"; did you mean {close[0]!r}?" if close else ""
                raise self.error(f"has no setting {key!r}{hint}")

    def number(self, key: str) -> float | None:
        value = self.values.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
            raise self.error(f"{key} must be a number, not {value!r}")
        return float(value)

    def positive_integer(self, key: str) -> int | None:
        value = self.values.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise self.error(f"{key} must be a whole number of at least 1, not {value!r}")
        return value

    def boolean(self, key: str) -> bool:
        value = self.values.get(key, False)
        if not isinstance(value, bool):
            raise self.error(f"{key} must be true or false, not {value!r}")
        return value

    def strings(self, key: str) -> tuple[str, ...]:
        value = self.values.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise self.error(f"{key} must be a list of strings, not {value!r}")
        return tuple(value)

    def codes(self, key: str) -> tuple[str, ...]:
        codes = self.strings(key)
        for code in codes:
            if code not in CODES:
                raise self.error(
                    f"{key} has unknown finding code {code!r} (choices: {', '.join(CODES)})"
                )
        return codes

    def constants(self) -> tuple[ConstantEntry, ...]:
        """[tool.exact.constants] maps a name to {value, suggestion, note}."""
        table = self.values.get("constants", {})
        if not isinstance(table, dict):
            raise self.error(f"constants must be a table, not {table!r}")
        return tuple(self._constant(name, spec) for name, spec in table.items())

    def _constant(self, name: str, spec: Any) -> ConstantEntry:
        where = f"constants.{name}"
        if not isinstance(spec, dict) or "value" not in spec:
            raise self.error(f'{where} must look like {{ value = "1.234567", suggestion = "NAME" }}')
        for key, value in spec.items():
            if key not in ("value", "suggestion", "note"):
                raise self.error(f"{where} has no setting {key!r}")
            if key != "value" and not isinstance(value, str):
                raise self.error(f"{where}.{key} must be a string, not {value!r}")
        raw = spec["value"]
        try:
            value = math.nan if isinstance(raw, bool) else float(raw)
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value) or value == 0:
            raise self.error(f"{where}.value must be a nonzero number, not {raw!r}")
        return ConstantEntry(
            form=name,
            suggestion=spec.get("suggestion", name),
            note=spec.get("note", "project constant"),
            decimal=str(raw).strip().replace("_", ""),
        )


_SETTINGS = (
    "min_surplus",
    "min_digits",
    "exclude",
    "truncation_only",
    "near_miss_only",
    "select",
    "ignore",
    "exclude_tests",
    "constants",
)


def load_config(start: Path) -> Config:
    """The configuration that applies to `start`, a file or directory.

    Raises ConfigError if there is one but it makes no sense.
    """
    start = start.resolve()
    if not start.is_dir():
        start = start.parent
    for directory in (start, *start.parents):
        pyproject = directory / "pyproject.toml"
        if not pyproject.is_file():
            continue
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as error:
            raise ConfigError(f"{pyproject}: cannot read file: {error}") from error
        except tomllib.TOMLDecodeError as error:
            raise ConfigError(f"{pyproject}: invalid TOML: {error}") from error
        tool = data.get("tool")
        values = tool.get("exact") if isinstance(tool, dict) else None
        if values is None:
            continue
        if not isinstance(values, dict):
            raise ConfigError(f"{pyproject}: [tool.exact] must be a table, not {values!r}")
        section = _Section(values, pyproject)
        section.reject_unknown(_SETTINGS)
        return Config(
            min_surplus=section.number("min_surplus"),
            min_digits=section.positive_integer("min_digits"),
            exclude=section.strings("exclude"),
            truncation_only=section.boolean("truncation_only"),
            near_miss_only=section.boolean("near_miss_only"),
            select=section.codes("select"),
            ignore=section.codes("ignore"),
            exclude_tests=section.boolean("exclude_tests"),
            constants=section.constants(),
            source=pyproject,
        )
    return Config()
