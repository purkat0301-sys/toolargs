# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- Validator: `prefixItems` (with `items` for the rest), `patternProperties`, `if`/`then`/`else`, `dependentRequired`, `dependentSchemas`, `propertyNames`, `minProperties`/`maxProperties`, `contains` with `minContains`/`maxContains`. Messages name the trigger, e.g. "missing property 'cvc', required when 'card' is given".
- Repair follows `prefixItems` positions and `patternProperties` (a key matching a pattern is not dropped as unknown; a value is repaired when exactly one pattern applies).
- `unsupported_keywords` now reports `unevaluated*`, `$dynamicRef`, pre-2020 `dependencies` and array-form `items`, and looks inside the new subschema keywords.
- JSON-Schema-Test-Suite (commit e2a68a1): 823 of 826 cases agree (the 3 are `\p{L}` patterns). See docs/EVAL.md.
- 10 tests (63 total).

## [0.1.0] - 2026-11-29
- `check(arguments, schema)` validates tool-call arguments against a JSON Schema (type, enum, const, properties, required, additionalProperties, items, length/number/array limits, pattern, anyOf/oneOf/allOf/not, local `$ref`) and reports every problem with its path.
- Repairs only unambiguous mistakes, each one recorded: numbers and booleans sent as strings, JSON strings for objects and arrays, enum spelling, a lone value for a list, `null` for an optional field, unknown properties where the schema forbids them.
- `feedback()` writes the remaining problems as text a model can act on, with the schema's own descriptions and allowed values.
- CLI: `toolargs check SCHEMA ARGS` (repaired JSON on stdout, report on stderr, `--json`, `--strict`, `--no-repair`).
- Measured against the JSON-Schema-Test-Suite and `jsonschema` (docs/EVAL.md).
