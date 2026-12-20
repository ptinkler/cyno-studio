"""Walking Pollo's OpenAPI spec: follow $refs, flatten an input's request shapes, read an enum."""

from __future__ import annotations

from typing import TYPE_CHECKING

from web.jsonutil import as_list, as_object, as_objects, as_str

if TYPE_CHECKING:
    from web.types import JsonValue

type Spec = dict[str, JsonValue]


def input_schema(spec: Spec, op: Spec) -> Spec:
    """A POST operation's `input` schema."""
    content = as_object(as_object(op.get("requestBody")).get("content"))
    body = resolve(spec, as_object(as_object(content.get("application/json")).get("schema")))
    return resolve(spec, as_object(as_object(body.get("properties")).get("input")))


def resolve(spec: Spec, node: Spec) -> Spec:
    """Follow a single $ref (one level is enough for these schemas)."""
    ref = as_str(node.get("$ref"))
    if not ref:
        return node
    cur = spec
    for part in ref.lstrip("#/").split("/"):
        cur = as_object(cur.get(part))
    return cur


def enum(schema: Spec, prop: str) -> list[str] | None:
    """A property's `enum` values (the string ones), or None when it declares none."""
    raw = as_object(as_object(schema.get("properties")).get(prop)).get("enum")
    if raw is None:
        return None
    return [s for item in as_list(raw) if (s := as_str(item)) is not None]


def branches(spec: Spec, schema: Spec) -> list[Spec]:
    """The request shapes of an `input` schema, nested oneOf/anyOf flattened."""
    schema = resolve(spec, schema)
    nested = [*as_objects(schema.get("oneOf")), *as_objects(schema.get("anyOf"))]
    if not nested:
        return [schema]
    return [b for n in nested for b in branches(spec, n)]
