"""A small, dependency-free JSON Schema (draft 2020-12 subset) validator for the artifact contracts.

Supported keywords: type, enum, const, required, properties, additionalProperties (bool or schema), items, minItems,
maxItems, minLength, minimum, maximum, pattern, oneOf, anyOf, $ref (local "#/$defs/..." only), $defs.
That is all the contracts in rf/core/schemas/ use; an unknown keyword raises so a schema cannot silently stop checking.
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemas")
KNOWN = {"$schema", "$id", "$defs", "$ref", "title", "description", "type", "enum", "const", "required", "properties",
         "additionalProperties", "items", "minItems", "maxItems", "minLength", "minimum", "maximum", "pattern", "oneOf",
         "anyOf", "default", "examples"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def load(name):
    with open(os.path.join(HERE, f"{name}.schema.json"), encoding="utf-8") as f:
        return json.load(f)


def names():
    return sorted(f[:-len(".schema.json")] for f in os.listdir(HERE) if f.endswith(".schema.json"))


def _is(v, t):
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, TYPES[t])


def validate(data, schema, root=None, path="$"):
    """a list of error strings (empty = valid)"""
    root = root or schema
    errs = []
    unknown = set(schema) - KNOWN
    if unknown:
        raise ValueError(f"schema uses unsupported keywords {sorted(unknown)} at {path}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError(f"only local $defs refs are supported: {ref}")
        return validate(data, root["$defs"][ref[len("#/$defs/"):]], root, path)
    t = schema.get("type")
    if t:
        ts = t if isinstance(t, list) else [t]
        if not any(_is(data, x) for x in ts):
            return [f"{path}: expected {'/'.join(ts)}, got {type(data).__name__}"]
    if "const" in schema and data != schema["const"]:
        errs.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and data not in schema["enum"]:
        errs.append(f"{path}: {data!r} not one of {schema['enum']}")
    if isinstance(data, str):
        if len(data) < schema.get("minLength", 0):
            errs.append(f"{path}: shorter than {schema['minLength']} characters")
        if "pattern" in schema and not re.search(schema["pattern"], data):
            errs.append(f"{path}: {data!r} does not match {schema['pattern']}")
    if _is(data, "number"):
        if "minimum" in schema and data < schema["minimum"]:
            errs.append(f"{path}: {data} < {schema['minimum']}")
        if "maximum" in schema and data > schema["maximum"]:
            errs.append(f"{path}: {data} > {schema['maximum']}")
    if isinstance(data, dict):
        for k in schema.get("required", []):
            if k not in data:
                errs.append(f"{path}: missing required {k!r}")
        props = schema.get("properties", {})
        for k, v in data.items():
            if k in props:
                errs += validate(v, props[k], root, f"{path}.{k}")
            else:
                ap = schema.get("additionalProperties", True)
                if ap is False:
                    errs.append(f"{path}: unexpected property {k!r}")
                elif isinstance(ap, dict):
                    errs += validate(v, ap, root, f"{path}.{k}")
    if isinstance(data, list):
        if len(data) < schema.get("minItems", 0):
            errs.append(f"{path}: needs at least {schema['minItems']} item(s), has {len(data)}")
        if "maxItems" in schema and len(data) > schema["maxItems"]:
            errs.append(f"{path}: at most {schema['maxItems']} item(s), has {len(data)}")
        if "items" in schema:
            for i, v in enumerate(data):
                errs += validate(v, schema["items"], root, f"{path}[{i}]")
    for key in ("oneOf", "anyOf"):
        if key in schema:
            ok = [s for s in schema[key] if not validate(data, s, root, path)]
            if key == "oneOf" and len(ok) != 1 or key == "anyOf" and not ok:
                errs.append(f"{path}: matches {len(ok)} of the {key} alternatives")
    return errs


def check(name, data):
    return validate(data, load(name))
