"""GET /api/dock-door/door/today, Sam's page: the fields of the answer and its numbers against the numbers of the
dock door counted from the CSV files and data/gate/ without IRIS (tests/gate_numbers.py, tests/gate_day.py).

1. The answer has exactly the fields of the page, in every block and every kind of what needs Sam.
2. On the day of data/gate/day.json (the contest snapshot, 09:00, the recorded day begun again): under the floor, the
   price of turning back the short label (all its fields, as tests/test_door_cost.py checks the price SCO counts for
   the line), whom to call first and what each missing truck brings (the answered ones
   last), the state of each question as SCO keeps it, what needs Sam, overnight, due today with the supplier's
   on-time count (task 1), the scanner lane - each equal to the numbers of tests/gate_day.py and tests/gate_numbers.py
   (the replacement not before: asOf plus the supplier's lead time from the CSV files).
   The door shows the warehouse clock: another day or hour is 400.
3. The air of the next 24 hours: the humidity readings of SCO (task 3), damp at 90% or more, and the open humidity
   issues of the dashboard.
4. Sam's page has no input field but the sign-in form, and its scripts are ASCII; bad parameters 400; no login 401.
5. The buttons of the page through the API, each read back from the page's answer and from SCO: "Call first" on the
   first truck to call, "Refuse at the door" on the short label and "Take it" on another line, the supplier's answer
   on the link of the first truck; then the recorded day begun again. The actions of other steps (the scanner, start
   over) are asked with GET (nothing is done): a missing route gives a "note" line, not a failure, until the step
   builds it.
"""
import importlib.util
import json
import os
import time
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")
API = "/api/dock-door/door/today"
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
CATEGORY = "Supplier owes a date"
# a reading of the delivery windows waits outside SCO's own KPI issue step at second 0 of each minute and SCO's task: up
# to 7 s more by the clock, and up to 3 s more after the end of SCO's task, for a start over, for an answer before its
# issue closes and for what the supplier process takes after such a reading (DockDoor.ScoMinute)
STEP_WAIT_S = 10

FIELDS = {
    "top": {"asOf", "clock", "title", "subtitle", "expiring", "rules", "underFloor", "needsSam", "overnight",
            "dueToday", "missing", "air", "scanner", "links", "demo"},
    "expiring": {"shortLabels", "pct"},
    "rules": {"callFirst", "silentMinutes", "callFirstMinutes"},
    "underFloor": {"part", "stock", "floor", "onTrucks"},
    "onTrucks": {"qty", "trucks"},
    "short_life_notice": {"kind", "shipmentId", "supplier", "part", "qty", "labelDate", "daysLeft", "scenario",
                          "checked", "cost", "actions"},
    "checked": {"lines", "trucks"},
    "cost": {"paper", "usable", "floor", "otherOnTheWay", "replacementNotBefore", "lotsNext", "expiringIfTaken"},
    "call_first": {"kind", "shipmentId", "supplier", "covers", "actions"},
    "covers": {"part", "stock", "today", "floor", "qty", "closesGap", "after"},
    "supplier_silent": {"kind", "issueId", "supplier", "shipmentId", "silentHours", "actions"},
    "new_date_missed": {"kind", "issueId", "supplier", "shipmentId", "promised", "actions"},
    "soft_goods_damp": {"kind", "issueId", "lotNumber", "part", "zone", "dampFrom", "handedToSamAt"},
    "overnight": {"answered", "waiting", "handedToSam", "events"},
    "event": {"at", "source", "text"},
    "dueToday": {"shipmentId", "supplier", "onTime", "usualDelayDays", "window", "lines"},
    "line": {"part", "qty", "softGoods", "underFloor", "notice", "samOrder", "samOrderAt", "replacement"},
    "replacement": {"issueId", "process", "supplierPage", "answer"},
    "missing": {"rank", "shipmentId", "supplier", "daysLate", "lines", "covers", "process", "issueId", "answer",
                "supplierPage"},
    "process": {"state", "askedAt", "answerDueBy", "handedToSamAt", "calledFirstAt"},
    "answer": {"newDate", "by", "at"},
    "air": {"hours", "dampFrom", "rule", "source", "issues"},
    "lotIssue": {"issueId", "state", "openedAt", "moveDueBy", "handedToSamAt", "dampFrom"},
    "hour": {"at", "rh", "damp"},
    "links": {"tasks", "startOver"},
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
    same("expiring", d["expiring"], "expiring")
    same("rules", d["rules"], "rules")
    for u in d["underFloor"]:
        same("underFloor", u, "underFloor")
        same("underFloor.onTrucks", u["onTrucks"], "onTrucks")
    for x in d["needsSam"]:
        same("needsSam." + x["kind"], x, x["kind"])
        if x["kind"] == "short_life_notice":
            same("needsSam.cost", x["cost"], "cost")
            same("needsSam.checked", x["checked"], "checked")
        if x["kind"] == "call_first":
            same("needsSam.covers", x["covers"], "covers")
    same("overnight", d["overnight"], "overnight")
    for e in d["overnight"]["events"]:
        same("overnight.events", e, "event")
    for x in d["dueToday"]:
        same("dueToday", x, "dueToday")
        for l in x["lines"]:
            same("dueToday.lines", l, "line")
            same("dueToday.lines.replacement", l["replacement"], "replacement")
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
        if set(s) not in ({"shipmentId", "action"}, {"lotNumber", "part", "action", "issue"}):
            bad.append("scanner: {}".format(sorted(s)))
        if s.get("issue") is not None:
            same("scanner.issue", s["issue"], "lotIssue")
    same("links", d["links"], "links")
    same("demo", d["demo"], "demo")
    t.check("door today: exactly the fields of the page", [], bad[:5])


def expected(n, p, day, answers):
    """2. What the answer must say, from tests/gate_numbers.py (n) and tests/gate_day.py (p)."""
    notice = {(x["shipmentId"], l["lineNumber"]): l for x in day["notices"] for l in x["lines"]}
    trucks = {x["shipmentId"]: x for x in n["trucks"]}
    issues = {i["shipmentId"]: i for i in p["issues"]["list"]}
    answer = {a["shipmentId"]: a for a in answers["answers"]}
    # Missing: the trucks without an answer first, then the answered ones, each part in the order to call them
    calls = sorted(p["callFirst"], key=lambda m: issues[m["shipmentId"]]["state"] == "answered")
    rank = {m["shipmentId"]: i + 1 for i, m in enumerate(calls)}
    out = {
        "underFloor": [(b["name"], b["usable"], b["lowerThreshold"], b["dueByAsOf"], b["dueByAsOfTrucks"]) for b in
                       sorted(n["belowThreshold"], key=lambda b: (b["usable"] / b["lowerThreshold"], b["item"]))],
        "refusal": [(r["shipmentId"], r["supplier"], r["name"], r["quantity"], r["labelDate"], r["daysLeft"],
                     notice[(r["shipmentId"], r["lineNumber"])].get("scenario", False), r["paper"], r["usable"],
                     r["floor"], sorted((o["quantity"], o["supplier"], "today" if o["status"] == "inWindow" else
                                         o["daysMissed"]) for o in r["otherOnTheWay"]), r["expiringIfTaken"])
                    for r in p["refusal"]],
        "order": [m["shipmentId"] for m in calls],
        "missing": {m["shipmentId"]: (rank[m["shipmentId"]], m["supplier"], m["daysMissed"],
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
    "price": "the short label: every field of its price (on paper, usable, floor, the others on the way, replacement not "
             "before asOf + the supplier's lead time, lots/next, cannot ship if taken), as tests/test_door_cost.py",
    "order": "missing: the trucks without an answer first, each part in the order to call them (the part furthest "
             "under its floor first; on a tie the truck that brings it back above the floor, then the later)",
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
    cost = load("test_door_cost")
    want["price"] = [cost.price(t, load("gate_numbers"), r)[0] for r in p["refusal"]]
    have["price"] = [cost.facts(x["cost"]) for x in d["needsSam"] if x["kind"] == "short_life_notice"]
    for key in NAMES:
        name = "door today {}: {}".format(at, NAMES[key])
        if isinstance(want[key], dict):
            t.check_map(name, want[key], have[key])
        else:
            t.check(name, want[key], have[key])

    # what a missing truck brings: usable now + the usable units on today's trucks + its own units = after
    covers = [x["covers"] for x in d["missing"] + [y for y in d["needsSam"] if y["kind"] == "call_first"] if x["covers"]]
    t.check("door today {}: every covers adds up: now + on today's trucks + on this truck = after".format(at), [],
            [c for c in covers if c["stock"] + c["today"] + c["qty"] != c["after"]])
    t.check_map("door today {}: covers, the usable units on today's trucks (tests/gate_day.py)".format(at),
                {m["shipmentId"]: m["covers"]["afterTodaysTrucks"] - m["covers"]["usable"] for m in p["callFirst"] if m["covers"]},
                {m["shipmentId"]: m["covers"]["today"] for m in d["missing"] if m["covers"]})
    # the notice lines of the trucks due or overdue today against the 21-day rule: how many, and how many fail
    cutoff = (date.fromisoformat(d["asOf"]) + timedelta(days=21)).isoformat()
    due = {x["shipmentId"] for x in n["trucks"] if x["status"] != "later"}
    lines = [(x["shipmentId"], l["labelDate"]) for x in day["notices"] if x["shipmentId"] in due for l in x["lines"]]
    t.check("door today {}: the short label says how many notice lines on how many trucks were checked, and the day's "
            "short labels".format(at),
            ([{"lines": len(lines), "trucks": len({s for s, _ in lines})}] * len(p["refusal"]),
             sum(1 for _, lab in lines if lab < cutoff)),
            ([x["checked"] for x in d["needsSam"] if x["kind"] == "short_life_notice"], d["expiring"]["shortLabels"]))
    t.check("door today {}: the stock that cannot ship, as the page of the four tasks reads it (task 4)".format(at),
            t.get("/api/dock-door/dashboard")["kpis"]["expiringInventory"]["pct"], d["expiring"]["pct"])


def check_rule(t, d, p):
    """The company's rule of whom to call first, Sam's switch (POST /door/rule, the setting CallFirstRule of the
    supplier process in the SCO production): by "late" the trucks most days past their window first (the answered ones
    last), "Call first" on the first three whose question waits, GET /door/missing in the same order; back to "floor",
    the page's answer is the one before."""
    t.check("door rule: the company's rules on the page: whom to call first by floor, the supplier has 1440 minutes, "
            "120 after Call first", {"callFirst": "floor", "silentMinutes": 1440, "callFirstMinutes": 120}, d["rules"])
    issues = {i["shipmentId"]: i for i in p["issues"]["list"]}
    want = sorted(p["callFirstLate"], key=lambda s: issues[s]["state"] == "answered")
    t.check("door rule: a bad value 400; the scanner 403",
            (400, 400, 403), tuple(t.call("/api/dock-door/door/rule", method="POST", auth=a, body=b)[0] for a, b in (
                (SAM, {"callFirst": "cheapest"}), (SAM, {}), (("scanner", "dockscan"), {"callFirst": "late"}))))
    start = time.time()
    status, r = t.call("/api/dock-door/door/rule", method="POST", auth=SAM, body={"callFirst": "late"})
    t.timing("door rule: Sam's switch to late, written in the production", time.time() - start, 3)
    started = time.time()
    _, late = t.call(API, auth=SAM)
    t.timing("door rule: the page's answer by late", time.time() - started, 5)
    _, m = t.call("/api/dock-door/door/missing", auth=SAM)
    t.check("door rule: Sam switches to late: 200, the setting of the process in the production (GET /day) is late",
            (200, "late", "late", "late"),
            (status, r.get("callFirstRule") if isinstance(r, dict) else r, t.get("/api/dock-door/day")["process"].get("callFirstRule"),
             (late.get("rules") or {}).get("callFirst")))
    t.check("door rule: by late, Missing has the trucks most days late first (the answered last); Call first on the "
            "first three whose question waits; GET /door/missing in the same order",
            (want, [s for s in want if issues[s]["state"] == "waiting"][:3], [s for s in want if issues[s]["state"] != "answered"]),
            ([x["shipmentId"] for x in late["missing"]], [x["shipmentId"] for x in late["needsSam"] if x["kind"] == "call_first"],
             [x["shipmentId"] for x in m.get("missing", []) if not x.get("answer")]))
    t.check("door rule: the first truck to call by late is not the one by floor ({})".format(d["missing"][0]["shipmentId"][:8]),
            True, late["missing"][0]["shipmentId"] != d["missing"][0]["shipmentId"])
    status, _ = t.call("/api/dock-door/door/rule", method="POST", auth=SAM, body={"callFirst": "floor"})
    _, back = t.call(API, auth=SAM)
    t.check("door rule: back to floor: the page's answer is the one before", (200, True), (status, back == d))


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


def wait(fn, timeout=120, step=0.2):
    """fn() until it is true or the time is over; returns (value, seconds). The time is not a budget: a slow machine
    waits longer, the times of the steps are their own lines (t.timing)."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def settled(d):
    """True once the supplier processes have caught up with the clock: every question asked (none still "opened"),
    none silent past its due time and not yet handed to Sam, every answered one closed by its process."""
    return all(m["issueId"] and m["process"]["state"] not in ("opened", "silent")
               and (not m["answer"] or m["process"]["state"] == "answered") for m in d["missing"])


def today_settled(t):
    """The answer of the door once the processes have caught up (they do within seconds of the start of the day)."""
    status, d = t.call(API)
    return d if status == 200 and isinstance(d, dict) and settled(d) else None


def row(d, sid):
    return next((m for m in d["missing"] if m["shipmentId"] == sid), None)


def shift(clock, as_of, hours):
    return (datetime.fromisoformat(as_of + " " + clock) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")


def check_actions(t, d, p):
    """5. The buttons of the page, each through its API call as Sam, then the page's answer and SCO itself."""
    as_of, clock = d["asOf"], d["clock"]
    now = as_of + "T" + clock
    first = p["callFirst"][0]
    sid = first["shipmentId"]

    # Call first: the question of the first truck to call is asked again now, the answer due in two hours
    start = time.time()
    status, c = t.call("/api/dock-door/door/missing/" + sid + "/call-first", method="POST", auth=SAM)
    status2, after = t.call(API, auth=SAM)
    t.timing("door buttons: Call first -> the page's answer shows it", time.time() - start, 5 + STEP_WAIT_S)
    m = row(after, sid) or {}
    t.check("door buttons: Call first on {} ({}): called first by Sam {}, answer due by {}, then yours".format(
            sid[:8], first["supplier"], clock, shift(clock, as_of, 2)[11:]),
            (200, 200, "asked", now, shift(clock, as_of, 2), m.get("issueId")),
            (status, status2, (m.get("process") or {}).get("state"), (m.get("process") or {}).get("calledFirstAt"),
             (m.get("process") or {}).get("answerDueBy"), c.get("issue") if isinstance(c, dict) else c))
    t.check("door buttons: after Call first that truck waits for Sam no more; the other trucks to call stay",
            [x["shipmentId"] for x in d["needsSam"] if x["kind"] == "call_first" and x["shipmentId"] != sid],
            [x["shipmentId"] for x in after["needsSam"] if x["kind"] == "call_first"])

    # Refuse at the door on the short label, Take it on another line of the same truck
    r = p["refusal"][0]
    truck = next(x for x in after["dueToday"] if x["shipmentId"] == r["shipmentId"])
    other = next(l["part"] for l in truck["lines"] if l["part"] != r["name"])
    order = "/api/dock-door/door/line/" + r["shipmentId"] + "/order"
    start = time.time()
    status, o = t.call(order, method="POST", auth=SAM, body={"part": r["name"], "order": "refuse_at_door"})
    status2, _ = t.call(order, method="POST", auth=SAM, body={"part": other, "order": "take"})
    _, after = t.call(API, auth=SAM)
    t.timing("door buttons: Refuse at the door -> the page's answer shows the order and the open issue", time.time() - start, 10 + STEP_WAIT_S)
    lines = {l["part"]: l for x in after["dueToday"] if x["shipmentId"] == r["shipmentId"] for l in x["lines"]}
    ref, take = lines.get(r["name"], {}), lines.get(other, {})
    rep = ref.get("replacement") or {}
    t.check("door buttons: Refuse at the door on {} {} ({}): the order in the line at {}, the question of the "
            "replacement asked; Take it on {}: the order, no question".format(r["quantity"], r["name"], r["shipmentId"][:8],
                                                                               clock, other),
            (200, 200, "refuse_at_door", now, "asked", True, "take", now, None),
            (status, status2, ref.get("samOrder"), ref.get("samOrderAt"), (rep.get("process") or {}).get("state"),
             str(rep.get("supplierPage")).startswith("/dock-door/supplier/"), take.get("samOrder"), take.get("samOrderAt"),
             take.get("replacement")))
    t.check("door buttons: after Sam's order the short label waits for him no more", [],
            [x["shipmentId"] for x in after["needsSam"] if x["kind"] == "short_life_notice"])
    _, price = t.call("/api/dock-door/door/line/" + r["shipmentId"] + "/cost?part=" + r["item"], auth=SAM)
    t.check("door buttons: the order in the line is the one of the price of the line (GET .../cost, DockDoor.Door.Cost)",
            (ref.get("samOrder"), ref.get("samOrderAt")),
            (price.get("samOrder"), price.get("samOrderAt")) if isinstance(price, dict) else price)
    i = t.get("/api/SC/scdata/v1/issues/" + rep["issueId"]) if rep.get("issueId") else {}
    t.check("door buttons: the issue of the refusal in SCO: {}, open, {}, the one of Sam's order".format(CATEGORY, r["supplier"]),
            (CATEGORY, "open", r["supplier"], o.get("issue") if isinstance(o, dict) else o),
            (i.get("issueCategory"), i.get("status"), json.loads(i.get("issueData") or "{}").get("supplier"), rep.get("issueId")))

    # the supplier answers on the link of the first truck: the new date of the recorded day for it
    new = first["covers"]["backAboveFloor"]["on"]
    link = "/api/dock-door/supplier/" + str(m.get("supplierPage")).rsplit("/", 1)[-1]
    start = time.time()
    status, a = t.call(link + "/answer", auth=False, method="POST", body={"newDate": new})
    after, _ = wait(lambda: (lambda x: x if x and (row(x, sid) or {}).get("process", {}).get("state") == "answered" else None)(
        t.call(API, auth=SAM)[1]))
    t.timing("door buttons: the supplier's answer -> the page's answer shows the issue closed", time.time() - start if after else None, 10 + STEP_WAIT_S)
    m = row(after or {"missing": []}, sid) or {}
    unanswered = [x["shipmentId"] for x in (after or {}).get("missing", []) if not x["answer"]]
    t.check("door buttons: the answer {} on the link of {}: in Missing after the {} still unanswered, answered by {}, "
            "{} back above the floor: {} of {}".format(new, sid[:8], len(unanswered), first["supplier"],
                                                      first["covers"]["name"], first["covers"]["withThisTruck"], first["covers"]["floor"]),
            (200, len(unanswered) + 1, {"newDate": new, "by": first["supplier"]}, True, first["covers"]["withThisTruck"]),
            (status, m.get("rank"), {k: (m.get("answer") or {}).get(k) for k in ("newDate", "by")},
             (m.get("covers") or {}).get("closesGap"), (m.get("covers") or {}).get("after")))
    t.check("door buttons: the answered truck waits for Sam no more", [],
            [x["kind"] for x in (after or {}).get("needsSam", []) if x.get("shipmentId") == sid])
    i = t.get("/api/SC/scdata/v1/issues/" + m["issueId"]) if m.get("issueId") else {}
    t.check("door buttons: SCO itself: the new date of the supply shipment, the issue closed with the supplier's name",
            (new, "closed", first["supplier"]),
            (str(t.get("/api/SC/scdata/v1/supplyshipments/" + sid).get("estimatedTimeOfArrival"))[:10], i.get("status"),
             i.get("resolutionUser")))

    # back: the recorded day of data/gate/ from 09:00 (the state after ./setup.sh)
    status, _ = t.call("/api/dock-door/day/start-over", method="POST")
    back, took = wait(lambda: today_settled(t))
    t.check("door buttons: start over: the questions of the morning again, no order of Sam's", (200, d["overnight"], []),
            (status, (back or {}).get("overnight"),
             [l["samOrder"] for x in (back or {}).get("dueToday", []) for l in x["lines"] if l["samOrder"]]))


def run(t):
    g, gd = load("gate_numbers"), load("gate_day")
    folder = g.dataset_dir()
    day, answers = read_gate("day.json"), read_gate("recorded-answers.json")
    as_of = t.as_of

    # the processes catch up within seconds of the start of the day (the tests before this one begin it again)
    _, took = wait(lambda: today_settled(t))
    t.timing("door today: the supplier processes caught up with the clock (asked, handed to Sam, closed by answers)", took, 20 + STEP_WAIT_S)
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
    sam = t.call(API, auth=SAM)
    t.check("door today: Sam reads the same answer", (200, d), sam)
    # the door shows the warehouse clock of SCO: its own day and hour answer, another one is 400
    other_day = str(date.fromisoformat(as_of) - timedelta(days=1))
    t.check("door today: asOf and at of the warehouse clock answer 200; another day or hour: 400 notTheClock",
            (200, 400, "notTheClock", 400, "notTheClock"),
            (t.call(API + "?asOf={}&at={}".format(as_of, d["clock"]))[0],) + tuple(
                x for q in ("?at=08:00", "?asOf=" + other_day) for x in (lambda r: (r[0], r[1].get("reason")
                                                                                  if isinstance(r[1], dict) else r[1]))(t.call(API + q))))

    p = None
    if as_of == day["asOf"]:
        n = g.compute(folder, as_of)
        p = gd.compute(folder, day, answers)
        compare(t, d, n, p, day, answers, day["dayStarts"][11:16])
        check_rule(t, d, p)
    else:
        print("note: the numbers of the door are checked only on the day of data/gate/day.json ({})".format(day["asOf"]))
    check_air(t, d, as_of + " " + d["clock"])
    check_page(t)

    t.check("door today: a bad asOf or at: 400", [400, 400, 400],
            [t.call(API + q)[0] for q in ("?asOf=11.12.2026", "?asOf=2026-02-30", "?at=25:00")])
    t.check("door today: without a login: 401", 401, t.call(API, auth=False)[0])
    if p is not None:
        check_actions(t, d, p)

    # asked with GET, so that nothing is done: a POST route answers GET with 405, a missing route with 404
    for method, path, what in ACTIONS:
        status, body = t.call(path)
        if status == 404 and not isinstance(body, dict):
            print("note: waiting for the endpoint of {}: {} {}".format(what, method, path))
        else:
            t.check("door action endpoint is there: {}".format(what), True, True)
