"""Model tables: TOML files beside the provider code, checked against their row types when loaded.

A file holds tables of shared values (`[defaults]`) and one `[models.<id>]` table per model. Each is checked
against the row's TypedDict: a wrong type or an unknown key (the TypedDicts forbid extras) fails at import.
"""

import tomllib
from pathlib import Path
from typing import cast

from pydantic import TypeAdapter

from web.jsonutil import as_object
from web.types import JsonValue


def _read(path: Path) -> dict[str, JsonValue]:
    with path.open("rb") as f:
        return cast("dict[str, JsonValue]", tomllib.load(f))  # the tables hold only strings, numbers, lists, tables


def load_rows[R](path: Path, row: type[R]) -> dict[str, R]:
    """The file's `[models.<id>]` rows, in file order."""
    adapter = TypeAdapter(row)
    return {key: adapter.validate_python(value) for key, value in as_object(_read(path).get("models")).items()}


def load_defaults[R](path: Path, row: type[R], table: str = "defaults") -> R:
    """One table of shared values (`[defaults]` unless named) that rows are layered over."""
    return TypeAdapter(row).validate_python(as_object(_read(path).get(table)))
