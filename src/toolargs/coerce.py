"""Repair the mistakes language models make in tool arguments, and nothing more.

Every repair is listed in `Result.changes`. A value that already satisfies the schema is never
touched (except that `fill_defaults`, which is off by default, adds missing defaults). A repair is made only when it is unambiguous: `"5"` for an integer, `"true"` for a
boolean, a JSON string for an object, `"red "` for the enum member `"Red"`, `null` for an optional
field, a lone value for a list. `"1,000"` is not turned into a number (it could be 1 or 1000),
`"yes"` is not turned into `true` unless asked for, and nothing is guessed from a field name.
"""

from __future__ import annotations

import copy
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .schema import Problem, SchemaError, _regex, equal, is_type, resolve, type_name, types_of, unsupported_keywords, validate

_INT = re.compile(r"^\s*[+-]?[0-9]+\s*$")
_INTFLOAT = re.compile(r"^\s*[+-]?[0-9]+\.0*\s*$")
_FLOAT = re.compile(r"^\s*[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\s*$")
_TRUE = {"true"}
_FALSE = {"false"}


@dataclass(frozen=True)
class Change:
    path: tuple
    rule: str
    before: Any
    after: Any

    @property
    def where(self) -> str:
        out = "$"
        for p in self.path:
            out += f"[{p}]" if isinstance(p, int) else f".{p}"
        return out

    def __str__(self) -> str:
        if self.rule.startswith("drop"):
            return f"{self.where}: {self.rule}: removed {json.dumps(self.before, ensure_ascii=False)}"
        return f"{self.where}: {self.rule}: {json.dumps(self.before, ensure_ascii=False)} -> {json.dumps(self.after, ensure_ascii=False)}"


@dataclass
class Options:
    loose_booleans: bool = False  # also "yes"/"no"/"1"/"0" and the numbers 1 and 0
    drop_extra: bool = True  # remove properties the schema forbids (additionalProperties: false)
    fill_defaults: bool = False  # add missing optional properties that have a "default"
    number_to_string: bool = True  # 42 -> "42" where a string is required


@dataclass
class Result:
    value: Any
    changes: list[Change] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)  # what is still wrong after repair
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def check(arguments: Any, schema: Any, options: Options | None = None, repair: bool = True) -> Result:
    """Validate `arguments`; with repair=True fix what can be fixed safely first. The input is not modified."""
    opts = options or Options()
    root = schema
    warnings = []
    uk = unsupported_keywords(schema)
    if uk:
        warnings.append("these schema keywords are not checked: " + ", ".join(sorted(uk)))
    value = copy.deepcopy(arguments)
    changes: list[Change] = []
    if repair:
        value = _fix(value, schema, root, (), changes, opts, 0)
    return Result(value, changes, validate(value, schema, root), warnings)


def _fix(v: Any, s: Any, root: dict, path: tuple, ch: list[Change], o: Options, depth: int) -> Any:
    if not isinstance(s, dict) or depth > 32:
        return v
    if not validate(v, s, root, path) and not (o.fill_defaults and isinstance(v, (dict, list))):
        return v  # already fine (defaults are the one thing added even to a valid value)
    if "$ref" in s:
        target = resolve(s["$ref"], root)
        merged = {k: x for k, x in s.items() if k != "$ref"}
        v = _fix(v, target, root, path, ch, o, depth + 1)
        if not merged:
            return v
        s = merged
        if not validate(v, s, root, path):
            return v
    for sub in s.get("allOf", []) if isinstance(s.get("allOf"), list) else []:
        v = _fix(v, sub, root, path, ch, o, depth + 1)
    for kw in ("anyOf", "oneOf"):
        subs = s.get(kw)
        if isinstance(subs, list) and subs:
            best = None
            for sub in subs:
                trial: list[Change] = []
                cand = _fix(copy.deepcopy(v), sub, root, path, trial, o, depth + 1)
                n = len(validate(cand, sub, root, path))
                if best is None or n < best[0]:
                    best = (n, cand, trial)
                if n == 0:
                    break
            if best and best[0] == 0:
                ch.extend(best[2])
                v = best[1]
    ts = types_of(s)
    if ts and not any(is_type(v, t) for t in ts):
        for t in ts:
            new, rule = _convert(v, t, s, o)
            if rule:
                ch.append(Change(path, rule, v, new))
                v = new
                break
    if isinstance(v, dict):
        v = _fix_object(v, s, root, path, ch, o, depth)
    elif isinstance(v, list):
        prefix = s.get("prefixItems") if isinstance(s.get("prefixItems"), list) else []
        items = s.get("items")
        v = [_fix(x, prefix[i], root, path + (i,), ch, o, depth + 1) if i < len(prefix)
             else _fix(x, items, root, path + (i,), ch, o, depth + 1) if isinstance(items, dict) else x
             for i, x in enumerate(v)]
    if "enum" in s and isinstance(s["enum"], list) and not any(equal(v, e) for e in s["enum"]):
        new = _enum_match(v, s["enum"])
        if new is not _NO:
            ch.append(Change(path, "enum-spelling", v, new))
            v = new
    return v


_NO = object()


def _convert(v: Any, t: str, s: dict, o: Options) -> tuple[Any, str | None]:
    if isinstance(v, str):
        try:
            if t == "integer":
                if _INT.match(v):
                    return int(v), "string-to-integer"
                if _INTFLOAT.match(v):
                    f = float(v)
                    if math.isfinite(f):
                        return int(f), "string-to-integer"
            elif t == "number" and _FLOAT.match(v):
                f = float(v)
                if math.isfinite(f):
                    return (int(v) if _INT.match(v) else f), "string-to-number"
        except ValueError:  # e.g. a string of 5000 digits: Python refuses to turn it into an int
            return v, None
        if t == "boolean":
            low = v.strip().lower()
            if low in _TRUE or (o.loose_booleans and low in {"yes", "y", "1"}):
                return True, "string-to-boolean"
            if low in _FALSE or (o.loose_booleans and low in {"no", "n", "0"}):
                return False, "string-to-boolean"
        elif t == "null" and v.strip().lower() in {"null", "none"}:
            return None, "string-to-null"
        elif t in ("object", "array"):
            text = v.strip()
            if text[:1] == ("{" if t == "object" else "["):
                try:
                    parsed = json.loads(text)
                except ValueError:
                    return v, None
                if is_type(parsed, t):
                    return parsed, "json-string-to-" + t
            if t == "array":
                return [v], "wrap-in-array"
    elif isinstance(v, bool):
        if t == "array":
            return [v], "wrap-in-array"
    elif isinstance(v, (int, float)):
        if t == "boolean" and o.loose_booleans and v in (0, 1):
            return bool(v), "number-to-boolean"
        if t == "string" and o.number_to_string:
            return (repr(v) if isinstance(v, float) else str(v)), "number-to-string"
        if t == "array":
            return [v], "wrap-in-array"
    elif isinstance(v, dict):
        if t == "array":
            return [v], "wrap-in-array"
    elif isinstance(v, list):
        if len(v) == 1 and t not in ("array",) and not isinstance(v[0], (list, dict)) or (len(v) == 1 and t == "object" and isinstance(v[0], dict)):
            return v[0], "unwrap-single-item"
    return v, None


def _enum_match(v: Any, enum: list) -> Any:
    if not isinstance(v, str):
        return _NO
    key = _norm(v)
    hits = [e for e in enum if isinstance(e, str) and _norm(e) == key]
    return hits[0] if len(hits) == 1 else _NO


def _norm(x: str) -> str:
    return re.sub(r"[\s_\-]+", "", x.strip().casefold())


def _fix_object(v: dict, s: dict, root: dict, path: tuple, ch: list[Change], o: Options, depth: int) -> dict:
    props = s.get("properties") if isinstance(s.get("properties"), dict) else {}
    required = set(s.get("required", [])) if isinstance(s.get("required"), list) else set()
    pats = s.get("patternProperties") if isinstance(s.get("patternProperties"), dict) else {}
    compiled = [(rx, sub) for p, sub in pats.items() if (rx := _regex(p)) is not None]
    out: dict = {}
    for k, val in v.items():
        sub = props.get(k)
        by_pattern = [ps for rx, ps in compiled if rx.search(k)]
        if sub is None and len(by_pattern) == 1:
            sub = by_pattern[0]  # repair only when exactly one pattern applies
        known = k in props or bool(by_pattern)
        if sub is None and not known and isinstance(s.get("additionalProperties"), dict):
            sub = s["additionalProperties"]
        if not known and s.get("additionalProperties") is False and o.drop_extra:
            ch.append(Change(path + (k,), "drop-unknown-property", val, None))
            continue
        if val is None and k in props and k not in required and not _accepts_null(props[k], root):
            ch.append(Change(path + (k,), "drop-null", None, None))
            continue
        out[k] = _fix(val, sub, root, path + (k,), ch, o, depth + 1) if sub is not None else val
    if o.fill_defaults:
        for k, sub in props.items():
            if k not in out and isinstance(sub, dict) and "default" in sub:
                ch.append(Change(path + (k,), "fill-default", None, sub["default"]))
                out[k] = copy.deepcopy(sub["default"])
    return out


def _accepts_null(sub: Any, root: dict) -> bool:
    return not validate(None, sub, root)
