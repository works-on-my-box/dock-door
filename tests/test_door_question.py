"""The questions of the door. Each SupplierOwesDate issue is one question with its own link: the link opens the page of
that one truck and takes an answer only while the issue is open. Sam's API shows the state of the supplier process of
each missed truck (asked when, answer due by when, handed to Sam when, called first when), the answered ones last
with their new date; "Call first" makes the process ask again now with the answer due in two hours, and a second
call changes nothing; "Ask again" takes an issue back from Sam. Sam's order "refuse_at_door" opens at once the issue
of the replacement date (the supplier answers with one date), "take" opens none. The silence before the issue goes to Sam is a setting of the process (here 1 minute), counted on the warehouse
clock by the process itself. The expected trucks and windows come from tests/gate_numbers.py (the CSV files, without
IRIS); everything is read back from SCO itself (its REST API for issues, supply shipments and the objects DoorOrder
and SupplierAnswer). The run ends with the settings of the process back (24 hours, 2 hours) and the recorded day of
data/gate/ begun again (the state after ./setup.sh)."""
import datetime
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import gate_numbers  # noqa: E402

KPI = "MissedWindows"
CATEGORY = "Supplier owes a date"
SUPPLIER = "/api/dock-door/supplier/"
# a reading of the delivery windows waits outside SCO's own KPI issue step at second 0 of each minute and SCO's task: up
# to 7 s more by the clock, and up to 3 s more after the end of SCO's task, for a start over, for an answer before its
# issue closes and for what the supplier process takes after such a reading (DockDoor.ScoMinute)
STEP_WAIT_S = 10
SAM =("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")


def wait(fn, timeout=120, step=0.1):
    """fn() until it is true or the time is over; returns (value, seconds). The limit is far above every budget: a slow
    machine makes a "slow" time line, not a failed check."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def sco_ts(day_time):
    """'2026-12-14 09:00:00' as the SCO REST API writes it."""
    return day_time.replace(" ", "T") + "Z"


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "suppliers.json")) as f:
        suppliers = json.load(f)["suppliers"]
    with open(os.path.join(ROOT, "data", "gate", "recorded-answers.json")) as f:
        recorded = json.load(f)["answers"]
    gate = gate_numbers.compute(gate_numbers.dataset_dir(), t.as_of)
    missed = {x["shipmentId"]: x for x in gate["trucks"] if x["status"] == "missed"}
    day0 = datetime.date.fromisoformat(t.as_of)
    morning = t.as_of + " 09:00:00"

    def at(hhmm, days=0):
        return str(day0 + datetime.timedelta(days=days)) + " " + hhmm + ":00"

    def issue(uid):
        return t.get("/api/SC/scdata/v1/issues/" + uid)

    def data(i):
        return json.loads((i or {}).get("issueData") or "{}")

    def sam_missing():
        status, m = t.call("/api/dock-door/door/missing", auth=SAM)
        return m if status == 200 and isinstance(m, dict) else {}

    def clock(to):
        return t.call("/api/dock-door/day/clock?to=" + to.replace(" ", "T")[:16], method="POST")[0]

    # the settings of the process and the day from 09:00
    status, s = t.call("/api/dock-door/day/process?silentMinutes=1440&callFirstMinutes=120", method="POST")
    t.check("question: the process settings: silent 1440 minutes, answer after Call first 120 minutes", (200, 1440, 120),
            (status, s.get("silentMinutes"), s.get("callFirstMinutes")) if isinstance(s, dict) else status)
    t.check("question: Sam cannot change the settings of the process: 403", 403,
            t.call("/api/dock-door/day/process?silentMinutes=1", method="POST", auth=SAM)[0])
    t.call("/api/dock-door/day/start-over", method="POST")
    early = {a["shipmentId"]: a for a in recorded if a["answeredAt"] <= morning}
    m, took = wait(lambda: (lambda m: m if len(m.get("missing", [])) == len(missed) and sum(1 for x in m["missing"] if x.get("answer")) == len(early)
                            and all((x.get("process") or {}).get("askedAt") for x in m["missing"]) else None)(sam_missing()))
    t.timing("question: start over -> every missed truck asked, its state in Sam's API", took, 20 + STEP_WAIT_S)
    rows = {x["shipmentId"]: x for x in (m or {}).get("missing", []) if not x.get("answer")}
    order_ = [x["shipmentId"] for x in (m or {}).get("missing", [])]
    answered = sorted(early.values(), key=lambda a: a["answeredAt"])
    t.check("question: Missing has all {} trucks that missed their window: the {} still missed first, then the {} answered in the order of the answers, with the new date".format(
            len(missed), len(missed) - len(early), len(early)),
            (sorted(set(missed) - set(early)), [(a["shipmentId"], "answered", a["newDate"], a["supplier"]) for a in answered]),
            (sorted(order_[:len(missed) - len(early)]),
             [(x["shipmentId"], x["process"]["state"], x["answer"]["newDate"], x["answer"]["by"]) for x in (m or {}).get("missing", [])[len(missed) - len(early):]]))

    # the state of each process on 09:00: asked at 17:00 of the last day of the window, silent 24 hours -> Sam's
    def expected(x):
        asked, due = x["windowEnd"] + " 17:00:00", str(datetime.date.fromisoformat(x["windowEnd"]) + datetime.timedelta(days=1)) + " 17:00:00"
        sam = due <= morning
        return ("with_sam" if sam else "asked", asked, due, due if sam else None, None)

    want = {s: expected(x) for s, x in missed.items() if s not in early}
    n_sam = sum(1 for v in want.values() if v[0] == "with_sam")
    t.check_map("question: Sam's API on 09:00, the process of each missed truck: {} answered, {} with Sam, {} asked (state, asked, due, handed, called)".format(
                len(early), n_sam, len(want) - n_sam), want,
                {s: (lambda p: (p.get("state"), p.get("askedAt"), p.get("answerDueBy"), p.get("handedToSamAt"), p.get("calledFirstAt")))(x["process"]) for s, x in rows.items()})
    sco = {i["impactedObjectId"]: i for i in t.get("/api/SC/scdata/v1/issues?triggerObjectId=" + KPI)}
    t.check_map("question: the same times in each SCO issue (issueData askedAt, answerDue, owner)",
                {s: (v[1], v[2], v[0] == "with_sam") for s, v in want.items()},
                {s: (data(sco.get(s)).get("askedAt"), data(sco.get(s)).get("answerDue"), data(sco.get(s)).get("owner") == "sam") for s in want})

    # one link per question: /dock-door/supplier/{token}, each opens the page of its own truck only; answered: read-only
    links = {x["shipmentId"]: x.get("supplierPage") or "" for x in (m or {}).get("missing", [])}
    tokens = {s: p.rsplit("/", 1)[1] for s, p in links.items() if p.startswith("/dock-door/supplier/")}
    t.check("question: one link per question ({} links /dock-door/supplier/<token>, all different, none of them a supplier's token)".format(len(missed)),
            (len(missed), len(missed), 0), (len(tokens), len(set(tokens.values())), len(set(tokens.values()) & {s["token"] for s in suppliers})))
    status, html = t.call(links[next(iter(rows))], auth=False)
    t.check("question: the link itself opens the supplier page without a login", (200, True), (status, "supplier.js" in str(html)))
    pages = {s: t.call(SUPPLIER + k, auth=False) for s, k in tokens.items()}
    t.check_map("question: each link opens without a login the page of its one truck; the answered ones read-only",
                {s: (200, s, "missed window", s in early) for s in tokens},
                {s: (st, (p.get("truck") or {}).get("shipmentId"), p["question"]["reason"], p["question"]["readOnly"]) if isinstance(p, dict) else (st,)
                 for s, (st, p) in pages.items()})

    # Call first: the scenario truck d9882c88 (Cocoa Ridge, asked at 17:00 yesterday)
    target = next(s for s in rows if s.startswith("d9882c88"))
    start = time.time()
    status, c = t.call("/api/dock-door/door/missing/" + target + "/call-first", method="POST", auth=SAM)
    t.timing("question: Call first -> the mark and the new due time in the SCO issue", time.time() - start, 5 + STEP_WAIT_S)
    t.check("question: Call first at 09:00: 200, called first now, answer due by 11:00, the original question kept",
            (200, True, "asked", morning, at("11:00"), want[target][1]),
            (status, c.get("changed"), c["process"]["state"], c["process"]["calledFirstAt"], c["process"]["answerDueBy"], c["process"]["askedAt"])
            if isinstance(c, dict) and c.get("process") else status)
    i = issue(c["issue"])
    t.check("question: SCO issue after Call first: calledFirstAt, answerDue, by sam, urgency 1, its text says so",
            (morning, at("11:00"), "sam", 1, True),
            (data(i).get("calledFirstAt"), data(i).get("answerDue"), data(i).get("calledFirstBy"), i.get("urgency"),
             str(i.get("description", "")).startswith("Called first by Sam 09:00")))
    status, again = t.call("/api/dock-door/door/missing/" + target + "/call-first", method="POST", auth=SAM)
    t.check("question: Call first again changes nothing", (200, False, morning, at("11:00")),
            (status, again.get("changed"), data(issue(c["issue"])).get("calledFirstAt"), data(issue(c["issue"])).get("answerDue")))
    in_window = next(x["shipmentId"] for x in gate["trucks"] if x["status"] == "inWindow")
    t.check("question: Call first for a truck in its window: 404; without a login: 401", (404, 401),
            (t.call("/api/dock-door/door/missing/" + in_window + "/call-first", method="POST", auth=SAM)[0],
             t.call("/api/dock-door/door/missing/" + target + "/call-first", method="POST", auth=False)[0]))

    # Ask again: an issue the process handed to Sam goes back to the process, asked now, due after the silence
    again_s = sorted(s for s, v in want.items() if v[0] == "with_sam")[0]
    status, g = t.call("/api/dock-door/door/missing/" + again_s + "/ask-again", method="POST", auth=SAM)
    t.check("question: Ask again on an issue with Sam at 09:00: 200, asked now, answer due in 24 hours, no longer Sam's",
            (200, True, "asked", morning, at("09:00", 1), None),
            (status, g.get("changed"), g["process"]["state"], g["process"]["askedAt"], g["process"]["answerDueBy"], g["process"]["handedToSamAt"])
            if isinstance(g, dict) and g.get("process") else status)
    i = issue(g["issue"])
    t.check("question: SCO issue after Ask again: owner gone, severity 2, the first ask kept, its text says so",
            (None, 2, want[again_s][1], True),
            (data(i).get("owner"), i.get("severity"), data(i).get("firstAskedAt"), str(i.get("description", "")).startswith("Asked again by Sam 09:00")))
    t.check("question: Ask again once more, and on an issue that is not Sam's: nothing changes", (200, False, 200, False),
            (lambda a, b: (a[0], a[1].get("changed"), b[0], b[1].get("changed")))(
                t.call("/api/dock-door/door/missing/" + again_s + "/ask-again", method="POST", auth=SAM),
                t.call("/api/dock-door/door/missing/" + next(s for s, v in want.items() if v[0] == "asked" and s != target) + "/ask-again", method="POST", auth=SAM)))

    # the process hands the issue to Sam by the warehouse clock, not by the wall clock
    time.sleep(2)
    t.check("question: 2 s later on the wall clock, the warehouse clock still 09:00: the called supplier is still asked",
            False, data(issue(c["issue"])).get("owner") == "sam")
    t.check("question: the warehouse clock to 11:00", 200, clock(at("11:00")))
    i, took = wait(lambda: (lambda i: i if data(i).get("owner") == "sam" else None)(issue(c["issue"])))
    t.check("question: 11:00, no answer after the call: the process handed the issue to Sam (handed at 11:00, severity 1, his text)",
            (True, at("11:00"), 1, True),
            (bool(i), data(i).get("withSamSince"), (i or {}).get("severity"), str((i or {}).get("description", "")).startswith("Yours, Sam")))
    p = next((x["process"] for x in sam_missing().get("missing", []) if x["shipmentId"] == target), {})
    t.check("question: Sam's API: with Sam since 11:00, called first at 09:00", ("with_sam", at("11:00"), morning),
            (p.get("state"), p.get("handedToSamAt"), p.get("calledFirstAt")))

    # the supplier answers on the link of the question with one date; then the page is read-only
    link = SUPPLIER + tokens[target]
    status, a = t.call(link + "/answer", auth=False, method="POST", body={"newDate": str(day0 + datetime.timedelta(days=1))})
    t.check("question: the answer is one date, no shipment id and no lines needed: 200", (200, target), (status, a.get("shipmentId") if isinstance(a, dict) else a))
    i, took = wait(lambda: (lambda i: i if i.get("status") == "closed" else None)(issue(c["issue"])))
    t.check("question: the issue closed with the supplier's name", ("closed", missed[target]["supplier"]), ((i or {}).get("status"), (i or {}).get("resolutionUser")))
    last = (sam_missing().get("missing") or [{}])[-1]
    t.check("question: Sam's Missing keeps the truck, last, answered, with the new date",
            (target, "answered", str(day0 + datetime.timedelta(days=1))),
            (last.get("shipmentId"), (last.get("process") or {}).get("state"), (last.get("answer") or {}).get("newDate")))
    status, page = t.call(link, auth=False)
    t.check("question: after the issue closed the link still opens the page, read-only, with the answer",
            (200, True, missed[target]["supplier"], True),
            (status, page["question"]["readOnly"], page["question"].get("closedBy"), "New date" in str(page["question"].get("note")))
            if isinstance(page, dict) else status)
    status, late = t.call(link + "/answer", auth=False, method="POST", body={"newDate": str(day0 + datetime.timedelta(days=2))})
    t.check("question: a second answer on a closed question: 409, the date in SCO unchanged",
            (409, "questionClosed", sco_ts(str(day0 + datetime.timedelta(days=1)) + " 09:00:00")),
            (status, late.get("reason") if isinstance(late, dict) else late, t.get("/api/SC/scdata/v1/supplyshipments/" + target).get("estimatedTimeOfArrival")))

    # Sam's order at the door from the supplier's notice; silence of the process 1 minute
    status, s = t.call("/api/dock-door/day/process?silentMinutes=1", method="POST")
    t.check("question: the process setting silent 1 minute (for the check)", (200, 1), (status, s.get("silentMinutes") if isinstance(s, dict) else s))
    truck = next(x for x in gate["trucks"] if x["shipmentId"].startswith("a4d7b9fc"))
    lines = {r["ProductId"]: r["ID"] for r in t.csv("supplyShipmentLines.csv") if r["ShipmentId"] == truck["shipmentId"]}
    product = {r["ID"]: r["Name"] for r in t.csv("products.csv")}
    refuse, other_item = lines["PART001"], next(k for k in lines if k != "PART001")
    take = lines[other_item]
    order = "/api/dock-door/door/line/" + truck["shipmentId"] + "/order"
    start = time.time()
    status, o = t.call(order, method="POST", auth=SAM, body={"part": product["PART001"], "order": "refuse_at_door"})
    t.timing("question: Sam's refusal -> the issue of the replacement date open in SCO and its supplier asked", time.time() - start, 10 + STEP_WAIT_S)
    now = at("11:00")
    t.check("question: refuse_at_door at 11:00 (the line by its part): 200, the question asked at once, answer due 1 minute later, its link",
            (200, True, refuse, "asked", now, at("11:01"), True),
            (status, o.get("changed"), o.get("lineId"), (o.get("process") or {}).get("state"), (o.get("process") or {}).get("askedAt"),
             (o.get("process") or {}).get("answerDueBy"), (o.get("supplierPage") or "").startswith("/dock-door/supplier/")) if isinstance(o, dict) else status)
    uid = o.get("issue") if isinstance(o, dict) else ""
    i = issue(uid)
    t.check("question: SCO issue of the refusal: category, trigger externalEvent DoorOrder, impacted the line, reason, supplier",
            (CATEGORY, "externalEvent", "DoorOrder", "SupplyShipmentLine", refuse, "open", "refused line", truck["supplier"], 430),
            (i.get("issueCategory"), i.get("triggerType"), i.get("triggerObjectId"), i.get("impactedObjectType"), i.get("impactedObjectId"),
             i.get("status"), data(i).get("reason"), data(i).get("supplier"), data(i).get("qty")))
    _, kept = t.call("/api/SC/scdata/v1/doororders?supplyShipmentLineId=" + refuse)
    t.check("question: SCO object DoorOrder: the order, who, when, the issue it opened",
            [("refuse_at_door", "sam", sco_ts(now), uid, truck["shipmentId"])],
            [(x.get("samOrder"), x.get("orderedBy"), x.get("orderedAt"), x.get("issueId"), x.get("supplyShipmentId")) for x in kept] if isinstance(kept, list) else kept)
    status, o2 = t.call(order, method="POST", auth=SAM, body={"lineId": refuse, "order": "refuse_at_door"})
    status3, o3 = t.call(order, method="POST", auth=SAM, body={"part": product["PART001"], "order": "take"})
    t.check("question: the same order again (the line by lineId) changes nothing; another order for the line: 409",
            (200, False, uid, 409, "orderGiven"), (status, o2.get("changed"), o2.get("issue"), status3, o3.get("reason")))
    status, o4 = t.call(order, method="POST", auth=SAM, body={"part": other_item, "order": "take"})
    t.check("question: take on the other line (part as the SCO item id): 200, no issue", (200, take, "take", None),
            (status, o4.get("lineId"), o4.get("order"), o4.get("issue")))
    delivered = next(r for r in t.csv("supplyShipments.csv") if r["DeliveryDate"] and r["DeliveryDate"][:10] <= t.as_of)
    arrived_part = next(r["ProductId"] for r in t.csv("supplyShipmentLines.csv") if r["ShipmentId"] == delivered["ID"])
    t.check("question: an order for a truck already unloaded: 409; not an order: 400; a part not on the truck: 404; no login: 401", (409, 400, 404, 401), (
        t.call("/api/dock-door/door/line/" + delivered["ID"] + "/order", method="POST", auth=SAM, body={"part": arrived_part, "order": "refuse_at_door"})[0],
        t.call(order, method="POST", auth=SAM, body={"part": product["PART001"], "order": "send_back"})[0],
        t.call(order, method="POST", auth=SAM, body={"part": "No such part", "order": "take"})[0],
        t.call(order, method="POST", auth=False, body={"part": other_item, "order": "take"})[0]))

    # silent 1 minute on the warehouse clock: the process hands the refusal issue to Sam
    time.sleep(2)
    t.check("question: 2 s later on the wall clock, the warehouse clock at 11:00: still asked", False, data(issue(uid)).get("owner") == "sam")
    t.check("question: the warehouse clock to 11:02", 200, clock(at("11:02")))
    i, took = wait(lambda: (lambda i: i if data(i).get("owner") == "sam" else None)(issue(uid)))
    t.check("question: silent 1 minute: the process handed the refusal issue to Sam at 11:01 (his text)", (True, at("11:01"), True),
            (bool(i), data(i).get("withSamSince"), str((i or {}).get("description", "")).startswith("Yours, Sam: " + truck["supplier"] + " silent 1 min")))

    # the supplier answers the refusal with the date of the replacement: one field; the truck keeps its time
    link = SUPPLIER + o["supplierPage"].rsplit("/", 1)[1]
    status, page = t.call(link, auth=False)
    t.check("question: the page of the refusal: the truck, the line turned back, the question open",
            (200, truck["shipmentId"], "refused line", 430, False),
            (status, (page.get("truck") or {}).get("shipmentId"), page["question"]["reason"], page["question"]["line"]["quantity"], page["question"]["readOnly"])
            if isinstance(page, dict) else status)
    eta_before = t.get("/api/SC/scdata/v1/supplyshipments/" + truck["shipmentId"]).get("estimatedTimeOfArrival")
    replacement = str(day0 + datetime.timedelta(days=6))
    start = time.time()
    status, a = t.call(link + "/answer", auth=False, method="POST", body={"newDate": replacement})
    i, _ = wait(lambda: (lambda i: i if i.get("status") == "closed" else None)(issue(uid)))
    t.timing("question: replacement date -> the issue closed with the supplier's name (SCO REST API)", time.time() - start if i else None, 10 + STEP_WAIT_S)
    t.check("question: the replacement date: 200; the issue closed with the supplier's name and the date in its note",
            (200, replacement + " 09:00:00", "closed", truck["supplier"], True),
            (status, a.get("replacementDate"), (i or {}).get("status"), (i or {}).get("resolutionUser"), "Replacement on" in str((i or {}).get("resolutionNote"))))
    _, ans = t.call("/api/SC/scdata/v1/supplieranswers?issueId=" + uid)
    t.check("question: SCO object SupplierAnswer of the refusal: reason, line, replacement date; the truck keeps its time of arrival",
            ([("refused line", refuse, sco_ts(replacement + " 09:00:00"), truck["supplier"])], eta_before),
            ([(x.get("reason"), x.get("supplyShipmentLineId"), x.get("newEta"), x.get("answeredBy")) for x in ans] if isinstance(ans, list) else ans,
             t.get("/api/SC/scdata/v1/supplyshipments/" + truck["shipmentId"]).get("estimatedTimeOfArrival")))
    refused = next((x for x in sam_missing().get("refused", []) if x.get("lineId") == refuse), {})
    t.check("question: Sam's API lists the refusal with its process answered", ("answered", uid), ((refused.get("process") or {}).get("state"), refused.get("issue")))

    # back: the settings of the process and the recorded day of data/gate/ (the state after ./setup.sh)
    status, s = t.call("/api/dock-door/day/process?silentMinutes=1440&callFirstMinutes=120", method="POST")
    t.check("question: the process settings back to 1440 and 120 minutes", (200, 1440, 120), (status, s.get("silentMinutes"), s.get("callFirstMinutes")))
    status, back = t.call("/api/dock-door/day/recorded", method="POST", body=recorded)
    t.check("question: the recorded day of data/gate/ again", (200, len(recorded)), (status, back.get("recorded") if isinstance(back, dict) else back))
    _, orders = t.call("/api/SC/scdata/v1/doororders")
    t.check("question: start over ends the links of the day before and Sam's orders: 403, no DoorOrder", (403, 403, []),
            (t.call(link, auth=False)[0], t.call(SUPPLIER + tokens[target], auth=False)[0], orders))
