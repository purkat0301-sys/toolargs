> **Your agent called the tool with `"days": "5"`, `"units": "Metric"` and `"options": "{\"hourly\": \"true\"}"`. The tool wanted an integer, a lowercase enum and an object. Now what?**
> toolargs fixes the mistakes that are safe to fix, tells you exactly what it changed, and for the rest writes an error message the model can act on. Zero dependencies; checked against the official JSON-Schema-Test-Suite and `jsonschema`.

<div align="center">

# toolargs

**Validate and repair LLM tool-call arguments against the tool's JSON Schema.**

[![CI](https://github.com/purkat0301-sys/toolargs/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/toolargs/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/repair.svg" alt="toolargs repairing a messy tool call: string to integer, enum spelling, JSON string to object, unknown keys removed" width="860">

<sub>Real output on the made-up files in <a href="examples">examples/</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

Models send `"5"` where the schema says integer, `"True"` where it says boolean, a JSON string where it says object, a stray `null`, an enum in the wrong case. Most frameworks either reject the call (the model burns a turn) or quietly coerce too much (`"1,000"` becomes 1). toolargs sits in between: a short list of repairs that have one right answer, each one logged, and a refusal for everything else, with the refusal written so the model can fix it on the next call.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/toolargs

toolargs check tool.schema.json args.json > fixed.json   # repaired JSON on stdout, report on stderr
toolargs check tool.schema.json - < args.json --json     # machine-readable report
toolargs check tool.schema.json args.json --strict       # exit 1 even if only repairs were needed
```

In Python:

```python
from toolargs import check, feedback

result = check(arguments, schema)          # arguments is not modified
if result.ok:
    call_tool(**result.value)              # the repaired copy
else:
    return feedback(result, schema, tool="get_forecast")   # send this back to the model
```

When something cannot be repaired, the message names every problem, the allowed values and the schema's own descriptions:

<div align="center">
<img src="docs/feedback.svg" alt="toolargs check on a broken call: missing city, days too large, wrong enum value, bad boolean" width="860">
</div>

## What it repairs (and what it will not)

| mistake | repair |
|---|---|
| `"5"`, `" 7 "`, `"3.0"`, `"1e2"` where a number is needed | the number |
| `"true"`, `"False"` for a boolean | the boolean (`--loose-booleans` also reads `yes/no/1/0`) |
| a JSON string `"{...}"` / `"[...]"` for an object or array | the parsed value, then repaired inside |
| `"Deep"`, `" very deep"` for the enum `deep` / `very-deep` | the enum member, only if exactly one matches |
| a lone value for an array, or a one-item array for a scalar | wrapped / unwrapped |
| `null` for an optional property | the property is dropped |
| a property the schema forbids (`additionalProperties: false`) | dropped (`--keep-extra` to keep) |
| a number where a string is needed | the string (`42` becomes `"42"`) |

Not repaired, on purpose: `"1,000"` (1 or 1000?), `"3.5"` for an integer, `"yes"` for a boolean unless asked, a wrong enum word, a missing required value, `null` for a required one, anything chosen by guessing from the field name. A value that already satisfies the schema is never touched.

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the method, the numbers and what is not covered.

<div align="center">
<img src="docs/eval.svg" alt="agreement with the JSON-Schema-Test-Suite and jsonschema, and the repair results on random schemas" width="900">
<br><sub>Image made for 0.1.0; the suite numbers below are for 0.2.0.</sub>
</div>

- **Validator against the official JSON-Schema-Test-Suite** (independent labelled cases, draft 2020-12 compatible groups with supported keywords): 823 of 826 cases agree in 0.2.0, which added `prefixItems`, `patternProperties`, `if/then/else`, `dependentRequired`, `dependentSchemas`, `propertyNames`, `contains` and min/max properties (0.1.0: 535 of 537). The three that do not use ECMAScript `\p{L}` in a pattern or pattern property, which Python's `re` cannot read; such a pattern is skipped and reported, not guessed.
- **Validator against `jsonschema`** on 20000 random schema/instance pairs (objects, arrays, scalars, enums, `anyOf`/`oneOf`/`allOf`/`not`, limits): 0 disagreements.
- **Repair**, my own labels (I corrupted valid instances in nine known ways, so the original is the right answer): 4068 of 4068 corrupted instances came back exactly as they were. A valid instance came back unchanged 10638 of 10638 times. Values that only look repairable (`"1,000"`, `"yes"`, a wrong enum word, ...): 0 of 2640 were "repaired".
- The corruptions and the checks were written by the same person, and only plain schemas were used for repair. Treat the repair numbers as "does what it says", not as how often a real model's mistake is covered. 63 unit tests on Python 3.10 to 3.13; the evals are not run in CI.

## Limits

- Supported schema keywords are listed at the top of [src/toolargs/schema.py](src/toolargs/schema.py). Others (`unevaluated*`, `$dynamicRef`, pre-2020 `dependencies` and array-form `items`) are ignored and listed in `result.warnings`, so a call can pass here and fail a full validator.
- Only local `$ref`s (`#/$defs/...`). `format` is not checked.
- `pattern` uses Python's regular expressions, not ECMAScript's.
- With `anyOf`/`oneOf` the first branch that works after repair is used; repair there is not part of the measurements above.
- Repairs change what the model said. They are all logged in `result.changes`; log them if you care.

## Compared with other options

Found by GitHub search on 2026-11-29, not run: several small projects with a similar aim (a Go SDK for tool-argument schemas and binding, a few TypeScript and Python "coerce LLM output" libraries, and a zero-dependency Python repair tool). Pydantic can coerce too, but needs a model class per tool. Nothing here is a claim about how they behave.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
