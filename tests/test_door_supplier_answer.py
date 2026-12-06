"""The supplier's answer: a truck that missed its delivery window gets a SupplierOwesDate issue from the SCO KPI issue
step (KPI MissedWindows); the process AskProcess in the SCO production asks the supplier on the page of the issue's
own link (17:00 of the last day of the window), hands the issue over to Sam after 24 hours of silence on the
warehouse clock, and closes it with the supplier's name when he answers; the answer writes the new date into the SCO
supply shipment. The expected trucks and windows come from tests/gate_numbers.py (the CSV files, without IRIS), the
recorded answers from data/gate/, the links of the questions from Sam's API. Everything is read back from SCO itself:
its REST API for issues, supply shipments, KPI values and the objects SupplierAnswer and LineNotice. The run ends with
the recorded day of data/gate/ begun again (the state after ./setup.sh)."""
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
# to 7 s more by the clock, and up to 3 s more after the end of SCO's task, for a start over and for an answer before
# its issue closes (DockDoor.ScoMinute)
STEP_WAIT_S = 10


def wait(fn, timeout=120, step=0.2):
    """fn() until it is true or the time is over; returns (value, seconds). The time is not a budget: a slow machine
    waits longer, the times of the steps are their own lines (t.timing)."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def sco_ts(day_time):
    """'2026-12-14 09:00:00' as the SCO REST API writes it."""
    return day_time.replace(" ", "T") + "Z"


def questions(t):
    """{shipmentId: token of the link of its question, /dock-door/supplier/<token>} for the missed trucks, from Sam's API."""
    _, sam = t.call("/api/dock-door/door/missing")
    return {x["shipmentId"]: x["supplierPage"].rsplit("/", 1)[1] for x in sam.get("missing", []) if x.get("supplierPage")}


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "suppliers.json")) as f:
        suppliers = json.load(f)["suppliers"]
    with open(os.path.join(ROOT, "data", "gate", "recorded-answers.json")) as f:
        recorded = json.load(f)["answers"]
    name = {s["id"]: s["name"] for s in suppliers}
    gate = gate_numbers.compute(gate_numbers.dataset_dir(), t.as_of)
    missed = {x["shipmentId"]: x for x in gate["trucks"] if x["status"] == "missed"}
    eta = {r["ID"]: r["ETA"] for r in t.csv("supplyShipments.csv")}
    morning = t.as_of + " 09:00:00"

    def issues():
        status, body = t.call("/api/SC/scdata/v1/issues?triggerObjectId=" + KPI)
        return body if status == 200 and isinstance(body, list) else []

    def kpi():
        """The value of the KPI; None while SCO does not give it (its KPI API answers 500 for a moment while the cube of
        the windows is built again, after an issue closed)."""
        status, k = t.call("/api/SC/scbi/v1/kpi/values/" + KPI)
        return k["values"][0]["value"] if status == 200 and isinstance(k, dict) else None

    def kpi_when(want):
        """The KPI once it gives want, or the last value it gave while wait waited."""
        seen = []

        def read():
            seen.append(kpi())
            return seen[-1] == want
        wait(read)
        return next((v for v in reversed(seen) if v is not None), None)

    def settled(answered_by_now):
        """Every issue has been asked (its category written by the process) and every answer so far has closed its issue."""
        got = issues()
        closed = {i["impactedObjectId"] for i in got if i.get("status") == "closed"}
        return got if got and all(i.get("issueCategory") == CATEGORY for i in got) and answered_by_now <= closed else None

    # the day after ./setup.sh: the timer of the production begins it when the container starts
    day, _ = wait(lambda: (lambda d: d if d.get("started") else None)(t.get("/api/dock-door/day")), step=1)
    t.check("door: the recorded day has begun", True, bool(day))

    # the recorded day from 09:00 again (the answers of data/gate/ recorded-answers.json up to it played)
    status, start = t.call("/api/dock-door/day/start-over", method="POST")
    t.check("door: start over answers 200 at 09:00", (200, morning), (status, start.get("now") if isinstance(start, dict) else None))
    early = {a["shipmentId"]: a for a in recorded if a["answeredAt"] <= morning}
    got, took = wait(lambda: settled(set(early)))
    t.timing("door: start over -> every issue asked and the answers by 09:00 closed", took, 20 + STEP_WAIT_S)

    # the SCO KPI issue step: one issue for each truck that missed its window (tests/gate_numbers.py), on the shipment
    t.check("door: {} trucks missed their window on {} (gate numbers, the 16 of the plan)".format(len(missed), t.as_of), 16, len(missed))
    t.check_map("door: one SCO issue for each truck that missed its window, impacted object SupplyShipment, category {}".format(CATEGORY),
                {s: ("SupplyShipment", CATEGORY) for s in missed},
                {i["impactedObjectId"]: (i.get("impactedObjectType"), i.get("issueCategory")) for i in (got or [])})
    t.check("door: KPI {} = missed trucks without an answer by 09:00".format(KPI), len(missed) - len(early),
            kpi_when(len(missed) - len(early)))
    by = {i["impactedObjectId"]: i for i in (got or [])}
    t.check_map("door: answers recorded by 09:00 closed their issues with the supplier's name, the new date in the SCO shipment",
                {s: ("closed", "bpl", a["supplier"], sco_ts(a["newDate"] + " 09:00:00")) for s, a in early.items()},
                {s: (by.get(s, {}).get("status"), by.get(s, {}).get("resolutionType"), by.get(s, {}).get("resolutionUser"),
                     t.get("/api/SC/scdata/v1/supplyshipments/" + s).get("estimatedTimeOfArrival")) for s in early})

    # silence: asked when the window closed (17:00 of its last day), due 24 hours later, on the warehouse clock
    def asked_at(x):
        return x["windowEnd"] + " 17:00:00"

    def due(x):
        return (datetime.date.fromisoformat(x["windowEnd"]) + datetime.timedelta(days=1)).isoformat() + " 17:00:00"

    def with_sam(i):
        data = json.loads(i.get("issueData") or "{}")
        return data.get("owner") == "sam", i.get("severity"), str(i.get("description", "")).startswith("Yours, Sam")

    open_now = {s: x for s, x in missed.items() if s not in early}
    t.check_map("door: silent 24 hours on the warehouse clock -> the issue is Sam's (owner, severity 1, his text)",
                {s: ((True, 1, True) if due(x) <= morning else (False, 2, False)) for s, x in open_now.items()},
                {s: with_sam(by.get(s, {})) for s in open_now})
    t.check_map("door: each issue says when its supplier was asked and when the answer is due",
                {s: (asked_at(x), due(x)) for s, x in missed.items()},
                {s: (lambda d: (d.get("askedAt"), d.get("answerDue")))(json.loads(by.get(s, {}).get("issueData") or "{}")) for s in missed})

    # the supplier page, no login, from the link of the truck's question: that one truck; his on-time count and place
    # from the SCO KPI
    live = sorted(open_now.values(), key=lambda x: (x["windowEnd"], x["shipmentId"]))[0]
    sup = live["supplierId"]
    token = questions(t)
    status, page = t.call(SUPPLIER + token[live["shipmentId"]], auth=False)
    t.check("door: supplier page without a login: the one truck of its question", (200, live["shipmentId"]),
            (status, page.get("truck", {}).get("shipmentId")) if isinstance(page, dict) else status)
    rows = {s["id"]: s for s in gate["suppliers"]}
    place = 1 + sum(1 for s in gate["suppliers"] if s["onTime"] / s["delivered"] > rows[sup]["onTime"] / rows[sup]["delivered"])
    t.check("door: supplier page: his on-time count and place among the six (SCO KPI SupplierOnTimeDelivery)",
            (name[sup], rows[sup]["onTime"], rows[sup]["delivered"], place, 6, rows[sup]["usualDelayDays"]),
            (page.get("supplier", {}).get("name"), page.get("onTime", {}).get("onTime"), page.get("onTime", {}).get("delivered"),
             page.get("onTime", {}).get("place"), page.get("onTime", {}).get("of"), page.get("usualDelayDays")))
    t.check("door: supplier page: the truck that missed its window shows as missed with its issue",
            ("Missed", live["windowEnd"]), (page.get("truck", {}).get("state"), page.get("truck", {}).get("windowEnd")))

    # protection: unknown link, the supplier's old link, a truck of another supplier, no SCO API, no Sam API, bad dates
    # and lines
    other_q = next(s for s in sorted(open_now) if open_now[s]["supplierId"] != sup)
    other = open_now[other_q]["supplierId"]
    other_truck = next(x["shipmentId"] for x in gate["trucks"] if x["supplierId"] == other)
    answer = SUPPLIER + token[live["shipmentId"]] + "/answer"
    t.check("door: an unknown link, and the supplier's own token of data/gate/suppliers.json: 403 each", [403, 403],
            [t.call(SUPPLIER + "0" * 32, auth=False)[0], t.call(SUPPLIER + next(s["token"] for s in suppliers if s["id"] == sup), auth=False)[0]])
    t.check("door: another supplier's truck with this link: 403", 403,
            t.call(answer, auth=False, method="POST", body={"shipmentId": other_truck, "newDate": t.as_of})[0])
    t.check("door: this truck with the link of another supplier's question: 403", 403,
            t.call(SUPPLIER + token[other_q] + "/answer", auth=False, method="POST", body={"shipmentId": live["shipmentId"], "newDate": t.as_of})[0])
    t.check("door: no login: the SCO REST API and Sam's API answer 401", (401, 401),
            (t.call("/api/SC/scdata/v1/supplyshipments/" + live["shipmentId"], auth=False)[0], t.call("/api/dock-door/door/missing", auth=False)[0]))
    day0 = datetime.date.fromisoformat(t.as_of)
    lines = page["truck"]["lines"]
    t.check("door: a new date before today, more than 30 days ahead, a line of another truck: 400 each", [400, 400, 400], [
        t.call(answer, auth=False, method="POST", body={"shipmentId": live["shipmentId"], "newDate": str(day0 - datetime.timedelta(days=1))})[0],
        t.call(answer, auth=False, method="POST", body={"shipmentId": live["shipmentId"], "newDate": str(day0 + datetime.timedelta(days=31))})[0],
        t.call(answer, auth=False, method="POST", body={"shipmentId": live["shipmentId"], "newDate": t.as_of,
                                                        "lines": [{"lineId": other_truck + "-10", "expirationDate": "2027-01-20"}]})[0]])
    t.check("door: rejected answers changed nothing in SCO", sco_ts(eta[live["shipmentId"]]),
            t.get("/api/SC/scdata/v1/supplyshipments/" + live["shipmentId"]).get("estimatedTimeOfArrival"))

    # the live answer: the new date in the SCO shipment, the issue closed with the supplier's name, the KPI one less
    new_date = str(day0 + datetime.timedelta(days=3))
    exp = str(day0 + datetime.timedelta(days=40))
    before, _ = wait(kpi)
    start = time.time()
    status, a = t.call(answer, auth=False, method="POST", body={"shipmentId": live["shipmentId"], "newDate": new_date,
                                                                  "lines": [{"lineId": l["lineId"], "expirationDate": exp} for l in lines]})
    t.check("door: the supplier's answer: 200, the time of arrival it replaced", (200, eta[live["shipmentId"]], new_date + " 09:00:00", len(lines)),
            (status, a.get("previousEta"), a.get("newEta"), a.get("lineDates")) if isinstance(a, dict) else status)
    ship, _ = wait(lambda: (lambda s: s if s.get("estimatedTimeOfArrival") == sco_ts(new_date + " 09:00:00") else None)(
        t.get("/api/SC/scdata/v1/supplyshipments/" + live["shipmentId"])), step=0.05)
    t.timing("door: answer -> new date in the SCO supply shipment (its REST API)", time.time() - start if ship else None, 5)
    t.check("door: SCO shipment: estimated and updated time of arrival = the new date", (sco_ts(new_date + " 09:00:00"),) * 2,
            ((ship or {}).get("estimatedTimeOfArrival"), (ship or {}).get("updatedEta")))
    uid = a.get("issue") if isinstance(a, dict) else None
    issue, _ = wait(lambda: (lambda i: i if i.get("status") == "closed" else None)(t.get("/api/SC/scdata/v1/issues/" + str(uid))), step=0.1)
    t.timing("door: answer -> issue closed with the supplier's name (SCO REST API)", time.time() - start if issue else None, 10 + STEP_WAIT_S)
    note = str((issue or {}).get("resolutionNote", ""))
    promised = "promised " + datetime.date.fromisoformat(str(page["question"]["promised"])[:10]).strftime("%d %b %Y")
    t.check("door: the issue of the truck: closed by the process, the supplier as the resolution user, the new date in the "
            "note and the date the truck was promised, as his page gives it ({})".format(promised),
            ("closed", "bpl", name[sup], True, True),
            ((issue or {}).get("status"), (issue or {}).get("resolutionType"), (issue or {}).get("resolutionUser"),
             " from " + name[sup] in note, note.endswith(promised)))
    t.check("door: KPI {}: the truck left the missed ones".format(KPI), before - 1, kpi_when(before - 1))
    _, kept = t.call("/api/SC/scdata/v1/supplieranswers?supplyShipmentId=" + live["shipmentId"])
    t.check("door: SCO object SupplierAnswer: who, when, was and became",
            [(name[sup], sco_ts(morning), sco_ts(eta[live["shipmentId"]]), sco_ts(new_date + " 09:00:00"), "supplier page", uid)],
            [(x.get("answeredBy"), x.get("answeredAt"), x.get("previousEta"), x.get("newEta"), x.get("source"), x.get("issueId"))
             for x in kept] if isinstance(kept, list) else kept)
    _, notices = t.call("/api/SC/scdata/v1/linenotices?supplyShipmentId=" + live["shipmentId"])
    t.check("door: SCO object LineNotice: the expiration date of each line",
            sorted((l["lineId"], exp) for l in lines),
            sorted((x.get("supplyShipmentLineId"), str(x.get("expirationDate"))[:10]) for x in notices) if isinstance(notices, list) else notices)
    _, sam = t.call("/api/dock-door/door/missing", auth=("sam", os.environ.get("SAM_PASSWORD") or "dockdoor"))
    t.check("door: Sam's list of missing trucks: the truck moved to the end, answered, with the new date; the answer in the answers",
            (live["shipmentId"], "answered", new_date, True),
            (lambda last: (last.get("shipmentId"), (last.get("process") or {}).get("state"), (last.get("answer") or {}).get("newDate"),
                           live["shipmentId"] in [x["shipmentId"] for x in sam.get("answered", [])]))((sam.get("missing") or [{}])[-1])
            if isinstance(sam, dict) else sam)

    # the recorded day goes on: the next recorded answer arrives by itself when the clock passes its time
    nxt = next(a for a in sorted(recorded, key=lambda a: a["answeredAt"]) if a["answeredAt"] > morning)
    status, moved = t.call("/api/dock-door/day/clock?to=" + nxt["answeredAt"].replace(" ", "T")[:16], method="POST")
    t.check("door: clock to {}: the recorded answer of {} played".format(nxt["answeredAt"][11:16], nxt["supplier"]), (200, [nxt["shipmentId"]]),
            (status, [p["shipmentId"] for p in moved.get("played", [])] if isinstance(moved, dict) else moved))
    rec, _ = wait(lambda: (lambda g: g if g.get("status") == "closed" else None)(
        next((i for i in issues() if i["impactedObjectId"] == nxt["shipmentId"]), {})))
    t.check("door: the recorded answer closed its issue with the supplier's name", ("closed", nxt["supplier"]),
            ((rec or {}).get("status"), (rec or {}).get("resolutionUser")))
    t.check("door: Sam's API cannot move the clock: 403", 403,
            t.call("/api/dock-door/day/clock?to=" + t.as_of + "T23:00", method="POST", auth=("sam", os.environ.get("SAM_PASSWORD") or "dockdoor"))[0])

    # silence by the clock: without recorded answers, the next morning the suppliers asked yesterday are Sam's, and
    # the trucks whose window closed yesterday get new issues from the SCO KPI issue step
    status, _ = t.call("/api/dock-door/day/recorded", method="POST", body=[])
    t.check("door: the day again without recorded answers", 200, status)
    got, _ = wait(lambda: settled(set()))
    asked = {i["impactedObjectId"] for i in (got or []) if not with_sam(i)[0]}
    next_day = str(day0 + datetime.timedelta(days=1))
    status, moved = t.call("/api/dock-door/day/clock?to={}T06:00".format(next_day), method="POST")
    later = gate_numbers.compute(gate_numbers.dataset_dir(), t.as_of)
    closing_today = {x["shipmentId"] for x in later["trucks"] if x["status"] == "inWindow" and x["windowEnd"] == t.as_of}
    got, took = wait(lambda: (lambda g: g if g and asked <= {i["impactedObjectId"] for i in g if with_sam(i)[0]}
                              and closing_today <= {i["impactedObjectId"] for i in g} and settled(set()) else None)(issues()))
    t.check("door: next day 06:00: the {} suppliers asked yesterday are silent 24 hours: Sam's".format(len(asked)), True, bool(got) and len(asked) > 0)
    t.check("door: next day 06:00: the {} trucks whose window closed yesterday have new issues".format(len(closing_today)),
            len(missed) + len(closing_today), len(got or []))

    # rate limit: more than 30 requests a minute from one link get 429
    token = questions(t)
    rate = next(s for s in sorted(token) if s not in (live["shipmentId"], other_q))
    codes = [t.call(SUPPLIER + token[rate], auth=False)[0] for _ in range(31)]
    first = codes.index(429) if 429 in codes else None
    t.check("door: more than 30 requests a minute from one link: 429, 200 before it", (True, True),
            (first is not None, all(c == 200 for c in codes[:first or 0])))

    # back to the recorded day of data/gate/ (the state after ./setup.sh): the live answer undone in SCO
    status, back = t.call("/api/dock-door/day/recorded", method="POST", body=recorded)
    t.check("door: the recorded day of data/gate/ again", (200, len(recorded)), (status, back.get("recorded") if isinstance(back, dict) else back))
    got, _ = wait(lambda: settled(set(early)))
    back_kpi = kpi_when(len(missed) - len(early))
    t.check("door: start over undid the live answer: the SCO shipment has its time of arrival again", sco_ts(eta[live["shipmentId"]]),
            t.get("/api/SC/scdata/v1/supplyshipments/" + live["shipmentId"]).get("estimatedTimeOfArrival"))
    t.check("door: start over: KPI {} back to the morning".format(KPI), len(missed) - len(early), back_kpi)
