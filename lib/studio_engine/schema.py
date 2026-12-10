"""Minimal, dependency-free JSON Schema validator (draft 2020-12 subset).

Supported keywords: type, enum, const, required, properties,
additionalProperties, items, minItems, maxItems, uniqueItems, minLength,
maxLength, pattern, minimum, maximum, exclusiveMinimum, exclusiveMaximum,
anyOf, oneOf, allOf, $ref (local "#/$defs/..." and "<file>.schema.json[#/...]").
Unsupported keywords are ignored; tests cross-check against `jsonschema`.
"""
from __future__ import annotations

import re
from typing import Any

from .util import PLUGIN_ROOT, StudioError, read_json

SCHEMA_DIR = PLUGIN_ROOT / "schemas"
_cache: dict[str, dict] = {}

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def load_schema(name: str) -> dict:
    if name not in _cache:
        fn = name if name.endswith(".json") else f"{name}.schema.json"
        _cache[name] = read_json(SCHEMA_DIR / fn)
    return _cache[name]


def _resolve(ref: str, root: dict) -> tuple[dict, dict]:
    file, _, frag = ref.partition("#")
    doc = load_schema(file) if file else root
    node = doc
    for part in [p for p in frag.split("/") if p]:
        node = node[part]
    return node, doc


def _validate(v: Any, s: Any, root: dict, path: str, errs: list[str]) -> None:
    if s is True or s is None:
        return
    if s is False:
        errs.append(f"{path}: not allowed")
        return
    if "$ref" in s:
        node, doc = _resolve(s["$ref"], root)
        _validate(v, node, doc, path, errs)
    t = s.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_TYPES[x](v) for x in types):
            errs.append(f"{path}: expected {'/'.join(types)}, got {type(v).__name__}")
            return
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} not one of {s['enum']}")
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: must equal {s['const']!r}")
    if isinstance(v, str):
        if "minLength" in s and len(v) < s["minLength"]:
            errs.append(f"{path}: shorter than {s['minLength']}")
        if "maxLength" in s and len(v) > s["maxLength"]:
            errs.append(f"{path}: longer than {s['maxLength']}")
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{path}: does not match {s['pattern']}")
    if _TYPES["number"](v):
        if "minimum" in s and v < s["minimum"]:
            errs.append(f"{path}: < minimum {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            errs.append(f"{path}: > maximum {s['maximum']}")
        if "exclusiveMinimum" in s and v <= s["exclusiveMinimum"]:
            errs.append(f"{path}: must be > {s['exclusiveMinimum']}")
        if "exclusiveMaximum" in s and v >= s["exclusiveMaximum"]:
            errs.append(f"{path}: must be < {s['exclusiveMaximum']}")
    if isinstance(v, dict):
        for k in s.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing required '{k}'")
        props = s.get("properties", {})
        for k, sub in props.items():
            if k in v:
                _validate(v[k], sub, root, f"{path}.{k}", errs)
        ap = s.get("additionalProperties", True)
        for k in v:
            if k not in props:
                if ap is False:
                    errs.append(f"{path}: unexpected property '{k}'")
                elif isinstance(ap, dict):
                    _validate(v[k], ap, root, f"{path}.{k}", errs)
    if isinstance(v, list):
        if "minItems" in s and len(v) < s["minItems"]:
            errs.append(f"{path}: fewer than {s['minItems']} items")
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append(f"{path}: more than {s['maxItems']} items")
        if s.get("uniqueItems"):
            seen = []
            for x in v:
                if x in seen:
                    errs.append(f"{path}: duplicate item {x!r}")
                    break
                seen.append(x)
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v):
                _validate(x, s["items"], root, f"{path}[{i}]", errs)
    for sub in s.get("allOf", []):
        _validate(v, sub, root, path, errs)
    for key in ("anyOf", "oneOf"):
        if key in s:
            ok = 0
            for sub in s[key]:
                e: list[str] = []
                _validate(v, sub, root, path, e)
                ok += not e
            if (key == "anyOf" and ok == 0) or (key == "oneOf" and ok != 1):
                errs.append(f"{path}: does not satisfy {key}")


def validate(value: Any, schema: str | dict) -> list[str]:
    root = load_schema(schema) if isinstance(schema, str) else schema
    errs: list[str] = []
    _validate(value, root, root, "$", errs)
    return errs


def require_valid(value: Any, schema: str | dict, what: str = "document") -> None:
    errs = validate(value, schema)
    if errs:
        raise StudioError("SCHEMA_INVALID", f"{what} failed validation ({len(errs)} errors)", errors=errs[:50])
