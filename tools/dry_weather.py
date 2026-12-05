"""The dry forecast: data/weather/open-meteo-dry.json is the sample Open-Meteo answer data/weather/open-meteo-sample.json
with every hour above 89% relative humidity set to 89%, so no hour is very damp (90% or more). The humidity feed
replays it with POST /api/dock-door/humidity/run?replay=dry. Usage: python3 tools/dry_weather.py (writes the file).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data", "weather", "open-meteo-sample.json")
DRY = os.path.join(ROOT, "data", "weather", "open-meteo-dry.json")


def dry(answer):
    """The same answer with the humidity of every hour at 89% at most."""
    out = json.loads(json.dumps(answer))
    out["hourly"]["relative_humidity_2m"] = [None if v is None else min(v, 89) for v in out["hourly"]["relative_humidity_2m"]]
    return out


if __name__ == "__main__":
    with open(SAMPLE) as f:
        answer = json.load(f)
    with open(DRY, "w") as f:
        json.dump(dry(answer), f, separators=(",", ":"))
    print("written " + DRY)
