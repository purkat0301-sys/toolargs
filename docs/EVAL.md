# How toolargs was measured

Raw output is in [eval-output.txt](eval-output.txt). The scripts are in [eval/](../eval); they need `jsonschema` (and a checkout of the JSON-Schema-Test-Suite for the first one) and are not run in CI.

## 1. The validator against the JSON-Schema-Test-Suite (`eval/suite.py`)

The official suite (MIT, kept outside this repository and never copied here) is a set of labelled cases: a schema, an instance, and whether it is valid. I run the files for the keywords toolargs supports (`type`, `enum`, `const`, `properties`, `required`, `additionalProperties`, `items`, `minItems`, `maxItems`, `uniqueItems`, `minLength`, `maxLength`, `pattern`, `minimum`, `maximum`, `multipleOf`, `anyOf`, `oneOf`, `allOf`, `not`, boolean schemas, `$ref`, `default`, infinite-loop detection). Groups are left out when the suite's own `compatibility` field says they are for other drafts (36), and skipped when they need an unsupported keyword or a feature this package does not have (`prefixItems`, `patternProperties`, `unevaluatedProperties`, `propertyNames`, `dependentSchemas`, `if/then/else`, format and external-schema tags): 30.

**149 groups, 537 cases: 535 agree with the suite, 2 do not.** The two are `\p{L}`-style patterns (an ECMAScript feature; Python's `re` rejects them). Such a pattern is skipped and listed in `result.warnings`, so the two "invalid" cases are accepted.

### 1b. 0.2.0: more keywords, same suite

Run on 2026-11-30 (北京时间 13:30) against a fresh checkout of the suite (commit `e2a68a1`, 2026-11-16), once, after the new keywords were written. The suite files for `prefixItems` (inside `items.json`), `patternProperties`, `if-then-else`, `dependentRequired`, `dependentSchemas`, `propertyNames`, `minProperties`, `maxProperties` and `contains` were added to the run.

```
groups left out because they are for other drafts (compatibility field, version 2020): 46
groups run: 228, skipped: 8  (skipped because of: {'format/external-schema tags': 6, 'unevaluatedProperties': 2})
cases: 826, agree with the suite: 823, disagree: 3
```

The three disagreements are `\p{L}` patterns again (two in `pattern`, one in `patternProperties`): Python's `re` cannot read them, so they are skipped and reported in `result.warnings`. Per-file counts are in [eval-output.txt](eval-output.txt).

Part A below was not extended to the new keywords; the random generator still produces only the 0.1.0 shapes. A re-run of `random_eval.py` on a new seed (41) gave 0 disagreements with `jsonschema` in part A, and one `optional-null` repair case left invalid in part B. The same case is left invalid by 0.1.0, so it is not caused by this change; it is not investigated yet.

## 2. The validator against `jsonschema` (`eval/random_eval.py`, part A)

20000 random schemas (objects with required/optional/forbidden extra properties, arrays with limits and `uniqueItems`, strings with length and patterns, integers and numbers with bounds and `multipleOf`, enums, type lists, `anyOf`/`oneOf`/`allOf`/`not`) each with one instance that is mostly valid and sometimes not (11725 valid, 8275 invalid). Judge: `jsonschema` 4.26 (Draft 2020-12). **0 disagreements.**

## 3. Repair (`eval/random_eval.py`, parts B and C): my labels

**The labels here are mine.** There is no outside source for "what the model should have sent", so I take a valid instance of a random schema and corrupt it in one known way; the original is the expected answer. Only plain schemas are used (no `anyOf`/`oneOf`), because with alternatives a "right" repair is not well defined.

- A valid instance comes back unchanged, with no changes logged: 10638 / 10638.
- After repair, `result.ok` agrees with `jsonschema` on the repaired value: 4068 / 4068.
- Nine corruption kinds, 4068 corrupted instances: integer as string, number as string, boolean as string (`"true"`, `"True"`, `" TRUE "`), object as JSON string, array as JSON string, enum in the wrong case, a lone value instead of a one-item array, `null` for an optional field, an unknown key where the schema forbids it. **All 4068 came back exactly as the original.** None came back valid but different, none stayed invalid.
- Part C is the other direction: values that only look repairable (`"1,000"`, `"3.5"` for an integer, `"five"`, `""`, `"yes"`, `"maybe"`, `1` and `0` for a boolean, a wrong enum word, `[]`, `{}`) put into integer, number, boolean and enum slots: 2640 tried, **0 were turned into a valid value.**

Corruptions and checks were written by the same person, so this says the repairs do what they say and do not over-reach on these shapes. It does not measure how often a real model's mistake falls inside the nine kinds.

## What went wrong on the first runs

- First suite run: 29 disagreements. Most were groups for draft 3 and 4 (`type: "any"`, boolean `required`, array-form `items`, `divisibleBy`), because I had not yet read the suite's `compatibility` field; filtering by it removed them. Two real bugs were left: a `$ref` with percent-encoded characters (`#/$defs/a%20b`) did not resolve (fixed), and a `type` list containing a schema crashed the validator with a `TypeError` instead of raising a clear error (fixed). The `\p{L}` patterns first raised an error, then were changed to skip-and-warn.
- First part C run: 177 values were "repaired". My junk list was wrong, not the code: `null` for an optional property is dropped on purpose, and the Arabic-Indic digit `٣` was read as 3 because Python's `\d` matches it. `null` came out of the list; digits are now ASCII only.
- A unit test found that `fill_defaults` did nothing on an already valid object, because the "already valid, do not touch" shortcut ran first. Fixed; that option is the one exception to "valid input is never touched".
- Huge digit strings (5000 digits) and `"1e999"` made the int/float conversion raise or produce infinity; both are now left alone (unit tests).

## Not covered

- The keywords listed in the README's Limits; `format`; remote `$ref`.
- Repair through `if/then/else`, `dependentSchemas` and `contains` (only `prefixItems` and `patternProperties` guide repair).
- Real model output: no recorded tool calls from any model were used.
- Repair inside `anyOf`/`oneOf` beyond the unit tests.
- Performance on very large arguments.
