"""The weather service of docker-compose.yml, outside IRIS: answers the Open-Meteo forecast request
(GET /v1/forecast?latitude=...&longitude=...&hourly=relative_humidity_2m&timezone=auto&start_date=...&end_date=...)
with a saved Open-Meteo answer of data/weather/, moved so that its first day is start_date (without start_date: the
day before today). The humidity feed of the app asks it every hour (the setting WeatherUrl of the production service
DockDoor.Humidity.Service). Paths: /v1/forecast and /sample/v1/forecast, the sample storm
(open-meteo-sample.json); /dry/v1/forecast, the same days dry (open-meteo-dry.json). The answer says what it is in
the field "saved": the file, the day it was fetched and the days it was moved, so the feed marks its readings as
saved, not live. Only these files are served, nothing is written. Usage: python3 tools/weather_server.py [PORT]
(default 8080).
"""
import datetime
import json
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "weather")
FILES = {"/v1/forecast": "open-meteo-sample.json", "/sample/v1/forecast": "open-meteo-sample.json",
         "/dry/v1/forecast": "open-meteo-dry.json"}


def answer(name, start_date=None):
    """The saved answer `name`, moved so that its first day is start_date (a date; default: the day before today)."""
    with open(os.path.join(FOLDER, name)) as f:
        data = json.load(f)
    times = data["hourly"]["time"]
    first = datetime.date.fromisoformat(times[0][:10])
    start = start_date or datetime.date.today() - datetime.timedelta(days=1)
    shift = start - first
    data["hourly"]["time"] = [(datetime.datetime.fromisoformat(t) + shift).strftime("%Y-%m-%dT%H:%M") for t in times]
    # a saved answer starts one day before the day it was fetched
    data["saved"] = {"file": name, "fetched": (first + datetime.timedelta(days=1)).isoformat(), "movedDays": shift.days}
    return data


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        name = FILES.get(url.path)
        if name is None:
            return self.reply(404, {"error": True, "reason": "Not found: " + url.path})
        try:
            start = urllib.parse.parse_qs(url.query).get("start_date", [None])[0]
            body = answer(name, datetime.date.fromisoformat(start) if start else None)
        except ValueError as e:
            return self.reply(400, {"error": True, "reason": str(e)})
        self.reply(200, body)

    def reply(self, status, body):
        raw = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (self.log_date_time_string(), fmt % args))
        sys.stdout.flush()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print("weather: saved Open-Meteo answers of {} on port {}".format(FOLDER, port), flush=True)
    ThreadingHTTPServer(("", port), Handler).serve_forever()
