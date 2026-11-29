"""Random schemas and instances: (A) agreement with `jsonschema` on valid / invalid, (B) what repair does.

(A) is judged by jsonschema (Draft 2020-12). (B) is judged partly by jsonschema (is the repaired value
valid?) and partly by MY OWN labels: I corrupt a valid instance in one known way, so the original is the
expected answer. Only plain schemas (objects, arrays, scalars, enums) are used in (B); with anyOf/oneOf a
"right" repair is not well defined.

usage: python eval/random_eval.py [N] [--seed S]
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from toolargs import Options, check, validate  # noqa: E402

WORDS = ["alpha", "beta", "gamma", "delta", "x", "42", "true", "Zürich", "", " pad ", "a-b", "Red", "red"]
KEYS = ["id", "name", "count", "tags", "opts", "mode", "limit", "flag", "city", "q"]


def leaf_schema(rng: random.Random) -> dict:
    k = rng.choice(["string", "string", "integer", "integer", "number", "boolean", "enum", "null"])
    if k == "string":
        s = {"type": "string"}
        if rng.random() < 0.3:
            s["minLength"] = rng.randint(0, 3)
        if rng.random() < 0.3:
            s["maxLength"] = rng.randint(3, 8)
        if rng.random() < 0.2:
            s["pattern"] = rng.choice(["^[a-z]+$", "^a", "[0-9]", "^\\S+$"])
        return s
    if k in ("integer", "number"):
        s = {"type": k}
        if rng.random() < 0.4:
            s["minimum"] = rng.randint(-5, 5)
        if rng.random() < 0.4:
            s["maximum"] = rng.randint(6, 60)
        if rng.random() < 0.15:
            s["exclusiveMinimum"] = rng.randint(-10, 0)
        if rng.random() < 0.15:
            s["multipleOf"] = rng.choice([2, 3, 5, 0.5])
        return s
    if k == "boolean":
        return {"type": "boolean"}
    if k == "null":
        return {"type": "null"}
    return {"type": "string", "enum": rng.sample(["fast", "deep", "very-deep", "Red", "blue", "x_y"], rng.randint(2, 4))}


def schema(rng: random.Random, depth: int = 0, plain: bool = False) -> dict:
    r = rng.random()
    if depth >= 3 or r < 0.35:
        s = leaf_schema(rng)
    elif r < 0.55:
        s = {"type": "array", "items": schema(rng, depth + 1, plain)}
        if rng.random() < 0.3:
            s["minItems"] = rng.randint(0, 2)
        if rng.random() < 0.3:
            s["maxItems"] = rng.randint(2, 4)
        if rng.random() < 0.15:
            s["uniqueItems"] = True
    elif r < 0.85 or plain:
        names = rng.sample(KEYS, rng.randint(1, 4))
        s = {"type": "object", "properties": {n: schema(rng, depth + 1, plain) for n in names}}
        req = [n for n in names if rng.random() < 0.5]
        if req:
            s["required"] = req
        if rng.random() < 0.5:
            s["additionalProperties"] = False
        elif not plain and rng.random() < 0.15:
            s["additionalProperties"] = leaf_schema(rng)
    else:
        kind = rng.choice(["anyOf", "oneOf", "allOf", "not", "type-list"])
        if kind == "not":
            s = {"not": leaf_schema(rng)}
        elif kind == "type-list":
            s = {"type": rng.sample(["string", "integer", "null", "boolean", "number"], 2)}
        else:
            s = {kind: [schema(rng, depth + 1, plain), schema(rng, depth + 1, plain)]}
    return s


def instance(rng: random.Random, s: dict, root: dict | None = None):
    """Mostly valid, sometimes not."""
    t = s.get("type")
    if "enum" in s:
        return rng.choice(s["enum"]) if rng.random() < 0.9 else rng.choice(WORDS)
    if isinstance(t, list):
        t = rng.choice(t)
    if t == "object":
        out = {}
        for n, sub in s.get("properties", {}).items():
            if n in s.get("required", []) and rng.random() < 0.95 or rng.random() < 0.5:
                out[n] = instance(rng, sub)
        if rng.random() < 0.15:
            out[rng.choice(["zzz", "extra"])] = rng.randint(0, 3)
        return out
    if t == "array":
        n = rng.randint(0, 4)
        return [instance(rng, s.get("items", {"type": "integer"})) for _ in range(n)]
    if t == "string":
        w = rng.choice(WORDS)
        return w if rng.random() < 0.9 else rng.randint(0, 5)
    if t == "integer":
        return rng.randint(-8, 70) if rng.random() < 0.95 else rng.choice([1.5, "7", None])
    if t == "number":
        return rng.choice([rng.randint(-8, 70), round(rng.uniform(-8, 70), 2)]) if rng.random() < 0.95 else rng.choice(["x", None])
    if t == "boolean":
        return rng.random() < 0.5 if rng.random() < 0.95 else rng.choice([0, "true"])
    if t == "null":
        return None if rng.random() < 0.9 else 0
    if "anyOf" in s or "oneOf" in s or "allOf" in s:
        sub = (s.get("anyOf") or s.get("oneOf") or s.get("allOf"))
        return instance(rng, rng.choice(sub))
    return rng.choice([None, 1, "a", [], {}, True, 2.5])


def run_agreement(rng: random.Random, n: int) -> Counter:
    c: Counter = Counter()
    bad = []
    for _ in range(n):
        s = schema(rng)
        inst = instance(rng, s)
        want = Draft202012Validator(s).is_valid(inst)
        got = not validate(inst, s)
        c["pairs"] += 1
        c["valid (jsonschema)"] += want
        if got != want:
            c["disagree"] += 1
            if len(bad) < 5:
                bad.append((s, inst, want))
    for s, i, w in bad:
        print("  DISAGREE", json.dumps(s)[:200], json.dumps(i)[:80], "jsonschema says", w)
    return c


# ---- repair (B) -----------------------------------------------------------------------------

def corrupt(rng: random.Random, v, s, path=()):
    """Return (corrupted copy, kind) or None. Each corruption has an unambiguous right answer: the original."""
    cands = []

    def walk(node, sub, p):
        t = sub.get("type")
        if "enum" in sub and isinstance(node, str):
            low = node.upper() if node.upper() != node else node.lower()
            if low != node and sum(1 for e in sub["enum"] if e.casefold().replace("-", "").replace("_", "") == node.casefold().replace("-", "").replace("_", "")) == 1:
                cands.append((p, "enum-case", low))
            return
        if t == "integer" and isinstance(node, int) and not isinstance(node, bool):
            cands.append((p, "int-as-string", str(node)))
        elif t == "number" and isinstance(node, (int, float)) and not isinstance(node, bool):
            cands.append((p, "number-as-string", repr(node)))
        elif t == "boolean" and isinstance(node, bool):
            cands.append((p, "bool-as-string", rng.choice(["true", "True", " TRUE "]) if node else rng.choice(["false", "False"])))
        elif t == "string" and isinstance(node, (str,)):
            pass
        elif t == "object" and isinstance(node, dict):
            if p:
                cands.append((p, "object-as-json-string", json.dumps(node)))
            props = sub.get("properties", {})
            for k, val in node.items():
                if k in props:
                    walk(val, props[k], p + (k,))
            for k in props:
                if k not in node and k not in sub.get("required", []):
                    cands.append((p + (k,), "optional-null", None))
            if sub.get("additionalProperties") is False:
                cands.append((p + ("zzz_extra",), "extra-key", 1))
        elif t == "array" and isinstance(node, list):
            if p and node:
                cands.append((p, "array-as-json-string", json.dumps(node)))
            if len(node) == 1 and not isinstance(node[0], (list, dict)) and sub.get("items", {}).get("type") in ("string", "integer", "number", "boolean") and p:
                cands.append((p, "lone-value", node[0]))
            for i, item in enumerate(node):
                walk(item, sub.get("items", {}), p + (i,))

    walk(v, s, path)
    # a non-string enum value changed to str would be a different corruption; skip those
    if not cands:
        return None
    p, kind, new = rng.choice(cands)
    out = copy.deepcopy(v)
    if not p:
        return None
    node = out
    for k in p[:-1]:
        node = node[k]
    node[p[-1]] = new
    return out, kind


def run_repair(rng: random.Random, n: int):
    stats: dict[str, Counter] = {}
    identity_ok = identity_n = 0
    sound = sound_n = 0
    wrong = []
    for _ in range(n):
        s = schema(rng, plain=True)
        base = instance(rng, s)
        if not Draft202012Validator(s).is_valid(base):
            continue
        # identity: a valid instance comes back unchanged
        r0 = check(base, s)
        identity_n += 1
        identity_ok += (r0.value == base and not r0.changes)
        c = corrupt(rng, base, s)
        if not c:
            continue
        bad, kind = c
        if Draft202012Validator(s).is_valid(bad) and kind != "extra-key":
            continue  # the corruption happened to be valid (e.g. "5" for a string): nothing to repair
        r = check(bad, s)
        st = stats.setdefault(kind, Counter())
        st["tried"] += 1
        jvalid = Draft202012Validator(s).is_valid(r.value)
        sound_n += 1
        sound += (jvalid == r.ok)
        if r.ok and r.value == base:
            st["recovered exactly"] += 1
        elif r.ok:
            st["valid but different from the original"] += 1
            if len(wrong) < 5:
                wrong.append((kind, json.dumps(base)[:70], json.dumps(bad)[:70], json.dumps(r.value)[:70]))
        else:
            st["left invalid"] += 1
    return stats, identity_ok, identity_n, sound, sound_n, wrong


JUNK = {"integer": ["1,000", "3.5", "five", "1e", "", "0x10", "12abc", "1 2", "٣", [], {}], "number": ["1,5", "abc", "", "1.2.3", "٣", [], {}],
        "boolean": ["yes", "no", "1", "0", "t", "maybe", "", 1, 0, [], {}], "enum": ["slow", "", 5, "fastest"]}


def run_junk(rng: random.Random, n: int):
    """Things that must NOT be repaired: values that only look repairable. Labels are mine."""
    tried = Counter()
    guessed = []
    for _ in range(n):
        s = schema(rng, plain=True)
        base = instance(rng, s)
        if not Draft202012Validator(s).is_valid(base):
            continue
        spots = []

        def walk(node, sub, p):
            t = sub.get("type")
            if "enum" in sub:
                spots.append((p, "enum"))
            elif t in ("integer", "number", "boolean"):
                spots.append((p, t))
            elif t == "object" and isinstance(node, dict):
                for k, v in node.items():
                    if k in sub.get("properties", {}):
                        walk(v, sub["properties"][k], p + (k,))
            elif t == "array" and isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, sub.get("items", {}), p + (i,))

        walk(base, s, ())
        spots = [x for x in spots if x[0]]
        if not spots:
            continue
        p, kind = rng.choice(spots)
        junk = rng.choice(JUNK[kind])
        bad = copy.deepcopy(base)
        node = bad
        for k in p[:-1]:
            node = node[k]
        node[p[-1]] = junk
        if Draft202012Validator(s).is_valid(bad):
            continue
        r = check(bad, s)
        tried[kind] += 1
        if r.ok:
            tried[kind + " repaired into something valid"] += 1
            if len(guessed) < 8:
                guessed.append((kind, json.dumps(junk), json.dumps(r.value)[:60], json.dumps(s)[:120]))
    return tried, guessed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("n", nargs="?", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    c = run_agreement(rng, a.n)
    print(f"(A) validator vs jsonschema: {c['pairs']} random schema/instance pairs ({c['valid (jsonschema)']} valid, {c['pairs'] - c['valid (jsonschema)']} invalid): disagreements {c['disagree']}")
    print()
    stats, iok, inn, sound, soundn, wrong = run_repair(random.Random(a.seed + 1), a.n)
    print(f"(B) repair on plain schemas. A valid instance comes back unchanged: {iok}/{inn}")
    print(f"    result.ok agrees with jsonschema on the repaired value: {sound}/{soundn}")
    print(f"    {'corruption (my labels)':<24}{'tried':>7}{'exact':>7}{'other-valid':>13}{'left invalid':>14}")
    for kind, st in sorted(stats.items()):
        print(f"    {kind:<24}{st['tried']:>7}{st['recovered exactly']:>7}{st['valid but different from the original']:>13}{st['left invalid']:>14}")
    for w in wrong:
        print("    DIFFERENT", w)
    tried, guessed = run_junk(random.Random(a.seed + 2), a.n)
    print()
    print("(C) values that only look repairable (\"1,000\", \"yes\", 1 for a boolean, \"3.5\" for an integer, a wrong enum word, ...): they must stay invalid")
    for k in ("integer", "number", "boolean", "enum"):
        print(f"    {k:<9} tried {tried[k]:>5}   repaired into a valid value: {tried[k + ' repaired into something valid']}")
    for g in guessed:
        print("    REPAIRED", g)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
