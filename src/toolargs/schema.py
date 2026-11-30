"""A validator for the part of JSON Schema that tool-call arguments use.

Supported: type (incl. lists and OpenAPI `nullable`), enum, const, properties, required,
additionalProperties (bool or schema), patternProperties, propertyNames, minProperties,
maxProperties, dependentRequired, dependentSchemas, items, prefixItems, contains (with
minContains / maxContains), minItems, maxItems, uniqueItems, minLength, maxLength, pattern,
minimum, maximum, exclusiveMinimum, exclusiveMaximum, multipleOf, anyOf, oneOf, allOf, not,
if / then / else, and local `$ref` (`#/$defs/x`, `#/definitions/x`, `#`).

Keywords that change what is valid but are not supported (unevaluated*, $dynamicRef, the
pre-2019 `dependencies` and array-form `items` / `additionalItems`, ...) are listed in
`unsupported_keywords(schema)`; the validator ignores them, as JSON Schema says to do with
keywords it does not know, so it can accept what a full validator would reject.
"""

from __future__ import annotations

import math
import re
from urllib.parse import unquote
from dataclasses import dataclass
from typing import Any

UNSUPPORTED = frozenset({
    "dependencies", "unevaluatedProperties", "unevaluatedItems", "$dynamicRef", "$recursiveRef", "additionalItems",
    "contentSchema",
})
SUBSCHEMA_KEYS = ("items", "additionalProperties", "not", "if", "then", "else", "contains", "propertyNames")
SUBSCHEMA_LISTS = ("anyOf", "oneOf", "allOf", "prefixItems")
SUBSCHEMA_MAPS = ("properties", "$defs", "definitions", "patternProperties", "dependentSchemas")


class SchemaError(Exception):
    pass


@dataclass(frozen=True)
class Problem:
    path: tuple  # keys and indexes from the arguments object
    keyword: str  # the schema keyword that failed
    message: str
    expected: Any = None  # for enum / type: what would have been accepted

    @property
    def where(self) -> str:
        out = "$"
        for p in self.path:
            out += f"[{p}]" if isinstance(p, int) else f".{p}"
        return out


def type_name(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return type(v).__name__


def is_type(v: Any, t: str) -> bool:
    if t == "string":
        return isinstance(v, str)
    if t == "integer":
        return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer())
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "boolean":
        return isinstance(v, bool)
    if t == "null":
        return v is None
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    return False


def equal(a: Any, b: Any) -> bool:
    """JSON equality: 1 == 1.0, but true != 1; objects and arrays compared deeply."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def types_of(schema: dict) -> list[str]:
    t = schema.get("type")
    out = [t] if isinstance(t, str) else list(t) if isinstance(t, list) else []
    if any(not isinstance(x, str) for x in out) or (t is not None and not out and not isinstance(t, list)):
        raise SchemaError(f"type must be a string or a list of strings, got {t!r}")
    if schema.get("nullable") is True and out and "null" not in out:
        out.append("null")
    return out


def resolve(ref: str, root: dict) -> Any:
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        raise SchemaError(f"only local references are supported, got {ref!r}")
    node: Any = root
    for part in unquote(ref[2:]).split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            raise SchemaError(f"cannot resolve {ref!r}")
    return node


def unsupported_keywords(schema: Any, _seen=None) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        if isinstance(schema.get("pattern"), str):
            try:
                re.compile(schema["pattern"])
            except re.error:
                found.add("pattern (not a Python regular expression)")
        for k, v in schema.items():
            if k in UNSUPPORTED:
                found.add(k)
            if k == "items" and isinstance(v, list):
                found.add("items (array form, before draft 2020-12)")
            if k == "patternProperties" and isinstance(v, dict):
                for pat in v:
                    if _regex(pat) is None:
                        found.add("patternProperties (not a Python regular expression)")
            if k in SUBSCHEMA_MAPS and isinstance(v, dict):
                for sub in v.values():
                    found |= unsupported_keywords(sub)
            elif k in SUBSCHEMA_KEYS and isinstance(v, dict):
                found |= unsupported_keywords(v)
            elif k in SUBSCHEMA_LISTS and isinstance(v, list):
                for sub in v:
                    found |= unsupported_keywords(sub)
    return found


def _regex(pattern: str):
    try:
        return re.compile(pattern)
    except (re.error, TypeError):
        return None


def _count(schema: dict, key: str) -> int | None:
    v = schema.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and not v.is_integer()):
        return None
    return int(v)


def validate(instance: Any, schema: Any, root: dict | None = None, path: tuple = (), _depth: int = 0) -> list[Problem]:
    """Every problem found, not just the first."""
    if schema is True or schema is None:
        return []
    if schema is False:
        return [Problem(path, "false", "no value is allowed here")]
    if not isinstance(schema, dict):
        raise SchemaError(f"a schema must be an object or a boolean, got {type_name(schema)}")
    root = root if root is not None else schema
    if _depth > 64:
        raise SchemaError("schema is nested or recursive beyond 64 levels")
    out: list[Problem] = []
    if "$ref" in schema:
        out += validate(instance, resolve(schema["$ref"], root), root, path, _depth + 1)
    ts = types_of(schema)
    if ts and not any(is_type(instance, t) for t in ts):
        out.append(Problem(path, "type", f"expected {' or '.join(ts)}, got {type_name(instance)} {_short(instance)}", ts))
        return out  # constraints below only make sense for the right type
    if "enum" in schema and isinstance(schema["enum"], list) and not any(equal(instance, e) for e in schema["enum"]):
        out.append(Problem(path, "enum", f"{_short(instance)} is not one of {_short(schema['enum'])}", schema["enum"]))
    if "const" in schema and not equal(instance, schema["const"]):
        out.append(Problem(path, "const", f"must be exactly {_short(schema['const'])}", [schema["const"]]))
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            out.append(Problem(path, "minLength", f"too short: {len(instance)} characters, at least {schema['minLength']} needed"))
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            out.append(Problem(path, "maxLength", f"too long: {len(instance)} characters, at most {schema['maxLength']} allowed"))
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], instance) is None:
                    out.append(Problem(path, "pattern", f"does not match the pattern {schema['pattern']!r}"))
            except re.error:
                pass  # an ECMAScript-only pattern such as \\p{L}: not checked (unsupported_keywords reports it)
    if is_type(instance, "number") and not isinstance(instance, bool):
        for kw, bad, text in (("minimum", lambda v, m: v < m, "at least"), ("maximum", lambda v, m: v > m, "at most"),
                              ("exclusiveMinimum", lambda v, m: v <= m, "more than"), ("exclusiveMaximum", lambda v, m: v >= m, "less than")):
            if kw in schema and isinstance(schema[kw], (int, float)) and not isinstance(schema[kw], bool) and bad(instance, schema[kw]):
                out.append(Problem(path, kw, f"{_short(instance)} is not {text} {schema[kw]}"))
        m = schema.get("multipleOf")
        if isinstance(m, (int, float)) and not isinstance(m, bool) and m > 0 and not _multiple(instance, m):
            out.append(Problem(path, "multipleOf", f"{_short(instance)} is not a multiple of {m}"))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            out.append(Problem(path, "minItems", f"{len(instance)} items, at least {schema['minItems']} needed"))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            out.append(Problem(path, "maxItems", f"{len(instance)} items, at most {schema['maxItems']} allowed"))
        if schema.get("uniqueItems") is True and any(equal(instance[i], instance[j]) for i in range(len(instance)) for j in range(i + 1, len(instance))):
            out.append(Problem(path, "uniqueItems", "items must all be different"))
        prefix = schema.get("prefixItems") if isinstance(schema.get("prefixItems"), list) else []
        for i, (item, sub) in enumerate(zip(instance, prefix)):
            out += validate(item, sub, root, path + (i,), _depth + 1)
        items = schema.get("items")
        if isinstance(items, (dict, bool)):
            for i, item in enumerate(instance[len(prefix):], start=len(prefix)):
                out += validate(item, items, root, path + (i,), _depth + 1)
        if "contains" in schema and isinstance(schema["contains"], (dict, bool)):
            hits = sum(1 for item in instance if not validate(item, schema["contains"], root, path, _depth + 1))
            lo = _count(schema, "minContains")
            lo = 1 if lo is None else lo
            hi = _count(schema, "maxContains")
            if hits < lo:
                out.append(Problem(path, "contains", f"{hits} item(s) match the required shape, at least {lo} needed"))
            if hi is not None and hits > hi:
                out.append(Problem(path, "maxContains", f"{hits} items match the shape, at most {hi} allowed"))
    if isinstance(instance, dict):
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        for name in schema.get("required", []) if isinstance(schema.get("required"), list) else []:
            if name not in instance:
                out.append(Problem(path + (name,), "required", f"missing required property '{name}'", [name]))
        for name, sub in props.items():
            if name in instance:
                out += validate(instance[name], sub, root, path + (name,), _depth + 1)
        pats = schema.get("patternProperties") if isinstance(schema.get("patternProperties"), dict) else {}
        compiled = [(rx, sub) for p, sub in pats.items() if (rx := _regex(p)) is not None]
        matched: set = set()
        for name in instance:
            for rx, sub in compiled:
                if rx.search(name):
                    matched.add(name)
                    out += validate(instance[name], sub, root, path + (name,), _depth + 1)
        if "propertyNames" in schema and isinstance(schema["propertyNames"], (dict, bool)):
            for name in instance:
                if validate(name, schema["propertyNames"], root, path, _depth + 1):
                    out.append(Problem(path + (name,), "propertyNames", f"property name '{name}' is not allowed"))
        lo, hi = _count(schema, "minProperties"), _count(schema, "maxProperties")
        if lo is not None and len(instance) < lo:
            out.append(Problem(path, "minProperties", f"{len(instance)} properties, at least {lo} needed"))
        if hi is not None and len(instance) > hi:
            out.append(Problem(path, "maxProperties", f"{len(instance)} properties, at most {hi} allowed"))
        dreq = schema.get("dependentRequired") if isinstance(schema.get("dependentRequired"), dict) else {}
        for trigger, needed in dreq.items():
            if trigger in instance and isinstance(needed, list):
                for name in needed:
                    if name not in instance:
                        out.append(Problem(path + (name,), "dependentRequired",
                                           f"missing property '{name}', required when '{trigger}' is given", [name]))
        dsch = schema.get("dependentSchemas") if isinstance(schema.get("dependentSchemas"), dict) else {}
        for trigger, sub in dsch.items():
            if trigger in instance:
                out += validate(instance, sub, root, path, _depth + 1)
        ap = schema.get("additionalProperties", True)
        for name in instance:
            if name in props or name in matched:
                continue
            if ap is False:
                out.append(Problem(path + (name,), "additionalProperties", f"unexpected property '{name}'", sorted(props)))
            elif isinstance(ap, dict):
                out += validate(instance[name], ap, root, path + (name,), _depth + 1)
    for kw in ("allOf",):
        subs = schema.get(kw)
        if isinstance(subs, list):
            for sub in subs:
                out += validate(instance, sub, root, path, _depth + 1)
    subs = schema.get("anyOf")
    if isinstance(subs, list) and subs:
        results = [validate(instance, s, root, path, _depth + 1) for s in subs]
        if all(results):
            best = min(results, key=len)
            out.append(Problem(path, "anyOf", f"matches none of the {len(subs)} allowed shapes; closest: " + "; ".join(p.message for p in best[:2])))
    subs = schema.get("oneOf")
    if isinstance(subs, list) and subs:
        results = [validate(instance, s, root, path, _depth + 1) for s in subs]
        n = sum(1 for r in results if not r)
        if n == 0:
            best = min(results, key=len)
            out.append(Problem(path, "oneOf", f"matches none of the {len(subs)} allowed shapes; closest: " + "; ".join(p.message for p in best[:2])))
        elif n > 1:
            out.append(Problem(path, "oneOf", f"matches {n} of the allowed shapes, it must match exactly one"))
    if "not" in schema and not validate(instance, schema["not"], root, path, _depth + 1):
        out.append(Problem(path, "not", "matches a shape that is not allowed"))
    if "if" in schema and isinstance(schema["if"], (dict, bool)):
        branch = "then" if not validate(instance, schema["if"], root, path, _depth + 1) else "else"
        if isinstance(schema.get(branch), (dict, bool)):
            out += validate(instance, schema[branch], root, path, _depth + 1)
    return out


def _multiple(v: float, m: float) -> bool:
    if isinstance(v, int) and isinstance(m, int):
        return v % m == 0
    try:
        q = v / m
        return q == int(q)
    except OverflowError:  # the float quotient is too large: decide exactly
        from fractions import Fraction
        return (Fraction(v) / Fraction(m)).denominator == 1
    except (ValueError, ZeroDivisionError):  # inf or nan
        return False


def _short(v: Any, limit: int = 60) -> str:
    import json
    try:
        s = json.dumps(v, ensure_ascii=False)
    except (TypeError, ValueError):
        s = repr(v)
    return s if len(s) <= limit else s[: limit - 3] + "..."
