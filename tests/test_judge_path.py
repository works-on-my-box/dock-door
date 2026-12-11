"""The judge's path on the dock door day, five steps by calls of the API, each step timed. The same path as the page
(and as tests/judge_path.js in a browser), without a browser:

0. Start over (Sam's login, POST /api/dock-door/demo/start-over, as the gatekeeper of the online demo calls it): back
   at 09:00 with the numbers of the morning, only once the supplier process has caught up with the clock.
1. Open: Sam's page at 09:00 - under the floor, the short label to decide on, whom to call first, the questions.
2. Sam, before the truck: turns back the short-label line of a4d7b9fc at the door; the issue of the replacement date
   opens and its supplier is asked.
3. Sam: calls first the supplier of the missing truck at the top of the list (d9882c88): asked again now, the answer
   due in two hours.
4. The door: the scan of cbe56f78 at 09:40 plays the recorded day up to that hour first - a4d7b9fc arrives at 09:20,
   the line Sam turned back stays on the truck - then cbe56f78 becomes lots in SCO, with the stock against the floor and
   the supplier's on-time count.
5. The supplier answers on the link of his question with the new date: the issue closed with his name, the new date in
   SCO, the part back above the floor on that day.
The expected numbers come from tests/gate_day.py (the CSV files and data/gate/, without IRIS). A step waits for its
result as long as it takes (at most WAIT seconds); its time is a "time" line against the aim of 5 s and a failure only
past the stop of 30 s, above the longest a step may take by its design (a start over next to SCO's minute and its task:
about 21 s). The run ends with the morning started over (the state after ./setup.sh)."""
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import gate_numbers  # noqa: E402

API = "/api/dock-door/"
SCDATA = "/api/SC/scdata/v1/"
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
SCANNER = ("scanner", "dockscan")
AIM, STOP, WAIT = 5, 30, 120
# a reading of the delivery windows waits outside SCO's own KPI issue step at second 0 of each minute and SCO's task: up
# to 7 s more by the clock, and up to 3 s more after the end of SCO's task, for a step that reads them on its way (a
# start over, the supplier's answer before its issue closes) or that the supplier process takes after such a reading
# (Refuse at the door and Call first right after a start over) - DockDoor.ScoMinute
STEP_WAIT_S = 10


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tests", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait(fn, timeout=WAIT, step=0.1):
    """fn() until it is true or the time is over; returns (value, seconds)."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def short(text):
    return str(text).split(" (")[0]


def minute(ts):
    """'2026-12-11 09:00:00' or '2026-12-11T09:00' as '2026-12-11T09:00' (None stays None)."""
    return None if ts is None else str(ts).replace(" ", "T")[:16]


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "day.json")) as f:
        day = json.load(f)
    with open(os.path.join(ROOT, "data", "gate", "recorded-answers.json")) as f:
        answers = json.load(f)
    if t.as_of != day["asOf"]:
        print("note: the judge's path is the day of the door's records, {}; the app's asOf is {}".format(day["asOf"], t.as_of))
        return
    p = load("gate_day").compute(gate_numbers.dataset_dir(), day, answers)
    refusal = p["refusal"][0]
    first = p["callFirst"][0]
    arrivals = {a["shipmentId"]: a for a in p["arrivals"]}
    recorded = sorted(day["arrivals"], key=lambda a: a["at"])
    scan = next(a for a in recorded if a["shipmentId"].startswith("cbe56f78"))
    before_scan = [a for a in recorded if a["at"] < scan["at"]]
    answer = next(a for a in answers["answers"] if a["shipmentId"] == first["shipmentId"])
    morning = day["dayStarts"]

    def step(name, seconds, budget=AIM):
        t.timing("judge path: " + name, seconds, budget)
        t.check("judge path: {}: within the stop of {} s".format(name, STOP), True, seconds is not None and seconds <= STOP)

    def today():
        status, d = t.call(API + "door/today", auth=SAM)
        return d if status == 200 and isinstance(d, dict) else {}

    def sam_missing():
        status, m = t.call(API + "door/missing", auth=SAM)
        return m if status == 200 and isinstance(m, dict) else {}

    def missing(ship):
        """The truck in Sam's list of missing trucks: the state of its question in SCO, its link, its answer."""
        return next((x for x in sam_missing().get("missing", []) if x["shipmentId"] == ship), {})

    def sco(path):
        status, r = t.call(SCDATA + path)
        return r if status == 200 and isinstance(r, dict) else {}

    # 0. Start over, as Sam: the morning at 09:00, the questions as the recorded day has them at 09:00
    t.check("judge path: start over is Sam's, not the scanner's: 403; no login: 401", (403, 401),
            (t.call(API + "demo/start-over", method="POST", auth=SCANNER)[0], t.call(API + "demo/start-over", method="POST", auth=False)[0]))
    start = time.time()
    status, s = t.call(API + "demo/start-over", method="POST", auth=SAM)
    took = time.time() - start
    t.timing("judge path: Start over -> 09:00, the supplier process caught up", took, AIM + STEP_WAIT_S)
    t.check("judge path: Start over within the stop of {} s".format(STOP), True, took <= STOP)
    t.check("judge path: Start over: 200, the clock at {}, settled".format(morning[11:16]), (200, morning, True),
            (status, s.get("now"), s.get("settled")) if isinstance(s, dict) else (status, s))

    # 1. Open: Sam's page at 09:00
    start = time.time()
    d = today()
    took = time.time() - start
    step("1 open Sam's page", took if d else None)
    under = {short(u["part"]): (u["stock"], u["floor"]) for u in d.get("underFloor", [])}
    notice = next((n for n in d.get("needsSam", []) if n.get("kind") == "short_life_notice"), {})
    calls = [n["shipmentId"] for n in d.get("needsSam", []) if n.get("kind") == "call_first"]
    over = d.get("overnight") or {}
    t.check("judge path: 1. {} at 09:00: {} {} of {}; the short label of {} ({} {}, {} days): on paper {} of {}, usable {}; call first {} ({} of {} after it)".format(
            d.get("title"), short(refusal["name"]), refusal["usableNow"], refusal["floor"], refusal["shipmentId"][:8], refusal["quantity"], short(refusal["name"]),
            refusal["daysLeft"], refusal["paper"], refusal["floor"], refusal["usable"], first["shipmentId"][:8], first["covers"]["withThisTruck"], first["covers"]["floor"]),
            (morning[11:16], (refusal["usableNow"], refusal["floor"]), refusal["shipmentId"], refusal["quantity"], refusal["daysLeft"],
             refusal["paper"], refusal["usable"], first["shipmentId"], first["covers"]["withThisTruck"]),
            (d.get("clock"), under.get(short(refusal["name"])), notice.get("shipmentId"), notice.get("qty"), notice.get("daysLeft"),
             (notice.get("cost") or {}).get("paper"), (notice.get("cost") or {}).get("usable"), calls[0] if calls else None,
             (next((n for n in d.get("needsSam", []) if n.get("kind") == "call_first"), {}).get("covers") or {}).get("after")))
    issues = p["issues"]
    t.check("judge path: 1. the questions at 09:00: {} answered, {} waiting, {} with Sam; {} missing trucks, {} first".format(
            issues["answered"], issues["waiting"], issues["handedToSam"], len(p["callFirst"]), first["shipmentId"][:8]),
            (issues["answered"], issues["waiting"], issues["handedToSam"], len(p["callFirst"]), first["shipmentId"]),
            (over.get("answered"), over.get("waiting"), over.get("handedToSam"), len(d.get("missing", [])), (d.get("missing") or [{}])[0].get("shipmentId")))
    states = [(x.get("process") or {}).get("state") for x in sam_missing().get("missing", [])]
    t.check("judge path: 1. the same questions in SCO (Sam's list of missing trucks): {} answered, {} asked, {} with Sam".format(
            issues["answered"], issues["waiting"], issues["handedToSam"]),
            (issues["answered"], issues["waiting"], issues["handedToSam"], len(p["callFirst"])),
            (states.count("answered"), states.count("asked"), states.count("with_sam"), len(states)))

    # 2. Sam turns back the short-label line at the door: the issue of the replacement date, its supplier asked
    start = time.time()
    status, o = t.call(API + "door/line/" + refusal["shipmentId"] + "/order", method="POST", auth=SAM,
                       body={"part": refusal["name"], "order": "refuse_at_door"})
    refused, took = wait(lambda: next((x for x in sam_missing().get("refused", []) if x.get("lineId") == (o or {}).get("lineId")
                                       and (x.get("process") or {}).get("state") == "asked"), None) if status == 200 else None)
    step("2 Refuse at the door -> the replacement asked", time.time() - start if refused else None, AIM + STEP_WAIT_S)
    issue = sco("issues/" + str((refused or {}).get("issue")))
    t.check("judge path: 2. Refuse at the door: 200 at 09:00; the issue Supplier owes a date open in SCO, {} asked at once".format(refusal["supplier"]),
            (200, "refuse_at_door", morning, "open", refusal["supplier"], morning),
            (status, (o or {}).get("order"), (o or {}).get("orderedAt"), str(issue.get("status")).replace("workflow", "open"),
             json.loads(issue.get("issueData") or "{}").get("supplier"), ((refused or {}).get("process") or {}).get("askedAt")))
    status, c = t.call(API + "door/line/" + refusal["shipmentId"] + "/cost?part=" + refusal["item"], auth=SAM)
    t.check("judge path: 2. the line carries Sam's order and its time; its price stays: on paper {}, usable {} of {}".format(refusal["paper"], refusal["usable"], refusal["floor"]),
            (200, "refuse_at_door", morning.replace(" ", "T")[:16], refusal["paper"], refusal["usable"]),
            (status, c.get("samOrder"), c.get("samOrderAt"), (c.get("cost") or {}).get("paper"), (c.get("cost") or {}).get("usable")) if isinstance(c, dict) else status)
    d = today()
    line = next((l for x in d.get("dueToday", []) if x["shipmentId"] == refusal["shipmentId"] for l in x.get("lines", []) if short(l["part"]) == short(refusal["name"])), {})
    t.check("judge path: 2. Sam's page: the short label no longer waits for him; the line says refuse at the door, the supplier asked about the replacement",
            (False, "refuse_at_door", "asked"),
            (any(n.get("kind") == "short_life_notice" and n.get("shipmentId") == refusal["shipmentId"] for n in d.get("needsSam", [])), line.get("samOrder"),
             ((line.get("replacement") or {}).get("process") or {}).get("state")))

    # 3. Sam calls the supplier of the first missing truck first: asked again now, the answer due in two hours
    start = time.time()
    status, c = t.call(API + "door/missing/" + first["shipmentId"] + "/call-first", method="POST", auth=SAM)
    marked, took = wait(lambda: (lambda x: x if (x.get("process") or {}).get("calledFirstAt") else None)(missing(first["shipmentId"])))
    step("3 Call first -> the mark and the new due time", time.time() - start if marked else None, AIM + STEP_WAIT_S)
    due = morning[:11] + "11:00:00"
    t.check("judge path: 3. Call first {}: 200; called first at 09:00, the answer due by 11:00, still asked".format(first["shipmentId"][:8]),
            (200, "asked", morning, due), (status, ((marked or {}).get("process") or {}).get("state"),
                                           ((marked or {}).get("process") or {}).get("calledFirstAt"), ((marked or {}).get("process") or {}).get("answerDueBy")))
    d = today()
    row = next((x for x in d.get("missing", []) if x["shipmentId"] == first["shipmentId"]), {})
    t.check("judge path: 3. Sam's page: {} called first at 09:00, the answer due by 11:00; no Call first for it in Needs Sam".format(first["shipmentId"][:8]),
            (minute(morning), minute(due), False),
            (minute((row.get("process") or {}).get("calledFirstAt")), minute((row.get("process") or {}).get("answerDueBy")),
             any(n.get("kind") == "call_first" and n.get("shipmentId") == first["shipmentId"] for n in d.get("needsSam", []))))

    # 4. The door: the scan of cbe56f78 plays the recorded day up to its hour first
    start = time.time()
    status, a = t.call(API + "gate/arrival", method="POST", auth=SCANNER, body={"shipmentId": scan["shipmentId"]})
    step("4 scan arrival {} at {} (the recorded day played to it)".format(scan["shipmentId"][:8], scan["at"][11:16]), time.time() - start if status == 200 else None)
    a = a if isinstance(a, dict) else {}
    played = [(e.get("kind"), e.get("shipmentId")) for e in ((a.get("clock") or {}).get("events") or []) if e.get("kind") == "arrival"]
    t.check("judge path: 4. the scan at {} played the arrivals recorded before it first: {}".format(scan["at"][11:16], ", ".join(x["shipmentId"][:8] + " " + x["at"][11:16] for x in before_scan)),
            [("arrival", x["shipmentId"]) for x in before_scan], played)
    # each truck played first comes with its lines as its own scan answered them: Sam's page shows them after the scan
    back = lambda x, l: x["shipmentId"] == refusal["shipmentId"] and l["item"] == refusal["item"]
    t.check("judge path: 4. the answer of the scan gives the lines of the trucks it played: {}".format(
            "; ".join("{} {} {}: turned back by Sam's order".format(x["shipmentId"][:8], l["quantity"], short(l["name"]))
                      for x in before_scan for l in x["lines"] if back(x, l))),
            {x["shipmentId"]: sorted((short(l["name"]), l["quantity"], "turned back by Sam's order" if back(x, l) else "received",
                                      None if back(x, l) else l["lotNumber"]) for l in x["lines"]) for x in before_scan},
            {e.get("shipmentId"): sorted((short(l.get("part")), l.get("quantity"), l.get("outcome"),
                                          l.get("lotNumber") if l.get("outcome") == "received" else None) for l in e.get("lines") or [])
             for e in ((a.get("clock") or {}).get("events") or []) if e.get("kind") == "arrival"})
    _, kept = t.call(SCDATA + "doorreceipts?supplyShipmentId=" + refusal["shipmentId"])
    by_line = {r.get("supplyShipmentLineId"): r for r in kept} if isinstance(kept, list) else {}
    turned = next((r for r in by_line.values() if r.get("productId") == refusal["item"]), {})
    t.check("judge path: 4. {} arrived at {}: {} {} turned back by Sam's order (no lot), the rest of the truck lots".format(
            refusal["shipmentId"][:8], before_scan[-1]["at"][11:16] if before_scan else "", refusal["quantity"], short(refusal["name"])),
            ("turned back by Sam's order", None, len(next(x for x in recorded if x["shipmentId"] == refusal["shipmentId"])["lines"]) - 1),
            (turned.get("outcome"), turned.get("inventoryId") or None, sum(1 for r in by_line.values() if r.get("outcome") == "received")))
    want = arrivals[scan["shipmentId"]]
    stock = {short(s["part"]): (s["before"], s["after"], s["floor"]) for s in a.get("stock", [])}
    after = (a.get("sco") or {}).get("after") or {}
    t.check("judge path: 4. {}: SCO records it (Delivered at {}, {} lots); {}; {} {} -> {}".format(
            scan["shipmentId"][:8], scan["at"][11:16], len(scan["lines"]),
            "; ".join("{} {} -> {} of {}".format(short(x["name"]), x["before"], x["after"], x["floor"]) for x in want["parts"] if x["belowFloor"] or x["before"] < x["floor"]),
            want["supplier"], want["supplierCount"][0], want["supplierCount"][1]),
            ("Delivered", scan["at"].replace(" ", "T") + "Z", len(scan["lines"]),
             {short(x["name"]): (x["before"], x["after"], x["floor"]) for x in want["parts"]}, want["supplierCount"]),
            ((after.get("supplyShipment") or {}).get("status"), (after.get("supplyShipment") or {}).get("actualTimeOfArrival"),
             sum(1 for x in after.get("lots", []) if x.get("uid")), stock,
             ["{} of {}".format(x["onTime"], x["delivered"]) for x in ((a.get("onTime") or {}).get("before") or {}, (a.get("onTime") or {}).get("after") or {})]))
    d = today()
    under = {short(u["part"]): (u["stock"], u["floor"]) for u in d.get("underFloor", [])}
    lane = [s.get("shipmentId") for s in d.get("scanner", []) if s.get("action") == "scan_arrival"]
    candy = next(x for x in want["parts"] if short(x["name"]) == short(refusal["name"]))
    t.check("judge path: 4. Sam's page: the clock at {}; {} {} of {} under the floor; {} and the trucks before it out of the scanner lane".format(
            scan["at"][11:16], short(refusal["name"]), candy["after"], candy["floor"], scan["shipmentId"][:8]),
            (scan["at"][11:16], (candy["after"], candy["floor"]), []),
            (d.get("clock"), under.get(short(refusal["name"])), [s for s in lane if s in [x["shipmentId"] for x in before_scan + [scan]]]))

    # 5. The supplier answers on the link of his question: one date
    page = (missing(first["shipmentId"]).get("supplierPage") or "")
    token = page.rsplit("/", 1)[-1]
    start = time.time()
    status, r = t.call(API + "supplier/" + token + "/answer", auth=False, method="POST", body={"newDate": answer["newDate"]})
    issue_uid = ((marked or {}).get("issue") or {}).get("uid") or (r.get("issue") if isinstance(r, dict) else None)
    closed, took = wait(lambda: (lambda i: i if i.get("status") == "closed" else None)(sco("issues/" + str(issue_uid))))
    step("5 the supplier's answer -> the issue closed with his name", time.time() - start if closed else None, AIM + STEP_WAIT_S)
    x = missing(first["shipmentId"])
    row = next((m for m in today().get("missing", []) if m["shipmentId"] == first["shipmentId"]), {})
    covers = row.get("covers") or {}
    t.check("judge path: 5. Sam's page: {} answered, due {} by {}".format(first["shipmentId"][:8], answer["newDate"], first["supplier"]),
            ("answered", answer["newDate"], first["supplier"]),
            ((row.get("process") or {}).get("state"), (row.get("answer") or {}).get("newDate"), (row.get("answer") or {}).get("by")))
    t.check("judge path: 5. {} answers {} on his page: 200; the issue closed with his name; the new date in SCO; {}".format(
            first["supplier"], answer["newDate"], first["covers"]["backAboveFloor"]["text"]),
            (200, "closed", first["supplier"], answer["newDate"] + "T09:00:00Z", "answered", answer["newDate"], first["covers"]["withThisTruck"]),
            (status, (closed or {}).get("status"), (closed or {}).get("resolutionUser"),
             sco("supplyshipments/" + first["shipmentId"]).get("estimatedTimeOfArrival"),
             (x.get("process") or {}).get("state"), (x.get("answer") or {}).get("newDate"), covers.get("after")))

    # back to the morning
    start = time.time()
    status, s = t.call(API + "demo/start-over", method="POST", auth=SAM)
    t.timing("judge path: Start over after the path", time.time() - start, AIM + STEP_WAIT_S)
    t.check("judge path: Start over after the path: 200 at {}, settled; nothing of the path left".format(morning[11:16]),
            (200, morning, True, [], []),
            (status, s.get("now"), s.get("settled"), t.call(SCDATA + "doorreceipts")[1], t.call(SCDATA + "doororders")[1]) if isinstance(s, dict) else (status, s))
