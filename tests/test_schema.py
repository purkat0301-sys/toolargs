import pytest

from toolargs import SchemaError, validate


def ok(v, s):
    return validate(v, s) == []


def kinds(v, s):
    return sorted({p.keyword for p in validate(v, s)})


def test_types():
    assert ok("a", {"type": "string"}) and not ok(1, {"type": "string"})
    assert ok(1, {"type": "integer"}) and ok(1.0, {"type": "integer"}) and not ok(1.5, {"type": "integer"})
    assert ok(1, {"type": "number"}) and not ok(True, {"type": "number"}) and not ok(True, {"type": "integer"})
    assert ok(None, {"type": "null"}) and ok(True, {"type": "boolean"}) and not ok(0, {"type": "boolean"})
    assert ok([], {"type": "array"}) and ok({}, {"type": "object"})
    assert ok(None, {"type": ["string", "null"]}) and not ok(1, {"type": ["string", "null"]})


def test_nullable_openapi():
    assert ok(None, {"type": "string", "nullable": True})


def test_enum_and_const_distinguish_bool_from_number():
    assert ok(1, {"enum": [1, 2]}) and ok(1.0, {"enum": [1]}) and not ok(True, {"enum": [1]})
    assert ok({"a": [1]}, {"const": {"a": [1]}}) and not ok({"a": [True]}, {"const": {"a": [1]}})


def test_string_constraints():
    s = {"type": "string", "minLength": 2, "maxLength": 3, "pattern": "^a"}
    assert ok("ab", s) and not ok("a", s) and not ok("abcd", s) and not ok("ba", s)
    assert ok("\U0001F600\U0001F600", {"minLength": 2})  # counted in code points


def test_numeric_constraints():
    s = {"minimum": 1, "maximum": 5, "exclusiveMaximum": 5, "multipleOf": 2}
    assert ok(2, s) and ok(4, s) and not ok(0, s) and not ok(5, s) and not ok(3, s)
    assert ok(0.5, {"multipleOf": 0.25}) and not ok(0.3, {"multipleOf": 0.25})
    assert ok("text", {"minimum": 5})  # constraints only apply to their own type


def test_array_constraints():
    s = {"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 2, "uniqueItems": True}
    assert ok([1, 2], s) and not ok([], s) and not ok([1, 2, 3], s) and not ok([1, 1], s) and not ok([1, "a"], s)
    assert ok([1, True], {"uniqueItems": True})
    assert ok([1, 1.0], {"uniqueItems": False})
    assert not ok([1, 1.0], {"uniqueItems": True})


def test_object_constraints_report_every_problem_with_paths():
    s = {"type": "object", "required": ["a", "b"], "properties": {"a": {"type": "integer"}, "c": {"type": "string"}}, "additionalProperties": False}
    probs = validate({"a": "x", "c": 3, "z": 1}, s)
    assert sorted((p.where, p.keyword) for p in probs) == [("$.a", "type"), ("$.b", "required"), ("$.c", "type"), ("$.z", "additionalProperties")]


def test_additional_properties_schema():
    s = {"additionalProperties": {"type": "integer"}, "properties": {"a": {"type": "string"}}}
    assert ok({"a": "x", "b": 1}, s) and not ok({"a": "x", "b": "y"}, s)


def test_combinators():
    assert ok(1, {"anyOf": [{"type": "string"}, {"type": "integer"}]}) and not ok(1.5, {"anyOf": [{"type": "string"}, {"type": "integer"}]})
    assert ok(1, {"oneOf": [{"type": "integer"}, {"minimum": 5}]}) and not ok(7, {"oneOf": [{"type": "integer"}, {"minimum": 5}]})
    assert ok(3, {"allOf": [{"minimum": 1}, {"maximum": 5}]}) and not ok(9, {"allOf": [{"minimum": 1}, {"maximum": 5}]})
    assert ok(3, {"not": {"type": "string"}}) and not ok("a", {"not": {"type": "string"}})


def test_refs():
    s = {"$defs": {"n": {"type": "integer"}}, "type": "object", "properties": {"a": {"$ref": "#/$defs/n"}}}
    assert ok({"a": 1}, s) and not ok({"a": "x"}, s)
    rec = {"type": "object", "properties": {"next": {"$ref": "#"}}}
    assert ok({"next": {"next": {}}}, rec) and not ok({"next": {"next": 1}}, rec)


def test_remote_ref_is_an_error():
    with pytest.raises(SchemaError):
        validate(1, {"$ref": "http://example.com/x.json"})


def test_endless_ref_loop_is_an_error_not_a_hang():
    with pytest.raises(SchemaError):
        validate(1, {"$ref": "#"})


def test_boolean_schemas():
    assert ok(1, True) and not ok(1, False)
    assert ok({"a": 1}, {"properties": {"a": True}}) and not ok({"a": 1}, {"properties": {"a": False}})


def test_unknown_keywords_are_ignored():
    assert ok(1, {"type": "integer", "x-note": "hi", "format": "int64", "description": "d"})


def test_problem_where():
    assert validate({"a": [1, "x"]}, {"properties": {"a": {"items": {"type": "integer"}}}})[0].where == "$.a[1]"


def test_pattern_python_cannot_compile_is_skipped_and_reported():
    from toolargs.schema import unsupported_keywords
    s = {"type": "string", "pattern": "^\\p{L}+$"}
    assert validate("abc", s) == [] and validate("123", s) == []
    assert any(k.startswith("pattern") for k in unsupported_keywords(s))


def test_percent_encoded_ref():
    s = {"$defs": {"a b": {"type": "integer"}}, "properties": {"x": {"$ref": "#/$defs/a%20b"}}}
    assert validate({"x": 1}, s) == [] and validate({"x": "q"}, s)
