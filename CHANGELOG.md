# Changelog

Dates are Asia/Shanghai.

## [0.1.0] - 2026-11-29
- `check(arguments, schema)` validates tool-call arguments against a JSON Schema (type, enum, const, properties, required, additionalProperties, items, length/number/array limits, pattern, anyOf/oneOf/allOf/not, local `$ref`) and reports every problem with its path.
- Repairs only unambiguous mistakes, each one recorded: numbers and booleans sent as strings, JSON strings for objects and arrays, enum spelling, a lone value for a list, `null` for an optional field, unknown properties where the schema forbids them.
- `feedback()` writes the remaining problems as text a model can act on, with the schema's own descriptions and allowed values.
- CLI: `toolargs check SCHEMA ARGS` (repaired JSON on stdout, report on stderr, `--json`, `--strict`, `--no-repair`).
- Measured against the JSON-Schema-Test-Suite and `jsonschema` (docs/EVAL.md).
