"""Keywords added in 0.2.0. Labels for these keywords also come from the JSON-Schema-Test-Suite (eval/suite.py)."""
import pytest

from toolargs import check, validate
from toolargs.schema import unsupported_keywords


def kws(problems):
    return sorted(p.keyword for p in problems)


def test_prefix_items_then_items():
    s = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}], "items": False}
    assert validate(["a", 1], s) == []
    assert validate(["a"], s) == []
    assert [p.where for p in validate([1, "x"], s)] == ["$[0]", "$[1]"]
    assert kws(validate(["a", 1, True], s)) == ["false"]


def test_pattern_properties_and_additional_properties():
    s = {"type": "object", "properties": {"id": {"type": "integer"}},
         "patternProperties": {"^x-": {"type": "string"}}, "additionalProperties": False}
    assert validate({"id": 1, "x-trace": "abc"}, s) == []
    assert kws(validate({"id": 1, "x-trace": 5}, s)) == ["type"]
    assert kws(validate({"id": 1, "other": 5}, s)) == ["additionalProperties"]


def test_if_then_else():
    s = {"type": "object", "if": {"properties": {"unit": {"const": "pct"}}, "required": ["unit"]},
         "then": {"properties": {"value": {"maximum": 100}}}, "else": {"properties": {"value": {"minimum": 0}}}}
    assert validate({"unit": "pct", "value": 50}, s) == []
    assert kws(validate({"unit": "pct", "value": 150}, s)) == ["maximum"]
    assert kws(validate({"unit": "abs", "value": -1}, s)) == ["minimum"]
    assert validate({"value": 150}, {"if": {"required": ["unit"]}, "then": {"maximum": 1}}) == []


def test_dependent_required_and_schemas():
    s = {"type": "object", "dependentRequired": {"card": ["expiry", "cvc"]},
         "dependentSchemas": {"discount": {"required": ["code"]}}}
    assert validate({}, s) == []
    probs = validate({"card": "4111", "expiry": "12/30"}, s)
    assert kws(probs) == ["dependentRequired"] and "required when 'card' is given" in probs[0].message
    assert kws(validate({"discount": 5}, s)) == ["required"]


def test_property_names_and_counts():
    s = {"type": "object", "propertyNames": {"pattern": "^[a-z_]+$"}, "minProperties": 1, "maxProperties": 2}
    assert validate({"ok_name": 1}, s) == []
    assert kws(validate({}, s)) == ["minProperties"]
    assert kws(validate({"a": 1, "b": 2, "c": 3}, s)) == ["maxProperties"]
    assert kws(validate({"Bad": 1}, s)) == ["propertyNames"]


def test_contains_min_max():
    s = {"type": "array", "contains": {"type": "integer"}, "minContains": 2, "maxContains": 3}
    assert validate([1, "a", 2], s) == []
    assert kws(validate([1, "a"], s)) == ["contains"]
    assert kws(validate([1, 2, 3, 4], s)) == ["maxContains"]
    assert kws(validate(["a"], {"contains": {"type": "integer"}})) == ["contains"]
    assert validate([], {"contains": {"type": "integer"}, "minContains": 0}) == []


def test_unsupported_keywords_after_0_2():
    assert unsupported_keywords({"prefixItems": [{}], "if": {}, "patternProperties": {"^a": {}}}) == set()
    assert unsupported_keywords({"items": [{"type": "string"}]}) == {"items (array form, before draft 2020-12)"}
    assert unsupported_keywords({"if": {"unevaluatedItems": False}}) == {"unevaluatedItems"}
    assert unsupported_keywords({"patternProperties": {"\\p{L}": {}}}) == {"patternProperties (not a Python regular expression)"}


def test_repair_uses_prefix_items_and_pattern_properties():
    s = {"type": "object", "properties": {"point": {"type": "array", "prefixItems": [{"type": "number"}, {"type": "number"}]}},
         "patternProperties": {"^n_": {"type": "integer"}}, "additionalProperties": False}
    r = check({"point": ["1.5", "2"], "n_count": "7", "junk": 1}, s)
    assert r.ok and r.value == {"point": [1.5, 2], "n_count": 7}
    assert sorted(c.rule for c in r.changes) == sorted(["drop-unknown-property", "string-to-integer", "string-to-number", "string-to-number"])


@pytest.mark.parametrize("value", [{"n_a": "x"}, {"n_a": "1.5"}])
def test_pattern_value_that_cannot_be_repaired_stays_invalid(value):
    r = check(value, {"type": "object", "patternProperties": {"^n_": {"type": "integer"}}})
    assert not r.ok and r.value == value
