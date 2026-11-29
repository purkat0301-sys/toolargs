"""Turn problems into a message a model can act on in its next tool call."""

from __future__ import annotations

from typing import Any

from .coerce import Result
from .schema import Problem, SchemaError, resolve


def _sub(schema: Any, root: dict, path: tuple) -> Any:
    node = schema
    for p in path:
        if not isinstance(node, dict):
            return None
        if "$ref" in node:
            try:
                node = resolve(node["$ref"], root)
            except SchemaError:
                return None
        if isinstance(p, int):
            node = node.get("items")
        else:
            props = node.get("properties") if isinstance(node.get("properties"), dict) else {}
            node = props.get(p)
    return node


def feedback(result: Result, schema: Any, tool: str | None = None) -> str:
    """Plain text: what was wrong, where, what is allowed, and what was already repaired."""
    if result.ok:
        return ""
    head = f"The arguments for {tool} were not valid." if tool else "The tool arguments were not valid."
    lines = [head + " Call the tool again with these fixed:"]
    for p in result.problems:
        lines.append("- " + _line(p, schema))
    if result.changes:
        lines.append("(Already corrected automatically: " + "; ".join(f"{c.where} {c.rule}" for c in result.changes[:5]) + ")")
    return "\n".join(lines)


def _line(p: Problem, schema: Any) -> str:
    text = f"{p.where}: {p.message}"
    sub = _sub(schema, schema, p.path[:-1] if p.keyword in ("required",) else p.path) if isinstance(schema, dict) else None
    if p.keyword == "required":
        parent = _sub(schema, schema, p.path[:-1]) if isinstance(schema, dict) else None
        prop = (parent or {}).get("properties", {}).get(p.path[-1]) if isinstance(parent, dict) else None
        if isinstance(prop, dict):
            bits = []
            if "type" in prop:
                bits.append("type " + (prop["type"] if isinstance(prop["type"], str) else "/".join(prop["type"])))
            if "enum" in prop:
                bits.append("one of " + ", ".join(repr(e) for e in prop["enum"]))
            if prop.get("description"):
                bits.append(str(prop["description"]).strip().rstrip("."))
            if bits:
                text += " (" + "; ".join(bits) + ")"
    elif isinstance(sub, dict) and sub.get("description") and p.keyword != "additionalProperties":
        text += f" [{str(sub['description']).strip().rstrip('.')}]"
    if p.keyword == "additionalProperties" and p.expected:
        text += "; allowed properties: " + ", ".join(p.expected)
    return text
