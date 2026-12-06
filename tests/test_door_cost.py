"""Sam's order on a line from the supplier's notice, before the truck is unloaded, and the price of turning the line
back, counted in SCO: GET /api/dock-door/door/line/{shipmentId}/cost?part=... (DockDoor.Door.Cost).

1. Before the order, the short label of a4d7b9fc (Candy Canes 430, label 28 Dec): on paper and usable after today's
   trucks against the floor, the other trucks on the way with the item and the units that cannot ship if the line is
   taken equal the numbers of tests/gate_day.py; the replacement not before asOf plus the supplier's lead time (the
   median days from the purchase order to the arrival, from the CSV files); the answer of lots/next in it is the
   answer of GET /lots/next itself and the label date is before its cutoff; the task 4 KPI ExpiringInventoryUnits for
   the item is the value of the SCO KPI API and of the CSV files.
2. Sam turns the line back: the same price after the order, the order in the answer; SCO keeps the order (DoorOrder)
   and the issue of the replacement date is open at once. The truck arrives: the line is no lot. Then an order on its
   other line: 409; the same order again changes nothing; another order for the line: 409.
3. The day again; Sam takes the line and the truck arrives: the SCO KPI ExpiringInventoryUnits of the item grows by
   exactly the units the answer said, and lots/next skips the new lot (one more lot too soon to ship, the same lot).
4. Errors: no part 400, a part not on the truck 404, no login 401, the scanner 403.
The run ends with the day begun again (the state after ./setup.sh)."""
import importlib.util
import json
import os
import time
from collections import defaultdict
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
SCANNER = ("scanner", "dockscan")
SCDATA = "/api/SC/scdata/v1/"
EXPIRING = "/api/SC/scbi/v1/kpi/values/ExpiringInventoryUnits?expandDimension=item"
CATEGORY = "Supplier owes a date"
# the supplier process may be in a reading of the delivery windows that waits outside SCO's own KPI issue step at second
# 0 of each minute and SCO's task: up to 7 s more before it asks by the clock, and up to 3 s more after the end of SCO's
# task (DockDoor.ScoMinute)
STEP_WAIT_S = 10
TOP ={"asOf", "shipmentId", "supplier", "lineId", "item", "part", "qty", "labelDate", "daysLeft", "arrivedAt",
       "samOrder", "samOrderAt", "cost", "sco"}
COST = {"paper", "usable", "floor", "otherOnTheWay", "replacementNotBefore", "lotsNext", "expiringIfTaken"}


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tests", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait(fn, timeout=120, step=0.2):
    """fn() until it is true or the time is over; returns (value, seconds)."""
    start = time.time()
    while True:
        v = fn()
        if v or time.time() - start > timeout:
            return v, time.time() - start
        time.sleep(step)


def facts(c):
    """The price as the test compares it: the other trucks in a fixed order."""
    return dict(c, otherOnTheWay=sorted((o["qty"], o["supplier"], o.get("due", o.get("lateDays"))) for o in c["otherOnTheWay"]))


def price(t, g, r):
    """What the price of turning back the line r of tests/gate_day.py ("refusal") must be, as facts() gives it: the
    numbers of tests/gate_day.py and the replacement not before asOf plus the supplier's lead time from the CSV files
    (the median of the days from the purchase order to the arrival, deliveries by asOf). Also tests/test_door_today.py
    checks needsSam[].cost of door/today with it. Returns (the price, those days of each delivery, the median)."""
    shipments = {s["ID"]: s for s in t.csv("supplyShipments.csv")}
    order_of = {l["ShipmentId"]: l["OrderId"] for l in t.csv("supplyShipmentLines.csv")}
    placed = {p["ID"]: p["PlacedDate"][:10] for p in t.csv("purchaseOrders.csv")}
    supplier = shipments[r["shipmentId"]]["SupplierId"]
    lead = sorted((date.fromisoformat(s["DeliveryDate"][:10]) - date.fromisoformat(placed[order_of[s["ID"]]])).days
                  for s in shipments.values() if s["SupplierId"] == supplier and s["DeliveryDate"]
                  and s["DeliveryDate"][:10] <= t.as_of and placed.get(order_of.get(s["ID"])))
    usual = lead[(len(lead) + 1) // 2 - 1]
    want = {"paper": r["paper"], "usable": r["usable"], "floor": r["floor"],
            "otherOnTheWay": sorted((o["quantity"], o["supplier"], "today" if o["status"] == "inWindow" else o["daysMissed"])
                                    for o in r["otherOnTheWay"]),
            "replacementNotBefore": str(date.fromisoformat(t.as_of) + timedelta(days=usual)),
            "lotsNext": "lots/next will not ship a lot with less than {} days".format(g.MIN_DAYS),
            "expiringIfTaken": r["expiringIfTaken"]}
    return want, lead, usual


def run(t):
    g, gd = load("gate_numbers"), load("gate_day")
    with open(os.path.join(ROOT, "data", "gate", "day.json"), encoding="ascii") as f:
        day = json.load(f)
    with open(os.path.join(ROOT, "data", "gate", "recorded-answers.json"), encoding="ascii") as f:
        answers = json.load(f)
    if t.as_of != day["asOf"]:
        print("note: the door's records are for {}, the app's asOf is {}: the price is checked only on that day".format(day["asOf"], t.as_of))
        return
    folder = g.dataset_dir()
    refusal = gd.compute(folder, day, answers)["refusal"]
    t.check("cost: the door's records have one short label, Candy Canes 430 on a4d7b9fc", [("a4d7b9fc", "PART001", 430)],
            [(r["shipmentId"][:8], r["item"], r["quantity"]) for r in refusal])
    r = refusal[0]
    ship, item = r["shipmentId"], r["item"]
    other_item = next(l["item"] for x in day["notices"] if x["shipmentId"] == ship for l in x["lines"] if l["item"] != item)
    path = "/api/dock-door/door/line/{}/cost?part=".format(ship)
    order = "/api/dock-door/door/line/{}/order".format(ship)

    # what the answer must say: tests/gate_day.py, and the lead time and the expiring units from the CSV files
    want, lead, usual = price(t, g, r)
    site = next(s["DestinationId"] for s in t.csv("supplyShipments.csv") if s["ID"] == ship)
    cutoff = "{} 00:00:00".format(date.fromisoformat(t.as_of) + timedelta(days=g.MIN_DAYS))
    cannot_ship = defaultdict(float)
    for p in t.csv("productInventory.csv"):
        if p["LocationId"] == site and float(p["Quantity"]) > 0 and p["ExpirationDate"] < cutoff:
            cannot_ship[p["ProductId"]] += float(p["Quantity"])

    def cost(auth=SAM):
        status, d = t.call(path + item, auth=auth)
        return d if status == 200 and isinstance(d, dict) else {"status": status, "answer": d}

    def kpi(of):
        v = next((x for x in t.get(EXPIRING)["values"] if x["label"] == of), {})
        return v.get("value")

    def lots_next():
        return t.get("/api/dock-door/lots/next?item={}&location={}".format(item, site))

    def start_over():
        status, _ = t.call("/api/dock-door/day/start-over", method="POST")
        return status

    # 1. before the order
    t.check("cost: start over: 200", 200, start_over())
    started = time.time()
    d = cost()
    t.timing("cost: the answer", time.time() - started, 5)
    t.check("cost: exactly the fields of the answer and of the price (needsSam[].cost of door/today)", (TOP, COST),
            (set(d), set(d.get("cost") or {})))
    t.check("cost: a4d7b9fc {} {}: line, label date and days left as the supplier's notice gives them, no order".format(r["quantity"], r["name"]),
            (ship, "Golden Oven Bakery", item, r["name"], r["quantity"], r["labelDate"], r["daysLeft"], None, None, None),
            (d.get("shipmentId"), d.get("supplier"), d.get("item"), d.get("part"), d.get("qty"), d.get("labelDate"), d.get("daysLeft"),
             d.get("arrivedAt"), d.get("samOrder"), d.get("samOrderAt")))
    before = facts(d["cost"]) if "cost" in d else d
    t.check_map("cost: before the order: on paper {} and usable {} of {}, the others on the way, replacement not before asOf + {} days, "
                "{} cannot ship if taken (tests/gate_day.py, the CSV files)".format(r["paper"], r["usable"], r["floor"], usual, r["expiringIfTaken"]),
                want, before)
    ln = lots_next()
    sco = d.get("sco") or {}
    t.check("cost: lots/next in the answer is the answer of GET /lots/next itself; the label date is before its cutoff, so lots/next would not ship the line",
            (ln, False, True), (sco.get("lotsNext"), sco.get("lineShips"), r["labelDate"] < ln["shipByCutoff"]))
    now = kpi(item)
    t.check("cost: the task 4 KPI ExpiringInventoryUnits for {}: the SCO KPI API and the CSV files; if taken, plus {}, its lot too soon to ship".format(item, r["expiringIfTaken"]),
            (g.number(cannot_ship[item]), {"kpi": "ExpiringInventoryUnits", "item": item, "now": now, "ifTaken": now + r["expiringIfTaken"], "lineStatus": "Too soon to ship"}),
            (now, sco.get("expiringUnits")))
    t.check("cost: the supplier's lead time in the answer: SCO (Embedded Python) and the CSV files", (len(lead), usual),
            ((sco.get("leadTime") or {}).get("deliveries"), (sco.get("leadTime") or {}).get("usualDays")))

    # 2. Sam turns the line back
    status, o = t.call(order, method="POST", auth=SAM, body={"part": item, "order": "refuse_at_door"})
    t.check("cost: Sam turns back the line at the door: 200", (200, "refuse_at_door"), (status, o.get("order") if isinstance(o, dict) else o))
    d = cost()
    t.check_map("cost: after the order: the same price", want, facts(d["cost"]) if "cost" in d else d)
    clock = t.get("/api/dock-door/day")["now"]
    t.check("cost: after the order: Sam's order and its time in the answer", ("refuse_at_door", clock[:16].replace(" ", "T")),
            (d.get("samOrder"), d.get("samOrderAt")))
    _, kept = t.call(SCDATA + "doororders?supplyShipmentLineId=" + d.get("lineId", ""))
    uid = o.get("issue") if isinstance(o, dict) else ""
    opened = t.call(SCDATA + "issues/" + str(uid))[1]
    # the process of the issue asks the supplier: his name and the time in the issue
    issue, took = wait(lambda: (lambda i: i if isinstance(i, dict) and json.loads(i.get("issueData") or "{}").get("askedAt") else None)(
        t.call(SCDATA + "issues/" + str(uid))[1]))
    t.timing("cost: Sam's refusal -> the process asked the supplier of the replacement", took if issue else None, 10 + STEP_WAIT_S)
    t.check("cost: the issue of the replacement date is open in SCO right after the order", "open", (opened or {}).get("status") if isinstance(opened, dict) else opened)
    t.check("cost: SCO keeps the order (DoorOrder); the issue of the replacement date is open and asks the supplier",
            ([("refuse_at_door", "sam", uid)], CATEGORY, "Golden Oven Bakery", d.get("lineId")),
            ([(x.get("samOrder"), x.get("orderedBy"), x.get("issueId")) for x in kept] if isinstance(kept, list) else kept,
             (issue or {}).get("issueCategory"), json.loads((issue or {}).get("issueData") or "{}").get("supplier"), (issue or {}).get("impactedObjectId")))
    status, a = t.call("/api/dock-door/gate/arrival", method="POST", auth=SCANNER, body={"shipmentId": ship})
    back = next((l for l in (a.get("lines") if isinstance(a, dict) else []) if l["item"] == item), {})
    t.check("cost: the truck arrives: the line Sam turned back is no lot (SCO 404)", (200, "turned back by Sam's order", 404),
            (status, back.get("outcome"), t.call(SCDATA + "productinventories/" + str(back.get("lotNumber")))[0]))
    t.check("cost: after the truck is unloaded: an order on its other line 409 arrived; the same order again 200, nothing changes; another order 409",
            ((409, "arrived"), (200, False), (409, "orderGiven")),
            tuple((lambda s, b: (s, b.get("reason") if s != 200 else b.get("changed")))(*t.call(order, method="POST", auth=SAM, body=body))
                  for body in ({"part": other_item, "order": "take"}, {"part": item, "order": "refuse_at_door"}, {"part": item, "order": "take"})))
    d = cost()
    t.check("cost: after the arrival the answer says when it came", (day_at(day, ship), "refuse_at_door"), (d.get("arrivedAt"), d.get("samOrder")))

    # 3. the day again; Sam takes the line and the truck arrives
    t.check("cost: start over: 200", 200, start_over())
    kpi0, ln0 = kpi(item), lots_next()
    status, o = t.call(order, method="POST", auth=SAM, body={"part": item, "order": "take"})
    t.check("cost: Sam takes the line: 200, no issue", (200, "take", None), (status, o.get("order"), o.get("issue")) if isinstance(o, dict) else status)
    d = cost()
    t.check("cost: after take: the same price, Sam's order take", (want, "take"), (facts(d["cost"]) if "cost" in d else d, d.get("samOrder")))
    status, a = t.call("/api/dock-door/gate/arrival", method="POST", auth=SCANNER, body={"shipmentId": ship})
    taken = next((l for l in (a.get("lines") if isinstance(a, dict) else []) if l["item"] == item), {})
    t.check("cost: the truck arrives: the line taken is a lot with its label date", (200, "received", r["labelDate"]),
            (status, taken.get("outcome"), taken.get("labelDate")))
    grown, took = wait(lambda: kpi(item) == kpi0 + r["expiringIfTaken"])
    t.check("cost: the SCO KPI ExpiringInventoryUnits of {} grows by {}, as the answer said ({} -> {})".format(item, r["expiringIfTaken"], kpi0, kpi0 + r["expiringIfTaken"]),
            kpi0 + r["expiringIfTaken"], kpi(item))
    t.timing("cost: arrival -> the task 4 KPI counts the lot", took if grown else None, 5)
    ln1 = lots_next()
    t.check("cost: lots/next skips the new lot: the same lot shipped, one more lot too soon to ship",
            (ln0.get("lot"), ln0["skippedLots"]["tooSoonToShip"] + 1), (ln1.get("lot"), ln1["skippedLots"]["tooSoonToShip"]))

    # 4. errors
    t.check("cost: no part 400; a part not on the truck 404; no login 401; the scanner 403", (400, 404, 401, 403),
            (t.call(path[:-len("?part=")])[0], t.call(path + "No%20such%20part")[0], t.call(path + item, auth=False)[0],
             t.call(path + item, auth=SCANNER)[0]))

    # back: the day from 09:00 again
    t.check("cost: start over: 200", 200, start_over())
    wait(lambda: kpi(item) == kpi0)
    t.check("cost: after start over: no order, the task 4 KPI back to {}".format(kpi0), ([], kpi0), (t.get(SCDATA + "doororders"), kpi(item)))


def day_at(day, ship):
    """The time of the recorded arrival of a truck, as the answer writes it."""
    return next(a["at"] for a in day["arrivals"] if a["shipmentId"] == ship)
