"""GET /api/dock-door/door/today, Sam's page: the fields of the answer and its numbers against the numbers of the
dock door counted from the CSV files and data/gate/ without IRIS (tests/gate_numbers.py, tests/gate_day.py).

1. The answer has exactly the fields of the page, in every block and every kind of what needs Sam.
2. On the day of data/gate/day.json (the contest snapshot, 09:00): under the floor, the price of turning back the
   short label, whom to call first and what each missing truck brings, the state of each question, what needs Sam,
   overnight, due today with the supplier's on-time count (task 1), the scanner lane - each equal to the numbers of
   tests/gate_day.py and tests/gate_numbers.py. The same at another hour of the clock (08:00).
3. The air of the next 24 hours: the humidity readings of SCO (task 3), damp at 90% or more, and the open humidity
   issues of the dashboard.
4. Sam's page has no input field but the sign-in form, and its scripts are ASCII; bad parameters 400; no login 401.
5. The actions of the page (call first, Sam's order on a line, the scanner, start over) are endpoints of other steps:
   asked with GET (nothing is done), a missing route gives a "note" line, not a failure, until the step builds it.
"""
import importlib.util
import json
import os
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")
API = "/api/dock-door/door/today"

FIELDS = {
    "top": {"asOf", "clock", "title", "subtitle", "underFloor", "needsSam", "overnight", "dueToday", "missing", "air",
            "scanner", "links", "demo"},
    "underFloor": {"part", "stock", "floor", "onTrucks"},
    "onTrucks": {"qty", "trucks"},
    "short_life_notice": {"kind", "shipmentId", "supplier", "part", "qty", "labelDate", "daysLeft", "scenario", "cost",
                          "actions"},
    "cost": {"paper", "usable", "floor", "otherOnTheWay", "replacementNotBefore", "lotsNext", "expiringIfTaken"},
    "call_first": {"kind", "shipmentId", "supplier", "covers", "actions"},
    "covers": {"part", "stock", "floor", "qty", "closesGap", "after"},
    "supplier_silent": {"kind", "issueId", "supplier", "shipmentId", "silentHours", "actions"},
    "new_date_missed": {"kind", "issueId", "supplier", "shipmentId", "promised", "actions"},
    "soft_goods_damp": {"kind", "issueId", "lotNumber", "part", "zone", "dampFrom"},
    "overnight": {"answered", "waiting", "handedToSam", "events"},
    "event": {"at", "source", "text"},
    "dueToday": {"shipmentId", "supplier", "onTime", "usualDelayDays", "window", "lines"},
    "line": {"part", "qty", "softGoods", "underFloor", "notice", "samOrder"},
    "missing": {"rank", "shipmentId", "supplier", "daysLate", "lines", "covers", "process", "issueId", "answer",
                "supplierPage", "report"},
    "process": {"state", "askedAt", "answerDueBy", "handedToSamAt", "calledFirstAt"},
    "answer": {"newDate", "by", "at"},
    "air": {"hours", "dampFrom", "rule", "issues"},
    "hour": {"at", "rh", "damp"},
    "links": {"tasks", "report", "startOver"},
    "demo": {"seat", "seats", "leaseEndsInSeconds"},
}
STATE = {"answered": "answered", "handedToSam": "with_sam", "waiting": "asked"}
# the actions of the page and the step that builds each endpoint
ACTIONS = [("POST", "/api/dock-door/door/missing/00000000-probe/call-first", "call first (line A, D1-dop)"),
           ("POST", "/api/dock-door/door/missing/00000000-probe/ask-again", "ask again (line A)"),
           ("POST", "/api/dock-door/door/line/00000000-probe/order", "Sam's order on a line (line A, D4)"),
           ("POST", "/api/dock-door/gate/arrival", "scan arrival (line A, D3)"),
           ("POST", "/api/dock-door/gate/move", "scan move (line A, D3, D5)"),
           ("POST", "/api/dock-door/demo/start-over", "start over (D6)")]


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tests", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_gate(name):
    with open(os.path.join(GATE, name), encoding="ascii") as f:
        return json.load(f)


def minute(ts):
    return ts.replace(" ", "T")[:16]


def check_fields(t, d):
    """1. Exactly the fields of the page."""
    bad = []

    def same(where, obj, kind):
        if obj is not None and set(obj) != FIELDS[kind]:
            bad.append("{}: {}".format(where, sorted(set(obj) ^ FIELDS[kind])))

    same("answer", d, "top")
    for u in d["underFloor"]:
        same("underFloor", u, "underFloor")
        same("underFloor.onTrucks", u["onTrucks"], "onTrucks")
    for x in d["needsSam"]:
        same("needsSam." + x["kind"], x, x["kind"])
        if x["kind"] == "short_life_notice":
            same("needsSam.cost", x["cost"], "cost")
        if x["kind"] == "call_first":
            same("needsSam.covers", x["covers"], "covers")
    same("overnight", d["overnight"], "overnight")
    for e in d["overnight"]["events"]:
        same("overnight.events", e, "event")
    for x in d["dueToday"]:
        same("dueToday", x, "dueToday")
        for l in x["lines"]:
            same("dueToday.lines", l, "line")
    for x in d["missing"]:
        same("missing", x, "missing")
        same("missing.covers", x["covers"], "covers")
        same("missing.process", x["process"], "process")
        same("missing.answer", x["answer"], "answer")
        for l in x["lines"]:
            same("missing.lines", l, "line")
    same("air", d["air"], "air")
    for h in d["air"]["hours"]:
        same("air.hours", h, "hour")
    for s in d["scanner"]:
        if set(s) not in ({"shipmentId", "action"}, {"lotNumber", "action"}):
            bad.append("scanner: {}".format(sorted(s)))
    same("links", d["links"], "links")
    same("demo", d["demo"], "demo")
    t.check("door today: exactly the fields of the page", [], bad[:5])


def expected(n, p, day, answers):
    """2. What the answer must say, from tests/gate_numbers.py (n) and tests/gate_day.py (p)."""
    notice = {(x["shipmentId"], l["lineNumber"]): l for x in day["notices"] for l in x["lines"]}
    trucks = {x["shipmentId"]: x for x in n["trucks"]}
    issues = {i["shipmentId"]: i for i in p["issues"]["list"]}
    answer = {a["shipmentId"]: a for a in answers["answers"]}
    out = {
        "underFloor": [(b["name"], b["usable"], b["lowerThreshold"], b["dueByAsOf"], b["dueByAsOfTrucks"]) for b in
                       sorted(n["belowThreshold"], key=lambda b: (b["usable"] / b["lowerThreshold"], b["item"]))],
        "refusal": [(r["shipmentId"], r["supplier"], r["name"], r["quantity"], r["labelDate"], r["daysLeft"],
                     notice[(r["shipmentId"], r["lineNumber"])].get("scenario", False), r["paper"], r["usable"],
                     r["floor"], sorted((o["quantity"], o["supplier"], "today" if o["status"] == "inWindow" else
                                         o["daysMissed"]) for o in r["otherOnTheWay"]), r["expiringIfTaken"])
                    for r in p["refusal"]],
        "order": [m["shipmentId"] for m in p["callFirst"]],
        "missing": {m["shipmentId"]: (m["rank"], m["supplier"], m["daysMissed"],
                                      None if not m["covers"] else
                                      (m["covers"]["name"], m["covers"]["usable"], m["covers"]["floor"],
                                       m["covers"]["quantity"], m["covers"]["closesGap"], m["covers"]["withThisTruck"]),
                                      len(trucks[m["shipmentId"]]["lines"]))
                    for m in p["callFirst"]},
        "process": {i: (STATE[x["state"]], minute(x["askedAt"]),
                        minute(x["handedToSamAt"]) if x["state"] == "handedToSam" else None,
                        answer[i]["newDate"] if x["state"] == "answered" else None) for i, x in issues.items()},
        "callFirst": [m["shipmentId"] for m in p["callFirst"]
                      if m["covers"] and issues[m["shipmentId"]]["state"] == "waiting"],
        "silent": [(m["shipmentId"], issues[m["shipmentId"]]["hoursSinceAsked"]) for m in p["callFirst"]
                   if issues[m["shipmentId"]]["state"] == "handedToSam"],
        "overnight": {k: p["issues"][k] for k in ("answered", "waiting", "handedToSam")},
        "dueToday": {x["shipmentId"]: (x["supplier"], next((s["onTime"], s["delivered"], s["usualDelayDays"])
                                                           for s in n["suppliers"] if s["id"] == x["supplierId"]),
                                       x["windowStart"], x["windowEnd"],
                                       [(l["name"], l["quantity"], notice[(x["shipmentId"], i)]["labelDate"])
                                        for i, l in zip(sorted(k[1] for k in notice if k[0] == x["shipmentId"]),
                                                        x["lines"])])
                     for x in n["trucks"] if x["status"] == "inWindow"},
        "scanner": [a["shipmentId"] for a in sorted(day["arrivals"], key=lambda a: (a["at"], a["shipmentId"]))],
    }
    return out


def got(d):
    """The same shape from the answer of the API."""
    first = {}
    for x in d["needsSam"]:
        first.setdefault(x["kind"], []).append(x)
    return {
        "underFloor": [(u["part"], u["stock"], u["floor"], u["onTrucks"]["qty"], u["onTrucks"]["trucks"])
                       for u in d["underFloor"]],
        "refusal": [(x["shipmentId"], x["supplier"], x["part"], x["qty"], x["labelDate"], x["daysLeft"], x["scenario"],
                     x["cost"]["paper"], x["cost"]["usable"], x["cost"]["floor"],
                     sorted((o["qty"], o["supplier"], o.get("due", o.get("lateDays"))) for o in x["cost"]["otherOnTheWay"]),
                     x["cost"]["expiringIfTaken"]) for x in first.get("short_life_notice", [])],
        "order": [m["shipmentId"] for m in d["missing"]],
        "missing": {m["shipmentId"]: (m["rank"], m["supplier"], m["daysLate"],
                                      None if not m["covers"] else
                                      (m["covers"]["part"], m["covers"]["stock"], m["covers"]["floor"],
                                       m["covers"]["qty"], m["covers"]["closesGap"], m["covers"]["after"]),
                                      len(m["lines"])) for m in d["missing"]},
        "process": {m["shipmentId"]: (m["process"]["state"], m["process"]["askedAt"], m["process"]["handedToSamAt"]
                                      if m["process"]["state"] == "with_sam" else None,
                                      (m["answer"] or {}).get("newDate")) for m in d["missing"]},
        "callFirst": [x["shipmentId"] for x in first.get("call_first", [])],
        "silent": [(x["shipmentId"], x["silentHours"]) for x in first.get("supplier_silent", [])],
        "overnight": {k: d["overnight"][k] for k in ("answered", "waiting", "handedToSam")},
        "dueToday": {x["shipmentId"]: (x["supplier"], (x["onTime"]["n"], x["onTime"]["m"], x["usualDelayDays"]),
                                       x["window"]["from"], x["window"]["to"],
                                       [(l["part"], l["qty"], (l["notice"] or {}).get("labelDate")) for l in x["lines"]])
                     for x in d["dueToday"]},
        "scanner": [s["shipmentId"] for s in d["scanner"] if s["action"] == "scan_arrival"],
    }


NAMES = {
    "underFloor": "under the floor: part, usable stock, floor, units and trucks with the window open or missed",
    "refusal": "the short label: label date, days left, on paper, usable, floor, the others on the way, cannot ship if taken",
    "order": "missing: the order to call them (the part furthest under its floor first; on a tie the truck that brings "
             "it back above the floor, then the later)",
    "missing": "missing: rank, supplier, days late, what it brings against the floor, lines",
    "process": "missing: the state of each question, asked at, with Sam since, the new date",
    "callFirst": "needs Sam: call first, the trucks under the floor whose question waits, in that order",
    "silent": "needs Sam: the questions with Sam and how long the supplier is silent",
    "overnight": "overnight: answered, waiting, handed to Sam",
    "dueToday": "due today: the trucks in their window, the supplier's on-time count (task 1) and usual delay, lines and labels",
    "scanner": "scanner: the trucks promised for today",
}


def compare(t, d, n, p, day, answers, at):
    want, have = expected(n, p, day, answers), got(d)
    for key in NAMES:
        name = "door today {}: {}".format(at, NAMES[key])
        if isinstance(want[key], dict):
            t.check_map(name, want[key], have[key])
        else:
            t.check(name, want[key], have[key])


def check_air(t, d, clock):
    a = d["air"]
    hours = [h["at"] for h in a["hours"]]
    start = datetime.fromisoformat(clock).replace(minute=0)
    t.check("door today: air, the 24 hours from the hour of the clock",
            [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(24)], hours)
    damp = [h for h in a["hours"] if h["damp"]]
    t.check("door today: air, damp at 90% or more; damp from the first damp hour",
            ([h["rh"] >= 90 for h in a["hours"]], None if not damp else damp[0]["at"][11:16]),
            ([h["damp"] for h in a["hours"]], a["dampFrom"] if not a["dampFrom"] else a["dampFrom"][-5:]))
    dash = t.get("/api/dock-door/dashboard")
    t.check("door today: air, the open humidity issues of SCO (task 3)", sorted(i["uid"] for i in dash["humidityIssues"]),
            sorted(i["uid"] for i in a["issues"]))


def check_page(t):
    status, page = t.call("/dock-door/", auth=False)
    t.check("door page: /dock-door/ opens Sam's page without a login", (200, True),
            (status, "<title>Dock Door - Sam's orders for today</title>" in str(page)))
    with open(os.path.join(ROOT, "src", "web", "index.html"), encoding="ascii") as f:
        html = f.read()
    login = html[html.find('<form id="login"'):html.find("</form>")]
    with open(os.path.join(ROOT, "src", "web", "door.js"), encoding="ascii") as f:
        script = f.read()
    t.check("door page: no input field but the sign-in form (index.html, door.js)",
            (login.count("<input"), False, False),
            (html.count("<input") + html.count("<textarea") + html.count("<select"),
             any(s in script for s in ('"input"', '"textarea"', '"select"')), "contenteditable" in html + script))
    bad = []
    for name in sorted(os.listdir(os.path.join(ROOT, "src", "web"))):
        if name.endswith(".js"):
            with open(os.path.join(ROOT, "src", "web", name), "rb") as f:
                if any(b > 127 for b in f.read()):
                    bad.append(name)
    t.check("door page: the scripts are ASCII", [], bad)


def run(t):
    g, gd = load("gate_numbers"), load("gate_day")
    folder = g.dataset_dir()
    day, answers = read_gate("day.json"), read_gate("recorded-answers.json")
    as_of = t.as_of

    started = time.time()
    status, d = t.call(API + "?asOf=" + as_of)
    took = time.time() - started
    t.check("door today: GET {}?asOf={} answers 200 for superuser".format(API, as_of), 200, status)
    if status != 200:
        print("note: the answer was: {}".format(str(d)[:300]))
        return
    t.timing("door today: the answer", took, 5)
    check_fields(t, d)
    t.check("door today: the day, the clock and the title", (as_of, day["dayStarts"][11:16] if as_of == day["asOf"]
                                                             else "09:00", "Sam's orders for today"),
            (d["asOf"], d["clock"], d["subtitle"]))
    dot = " " + chr(183) + " "
    t.check("door today: the title", "Dock Door{}{} {} {}{}{}".format(
        dot, int(as_of[8:]), datetime.fromisoformat(as_of).strftime("%b"), as_of[:4], dot, d["clock"]), d["title"])
    sam = t.call(API, auth=("sam", os.environ.get("SAM_PASSWORD") or "dockdoor"))
    t.check("door today: Sam reads the same answer", (200, d), sam)

    if as_of == day["asOf"]:
        n = g.compute(folder, as_of)
        compare(t, d, n, gd.compute(folder, day, answers), day, answers, day["dayStarts"][11:16])
        # another hour of the clock: the questions as they stood at 08:00
        early = dict(day, dayStarts=as_of + " 08:00:00")
        status, d8 = t.call(API + "?asOf={}&at=08:00".format(as_of))
        t.check("door today: at=08:00 answers 200 with the clock 08:00", (200, "08:00"), (status, d8.get("clock")))
        if status == 200:
            compare(t, d8, n, gd.compute(folder, early, answers), early, answers, "08:00")
    else:
        print("note: the numbers of the door are checked only on the day of data/gate/day.json ({})".format(day["asOf"]))
    check_air(t, d, as_of + " " + d["clock"])
    check_page(t)

    t.check("door today: a bad asOf or at: 400", [400, 400, 400],
            [t.call(API + q)[0] for q in ("?asOf=11.12.2026", "?asOf=2026-02-30", "?at=25:00")])
    t.check("door today: without a login: 401", 401, t.call(API, auth=False)[0])

    # asked with GET, so that nothing is done: a POST route answers GET with 405, a missing route with 404
    for method, path, what in ACTIONS:
        status, body = t.call(path)
        if status == 404 and not isinstance(body, dict):
            print("note: waiting for the endpoint of {}: {} {}".format(what, method, path))
        else:
            t.check("door action endpoint is there: {}".format(what), True, True)
