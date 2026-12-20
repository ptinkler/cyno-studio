"""Print the TOML rows for Venice text, image or edit models, to add them to web/providers/venice/tables/<kind>.toml.

A row is the model's /models record without its prices (those stay live). Reading /models is free. Review the rows
before adding them; a text model's `max_images` (how many images it takes in one request) is set by hand.

    VENICE_API_KEY=… PYTHONPATH=src/py uv run python -m scripts.venice_listed_rows text venice-uncensored
    VENICE_API_KEY=… PYTHONPATH=src/py uv run python -m scripts.venice_listed_rows image --all
"""

import json
import os
import sys
import tomllib
from typing import get_type_hints

from pydantic import TypeAdapter

from web.auth import keyctx
from web.jsonutil import as_list, as_object, as_objects, as_str, body_of
from web.providers.venice import client
from web.providers.venice.listed_models import Capabilities, Constraints, ListedModel
from web.types import JsonValue

KINDS = ("text", "image", "inpaint")


def _toml(value: JsonValue) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def _kept(values: dict[str, JsonValue], shape: type) -> list[str]:
    """The keys of `values` the row type has, as TOML lines (false flags left out)."""
    return [f"{k} = {_toml(v)}" for k, v in values.items() if k in get_type_hints(shape) and v is not False]


def row(raw: dict[str, JsonValue]) -> str:
    """A `[[models]]` entry for one /models record."""
    spec = as_object(raw.get("model_spec"))
    model_id = as_str(raw.get("id")) or ""
    lines = ["[[models]]", f"id = {_toml(model_id)}", f"name = {_toml(as_str(spec.get('name')) or model_id)}"]
    if isinstance(created := raw.get("created"), int):
        lines.append(f"created = {created}")
    context = spec.get("availableContextTokens") or raw.get("context_length")
    if isinstance(context, int):
        lines.append(f"context_length = {context}")
    if spec.get("uncensored") is True:
        lines.append("uncensored = true")
    if privacy := as_str(spec.get("privacy")):
        lines.append(f"privacy = {_toml(privacy)}")
    for table, shape in (("capabilities", Capabilities), ("constraints", Constraints)):
        if kept := _kept(as_object(spec.get(table)), shape):
            lines += [f"[models.{table}]", *kept]
    return "\n".join(lines) + "\n"


def _online(record: dict[str, JsonValue]) -> bool:
    return not as_object(record.get("model_spec")).get("offline")


def rows_of(listed: list[dict[str, JsonValue]]) -> tuple[ListedModel, ...]:
    """The rows the printer would write for these /models records, loaded back (test doubles use this)."""
    entries = as_list(tomllib.loads("\n".join(row(m) for m in listed if _online(m))).get("models"))
    adapter = TypeAdapter(ListedModel)
    return tuple(adapter.validate_python(entry) for entry in entries)


def listing(kind: str) -> list[dict[str, JsonValue]]:
    """Venice's online models of one kind, as listed."""
    data = as_object(body_of(client.request(client.Call("GET", "/models", params={"type": kind})))).get("data")
    return [m for m in as_objects(data) if _online(m)]


def main() -> None:
    """Print a row for each model named (every listed one with --all)."""
    kind, *ids = sys.argv[1:]
    if kind not in KINDS:
        sys.exit(f"The kind is one of {', '.join(KINDS)}")
    keyctx.set_keys({"venice": os.environ["VENICE_API_KEY"]})
    listed = {as_str(m.get("id")) or "": m for m in listing(kind)}
    wanted = list(listed) if ids == ["--all"] else ids
    if missing := [i for i in wanted if i not in listed]:
        sys.exit(f"Not in Venice's {kind} list: {', '.join(missing)}")
    sys.stdout.write("\n".join(row(listed[i]) for i in wanted))


if __name__ == "__main__":
    main()
