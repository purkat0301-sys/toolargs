"""Run the validator over the official JSON-Schema-Test-Suite (an independent set of labelled cases).

Each case in the suite is a schema, an instance and whether the instance is valid. Groups whose schema
uses a keyword this package does not support (or a non-local $ref, $id, $anchor, ...) are skipped
and counted; the rest are run. The suite is kept outside the repository (MIT licence) and never copied.

usage: python eval/suite.py /path/to/JSON-Schema-Test-Suite/validation/tests
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolargs import SchemaError, validate  # noqa: E402
from toolargs.schema import UNSUPPORTED  # noqa: E402

FILES = ["type", "enum", "const", "properties", "required", "additionalProperties", "items", "minItems", "maxItems",
         "uniqueItems", "minLength", "maxLength", "pattern", "minimum", "maximum", "multipleOf", "anyOf", "oneOf",
         "allOf", "not", "boolean_schema", "ref", "infinite-loop-detection", "default",
         # added in 0.2.0
         "prefixItems", "patternProperties", "if-then-else", "dependentRequired", "dependentSchemas", "propertyNames",
         "minProperties", "maxProperties", "contains", "minContains", "maxContains"]
BLOCK = UNSUPPORTED | {"$id", "$anchor", "$dynamicAnchor", "$dynamicRef", "$vocabulary", "$comment_", "format_"}


def keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from keys(v)


def uses_remote_ref(node) -> bool:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str) and not v.startswith("#"):
                return True
            if uses_remote_ref(v):
                return True
    elif isinstance(node, list):
        return any(uses_remote_ref(v) for v in node)
    return False


def compatible(spec: str | None, version: int = 2020) -> bool:
    """The suite's own pseudocode (validation/README.md) for the `compatibility` field."""
    if not spec:
        return True
    ok = True
    for part in spec.split(","):
        part = part.strip()
        if part.startswith("<="):
            op, v = "<=", int(part[2:])
        elif part.startswith("="):
            op, v = "=", int(part[1:])
        else:
            op, v = "", int(part)
        ok = version >= v if op == "" else version <= v if op == "<=" else version == v
        if version <= v:
            break
    return ok


def main() -> int:
    root = Path(sys.argv[1])
    ran = skipped = passed = older = 0
    case_pass = case_fail = 0
    why = Counter()
    fails = []
    per_file = {}
    for name in FILES:
        f = root / f"{name}.json"
        if not f.exists():
            continue
        fr = fs = fp = ff = 0
        data = json.loads(f.read_text())
        for group in data["tests"] if isinstance(data, dict) else data:
            if not compatible(group.get("compatibility")):
                older += 1
                continue
            if group.get("tags") or group.get("externalSchemas"):
                skipped += 1
                fs += 1
                why["format/external-schema tags"] += 1
                continue
            schema = group["schema"]
            ks = set(keys(schema)) & BLOCK
            # property names that happen to be keywords (e.g. "properties": {"if": ...}) are not keywords: only block real ones
            blocked = [k for k in ks if k in _real_keywords(schema)]
            if not blocked and _odd_type(schema):
                blocked = ["non-string type"]
            if blocked or uses_remote_ref(schema):
                skipped += 1
                fs += 1
                why[(blocked[0] if blocked else "remote $ref")] += 1
                continue
            ran += 1
            fr += 1
            for case in group["tests"]:
                try:
                    got = not validate(case["data"], schema)
                except SchemaError as e:
                    got = None
                    err = f"SchemaError: {e}"
                except RecursionError:
                    got, err = None, "RecursionError"
                if got is case["valid"]:
                    case_pass += 1
                    fp += 1
                else:
                    case_fail += 1
                    ff += 1
                    fails.append(f"{name}: {group['description']} / {case['description']}: expected valid={case['valid']}, got {got}")
        per_file[name] = (fr, fs, fp, ff)
    print(f"{'file':<24}{'groups run':>11}{'skipped':>9}{'cases ok':>10}{'cases wrong':>13}")
    for n, (a, b, c, d) in per_file.items():
        print(f"{n:<24}{a:>11}{b:>9}{c:>10}{d:>13}")
    print(f"\ngroups left out because they are for other drafts (compatibility field, version 2020): {older}")
    print(f"groups run: {ran}, skipped: {skipped}  (skipped because of: {dict(why.most_common())})")
    print(f"cases: {case_pass + case_fail}, agree with the suite: {case_pass}, disagree: {case_fail}")
    for x in fails[:40]:
        print("  DISAGREE", x)
    return 1 if case_fail else 0


def _odd_type(node) -> bool:
    if isinstance(node, dict):
        t = node.get("type")
        if t is not None and (not isinstance(t, (str, list)) or (isinstance(t, list) and any(not isinstance(x, str) for x in t))):
            return True
        return any(_odd_type(v) for k, v in node.items() if k not in ("enum", "const", "default", "examples"))
    if isinstance(node, list):
        return any(_odd_type(v) for v in node)
    return False


def _real_keywords(schema) -> set:
    """Keys that sit where a schema keyword would, not inside `properties`/`enum`/`const` data."""
    out = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                out.add(k)
                if k in ("properties", "$defs", "definitions", "dependentSchemas", "patternProperties"):
                    if isinstance(v, dict):
                        for sub in v.values():
                            walk(sub)
                elif k in ("enum", "const", "default", "examples"):
                    continue
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(schema)
    return out


if __name__ == "__main__":
    raise SystemExit(main())
