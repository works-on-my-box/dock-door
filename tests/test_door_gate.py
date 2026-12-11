"""The dock door receives: the scans of the scanner become facts of SCO.

1. The setup plays no arrival: after start over the five trucks of data/gate/day.json are in transit in SCO, there is
   no receipt and no lot of the door.
2. Sam turns back the short-label line of a4d7b9fc at the door, then the truck arrives: that line becomes no lot, its
   receipt says "turned back by Sam's order"; the other line is a lot.
3. cbe56f78 arrives: the answer carries what SCO answers before and after (no arrival, no lots - an arrival, lots with
   their number, zone and label date), then the usable stock against the lower threshold, then the supplier's on-time
   count of task 1; each lot is read back from the SCO REST API; the on-time count of the SCO KPI changes within the
   budget of 5 s (the stop is 15 s). The supplier's usual lead time from the purchase order (Embedded Python). The
   same arrival again changes nothing.
4. A lot put by the door is moved to the dry room (its location number in SCO); the same move again changes nothing.
   A scan at a later hour plays the recorded day up to it first: the arrivals of data/gate/day.json before it that
   were not scanned arrive by themselves at their own times (5b1c8fb2 before 7ccb5465, 88afe7d8 with the move).
5. A truck that missed its window arrives (d9882c88, its supplier asked): its door issue is closed by the arrival
   (SCO REST API: closed, the process's note), its lateness against the window and its lead time from the purchase
   order are counted (Embedded Python, DockDoor.Gate.Times).
6. The scanner user posts arrivals and moves and nothing else: every other path answers it 403.
7. Start over undoes every scan: the trucks in transit again, no receipts, no lots, the on-time counts back.
The expected numbers come from the CSV files, data/gate/day.json and tests/gate_numbers.py, not from the app."""
import json
import os
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import gate_numbers  # noqa: E402

ARRIVAL, MOVE = "/api/dock-door/gate/arrival", "/api/dock-door/gate/move"
SCDATA = "/api/SC/scdata/v1/"
ONTIME = "/api/SC/scbi/v1/kpi/values/SupplierOnTimeDelivery?expandDimension=supplier"
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
SCANNER = ("scanner", "dockscan")
TURNED_BACK = "turned back by Sam's order"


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
    """'2026-12-11 09:40:00' as the SCO REST API writes it."""
    return day_time.replace(" ", "T") + "Z"


def median(values):
    values = sorted(values)
    return values[(len(values) + 1) // 2 - 1] if values else None


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "day.json")) as f:
        day = json.load(f)
    if t.as_of != day["asOf"]:
        print("note: the door's records are for {}, the app's asOf is {}: the receiving is checked only on that day".format(day["asOf"], t.as_of))
        return
    g = gate_numbers.compute(gate_numbers.dataset_dir(), t.as_of)
    trucks = {x["shipmentId"]: x for x in g["trucks"]}
    full = lambda short: next(s for s in trucks if s.startswith(short))
    recorded = {a["shipmentId"]: a for a in day["arrivals"]}
    shipments = {r["ID"]: r for r in t.csv("supplyShipments.csv")}
    order_of = {r["ShipmentId"]: r["OrderId"] for r in t.csv("supplyShipmentLines.csv")}
    placed = {r["ID"]: r["PlacedDate"][:10] for r in t.csv("purchaseOrders.csv")}
    floors = {(r["LocationId"], r["ProductId"]): float(r["LowerThreshold"]) for r in t.csv("inventoryThresholds.csv")}
    on_time = {r["name"]: (r["onTime"], r["delivered"]) for r in g["suppliers"]}
    cutoff = "{} 00:00:00".format(date.fromisoformat(t.as_of) + timedelta(days=21))
    usable = defaultdict(float)
    for r in t.csv("productInventory.csv"):
        if float(r["Quantity"]) > 0 and r["ExpirationDate"] >= cutoff:
            usable[(r["LocationId"], r["ProductId"])] += float(r["Quantity"])
    lead = defaultdict(list)  # days from the purchase order to the arrival of each delivery by asOf, by supplier
    for s in shipments.values():
        if s["DeliveryDate"] and s["DeliveryDate"][:10] <= t.as_of and placed.get(order_of.get(s["ID"])):
            lead[s["SupplierId"]].append((date.fromisoformat(s["DeliveryDate"][:10]) - date.fromisoformat(placed[order_of[s["ID"]]])).days)

    def kpi_count(supplier):
        v = next((x for x in t.get(ONTIME)["values"] if x["label"] == supplier), {}).get("details", {})
        return v.get("rawValue"), v.get("baseValue")

    def receipts(ship):
        status, r = t.call(SCDATA + "doorreceipts?supplyShipmentId=" + ship)
        return r if status == 200 and isinstance(r, list) else []

    def lot(number):
        return t.call(SCDATA + "productinventories/" + number)

    arrived = set()

    def count(ship, at):
        """The on-time count of the truck's supplier and the set of arrived trucks after its arrival at <at>."""
        supplier = trucks[ship]["supplier"]
        ok = (datetime.fromisoformat(at) - datetime.fromisoformat(shipments[ship]["CommittedDeliveryDate"])).total_seconds() <= 8 * 3600
        on_time[supplier] = (on_time[supplier][0] + ok, on_time[supplier][1] + 1)
        arrived.add(ship)

    def played_until(at, but=None):
        """The recorded arrivals up to <at> that the clock has played by itself (a scan or a move at a later hour plays
        the recorded day up to it first): their on-time counts and usable stock, none turned back."""
        for r in sorted(day["arrivals"], key=lambda r: r["at"]):
            if r["at"] <= at and r["shipmentId"] not in arrived and r["shipmentId"] != but:
                count(r["shipmentId"], r["at"])
                for l in r["lines"]:
                    if l["labelDate"] + " 00:00:00" >= cutoff:
                        usable[(shipments[r["shipmentId"]]["DestinationId"], l["item"])] += l["quantity"]

    def arrive(ship, auth=SCANNER):
        """Posts the arrival; checks the expected stock and on-time count; returns the answer."""
        x = trucks[ship]
        at = recorded[ship]["at"] if ship in recorded else None
        site = shipments[ship]["DestinationId"]
        played_until(at or t.get("/api/dock-door/day")["now"], ship)
        before_count = on_time[x["supplier"]]
        start = time.time()
        status, d = t.call(ARRIVAL, method="POST", auth=auth, body={"shipmentId": ship})
        counted, _ = wait(lambda: kpi_count(x["supplier"])[1] == before_count[1] + 1, step=0.05)
        took = time.time() - start if counted else None
        if not isinstance(d, dict) or status != 200:
            t.check("gate: arrival of {}: 200".format(ship[:8]), 200, (status, str(d)[:300]))
            return {}
        at = at or d.get("arrivedAt")
        count(ship, at)
        t.check("gate: arrival of {} ({}): 200, arrived at {}; the on-time count of the SCO KPI {} of {} -> {} of {}".format(
                ship[:8], x["supplier"], at, before_count[0], before_count[1], *on_time[x["supplier"]]),
                (True, at, {"onTime": before_count[0], "delivered": before_count[1]}, {"onTime": on_time[x["supplier"]][0], "delivered": on_time[x["supplier"]][1]},
                 on_time[x["supplier"]]),
                (d.get("changed"), d.get("arrivedAt"), d["onTime"]["before"], d["onTime"]["after"], kpi_count(x["supplier"])))
        # the usable stock of each item against its lower threshold: lines turned back and short labels add nothing
        want = []
        for l in d["lines"]:
            if l["item"] not in [w[0] for w in want]:
                want.append([l["item"], usable[(site, l["item"])], None, floors.get((site, l["item"]))])
        for l in d["lines"]:
            if l["outcome"] == "received" and l["labelDate"] + " 00:00:00" >= cutoff:
                usable[(site, l["item"])] += l["quantity"]
        for w in want:
            w[2] = usable[(site, w[0])]
        t.check("gate: {}: usable stock against the lower threshold before and after (task 2 rule)".format(ship[:8]),
                [tuple(w) for w in want], [(s["item"], s["before"], s["after"], s["floor"]) for s in d["stock"]])
        return dict(d, took=took)

    # 1. start over: no arrival is played
    status, _ = t.call("/api/dock-door/day/start-over", method="POST")
    t.check("gate: start over: 200", 200, status)
    d9882c88, a4d7b9fc, cbe56f78, c7ccb5465 = full("d9882c88"), full("a4d7b9fc"), full("cbe56f78"), full("7ccb5465")
    m, _ = wait(lambda: next((x for x in t.get("/api/dock-door/door/missing")["missing"]
                              if x["shipmentId"] == d9882c88 and (x.get("process") or {}).get("state") == "asked"), None))
    t.check("gate: the setup plays no arrival: the {} trucks of the door's records in transit in SCO, no receipt, no lot of the door".format(len(recorded)),
            ([("Shipped", None)] * len(recorded), [], []),
            ([(lambda s: (s.get("status"), s.get("actualTimeOfArrival")))(t.get(SCDATA + "supplyshipments/" + s)) for s in recorded],
             t.get(SCDATA + "doorreceipts"), t.get(SCDATA + "productinventories?status=Received")))
    t.check("gate: the SCO KPI of task 1 counts the {} deliveries of the contest data".format(g["delivered"]),
            g["delivered"], sum(x["details"]["baseValue"] for x in t.get(ONTIME)["values"]))
    issue = (m or {}).get("issue", {}).get("uid")
    t.check("gate: d9882c88 missed its window; its door issue is open, the supplier asked", (True, "asked"),
            (bool(issue), ((m or {}).get("process") or {}).get("state")))

    # 2. Sam turns back the short-label line of a4d7b9fc, then it arrives
    notice = next(n for n in day["notices"] if n["shipmentId"] == a4d7b9fc)
    short = next(l for l in notice["lines"] if l.get("scenario"))
    status, o = t.call("/api/dock-door/door/line/" + a4d7b9fc + "/order", method="POST", auth=SAM, body={"part": short["item"], "order": "refuse_at_door"})
    t.check("gate: Sam turns back {} {} of a4d7b9fc at the door: 200".format(short["quantity"], short["name"]), 200, status)
    d = arrive(a4d7b9fc)
    back = next((l for l in d.get("lines", []) if l["item"] == short["item"]), {})
    rest = [l for l in d.get("lines", []) if l["item"] != short["item"]]
    status_back, _ = lot(back.get("lotNumber", "x"))
    kept = {r["supplyShipmentLineId"]: r for r in receipts(a4d7b9fc)}
    t.check("gate: a4d7b9fc: the line Sam turned back is no lot (SCO 404), its receipt says so; the other line is a lot in SCO",
            (TURNED_BACK, 404, TURNED_BACK, None, ["received"] * len(rest), [200] * len(rest)),
            (back.get("outcome"), status_back, kept.get(back.get("lineId"), {}).get("outcome"), kept.get(back.get("lineId"), {}).get("inventoryId"),
             [l["outcome"] for l in rest], [lot(l["lotNumber"])[0] for l in rest]))

    # 3. cbe56f78: SCO before and after, stock, on-time count, lots read back, its time
    rec = recorded[cbe56f78]
    d = arrive(cbe56f78)
    t.timing("gate: arrival -> the supplier's on-time count changed in the SCO KPI (task 1)", d.get("took"), 5)
    t.check("gate: arrival -> the on-time count changed within the stop of 15 s", True, d.get("took") is not None and d["took"] <= 15)
    t.check("gate: the answer gives SCO's record first, then the stock against the threshold, then the on-time count",
            ["sco", "stock", "onTime"], [k for k in d if k in ("sco", "stock", "onTime")])
    before, after = d["sco"]["before"], d["sco"]["after"]
    t.check("gate: SCO before: the truck Shipped without an arrival, none of its {} lots".format(len(rec["lines"])),
            ("Shipped", None, ["No ProductInventory with uid [{}] was found.".format(l["lotNumber"]) for l in rec["lines"]]),
            (before["supplyShipment"].get("status"), before["supplyShipment"].get("actualTimeOfArrival"), [x.get("Message") for x in before["lots"]]))
    want = [(l["lotNumber"], l["item"], l["quantity"], l["zone"], sco_ts(l["labelDate"] + " 00:00:00"), sco_ts(rec["at"])) for l in rec["lines"]]
    t.check("gate: SCO after: the truck Delivered at {}, its lots with number, zone and label date".format(rec["at"][11:16]),
            ("Delivered", sco_ts(rec["at"]), want),
            (after["supplyShipment"].get("status"), after["supplyShipment"].get("actualTimeOfArrival"),
             [(x.get("lotNumber"), x.get("productId"), x.get("quantity"), x.get("locationNumber"), x.get("expirationDate"), x.get("storageDate")) for x in after["lots"]]))
    t.check("gate: each lot read back from the SCO REST API by its number", [(200, w) for w in want],
            [(lambda r: (r[0], (r[1].get("lotNumber"), r[1].get("productId"), r[1].get("quantity"), r[1].get("locationNumber"), r[1].get("expirationDate"),
                                r[1].get("storageDate")) if isinstance(r[1], dict) else r[1]))(lot(l["lotNumber"])) for l in rec["lines"]])
    stock = {s["part"].split(" (")[0]: (s["before"], s["after"], s["floor"]) for s in d["stock"]}
    t.check("gate: cbe56f78 on the contest snapshot: Candy Canes 70 -> 280 of 700, Gingerbread House Kit 480 -> 740 of 950; Harvest Hollow 160 of 259 -> 161 of 260",
            ((70, 280, 700), (480, 740, 950), (160, 259), (161, 260)),
            (stock.get("Candy Canes"), stock.get("Gingerbread House Kit"),
             (d["onTime"]["before"]["onTime"], d["onTime"]["before"]["delivered"]), (d["onTime"]["after"]["onTime"], d["onTime"]["after"]["delivered"])))
    sup = shipments[cbe56f78]["SupplierId"]
    days = (date.fromisoformat(rec["at"][:10]) - date.fromisoformat(placed[order_of[cbe56f78]])).days
    t.check("gate: the supplier's usual lead time: median days from the purchase order to the arrival, deliveries by asOf (Embedded Python)",
            (days, len(lead[sup]) + 1, median(lead[sup] + [days])),
            (d["times"]["leadTimeDays"], d["leadTime"]["deliveries"], d["leadTime"]["usualDays"]))
    lots_before = t.get(SCDATA + "productinventories?status=Received")
    status, again = t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": cbe56f78})
    t.check("gate: the same arrival again: 200, changed false; SCO unchanged (lots, receipts, on-time count)",
            (200, False, len(lots_before), len(rec["lines"]), on_time[trucks[cbe56f78]["supplier"]]),
            (status, again.get("changed") if isinstance(again, dict) else again, len(t.get(SCDATA + "productinventories?status=Received")),
             len(receipts(cbe56f78)), kpi_count(trucks[cbe56f78]["supplier"])))

    # 4. a lot put by the door moves to the dry room
    rec = recorded[c7ccb5465]
    arrive(c7ccb5465)
    mv = day["moves"][0]
    status, before_move = lot(mv["lotNumber"])
    status, d = t.call(MOVE, method="POST", auth=SAM, body={"lotNumber": mv["lotNumber"]})
    status_lot, after_move = lot(mv["lotNumber"])
    _, moves = t.call(SCDATA + "doormoves?lotNumber=" + mv["lotNumber"])
    t.check("gate: {} put by the door ({}), the scan of the move: 200; its zone in SCO {} -> {}; a DoorMove at {}".format(
            mv["name"], mv["from"], mv["from"], mv["to"], mv["at"][11:16]),
            (mv["from"], 200, True, mv["to"], mv["to"], [(mv["from"], mv["to"], sco_ts(mv["at"]), "sam")]),
            (before_move.get("locationNumber"), status, d.get("changed"), (d.get("sco") or {}).get("after", {}).get("locationNumber"), after_move.get("locationNumber"),
             [(x.get("fromZone"), x.get("toZone"), x.get("movedAt"), x.get("movedBy")) for x in moves] if isinstance(moves, list) else moves))
    status, d = t.call(MOVE, method="POST", auth=SCANNER, body={"lotNumber": mv["lotNumber"]})
    t.check("gate: the same move again: 200, changed false, one DoorMove", (200, False, 1),
            (status, d.get("changed"), len(t.get(SCDATA + "doormoves?lotNumber=" + mv["lotNumber"]))))

    # 5. a truck that missed its window arrives: its door issue is closed by the arrival
    t.check("gate: d9882c88 still asked at {} (its supplier answers at 13:30)".format(t.get("/api/dock-door/day")["now"][11:16]), "open",
            str(t.get(SCDATA + "issues/" + str(issue)).get("status")).replace("workflow", "open"))
    d = arrive(d9882c88)
    closed, took = wait(lambda: (lambda i: i if i.get("status") == "closed" else None)(t.get(SCDATA + "issues/" + str(issue))))
    t.timing("gate: arrival of a missed truck -> its issue closed (SCO REST API)", took if closed else None, 10)
    x = trucks[d9882c88]
    arrived_day = date.fromisoformat(d.get("arrivedAt", t.as_of)[:10])
    po_day = date.fromisoformat(placed[order_of[d9882c88]])
    t.check("gate: d9882c88: the issue closed by the arrival (process note), the answer's issue = SCO's",
            ("closed", "bpl", "Closed by arrival " + d.get("arrivedAt", ""), issue, "closed"),
            ((closed or {}).get("status"), (closed or {}).get("resolutionType"), (closed or {}).get("resolutionNote"), d.get("issue"),
             ((d.get("sco") or {}).get("after") or {}).get("issue", {}).get("status")))
    t.check("gate: d9882c88: days past the window, after the promise, lead time from the purchase order (Embedded Python) - in the answer and in every DoorReceipt",
            ((arrived_day - date.fromisoformat(x["windowEnd"])).days, (arrived_day - date.fromisoformat(x["promisedDate"])).days, (arrived_day - po_day).days,
             [(arrived_day - date.fromisoformat(x["windowEnd"])).days] * len(x["lines"])),
            (d["times"]["daysPastWindow"], d["times"]["daysAfterPromise"], d["times"]["leadTimeDays"], [r.get("daysPastWindow") for r in receipts(d9882c88)]))

    # 6. the scanner posts arrivals and moves, nothing else; bad scans
    delivered = next(s for s in shipments.values() if s["DeliveryDate"] and s["DeliveryDate"][:10] <= t.as_of)
    t.check("gate: the scanner gets 403 on every other path: Sam's page, the next lot, Sam's order, start over, the SCO REST API",
            [403] * 5, [t.call("/api/dock-door/door/today", auth=SCANNER)[0], t.call("/api/dock-door/lots/next?item=PART003", auth=SCANNER)[0],
                        t.call("/api/dock-door/door/line/" + full("5b1c8fb2") + "/order", method="POST", auth=SCANNER, body={"part": "PART005", "order": "take"})[0],
                        t.call("/api/dock-door/day/start-over", method="POST", auth=SCANNER)[0],
                        t.call(SCDATA + "supplyshipments/" + cbe56f78, auth=SCANNER)[0]])
    t.check("gate: no shipmentId 400; unknown truck 404; delivered before the door's day 409; unknown lot 404; no login 401",
            (400, 404, 409, 404, 401),
            (t.call(ARRIVAL, method="POST", auth=SCANNER, body={})[0], t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": "no-such-truck"})[0],
             t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": delivered["ID"]})[0],
             t.call(MOVE, method="POST", auth=SCANNER, body={"lotNumber": "LOT-none"})[0],
             t.call(ARRIVAL, method="POST", auth=False, body={"shipmentId": cbe56f78})[0]))
    # a scan of another day than the warehouse clock's, and a lot number SCO has already, are refused before anything
    # moves: the clock, the truck and the contest lot stay as they were
    free = next(s for s, x in sorted(trucks.items()) if x["status"] == "inWindow" and s not in recorded)
    taken = t.csv("productInventory.csv")[0]["id"]
    received = recorded[cbe56f78]["lines"][0]["lotNumber"]
    before = (t.get("/api/dock-door/day").get("now"), t.get(SCDATA + "supplyshipments/" + free).get("status"), lot(taken)[1])
    refused = [t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": free, "at": "9999-12-31 23:00"}),
               t.call(MOVE, method="POST", auth=SCANNER, body={"lotNumber": received, "at": "2026-12-31 09:00"}),
               t.call(ARRIVAL, method="POST", auth=SCANNER, body={"shipmentId": free, "lines": [{"lineNumber": int(l["lineNumber"]), "lotNumber": taken}
                                                                                               for l in t.csv("supplyShipmentLines.csv") if l["ShipmentId"] == free][:1]})]
    t.check("gate: a scan of another day than the warehouse clock's 400 (arrival at 9999-12-31, move at 2026-12-31); a line with the lot number"
            " of a contest lot 400 lotExists; the clock, the truck {} and that lot unchanged".format(free[:8]),
            ([400, 400, 400], "lotExists", before),
            ([r[0] for r in refused], (refused[2][1] or {}).get("reason") if isinstance(refused[2][1], dict) else refused[2][1],
             (t.get("/api/dock-door/day").get("now"), t.get(SCDATA + "supplyshipments/" + free).get("status"), lot(taken)[1])))

    i = t.get(SCDATA + "issues/" + str(issue))
    t.check("gate: d9882c88: after its process ended, the issue is still closed by the arrival", ("closed", "bpl", "Closed by arrival " + d.get("arrivedAt", "")),
            (i.get("status"), i.get("resolutionType"), i.get("resolutionNote")))

    # 7. start over undoes every scan
    status, _ = t.call("/api/dock-door/day/start-over", method="POST")
    t.check("gate: start over undoes the scans: the trucks in transit again, no receipt, no lot, no move, the on-time counts of the contest data",
            (200, [("Shipped", None)] * 4, [], [], [], {r["name"]: (r["onTime"], r["delivered"]) for r in g["suppliers"]}),
            (status, [(lambda s: (s.get("status"), s.get("actualTimeOfArrival")))(t.get(SCDATA + "supplyshipments/" + s)) for s in (d9882c88, a4d7b9fc, cbe56f78, c7ccb5465)],
             t.get(SCDATA + "doorreceipts"), t.get(SCDATA + "productinventories?status=Received"), t.get(SCDATA + "doormoves"),
             {x["label"]: (x["details"]["rawValue"], x["details"]["baseValue"]) for x in t.get(ONTIME)["values"]}))
    t.check("gate: after start over the SCO KPI of task 1 answers by purchase order (no order left without a delivery)", 200,
            t.call(ONTIME.replace("=supplier", "=purchaseOrder"))[0])
