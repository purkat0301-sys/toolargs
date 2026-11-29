"""Command line: toolargs check SCHEMA ARGS"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .coerce import Options, check
from .feedback import feedback
from .schema import SchemaError

EXIT_OK, EXIT_INVALID, EXIT_USAGE = 0, 1, 2


def _load(path: str):
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
        return json.loads(text)
    except (OSError, ValueError) as e:
        raise SystemExit(f"toolargs: cannot read {path}: {e}") from None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="toolargs", description="Validate and repair LLM tool-call arguments against a JSON Schema.")
    p.add_argument("--version", action="version", version=f"toolargs {__version__}")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="repair, validate, print the result")
    c.add_argument("schema", help="JSON Schema file (the tool's inputSchema / parameters)")
    c.add_argument("arguments", help="the arguments the model sent (JSON file, or - for stdin)")
    c.add_argument("--no-repair", action="store_true", help="validate only")
    c.add_argument("--loose-booleans", action="store_true", help='also read "yes"/"no"/"1"/"0" and 1/0 as booleans')
    c.add_argument("--keep-extra", action="store_true", help="do not drop properties the schema forbids")
    c.add_argument("--fill-defaults", action="store_true", help="add missing optional properties that have a default")
    c.add_argument("--json", action="store_true", help="print a JSON report instead of text")
    c.add_argument("--strict", action="store_true", help="exit 1 if anything had to be repaired")
    a = p.parse_args(argv)
    if a.cmd != "check":
        p.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        schema, args = _load(a.schema), _load(a.arguments)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return EXIT_USAGE
    opts = Options(loose_booleans=a.loose_booleans, drop_extra=not a.keep_extra, fill_defaults=a.fill_defaults)
    try:
        r = check(args, schema, opts, repair=not a.no_repair)
    except SchemaError as e:
        print(f"toolargs: the schema cannot be used: {e}", file=sys.stderr)
        return EXIT_USAGE
    if a.json:
        print(json.dumps({"ok": r.ok, "arguments": r.value,
                          "changes": [{"path": c_.where, "rule": c_.rule, "before": c_.before, "after": c_.after} for c_ in r.changes],
                          "problems": [{"path": q.where, "keyword": q.keyword, "message": q.message} for q in r.problems],
                          "warnings": r.warnings}, indent=2, ensure_ascii=False))
    else:
        for w in r.warnings:
            print(f"warning: {w}", file=sys.stderr)
        for c_ in r.changes:
            print(f"repaired  {c_}", file=sys.stderr)
        if r.ok:
            print(json.dumps(r.value, indent=2, ensure_ascii=False))
        else:
            print(feedback(r, schema), file=sys.stderr)
    if not r.ok:
        return EXIT_INVALID
    if a.strict and r.changes:
        return EXIT_INVALID
    return EXIT_OK
