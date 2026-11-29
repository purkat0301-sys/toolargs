"""The library in three lines. Run from the repository root: python examples/api.py"""
import json

from toolargs import check, feedback

schema = json.load(open("examples/weather.schema.json"))
result = check({"city": "Oslo", "days": "30", "units": "kelvin"}, schema)
print("valid:", result.ok)
print("repaired:", [str(c) for c in result.changes])
print(feedback(result, schema, tool="get_forecast"))
