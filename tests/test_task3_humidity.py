"""Task 3, Humidity Alerts: the feed in the SCO production loads a saved Open-Meteo answer (?replay=sample), replayed
with its first day, the start of the storm, on the day of the screen (asOf, 07:00 at the warehouse; damp from 10:00),
the KPI WarehouseDampHours counts the forecast hours at 90% or
more, and the SCO KPI issue step keeps exactly one open issue for each very damp day of the warehouse. The expected
numbers come from data/weather/open-meteo-sample.json, moved to asOf the same way. The dry forecast
(data/weather/open-meteo-dry.json) is the output of tools/dry_weather.py. The live Open-Meteo run is tried once; without
network it is reported as skipped, not as a failure. The run ends with the forecast of the dataset as the source.
With a WeatherUrl on the service (./setup.sh: the service weather of docker-compose.yml) the source is asked over HTTP
outside IRIS: the last run of the service asked it, the replays ask the service weather, and the service weather has
no port on the host (WEATHER_ON_HOST, set by ./test.sh); without it the saved files are read. Every run of the feed says
when its cube builds and KPI issue step began (kpiStep): outside SCO's own step at second 0 of each minute, and not
while SCO's task ran or 2 s after it."""
import datetime
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data", "weather", "open-meteo-sample.json")
DRY = os.path.join(ROOT, "data", "weather", "open-meteo-dry.json")
REPLAY_HOUR = 7
LOCATION = "LOC-WARE-001"
KPI = "WarehouseDampHours"
THRESHOLD = 90
RUN = "/api/dock-door/humidity/run"
# SCO's own task runs the KPI issue step every minute, at second 0; the app's own step begins outside the seconds from
# 2 before to 5 after (the reading of the delivery windows), from 4 before for the humidity feed (its cube builds come
# first), and not while SCO's task (SC_MasterTask) runs or 2 s after it ends: its end is in whole seconds, the step at
# least 3 of them later - DockDoor.ScoMinute
STEP_WINDOW = {"windows": (58, 5), "humidity": (56, 5)}
AFTER_TASK = 3


def second_of_minute(at):
    """The second of the minute, with its fraction, of a time of the app (2026-12-11T02:00:05.012Z)."""
    t = datetime.datetime.strptime(at.rstrip("Z"), "%Y-%m-%dT%H:%M:%S.%f")
    return t.second + t.microsecond / 1e6


def step_fault(kind, step):
    """None when the app's step {at, waited, task, afterTask, taskWaited} of <kind> began outside its window of SCO's
    minute, and not while SCO's task ran or less than AFTER_TASK whole seconds after its end, else what is wrong (also
    when it does not say how it found the task). A step that went because SCO's task ran longer than the app waits for
    it (task: timeout) is not a fault: a note line says where and when."""
    if not isinstance(step, dict) or not step.get("at"):
        return "no kpiStep"
    s, (before, after) = second_of_minute(step["at"]), STEP_WINDOW[kind]
    if s >= before or s < after:
        return step["at"]
    task, gap = step.get("task"), step.get("afterTask")
    if task == "timeout":
        print("note: the KPI issue step ({}) at {}: SCO's task ran longer than the app waits for it ({:g} s), "
              "the step went".format(kind, step["at"], step.get("taskWaited", 0)))
    elif task not in ("idle", "waited") or not isinstance(gap, (int, float)) or gap < AFTER_TASK:
        return "{}: task {}, {} s after its end".format(step["at"], task, gap)
    return None


def feed(t, runs, query=""):
    """POST the humidity feed (RUN + query); the answer is kept in <runs> for the check of the KPI issue steps."""
    status, body = t.call(RUN + query, method="POST")
    runs.append((RUN + query, status, body))
    return status, body


def damp_days(as_of, path=SAMPLE):
    """Very damp forecast days of a saved answer replayed on asOf at 07:00 (as the feed does): for each local day, the
    hours at THRESHOLD% or more, the first of them and the peak humidity of the day."""
    with open(path) as f:
        data = json.load(f)
    times = data["hourly"]["time"]
    day0 = datetime.date.fromisoformat(as_of)
    # its first day, the start of the storm, on asOf
    shift = day0 - datetime.date.fromisoformat(times[0][:10])
    now_local = "{}T{:02d}:00".format(as_of, REPLAY_HOUR)
    days = {}
    for t, rh in zip(times, data["hourly"]["relative_humidity_2m"]):
        t = (datetime.datetime.fromisoformat(t) + shift).strftime("%Y-%m-%dT%H:%M")
        if rh is None or t <= now_local:
            continue
        d = days.setdefault(t[:10], {"hours": 0, "first": None, "peak": 0})
        d["peak"] = max(d["peak"], int(rh))
        if rh >= THRESHOLD:
            d["hours"] += 1
            d["first"] = d["first"] or t.replace("T", " ") + ":00"
    return {d: v for d, v in days.items() if v["hours"]}


def damp_hours_by_day(as_of):
    return {d: v["hours"] for d, v in damp_days(as_of).items()}


def run_sample(t, runs):
    status, body = feed(t, runs, "?replay=sample")
    return status, body, damp_hours_by_day(t.as_of)


def open_issues(t):
    status, issues = t.call("/api/SC/scdata/v1/issues?triggerObjectId={}&status=open".format(KPI))
    return issues if status == 200 else []


def day_uid(day):
    return "HUMIDITY-{}-{}".format(LOCATION, day)


def run(t):
    runs = []
    # live Open-Meteo, one request
    status, body = feed(t, runs)
    result = body.get("result", "") if isinstance(body, dict) else str(body)
    if status == 200 and result.startswith("failed") and any(s in result for s in ("URLError", "timed out", "TimeoutError")):
        print("skipped: task 3: live Open-Meteo run (no network)")
    else:
        t.check("task 3: live Open-Meteo run answers without an error",
                (200, True), (status, "readings from open-meteo" in result and not result.startswith("failed")))

    status, body, expected = run_sample(t, runs)
    t.check("task 3: sample run answers without an error", (200, False), (status, str(body.get("result", "failed")).startswith("failed")))
    url = body.get("weatherUrl", "") if isinstance(body, dict) else ""
    if url:
        last = body.get("service", {}).get("lastRun", {})
        t.check("task 3: the last run of the service asked its WeatherUrl {} over HTTP".format(url), (True, True),
                (str(last.get("source", "")).startswith("http"), "readings from" in str(last.get("result", ""))))
        t.check("task 3: replay sample asks the service weather over HTTP", "http://weather:8080/sample/v1/forecast", body.get("source"))
        if "WEATHER_ON_HOST" in os.environ:
            t.check("task 3: the service weather runs with no port on the host", "running", os.environ["WEATHER_ON_HOST"])
    t.check("task 3: KPI {} = forecast hours at {}%+ in the sample replayed on asOf, 07:00".format(KPI, THRESHOLD),
            sum(expected.values()), t.get("/api/SC/scbi/v1/kpi/values/" + KPI)["values"][0]["value"])
    by_day = t.get("/api/SC/scbi/v1/kpi/values/{}?expandDimension=day".format(KPI))["values"]
    label = lambda d: "{:%b} {} {}".format(d, d.day, d.year)
    t.check_map("task 3: KPI by day",
                {label(datetime.date.fromisoformat(d)): h for d, h in expected.items()},
                {v["label"]: v["value"] for v in by_day if v["value"]})

    issues = open_issues(t)
    t.check_map("task 3: one open issue for each very damp day, raised by the KPI",
                {day_uid(d): 1 for d in expected}, Counter(i.get("impactedObjectId") for i in issues))
    got = {}
    for i in issues:
        _, day = t.call("/api/SC/scdata/v1/humiditydays/" + i.get("impactedObjectId", ""))
        got[i.get("impactedObjectId")] = (i.get("issueCategory"), i.get("impactedObjectType"), len(i.get("description", "")) <= 128,
                                          day.get("locationId") if isinstance(day, dict) else None,
                                          day.get("veryDampHours") if isinstance(day, dict) else None)
    t.check_map("task 3: issue category Humidity, impacted day of {}, description of 128 characters at most".format(LOCATION),
                {day_uid(d): ("Humidity", "HumidityDay", True, LOCATION, h) for d, h in expected.items()}, got)
    service = body.get("service", {}) if isinstance(body, dict) else {}
    t.check("task 3: feed host DockDoor.Humidity.Service runs in the SCO production",
            (1, 1, "OK"), (service.get("productionRunning"), service.get("enabled"), service.get("status")))

    first = {i.get("impactedObjectId"): i.get("uid") for i in issues}
    status, body, expected = run_sample(t, runs)
    issues = open_issues(t)
    t.check_map("task 3: repeated run: still one open issue for each very damp day",
                {day_uid(d): 1 for d in expected}, Counter(i.get("impactedObjectId") for i in issues))
    again = {i.get("impactedObjectId"): i.get("uid") for i in issues}
    t.check_map("task 3: repeated run keeps the issue of each day", first, again)
    _, readings = t.call("/api/SC/scdata/v1/humidityreadings?locationId=" + LOCATION)
    t.check("task 3: the readings of the replayed sample are marked sample forecast",
            ["sample forecast"], sorted({r.get("source") for r in readings}) if isinstance(readings, list) else None)

    # the dry forecast: the sample with every hour below 90%, the output of tools/dry_weather.py
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import dry_weather
    with open(SAMPLE) as f, open(DRY) as g:
        t.check("task 3: data/weather/open-meteo-dry.json is the dry sample of tools/dry_weather.py", dry_weather.dry(json.load(f)), json.load(g))
    status, body = feed(t, runs, "?replay=dry")
    t.check("task 3: dry forecast: no very damp hour, no open humidity issue", (200, 0, {}),
            (status, t.get("/api/SC/scbi/v1/kpi/values/" + KPI)["values"][0]["value"] or 0, Counter(i.get("impactedObjectId") for i in open_issues(t))))
    t.check("task 3: a replay other than sample, dry or dataset: 400", 400, t.call(RUN + "?replay=storm", method="POST")[0])

    # back to the forecast of the dataset
    status, body = feed(t, runs, "?replay=dataset")
    t.check("task 3: the forecast of the dataset is the source again", (200, True),
            (status, (body.get("source") == url if url else str(body.get("source", "")).endswith("open-meteo-sample.json"))
             if isinstance(body, dict) else None))

    # SCO's own task runs the KPI issue step every minute at second 0: each run of the feed above began its cube builds
    # and KPI issue step outside that moment and SCO's task (a run that failed before its builds has no step)
    faults = [(path, step_fault("humidity", b.get("kpiStep"))) for path, status, b in runs
              if status == 200 and isinstance(b, dict) and not str(b.get("result", "")).startswith("failed")]
    t.check("task 3: every run of the feed: its cube builds and KPI issue step began outside SCO's minute (not from 56 s to 5 s), "
            "and not while SCO's task ran or 2 s after it", [], [x for x in faults if x[1]])
