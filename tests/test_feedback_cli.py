import json

from toolargs import check, feedback
from toolargs.cli import main

SCHEMA = {"type": "object", "properties": {
    "city": {"type": "string", "description": "City name, English."},
    "days": {"type": "integer", "minimum": 1, "maximum": 14, "description": "Forecast length"},
    "units": {"type": "string", "enum": ["metric", "imperial"]}}, "required": ["city", "units"], "additionalProperties": False}


def test_feedback_names_each_problem_and_what_is_allowed():
    r = check({"days": 30, "units": "kelvin", "extra": 1}, SCHEMA)
    text = feedback(r, SCHEMA, tool="get_forecast")
    assert text.startswith("The arguments for get_forecast were not valid.")
    assert "missing required property 'city' (type string; City name, English)" in text
    assert '$.days: 30 is not at most 14 [Forecast length]' in text
    assert '"kelvin" is not one of ["metric", "imperial"]' in text


def test_feedback_is_empty_when_valid():
    assert feedback(check({"city": "Oslo", "units": "metric"}, SCHEMA), SCHEMA) == ""


def test_feedback_mentions_what_was_already_fixed():
    r = check({"days": "30", "units": "Metric"}, SCHEMA)
    assert "Already corrected automatically" in feedback(r, SCHEMA)


def _files(tmp_path, args):
    s, a = tmp_path / "s.json", tmp_path / "a.json"
    s.write_text(json.dumps(SCHEMA))
    a.write_text(json.dumps(args))
    return str(s), str(a)


def test_cli_prints_repaired_json_and_exits_0(tmp_path, capsys):
    s, a = _files(tmp_path, {"city": "Oslo", "days": "3", "units": "Metric"})
    assert main(["check", s, a]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out) == {"city": "Oslo", "days": 3, "units": "metric"}
    assert "repaired" in cap.err


def test_cli_exit_1_and_feedback_on_stderr_when_invalid(tmp_path, capsys):
    s, a = _files(tmp_path, {"units": "kelvin"})
    assert main(["check", s, a]) == 1
    cap = capsys.readouterr()
    assert cap.out == "" and "missing required property 'city'" in cap.err


def test_cli_strict_fails_on_any_repair(tmp_path):
    s, a = _files(tmp_path, {"city": "Oslo", "days": "3", "units": "metric"})
    assert main(["check", s, a, "--strict"]) == 1
    assert main(["check", s, a]) == 0


def test_cli_json_report(tmp_path, capsys):
    s, a = _files(tmp_path, {"city": "Oslo", "days": "3", "units": "metric", "zzz": 1})
    main(["check", s, a, "--json"])
    d = json.loads(capsys.readouterr().out)
    assert d["ok"] is True and [c["rule"] for c in d["changes"]] == ["string-to-integer", "drop-unknown-property"]


def test_cli_no_repair(tmp_path):
    s, a = _files(tmp_path, {"city": "Oslo", "days": "3", "units": "metric"})
    assert main(["check", s, a, "--no-repair"]) == 1


def test_cli_usage_errors(tmp_path, capsys):
    assert main([]) == 2
    assert main(["check", str(tmp_path / "nope.json"), str(tmp_path / "nope2.json")]) == 2
    s = tmp_path / "bad.json"
    s.write_text('{"$ref": "http://x/y"}')
    a = tmp_path / "a.json"
    a.write_text("{}")
    assert main(["check", str(s), str(a)]) == 2
