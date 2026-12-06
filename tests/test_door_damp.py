"""Damp air at the dock door: task 3 where it works on the door's day.

1. The forecast: the saved storm (data/weather/open-meteo-sample.json) is replayed with its first day on asOf, so the
   air of the door's day is damp from 10:00: the readings of SCO for asOf are those of the sample's first day, marked
   "sample forecast"; Sam's page at 09:00 says "damp from 10:00: soft goods go to the dry zone".
2. The air band of Sam's page carries the open issues of the damp days of task 3: one for each very damp forecast day
   of the sample replayed so (counted here from the file), the same as the open humidity issues of SCO.
3. No lot from the weekend: after start over no lot of the door stands by the door, there is no issue of soft goods
   in damp air and nothing of the kind waits for Sam.
4. cbe56f78 arrives at 09:40: its soft goods - Candy Canes and Gingerbread House Kit - go to the dry zone by the
   forecast, "damp from 10:00", in the answer of the arrival and in SCO; the other line to the main floor.
5. 7ccb5465 arrives at 10:40: its candy lot is put by the door (the one exception of data/gate/day.json) in a damp hour,
   so an issue "Soft goods in damp air" opens in SCO on the lot, its move due 60 minutes later; the scanner lane of
   Sam's page shows the lot with its issue; the scan of the move closes the issue ("Closed by move"), the lot is in the
   dry zone in SCO and leaves the lane.
6. Again from the start: the lot by the door, the warehouse clock at 11:39 - the issue is not Sam's yet; at 11:40 it is
   (SCO: owner sam, severity 1, his text; Sam's page: needsSam soft_goods_damp); the scan of the move closes it.
7. Start over at the end: no issue of soft goods in damp air left.
The expected numbers come from data/weather/open-meteo-sample.json, data/gate/day.json and products.csv, not from the app.
"""
import importlib.util
import json
import os
import time
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "/api/dock-door/door/today"
ARRIVAL, MOVE = "/api/dock-door/gate/arrival", "/api/dock-door/gate/move"
SCDATA = "/api/SC/scdata/v1/"
SCANNER = ("scanner", "dockscan")
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
CATEGORY = "Soft goods in damp air"
TRIGGER = "DoorDampAir"
THRESHOLD = 90
LOCATION = "LOC-WARE-001"
MOVE_MINUTES = 60
SOFT = ("Cookies", "Candy")
EXCEPTION = "put by the door: the exception of the recorded day"


def sample(as_of):
    """The hours of the saved storm replayed with its first day on asOf: {"YYYY-MM-DD HH:MM": relative humidity}."""
    with open(os.path.join(ROOT, "data", "weather", "open-meteo-sample.json")) as f:
        data = json.load(f)
    times = data["hourly"]["time"]
    shift = date.fromisoformat(as_of) - date.fromisoformat(times[0][:10])
    return {(datetime.fromisoformat(x) + shift).strftime("%Y-%m-%d %H:%M"): rh
            for x, rh in zip(times, data["hourly"]["relative_humidity_2m"]) if rh is not None}


def first_damp(hours, at):
    """The first damp hour from the hour of `at` to the end of its day, "HH:MM" (None when there is none)."""
    start = at[:13] + ":00"
    return next((h[11:] for h in sorted(hours) if start <= h and h[:10] == at[:10] and hours[h] >= THRESHOLD), None)


def task3():
    spec = importlib.util.spec_from_file_location("task3", os.path.join(ROOT, "tests", "test_task3_humidity.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait(fn, timeout=120, step=0.2):
    """fn() until it is true or the time is over; returns (value, seconds). The time is not a budget: a slow machine
    waits longer, the times of the steps are their own lines (t.timing)."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "day.json")) as f:
        day = json.load(f)
    if t.as_of != day["asOf"]:
        print("note: the door's records are for {}, the app's asOf is {}: damp air at the door is checked only on that day".format(day["asOf"], t.as_of))
        return
    hours = sample(t.as_of)
    category = {r["ID"]: r["Category"] for r in t.csv("products.csv")}
    recorded = {a["shipmentId"][:8]: a for a in day["arrivals"]}
    exception = day["moves"][0]

    def damp_issues(status=None):
        status_, got = t.call(SCDATA + "issues?triggerObjectId=" + TRIGGER + ("&status=" + status if status else ""))
        return got if status_ == 200 and isinstance(got, list) else []

    def today():
        return t.get(API)

    def moves_in_lane(d):
        return [s for s in d["scanner"] if s["action"] == "scan_move"]

    def needs_damp(d):
        return [x for x in d["needsSam"] if x["kind"] == "soft_goods_damp"]

    def start_over():
        status, _ = t.call("/api/dock-door/day/start-over", method="POST")
        return status

    def clock(to):
        return t.call("/api/dock-door/day/clock?to=" + to.replace(" ", "T"), method="POST")[0]

    # 1. the forecast of the door's day: the saved storm from asOf, as the service weather serves it
    status, _ = t.call("/api/dock-door/humidity/run?replay=dataset", method="POST")
    t.check("damp: the humidity feed runs on the forecast of the dataset", 200, status)
    _, readings = t.call(SCDATA + "humidityreadings?locationId=" + LOCATION)
    readings = readings if isinstance(readings, list) else []
    of_day = {r["readingTime"].replace("T", " ")[:16]: r.get("relativeHumidity") for r in readings if r.get("readingTime", "").startswith(t.as_of)}
    want_damp = [h[11:] for h in sorted(hours) if h.startswith(t.as_of) and hours[h] >= THRESHOLD]
    t.check("damp: the readings of SCO on {}: the first day of the saved storm, damp {}; marked sample forecast".format(t.as_of, ", ".join(want_damp)),
            (want_damp, ["sample forecast"]),
            ([h[11:] for h in sorted(of_day) if (of_day[h] or 0) >= THRESHOLD], sorted({r.get("source") for r in readings})))
    t.check("damp: start over: 200", 200, start_over())
    d = today()
    want_from = first_damp(hours, t.as_of + " " + d["clock"])
    t.check("damp: Sam's page at {}: the air damp from {}, its rule, the source of the readings".format(d["clock"], want_from),
            (want_from, "damp from {}: soft goods go to the dry zone".format(want_from), "sample forecast"),
            (d["air"]["dampFrom"], d["air"]["rule"], d["air"]["source"]))
    t.check("damp: the door's day is damp from 10:00 (the saved storm starts on the day of the door)", "10:00", want_from)

    # 2. the issues of the damp days of task 3 in the air band
    days = task3().damp_days(t.as_of)
    want = sorted("HUMIDITY-{}-{}".format(LOCATION, x) for x in days)
    _, sco = t.call(SCDATA + "issues?triggerObjectId=WarehouseDampHours&status=open")
    t.check("damp: the air band carries the open issues of the damp days of task 3 ({}), the same as SCO's".format(
            ", ".join("{} {}".format(int(x[8:]), date.fromisoformat(x).strftime("%b")) for x in sorted(days))),
            (want, want, True), (sorted(i["day"] for i in d["air"]["issues"]),
                                 sorted(i.get("impactedObjectId") for i in sco) if isinstance(sco, list) else sco,
                                 all(i["description"].startswith("Damp air on ") for i in d["air"]["issues"])))

    # 3. no lot from the weekend
    t.check("damp: no lot from the weekend: after start over no lot of the door, no issue of soft goods in damp air, none in the lane or for Sam",
            ([], [], [], []), (t.get(SCDATA + "doorreceipts"), damp_issues(), moves_in_lane(d), needs_damp(d)))

    # 4. cbe56f78 at 09:40: soft goods to the dry zone by the forecast
    rec = recorded["cbe56f78"]
    status, a = t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": rec["shipmentId"]})
    a = a if isinstance(a, dict) else {}
    damp_from = first_damp(hours, rec["at"])
    want = [(l["name"], "dry" if category[l["item"]] in SOFT and damp_from else "main",
             ("damp from " + damp_from if damp_from else "no damp hour today") if category[l["item"]] in SOFT else "") for l in rec["lines"]]
    t.check("damp: cbe56f78 at {}: Candy Canes and Gingerbread House Kit to the dry zone, damp from {}; the rest to the main floor".format(rec["at"][11:16], damp_from),
            (200, want, damp_from, "damp from {}: soft goods go to the dry zone".format(damp_from)),
            (status, [(l.get("part"), l.get("zone"), l.get("zoneWhy")) for l in a.get("lines", [])], (a.get("air") or {}).get("dampFrom"), (a.get("air") or {}).get("rule")))
    t.check("damp: cbe56f78: the zones of its lots in SCO", [(l["lotNumber"], w[1]) for l, w in zip(rec["lines"], want)],
            [(l["lotNumber"], (lambda r: r[1].get("locationNumber") if isinstance(r[1], dict) else r[0])(t.call(SCDATA + "productinventories/" + l["lotNumber"]))) for l in rec["lines"]])
    t.check("damp: cbe56f78: no lot of it by the door, no issue of soft goods in damp air", ([], []), (a.get("dampIssues"), damp_issues()))

    # 5. 7ccb5465 at 10:40: the exception by the door, its issue, the scan of the move
    rec = recorded["7ccb5465"]
    lot = exception["lotNumber"]
    opened_at = rec["at"]
    due = (datetime.fromisoformat(opened_at) + timedelta(minutes=MOVE_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
    status, a = t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": rec["shipmentId"]})
    a = a if isinstance(a, dict) else {}
    by_lot = {l.get("lotNumber"): l for l in a.get("lines", [])}
    issues = damp_issues("open")
    issue = issues[0] if len(issues) == 1 else {}
    data = json.loads(issue.get("issueData") or "{}")
    t.check("damp: 7ccb5465 at {}: {} put by the door ({}) in a damp hour".format(opened_at[11:16], exception["name"], exception["from"]),
            (200, "dock", EXCEPTION, first_damp(hours, opened_at) is not None), (status, by_lot.get(lot, {}).get("zone"), by_lot.get(lot, {}).get("zoneWhy"),
                                                                             hours.get(opened_at[:13] + ":00", 0) >= THRESHOLD))
    t.check("damp: the issue Soft goods in damp air opens in SCO on the lot, its move due {} minutes later; the answer names it".format(MOVE_MINUTES),
            (1, CATEGORY, "ProductInventory", lot, "externalEvent", opened_at, due, "10:00", [{"lotNumber": lot, "issueId": issue.get("uid"), "moveDueBy": due}]),
            (len(issues), issue.get("issueCategory"), issue.get("impactedObjectType"), issue.get("impactedObjectId"), issue.get("triggerType"),
             data.get("openedAt"), data.get("moveDueBy"), data.get("dampFrom"), a.get("dampIssues")))
    d = today()
    lane = moves_in_lane(d)
    t.check("damp: Sam's page: the lot by the door in the scanner lane with its issue (move by {}); not Sam's yet".format(due[11:16]),
            ([(lot, exception["name"], issue.get("uid"), "open", due[:16].replace(" ", "T"), "10:00")], []),
            ([(s["lotNumber"], s.get("part"), (s.get("issue") or {}).get("issueId"), (s.get("issue") or {}).get("state"),
               (s.get("issue") or {}).get("moveDueBy"), (s.get("issue") or {}).get("dampFrom")) for s in lane], needs_damp(d)))
    start = time.time()
    status, m = t.call(MOVE, method="POST", auth=SCANNER, body={"lotNumber": lot})
    took = time.time() - start
    m = m if isinstance(m, dict) else {}
    closed = t.get(SCDATA + "issues/" + str(issue.get("uid")))
    t.timing("damp: the scan of the move -> the issue closed in SCO", took, 5)
    note = "Closed by move {}: dock -> dry".format(exception["at"][11:16])
    t.check("damp: the scan of the move at {}: the issue closed in SCO ({}), the lot in the dry zone in SCO, out of the lane".format(exception["at"][11:16], note),
            (200, "dry", "closed", "bpl", note, "scanner", issue.get("uid"), "dry", []),
            (status, m.get("to"), closed.get("status"), closed.get("resolutionType"), closed.get("resolutionNote"), closed.get("resolutionUser"),
             (m.get("issue") or {}).get("issueId"), t.get(SCDATA + "productinventories/" + lot).get("locationNumber"), moves_in_lane(today())))

    # 6. not moved for 60 minutes on the warehouse clock: Sam's
    t.check("damp: start over: 200", 200, start_over())
    status, a = t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": rec["shipmentId"]})
    issues = damp_issues("open")
    uid = issues[0].get("uid") if len(issues) == 1 else None
    before = (datetime.fromisoformat(due) - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M")
    clock(before)
    i = t.get(SCDATA + "issues/" + str(uid))
    d = today()
    t.check("damp: the lot by the door, the clock at {}: the issue is not Sam's yet".format(before[11:]),
            (200, None, 2, [], "open"), (status, json.loads(i.get("issueData") or "{}").get("owner"), i.get("severity"), needs_damp(d),
                                         ((moves_in_lane(d) or [{}])[0].get("issue") or {}).get("state")))
    status = clock(due[:16])
    i = t.get(SCDATA + "issues/" + str(uid))
    # Sam's own login reads his page
    sam_status, d = t.call(API, auth=SAM)
    t.check("damp: Sam reads his page with the lot by the door: 200", 200, sam_status)
    d = d if sam_status == 200 else today()
    want = [{"kind": "soft_goods_damp", "issueId": uid, "lotNumber": lot, "part": exception["name"], "zone": "dock", "dampFrom": "10:00",
             "handedToSamAt": due[:16].replace(" ", "T")}]
    t.check("damp: at {} on the warehouse clock, {} minutes by the door in damp air: the issue is Sam's in SCO (owner, severity 1, his text) and on his page".format(due[11:16], MOVE_MINUTES),
            (200, "open", "sam", 1, True, want, "with_sam"),
            (status, i.get("status"), json.loads(i.get("issueData") or "{}").get("owner"), i.get("severity"), str(i.get("description", "")).startswith("Yours, Sam"),
             needs_damp(d), ((moves_in_lane(d) or [{}])[0].get("issue") or {}).get("state")))
    status, m = t.call(MOVE, method="POST", auth=SCANNER, body={"lotNumber": lot})
    i = t.get(SCDATA + "issues/" + str(uid))
    d = today()
    t.check("damp: the scan of the move at {} closes Sam's issue; nothing of it waits for Sam".format(due[11:16]),
            (200, "closed", "Closed by move {}: dock -> dry".format(due[11:16]), [], []),
            (status, i.get("status"), i.get("resolutionNote"), needs_damp(d), moves_in_lane(d)))

    # 7. start over
    t.check("damp: start over removes the issues of soft goods in damp air", (200, []), (start_over(), damp_issues()))
