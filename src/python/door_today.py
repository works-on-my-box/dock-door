"""GET /api/dock-door/door/today: Sam's orders for today at the dock door, the answer the page /dock-door/ shows.

build(source, gate, asOf, at) returns the answer as a dict; DockDoor.Door.Today runs it in IRIS (Embedded Python)
with ScoSource. The numbers come from two places:
- the SCO data model: products, suppliers, lower thresholds, lots in stock, supply shipments and their lines, the
  task 1 KPI SupplierOnTimeDelivery, the humidity readings and the humidity issues of task 3 (ScoSource, SQL). The
  same rows from the CSV files of the contest snapshot (CsvSource) show the page without IRIS;
- the door's own records of the day, data/gate/: the supplier notices with label dates (day.json) and the supplier
  answers (recorded-answers.json), used when they are of the same asOf.

The rules are those of tests/gate_numbers.py and tests/gate_day.py, with which ./test.sh checks this answer:
- A supply shipment is in transit on asOf when it shipped by asOf and was not delivered by asOf. Its window: from its
  committed date to the committed date plus its supplier's usual delay (the 80th percentile, nearest rank, of the
  days late of its deliveries by asOf, at least 0). On asOf it is in its window ("Due today"), missed it ("Missing")
  or is due later.
- Usable, as in task 2: a lot that expires on or after asOf + 21 days, 00:00; a line on a truck whose label date
  (its notice) is on or after that day. A part is under the floor when its usable stock is below its lower threshold.
- The price of turning back a line with a short label: on paper, usable stock plus every unit of the part on the
  trucks promised for asOf; usable, usable stock plus their usable units, whatever Sam decides.
- Whom to call first: the missing trucks that carry a part under the floor, the part furthest below its floor first
  (usable stock as a share of the floor); on a tie, the truck that brings the part back above the floor (usable stock
  after today's trucks plus its units reach the floor), then the truck that is later; then the other missing trucks,
  the later first; then by shipment id.
- The question about a missing truck: asked at 17:00 of the last day of its window; answered when its answer came by
  the clock; else with Sam when asked more than 24 hours before; else asked, the answer due 24 hours after it.
Fields of other steps are null until those steps fill them: the SCO issue of each question, the supplier's page of
the question, Sam's order on a line, "called first", the replacement date, the external report.
"""
import csv
import json
import math
import os
from collections import defaultdict
from datetime import date, datetime, time, timedelta

MIN_DAYS = 21  # task 2: a lot ships when it has at least 21 days left
ON_TIME_HOURS = 8  # task 1: on time when it arrives at most 8 hours after its committed date
USUAL_DELAY_SHARE = (4, 5)  # the 80th percentile
SOFT = ("Cookies", "Candy")
LOCATION = "LOC-WARE-001"
DAY_STARTS = "09:00"
ASK_AT = time(17, 0)
SILENT_HOURS = 24
DAMP = 90  # task 3: an hour is very damp at 90% relative humidity or more
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DOT = " " + chr(183) + " "  # the middle dot of the title, the source stays ASCII


def day(ts):
    return date.fromisoformat(str(ts)[:10])


def moment(ts):
    return datetime.fromisoformat(str(ts).replace("T", " ")[:19])


def stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def number(x):
    x = float(x)
    return int(x) if x == int(x) else x


def dm(d):
    return "{} {}".format(d.day, MONTHS[d.month - 1])


class CsvSource:
    """The rows from the 17 CSV files of the contest snapshot (folder) and the saved forecast replayed as the humidity
    feed replays it (its second day on asOf), to look at the page without IRIS."""

    def __init__(self, folder, forecast):
        self.folder, self.forecast = folder, forecast

    def rows(self, name):
        with open(os.path.join(self.folder, name), newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def products(self):
        return {r["ID"]: (r["Name"], r["Type"], r["Category"]) for r in self.rows("products.csv")}

    def suppliers(self):
        return {r["ID"]: r["Name"] for r in self.rows("suppliers.csv")}

    def floors(self):
        return {r["ProductId"]: float(r["LowerThreshold"]) for r in self.rows("inventoryThresholds.csv")
                if r["LocationId"] == LOCATION}

    def lots(self):
        return [(r["ProductId"], float(r["Quantity"]), r["ExpirationDate"]) for r in self.rows("productInventory.csv")
                if r["LocationId"] == LOCATION and float(r["Quantity"]) > 0]

    def shipments(self):
        return [(r["ID"], r["SupplierId"], r["ShipDate"], r["CommittedDeliveryDate"], r["DeliveryDate"] or None)
                for r in self.rows("supplyShipments.csv")]

    def lines(self):
        return [(r["ShipmentId"], int(r["lineNumber"]), r["ProductId"], float(r["Quantity"]))
                for r in self.rows("supplyShipmentLines.csv")]

    def on_time(self, as_of):
        count = defaultdict(lambda: [0, 0])
        for _, sid, _, committed, delivered in self.shipments():
            if delivered and day(delivered) <= day(as_of):
                c = count[sid]
                c[0] += (moment(delivered) - moment(committed)).total_seconds() <= ON_TIME_HOURS * 3600
                c[1] += 1
        names = self.suppliers()
        return {names[sid]: tuple(c) for sid, c in count.items()}

    def humidity(self, as_of, start, end):
        with open(self.forecast, encoding="utf-8") as f:
            hourly = json.load(f)["hourly"]
        shift = day(as_of) - (day(hourly["time"][0]) + timedelta(days=1))
        hours = [(moment(t) + shift, rh) for t, rh in zip(hourly["time"], hourly["relative_humidity_2m"]) if rh is not None]
        return [(h, rh) for h, rh in hours if start <= h < end]

    def humidity_issues(self, as_of):
        return []


class ScoSource:
    """The same rows from the SCO data model (Embedded Python in IRIS: the module iris)."""

    def __init__(self, iris):
        self.iris = iris

    def q(self, sql, *args):
        return [list(r) for r in self.iris.sql.exec(sql, *args)]

    def products(self):
        return {r[0]: (r[1], r[2], r[3]) for r in self.q("SELECT uid, name, type, productCategory FROM SC_Data.Product")}

    def suppliers(self):
        return {r[0]: r[1] for r in self.q("SELECT uid, name FROM SC_Data.Supplier")}

    def floors(self):
        return {r[0]: float(r[1]) for r in self.q(
            "SELECT productId, quantityLowerThreshold FROM SC_Data.InventoryThreshold WHERE siteLocationId = ?", LOCATION)}

    def lots(self):
        return [(r[0], float(r[1]), r[2]) for r in self.q(
            "SELECT productId, quantity, expirationDate FROM SC_Data.ProductInventory WHERE siteLocationId = ? AND quantity > 0",
            LOCATION)]

    def shipments(self):
        return [tuple(r) for r in self.q("SELECT uid, supplierId, actualShipDate, committedTimeOfArrival, actualTimeOfArrival"
                                         " FROM SC_Data.SupplyShipment")]

    def lines(self):
        return [(r[0], int(r[1]), r[2], float(r[3])) for r in self.q(
            "SELECT supplyShipmentId, lineNumber, productId, quantityShipped FROM SC_Data.SupplyShipmentLine")]

    def on_time(self, as_of):
        # task 1 where it works: the KPI SupplierOnTimeDelivery of SCO, by supplier
        kpi = json.loads(self.iris.cls("DockDoor.KpiReader").Read("SupplierOnTimeDelivery", "supplier")._ToJSON())
        return {v["label"]: (int(v["details"]["rawValue"]), int(v["details"]["baseValue"])) for v in kpi.get("values", [])}

    def humidity(self, as_of, start, end):
        return [(moment(r[0]), r[1]) for r in self.q(
            "SELECT readingTime, relativeHumidity FROM SC_Data.HumidityReading WHERE locationId = ? AND readingTime >= ?"
            " AND readingTime < ? ORDER BY readingTime", LOCATION, start.isoformat(" "), end.isoformat(" "))]

    def humidity_issues(self, as_of):
        # task 3 where it works: the open issues of very damp days, raised by the SCO KPI issue step
        return [{"uid": r[0], "description": r[1], "severity": r[2], "day": r[3]} for r in self.q(
            "SELECT uid, description, severity, impactedObjectId FROM SC_Data.Issue WHERE status = 'open'"
            " AND issueCategory = 'Humidity' ORDER BY impactedObjectId")]


def read_gate(folder):
    """The door's records of data/gate/: day.json and recorded-answers.json."""
    out = {}
    for key, name in (("day", "day.json"), ("answers", "recorded-answers.json")):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            with open(path, encoding="ascii") as f:
                out[key] = json.load(f)
    return out


def build(src, gate, as_of, at="", demo=None):
    today = date.fromisoformat(as_of)
    record = gate.get("day") if gate.get("day", {}).get("asOf") == as_of else {}
    recorded = gate.get("answers") if gate.get("answers", {}).get("asOf") == as_of else {}
    at = at or (record["dayStarts"][11:16] if record else DAY_STARTS)
    clock = datetime.combine(today, time.fromisoformat(at))
    cutoff = today + timedelta(days=MIN_DAYS)

    products, suppliers, floors = src.products(), src.suppliers(), src.floors()
    name = lambda item: products[item][0]
    is_part = lambda item: products[item][1] == "Part"
    usable = defaultdict(float)
    for item, quantity, expires in src.lots():
        if day(expires) >= cutoff:
            usable[item] += quantity
    under = {item: (number(usable[item]), number(floor)) for item, floor in floors.items()
             if item in products and is_part(item) and usable[item] < floor}

    # the trucks in transit and their windows
    shipments = src.shipments()
    lines_of = defaultdict(list)
    for sid, n, item, quantity in sorted(src.lines()):
        lines_of[sid].append((n, item, quantity))
    late = defaultdict(list)
    for _, supplier, _, committed, delivered in shipments:
        if delivered and day(delivered) <= today:
            late[supplier].append((day(delivered) - day(committed)).days)
    usual = {s: max(0, sorted(v)[math.ceil(len(v) * USUAL_DELAY_SHARE[0] / USUAL_DELAY_SHARE[1]) - 1])
             for s, v in late.items()}
    trucks = []
    for sid, supplier, shipped, committed, delivered in sorted(shipments, key=lambda s: (str(s[3]), s[1], s[0])):
        if not shipped or day(shipped) > today or (delivered and day(delivered) <= today):
            continue
        start = day(committed)
        end = start + timedelta(days=usual.get(supplier, 0))
        status = "inWindow" if start <= today <= end else "missed" if end < today else "later"
        trucks.append({"id": sid, "supplierId": supplier, "supplier": suppliers.get(supplier, supplier),
                       "start": start, "end": end, "status": status, "lines": lines_of[sid]})

    notices = {x["shipmentId"]: {l["lineNumber"]: l for l in x["lines"]} for x in record.get("notices", [])}
    label = lambda sid, n: notices.get(sid, {}).get(n, {}).get("labelDate")
    good = lambda sid, n: label(sid, n) is None or day(label(sid, n)) >= cutoff
    todays = [t for t in trucks if t["start"] == today]
    paper, tonight = dict(usable), dict(usable)
    for t in todays:
        for n, item, quantity in t["lines"]:
            paper[item] = paper.get(item, 0) + quantity
            tonight[item] = tonight.get(item, 0) + (quantity if good(t["id"], n) else 0)

    def line(t, n, item, quantity):
        lab = label(t["id"], n)
        return {"part": name(item), "qty": number(quantity), "softGoods": is_part(item) and products[item][2] in SOFT,
                "underFloor": {"stock": under[item][0], "floor": under[item][1]} if item in under else None,
                "notice": {"labelDate": lab, "daysLeft": (day(lab) - today).days} if lab else None,
                "samOrder": None}  # Sam's order on the line: the order endpoint of the next step (line A, D4)

    # whom to call first
    answers = {a["shipmentId"]: a for a in recorded.get("answers", [])}
    missing = []
    for t in (t for t in trucks if t["status"] == "missed"):
        covers, share = None, None
        for n, item, quantity in t["lines"]:
            if item in under and good(t["id"], n) and (share is None or usable[item] / floors[item] < share):
                share = usable[item] / floors[item]
                after = number(tonight[item] + quantity)
                covers = {"part": name(item), "stock": under[item][0], "floor": under[item][1], "qty": number(quantity),
                          "closesGap": after >= floors[item], "after": after}
        asked = datetime.combine(t["end"], ASK_AT)
        due = asked + timedelta(hours=SILENT_HOURS)
        a = answers.get(t["id"])
        if a and moment(a["answeredAt"]) <= clock:
            state, handed = "answered", due if moment(a["answeredAt"]) > due else None
        elif clock > due:
            state, handed = "with_sam", due
        else:
            state, handed = "asked", None
        missing.append({"t": t, "share": share, "asked": asked,
                        "out": {"rank": 0, "shipmentId": t["id"], "supplier": t["supplier"],
                                "daysLate": (today - t["end"]).days,
                                "lines": [line(t, *l) for l in t["lines"]], "covers": covers,
                                "process": {"state": state, "askedAt": stamp(asked), "answerDueBy": stamp(due),
                                            "handedToSamAt": stamp(handed) if handed else None,
                                            "calledFirstAt": None},  # "Call first": the process of line A (D1-dop)
                                "issueId": None,  # the SCO issue of the question: line A (D1)
                                "answer": {"newDate": a["newDate"], "by": a["from"], "at": stamp(moment(a["answeredAt"]))}
                                if state == "answered" else None,
                                "supplierPage": None,  # the link of the question: line A (D1-dop)
                                "report": None}})  # the external report: D7
    missing.sort(key=lambda m: (m["share"] is None, m["share"] or 0, not (m["out"]["covers"] or {}).get("closesGap"),
                                -m["out"]["daysLate"], m["t"]["id"]))
    for i, m in enumerate(missing):
        m["out"]["rank"] = i + 1

    # what waits for Sam's word
    needs = []
    for t in trucks:
        for n, item, quantity in t["lines"]:
            if t["status"] == "later" or good(t["id"], n) or label(t["id"], n) is None:
                continue
            others = [o for o in trucks if o["id"] != t["id"] and o["status"] != "later"
                      and any(i2 == item for _, i2, _ in o["lines"])]
            needs.append({"kind": "short_life_notice", "shipmentId": t["id"], "supplier": t["supplier"],
                          "part": name(item), "qty": number(quantity), "labelDate": label(t["id"], n),
                          "daysLeft": (day(label(t["id"], n)) - today).days,
                          "scenario": bool(notices[t["id"]][n].get("scenario")),
                          "cost": {"paper": number(paper[item]), "usable": number(tonight[item]),
                                   "floor": number(floors[item]) if item in floors else None,
                                   "otherOnTheWay": [dict({"qty": number(q), "supplier": o["supplier"]},
                                                          **({"due": "today"} if o["status"] == "inWindow" else
                                                             {"lateDays": (today - o["end"]).days}))
                                                     for o in sorted(others, key=lambda o: (o["status"] != "inWindow",
                                                                                            o["end"], o["id"]))
                                                     for m, i2, q in o["lines"] if i2 == item],
                                   "replacementNotBefore": None,  # asOf + the supplier's lead time: D4
                                   "lotsNext": "lots/next will not ship a lot with less than {} days".format(MIN_DAYS),
                                   "expiringIfTaken": number(quantity)},
                          "actions": ["refuse_at_door", "take"]})
    for m in missing:
        o = m["out"]
        if o["covers"] and o["process"]["state"] == "asked":
            needs.append({"kind": "call_first", "shipmentId": o["shipmentId"], "supplier": o["supplier"],
                          "covers": o["covers"], "actions": ["call_first"]})
    for m in missing:
        o = m["out"]
        if o["process"]["state"] == "with_sam":
            needs.append({"kind": "supplier_silent", "issueId": None, "supplier": o["supplier"],
                          "shipmentId": o["shipmentId"],
                          "silentHours": number((clock - m["asked"]).total_seconds() / 3600), "actions": ["ask_again"]})
        elif o["process"]["state"] == "answered" and day(o["answer"]["newDate"]) < today:
            needs.append({"kind": "new_date_missed", "issueId": None, "supplier": o["supplier"],
                          "shipmentId": o["shipmentId"], "promised": o["answer"]["newDate"], "actions": ["ask_again"]})
    # soft goods by the door in damp air: the lots of the door (zone, lot number) come with the receiving step (D3, D5)

    # since the door closed yesterday at 17:00
    since = datetime.combine(today - timedelta(days=1), ASK_AT)
    events = []
    for m in missing:
        o, p = m["out"], m["out"]["process"]
        short = o["shipmentId"][:8]
        if since <= m["asked"] <= clock:
            events.append((m["asked"], "process", "Asked {} for a new date of truck {}: its window closed {}; answer due "
                           "by {} {}".format(o["supplier"], short, dm(m["t"]["end"]), dm(moment(p["answerDueBy"])),
                                             p["answerDueBy"][11:])))
        if p["handedToSamAt"] and since <= moment(p["handedToSamAt"]) <= clock:
            events.append((moment(p["handedToSamAt"]), "process", "No answer from {} in {} hours about truck {}: "
                           "handed to Sam".format(o["supplier"], SILENT_HOURS, short)))
        if o["answer"] and since <= moment(o["answer"]["at"]) <= clock:
            events.append((moment(o["answer"]["at"]), "supplier", "{}: truck {} comes on {}".format(
                o["supplier"], short, dm(day(o["answer"]["newDate"])))))
    count = lambda s: sum(m["out"]["process"]["state"] == s for m in missing)

    # the air of the next 24 hours from the hour of the clock (task 3)
    hour = clock.replace(minute=0)
    hours = [{"at": stamp(h), "rh": number(rh), "damp": rh >= DAMP} for h, rh in
             src.humidity(as_of, hour, hour + timedelta(hours=24))]
    first = next((moment(h["at"]) for h in hours if h["damp"]), None)
    damp_from = None if first is None else first.strftime("%H:%M") if first.date() == today else \
        "{} {}".format(dm(first.date()), first.strftime("%H:%M"))

    arriving = {a["shipmentId"]: a["at"] for a in record.get("arrivals", [])}
    on_time = src.on_time(as_of)  # task 1: the supplier's count, "n of m" on time
    return {
        "asOf": as_of,
        "clock": at,
        "title": "Dock Door" + DOT + "{} {}".format(dm(today), today.year) + DOT + at,
        "subtitle": "Sam's orders for today",
        "underFloor": [{"part": name(item), "stock": s, "floor": f,
                        "onTrucks": {"qty": number(sum(q for t in trucks if t["status"] != "later"
                                                       for _, i2, q in t["lines"] if i2 == item)),
                                     "trucks": len({t["id"] for t in trucks if t["status"] != "later"
                                                    for _, i2, _ in t["lines"] if i2 == item})}}
                       for item, (s, f) in sorted(under.items(), key=lambda u: (u[1][0] / u[1][1], u[0]))],
        "needsSam": needs,
        "overnight": {"answered": count("answered"), "waiting": count("asked"), "handedToSam": count("with_sam"),
                      "events": [{"at": stamp(at_), "source": s, "text": x} for at_, s, x in sorted(events)]},
        "dueToday": [{"shipmentId": t["id"], "supplier": t["supplier"],
                      "onTime": dict(zip(("n", "m"), on_time.get(t["supplier"], (None, None)))),
                      "usualDelayDays": usual.get(t["supplierId"], 0),
                      "window": {"from": t["start"].isoformat(), "to": t["end"].isoformat()},
                      "lines": [line(t, *l) for l in t["lines"]]}
                     for t in sorted((t for t in trucks if t["status"] == "inWindow"),
                                     key=lambda t: (t["end"], t["start"] != today, t["supplier"], t["id"]))],
        "missing": [m["out"] for m in missing],
        "air": {"hours": hours, "dampFrom": damp_from,
                "rule": "damp from {}: soft goods go to the dry zone".format(damp_from) if damp_from else None,
                "issues": src.humidity_issues(as_of)},
        # the door's scanner: the trucks promised for today not yet in; the lots by the door come with D3 and D5
        "scanner": [{"shipmentId": t["id"], "action": "scan_arrival"}
                    for t in sorted(todays, key=lambda t: (arriving.get(t["id"], "~"), t["id"]))],
        "links": {"tasks": "/dock-door/tasks", "report": None, "startOver": "/api/dock-door/demo/start-over"},
        "demo": demo,
    }
