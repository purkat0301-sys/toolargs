import copy

from toolargs import Options, check

S = {
    "type": "object",
    "properties": {
        "q": {"type": "string"}, "n": {"type": "integer", "minimum": 1}, "x": {"type": "number"}, "ok": {"type": "boolean"},
        "mode": {"type": "string", "enum": ["fast", "deep", "very-deep"]}, "tags": {"type": "array", "items": {"type": "string"}},
        "opts": {"type": "object", "properties": {"safe": {"type": "boolean"}}, "additionalProperties": False},
        "nick": {"type": "string"}, "either": {"anyOf": [{"type": "integer"}, {"type": "array", "items": {"type": "integer"}}]},
    },
    "required": ["q"],
}


def fix(args, schema=S, **kw):
    return check(args, schema, Options(**kw))


def rules(r):
    return [c.rule for c in r.changes]


def test_valid_input_is_never_touched():
    args = {"q": "5", "n": 3, "ok": True, "tags": ["1"], "mode": "fast"}
    r = fix(args)
    assert r.ok and r.changes == [] and r.value == args


def test_numbers_from_strings():
    r = fix({"q": "a", "n": " 7 ", "x": "2.50"})
    assert r.ok and r.value["n"] == 7 and r.value["x"] == 2.5 and isinstance(r.value["n"], int)


def test_integral_float_string_for_integer():
    assert fix({"q": "a", "n": "3.0"}).value["n"] == 3


def test_fractional_string_for_integer_is_not_rounded():
    r = fix({"q": "a", "n": "3.5"})
    assert not r.ok and r.value["n"] == "3.5"


def test_thousands_separators_are_not_guessed():
    r = fix({"q": "a", "n": "1,000"})
    assert not r.ok and r.value["n"] == "1,000"


def test_booleans():
    assert fix({"q": "a", "ok": "True"}).value["ok"] is True
    assert fix({"q": "a", "ok": " false "}).value["ok"] is False
    assert not fix({"q": "a", "ok": "yes"}).ok
    assert fix({"q": "a", "ok": "yes"}, loose_booleans=True).value["ok"] is True
    assert not fix({"q": "a", "ok": 1}).ok
    assert fix({"q": "a", "ok": 1}, loose_booleans=True).value["ok"] is True


def test_number_for_string():
    assert fix({"q": 42}).value["q"] == "42"
    assert not fix({"q": 42}, number_to_string=False).ok


def test_a_string_stays_a_string_when_a_string_is_wanted():
    assert fix({"q": "42"}).value["q"] == "42"


def test_json_string_for_object_and_array():
    r = fix({"q": "a", "opts": '{"safe": "true"}', "tags": '["a", "b"]'})
    assert r.ok and r.value["opts"] == {"safe": True} and r.value["tags"] == ["a", "b"]


def test_broken_json_string_is_left_alone():
    r = fix({"q": "a", "opts": '{"safe": '})
    assert not r.ok


def test_lone_value_wrapped_in_array_and_single_item_array_unwrapped():
    assert fix({"q": "a", "tags": "x"}).value["tags"] == ["x"]
    assert fix({"q": ["a"]}).value["q"] == "a"
    assert not fix({"q": ["a", "b"]}).ok


def test_enum_spelling():
    assert fix({"q": "a", "mode": " DEEP "}).value["mode"] == "deep"
    assert fix({"q": "a", "mode": "very deep"}).value["mode"] == "very-deep"
    assert not fix({"q": "a", "mode": "slow"}).ok


def test_ambiguous_enum_spelling_is_left_alone():
    s = {"type": "object", "properties": {"m": {"enum": ["A-b", "a b"]}}}
    assert not check({"m": "AB"}, s).ok


def test_null_for_optional_property_is_dropped_but_not_for_required():
    r = fix({"q": "a", "n": None})
    assert r.ok and "n" not in r.value
    assert not fix({"q": None}).ok


def test_null_kept_where_null_is_allowed():
    s = {"type": "object", "properties": {"a": {"type": ["integer", "null"]}}}
    assert check({"a": None}, s).changes == []


def test_unknown_properties_dropped_only_when_forbidden():
    r = fix({"q": "a", "opts": {"safe": True, "zzz": 1}})
    assert r.ok and r.value["opts"] == {"safe": True}
    assert "zzz" in {c.path[-1] for c in r.changes}
    assert fix({"q": "a", "other": 1}).value["other"] == 1
    r = fix({"q": "a", "opts": {"zzz": 1}}, drop_extra=False)
    assert not r.ok


def test_defaults_only_when_asked():
    s = {"type": "object", "properties": {"a": {"type": "integer", "default": 5}}}
    assert check({}, s).value == {}
    assert check({}, s, Options(fill_defaults=True)).value == {"a": 5}


def test_anyof_picks_the_branch_that_works():
    assert fix({"q": "a", "either": "3"}).value["either"] == 3
    assert fix({"q": "a", "either": ["3", "4"]}).value["either"] == [3, 4]


def test_ref_and_nested_items():
    s = {"$defs": {"row": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}},
         "type": "object", "properties": {"rows": {"type": "array", "items": {"$ref": "#/$defs/row"}}}}
    r = check({"rows": [{"id": "1"}, {"id": 2}, '{"id": "3"}']}, s)
    assert r.ok and r.value == {"rows": [{"id": 1}, {"id": 2}, {"id": 3}]}
    assert [c.where for c in r.changes] == ["$.rows[0].id", "$.rows[2]", "$.rows[2].id"]


def test_input_is_not_modified():
    args = {"q": "a", "n": "3", "opts": '{"safe": "true"}'}
    before = copy.deepcopy(args)
    fix(args)
    assert args == before


def test_changes_are_recorded_with_before_and_after():
    r = fix({"q": "a", "n": "3"})
    c = r.changes[0]
    assert (c.where, c.rule, c.before, c.after) == ("$.n", "string-to-integer", "3", 3)
    assert "$.n" in str(c)


def test_repair_off():
    r = check({"q": "a", "n": "3"}, S, repair=False)
    assert not r.ok and r.changes == []


def test_unsupported_keywords_are_reported():
    r = check({"a": 1}, {"type": "object", "patternProperties": {"^a": {"type": "string"}}})
    assert r.ok and "patternProperties" in r.warnings[0]


def test_repairing_never_makes_a_valid_value_invalid():
    # a repaired value can still be invalid, but a valid one must never get worse
    for args in ({"q": "a"}, {"q": "a", "n": 1}):
        assert fix(args).value == args


def test_huge_and_non_finite_numbers_are_left_alone():
    assert not fix({"q": "a", "x": "1e999"}).ok
    assert not fix({"q": "a", "n": "9" * 5000}).ok  # Python refuses such an int; must not crash


def test_only_ascii_digits_are_read_as_numbers():
    assert not fix({"q": "a", "n": "\u0663"}).ok


def test_exponent_and_leading_plus():
    assert fix({"q": "a", "x": "+1.5e2"}).value["x"] == 150.0
