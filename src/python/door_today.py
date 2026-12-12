"""GET /api/dock-door/door/today: Sam's orders for today at the dock door, the answer the page /dock-door/ shows.

build(source, gate, asOf, demo) returns the answer as a dict; DockDoor.Door.Today runs it in IRIS (Embedded Python)
with ScoSource. The numbers come from two places:
- SCO: the data model (products, suppliers, lower thresholds, lots in stock, supply shipments and their lines, the
  task 1 KPI SupplierOnTimeDelivery, the task 4 KPI ExpiringInventoryShare, the humidity readings and the humidity
  issues of task 3); the warehouse clock
  (DockDoor.Day); the usual delay of each supplier (DockDoor.Supplier.Window, the one rule of the delivery window);
  the questions of the door - the SupplierOwesDate issue of each truck that missed its window, the state of its
  supplier process and the link of the question (DockDoor.Supplier.Ask), the suppliers' answers (SupplierAnswer) -
  and Sam's orders at the door (DoorOrder) with the issue a refusal opened; the price of turning back a line and
  Sam's order on it (DockDoor.Door.Cost, the answer of GET /door/line/{shipmentId}/cost);
- the door's own records of the day, data/gate/day.json: the supplier notices with label dates and the arrivals,
  used when they are of the same asOf.

The rules; ./test.sh checks the answer against tests/gate_numbers.py and tests/gate_day.py, which count the same from
the CSV files without IRIS:
- A supply shipment is in transit on asOf when it shipped by asOf and was not delivered by asOf. Its window: from its
  committed date to the committed date plus its supplier's usual delay. On asOf it is in its window ("Due today"),
  missed it ("Missing") or is due later. A truck whose supplier has answered with a new date stays in Missing.
- Usable, as in task 2: a lot that expires on or after asOf + 21 days, 00:00; a line on a truck whose label date
  (its notice) is on or after that day. A part is under the floor when its usable stock is below its lower threshold.
- The price of turning back a line with a short label is the one SCO counts for that line (DockDoor.Door.Cost): on
  paper and usable after today's trucks, the other trucks on the way with the part, the replacement not before asOf
  plus the supplier's lead time, lots/next and the units of the task 4 KPI if it is taken. Once Sam has given his
  order on the line it waits for him no more: the order is in the line, as the price of the line gives it.
- Whom to call first: the missing trucks without an answer first, then those with one; in each, the trucks that carry
  a part under the floor, the part furthest below its floor first (usable stock as a share of the floor); on a tie,
  the truck that brings the part back above the floor (usable stock after today's trucks plus its units reach the
  floor), then the truck that is later; then the other missing trucks, the later first; then by shipment id. That is
  the company's rule "floor", the default; by its rule "late" (the setting CallFirstRule of the supplier process in
  the SCO production, Sam's switch) the truck longest overdue first, then by shipment id, the answered ones still last.
- The question about a missing truck, as SCO keeps it: asked when, answer due by when, handed to Sam when, called
  first when. "Call first" waits for Sam on a truck under the floor whose question waits and that he has not called
  yet (by the rule "late": on the first three such trucks of the order, under the floor or not); a question with Sam waits for him ("Ask again"); so does a new date that has passed.
- The air (task 3): the humidity readings of SCO for the 24 hours from the hour of the clock, damp at 90% or more,
  with their source ("sample forecast": the saved storm the humidity feed replays from asOf, damp from 10:00). The lots
  by the door: the lots the door received in zone dock, each with its issue of soft goods in damp air
  (DockDoor.Gate.Damp); that issue waits for Sam once the move is overdue.
"""
import json
import os
from collections import defaultdict
from datetime import date, datetime, time, timedelta

MIN_DAYS = 21  # task 2: a lot ships when it has at least 21 days left
SOFT = ("Cookies", "Candy")
LOCATION = "LOC-WARE-001"
KPI = "MissedWindows"  # the KPI whose issues are the questions about missing trucks (DockDoor.Supplier.Window)
CLOSES = time(17, 0)  # the door closes at 17:00: "overnight" is since then
DAMP = 90  # task 3: an hour is very damp at 90% relative humidity or more
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DOT = " " + chr(183) + " "  # the middle dot of the title, the source stays ASCII
TIMES = ("askedAt", "answerDueBy", "handedToSamAt", "calledFirstAt")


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


def process_of(p):
    """The state of a question as SCO keeps it (DockDoor.Supplier.Ask.Process), its times as the page reads them;
    "opened" while the process has not asked yet."""
    out = {"state": p.get("state") or "opened"}
    for key in TIMES:
        out[key] = stamp(moment(p[key])) if p.get(key) else None
    return out


class ScoSource:
    """The rows of the SCO data model and the door's questions and orders in SCO (Embedded Python in IRIS: the module
    iris)."""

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
        return [(r[0], int(r[1]), r[2], float(r[3]), r[4]) for r in self.q(
            "SELECT supplyShipmentId, lineNumber, productId, quantityShipped, uid FROM SC_Data.SupplyShipmentLine")]

    def on_time(self, as_of):
        # task 1 where it works: the KPI SupplierOnTimeDelivery of SCO, by supplier
        kpi = json.loads(self.iris.cls("DockDoor.KpiReader").Read("SupplierOnTimeDelivery", "supplier")._ToJSON())
        return {v["label"]: (int(v["details"]["rawValue"]), int(v["details"]["baseValue"])) for v in kpi.get("values", [])}

    def expiring(self):
        # task 4 where it works: the KPI ExpiringInventoryShare of SCO, read as the page of the four tasks reads it
        # (GET /dashboard): units that cannot ship and units in stock
        v = json.loads(self.iris.cls("DockDoor.KpiReader").Read("ExpiringInventoryShare", "")._ToJSON())["values"][0]
        return float(v["details"]["rawValue"]), float(v["details"]["baseValue"])

    def humidity(self, as_of, start, end):
        # the readings with their source: "sample forecast" when the feed replays the saved storm
        return [(moment(r[0]), r[1], r[2]) for r in self.q(
            "SELECT readingTime, relativeHumidity, source FROM SC_Data.HumidityReading WHERE locationId = ? AND readingTime >= ?"
            " AND readingTime < ? ORDER BY readingTime", LOCATION, start.isoformat(" "), end.isoformat(" "))]

    def by_the_door(self):
        # the lots the door received that stand by the door now (zone dock in SCO), each with the issue of soft goods
        # in damp air on it (DockDoor.Gate.Damp)
        damp = self.iris.cls("DockDoor.Gate.Damp")
        out = []
        for lot, item in self.q("SELECT r.inventoryId, r.productId FROM SC_Data.DoorReceipt r JOIN SC_Data.ProductInventory p"
                                " ON p.uid = r.inventoryId WHERE p.locationNumber = 'dock' ORDER BY r.receivedAt, r.inventoryId"):
            s = damp.State(lot)
            out.append({"lotNumber": lot, "item": item, "issue": None if isinstance(s, str) else json.loads(s._ToJSON())})
        return out

    def humidity_issues(self, as_of):
        # task 3 where it works: the open issues of very damp days, raised by the SCO KPI issue step
        return [{"uid": r[0], "description": r[1], "severity": r[2], "day": r[3]} for r in self.q(
            "SELECT uid, description, severity, impactedObjectId FROM SC_Data.Issue WHERE status = 'open'"
            " AND issueCategory = 'Humidity' ORDER BY impactedObjectId")]

    def now(self):
        # the warehouse clock of the door (DockDoor.Day): the time every rule of the door reads
        return moment(self.iris.cls("DockDoor.Day").Now())

    def rules(self):
        # the company's rules: the three settings of the supplier process in the SCO production (DockDoor.Setup)
        s = json.loads(self.iris.cls("DockDoor.Setup").ProcessSettings("", "", "")._ToJSON())
        return {"callFirst": s["callFirstRule"], "silentMinutes": s["silentMinutes"],
                "callFirstMinutes": s["callFirstMinutes"]}

    def usual(self, suppliers):
        # the usual delay of each supplier in days, by the rule of the delivery window (DockDoor.Supplier.Window)
        window = self.iris.cls("DockDoor.Supplier.Window")
        return {s: int(window.UsualDays(s)) for s in suppliers}

    def question(self, uid):
        # one question of the door: its SCO issue, the state of its supplier process, its link (DockDoor.Supplier.Ask)
        ask = self.iris.cls("DockDoor.Supplier.Ask")
        p = ask.Process(uid)
        return {"issueId": uid, "process": process_of({} if isinstance(p, str) else json.loads(p._ToJSON())),
                "supplierPage": ask.Page(uid) or None}

    def questions(self):
        # the question about each truck that missed its window: its latest SupplierOwesDate issue of the KPI
        latest = {r[1]: r[0] for r in self.q("SELECT uid, impactedObjectId FROM SC_Data.Issue WHERE triggerType = 'KPI'"
                                              " AND triggerObjectId = ? ORDER BY ID", KPI)}
        return {sid: self.question(uid) for sid, uid in latest.items()}

    def answers(self):
        # the suppliers' answers (SupplierAnswer): the latest new date of each truck; the replacement date of each line
        # Sam turned back, by the issue of the refusal
        trucks, lines = {}, {}
        for sid, by, at, eta, reason, issue in self.q(
                "SELECT supplyShipmentId, answeredBy, %ODBCOUT(answeredAt), %ODBCOUT(newEta), reason, issueId"
                " FROM SC_Data.SupplierAnswer ORDER BY answeredAt, ID"):
            a = {"newDate": str(eta)[:10], "by": by, "at": stamp(moment(at))}
            if reason == "refused line":
                lines[issue] = a
            else:
                trucks[sid] = a
        return trucks, lines

    def orders(self):
        # Sam's orders at the door (DoorOrder), by the line they are for
        return {r[0]: {"order": r[1], "at": moment(r[2]), "issueId": r[3] or None} for r in self.q(
            "SELECT supplyShipmentLineId, samOrder, %ODBCOUT(orderedAt), issueId FROM SC_Data.DoorOrder")}

    def price(self, line):
        # the price of turning back a line at the door and Sam's order on it, counted in SCO (DockDoor.Door.Cost, the
        # answer of GET /door/line/{shipmentId}/cost)
        return json.loads(self.iris.cls("DockDoor.Door.Cost").Json(line))


def read_gate(folder):
    """The door's records of data/gate/: day.json."""
    out = {}
    path = os.path.join(folder, "day.json")
    if os.path.exists(path):
        with open(path, encoding="ascii") as f:
            out["day"] = json.load(f)
    return out


def build(src, gate, as_of, demo=None):
    today = date.fromisoformat(as_of)
    record = gate.get("day") if gate.get("day", {}).get("asOf") == as_of else {}
    clock = src.now()
    at = clock.strftime("%H:%M")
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
    for sid, n, item, quantity, uid in sorted(src.lines()):
        lines_of[sid].append((n, item, quantity, uid))
    usual = src.usual(sorted({s[1] for s in shipments if s[1]}))
    # the trucks in transit now, and those the door received today (only for the short labels of the day)
    trucks, arrived = [], []
    for sid, supplier, shipped, committed, delivered in sorted(shipments, key=lambda s: (str(s[3]), s[1], s[0])):
        if not shipped or day(shipped) > today or (delivered and day(delivered) < today):
            continue
        start = day(committed)
        end = start + timedelta(days=usual.get(supplier, 0))
        status = "inWindow" if start <= today <= end else "missed" if end < today else "later"
        (arrived if delivered and day(delivered) == today else trucks).append(
            {"id": sid, "supplierId": supplier, "supplier": suppliers.get(supplier, supplier),
             "start": start, "end": end, "status": status, "lines": lines_of[sid]})

    notices = {x["shipmentId"]: {l["lineNumber"]: l for l in x["lines"]} for x in record.get("notices", [])}
    label = lambda sid, n: notices.get(sid, {}).get(n, {}).get("labelDate")
    good = lambda sid, n: label(sid, n) is None or day(label(sid, n)) >= cutoff
    # the notice lines of the trucks due or overdue today checked against the 21-day rule: now, and all day long
    checked = [(t["id"], n) for t in trucks if t["status"] != "later" for n, _, _, _ in t["lines"] if label(t["id"], n)]
    short_today = sum(1 for t in trucks + arrived if t["status"] != "later" for n, _, _, _ in t["lines"]
                      if label(t["id"], n) and not good(t["id"], n))
    todays = [t for t in trucks if t["start"] == today]
    tonight = dict(usable)
    for t in todays:
        for n, item, quantity, _ in t["lines"]:
            tonight[item] = tonight.get(item, 0) + (quantity if good(t["id"], n) else 0)

    # Sam's orders at the door and the suppliers' answers, as SCO keeps them
    orders = src.orders()
    answers, replacements = src.answers()

    def line(t, n, item, quantity, uid):
        lab, o = label(t["id"], n), orders.get(uid)
        # Sam's order and its time as the price of the line gives them (DockDoor.Door.Cost)
        p = src.price(uid) if o else {"samOrder": None, "samOrderAt": None}
        return {"part": name(item), "qty": number(quantity), "softGoods": is_part(item) and products[item][2] in SOFT,
                "underFloor": {"stock": under[item][0], "floor": under[item][1]} if item in under else None,
                "notice": {"labelDate": lab, "daysLeft": (day(lab) - today).days} if lab else None,
                "samOrder": p["samOrder"], "samOrderAt": p["samOrderAt"],
                # a refusal: the question of the replacement date to the supplier, its SCO issue and his answer
                "replacement": dict(src.question(o["issueId"]), answer=replacements.get(o["issueId"]))
                if o and o["issueId"] else None}

    # whom to call first
    questions = src.questions()
    missing = []
    for t in (t for t in trucks if t["status"] == "missed"):
        covers, share = None, None
        for n, item, quantity, _ in t["lines"]:
            if item in under and good(t["id"], n) and (share is None or usable[item] / floors[item] < share):
                share = usable[item] / floors[item]
                after = number(tonight[item] + quantity)
                # after = usable now + the usable units on today's trucks + this truck's units
                covers = {"part": name(item), "stock": under[item][0], "today": number(tonight[item] - usable[item]),
                          "floor": under[item][1], "qty": number(quantity), "closesGap": after >= floors[item],
                          "after": after}
        q = questions.get(t["id"]) or {"issueId": None, "process": process_of({}), "supplierPage": None}
        missing.append({"t": t, "share": share,
                        "out": {"rank": 0, "shipmentId": t["id"], "supplier": t["supplier"],
                                "daysLate": (today - t["end"]).days,
                                "lines": [line(t, *l) for l in t["lines"]], "covers": covers,
                                "process": q["process"], "issueId": q["issueId"], "answer": answers.get(t["id"]),
                                "supplierPage": q["supplierPage"]}})
    rules = src.rules()
    if rules["callFirst"] == "late":
        missing.sort(key=lambda m: (m["out"]["answer"] is not None, -m["out"]["daysLate"], m["t"]["id"]))
    else:
        missing.sort(key=lambda m: (m["out"]["answer"] is not None, m["share"] is None, m["share"] or 0,
                                    not (m["out"]["covers"] or {}).get("closesGap"), -m["out"]["daysLate"], m["t"]["id"]))
    for i, m in enumerate(missing):
        m["out"]["rank"] = i + 1

    # what waits for Sam's word
    needs = []
    for t in trucks:
        for n, item, quantity, uid in t["lines"]:
            if t["status"] == "later" or good(t["id"], n) or label(t["id"], n) is None or uid in orders:
                continue
            needs.append({"kind": "short_life_notice", "shipmentId": t["id"], "supplier": t["supplier"],
                          "part": name(item), "qty": number(quantity), "labelDate": label(t["id"], n),
                          "daysLeft": (day(label(t["id"], n)) - today).days,
                          "scenario": bool(notices[t["id"]][n].get("scenario")),
                          # the notice lines checked against the 21-day rule, of which this one fails
                          "checked": {"lines": len(checked), "trucks": len({s for s, _ in checked})},
                          # the four facts of the price, counted in SCO for this line
                          "cost": src.price(uid)["cost"],
                          "actions": ["refuse_at_door", "take"]})
    # Call first: by floor every truck under the floor whose question waits; by late the first three in the order whose
    # question waits, under the floor or not
    asked = [m["out"] for m in missing if not m["out"]["answer"] and m["out"]["process"]["state"] == "asked"
             and not m["out"]["process"]["calledFirstAt"]]
    for o in (asked[:3] if rules["callFirst"] == "late" else [o for o in asked if o["covers"]]):
        needs.append({"kind": "call_first", "shipmentId": o["shipmentId"], "supplier": o["supplier"],
                      "covers": o["covers"], "actions": ["call_first"]})
    for m in missing:
        o, p = m["out"], m["out"]["process"]
        if not o["answer"] and p["state"] == "with_sam":
            # silent since the last ask: the first one or Sam's call
            last = max(x for x in (p["askedAt"], p["calledFirstAt"]) if x)
            needs.append({"kind": "supplier_silent", "issueId": o["issueId"], "supplier": o["supplier"],
                          "shipmentId": o["shipmentId"],
                          "silentHours": number((clock - moment(last)).total_seconds() / 3600), "actions": ["ask_again"]})
        elif o["answer"] and day(o["answer"]["newDate"]) < today:
            needs.append({"kind": "new_date_missed", "issueId": o["issueId"], "supplier": o["supplier"],
                          "shipmentId": o["shipmentId"], "promised": o["answer"]["newDate"], "actions": ["ask_again"]})
    # soft goods by the door in damp air: the issue of the lot is Sam's once its move is overdue
    door_lots = src.by_the_door()
    for x in door_lots:
        i = x["issue"]
        if i and i["state"] == "with_sam":
            needs.append({"kind": "soft_goods_damp", "issueId": i["issueId"], "lotNumber": x["lotNumber"],
                          "part": name(x["item"]), "zone": "dock", "dampFrom": i["dampFrom"],
                          "handedToSamAt": stamp(moment(i["handedToSamAt"]))})

    # since the door closed yesterday at 17:00
    since = datetime.combine(today - timedelta(days=1), CLOSES)
    events = []
    for m in missing:
        o, p = m["out"], m["out"]["process"]
        short = o["shipmentId"][:8]
        if p["askedAt"] and since <= moment(p["askedAt"]) <= clock:
            events.append((moment(p["askedAt"]), "process", "Asked {} for a new date of truck {}: its window closed {}"
                           .format(o["supplier"], short, dm(m["t"]["end"]))))
        if p["calledFirstAt"] and since <= moment(p["calledFirstAt"]) <= clock:
            events.append((moment(p["calledFirstAt"]), "process", "Sam called {} first about truck {}: answer due by {}"
                           .format(o["supplier"], short, p["answerDueBy"][11:])))
        if p["handedToSamAt"] and since <= moment(p["handedToSamAt"]) <= clock:
            events.append((moment(p["handedToSamAt"]), "process", "No answer from {} about truck {}: handed to Sam"
                           .format(o["supplier"], short)))
        if o["answer"] and since <= moment(o["answer"]["at"]) <= clock:
            events.append((moment(o["answer"]["at"]), "supplier", "{}: truck {} comes on {}".format(
                o["supplier"], short, dm(day(o["answer"]["newDate"])))))
    waiting = [m["out"]["process"]["state"] for m in missing if not m["out"]["answer"]]

    # the air of the next 24 hours from the hour of the clock (task 3)
    hour = clock.replace(minute=0, second=0)
    readings = src.humidity(as_of, hour, hour + timedelta(hours=24))
    hours = [{"at": stamp(h), "rh": number(rh), "damp": rh >= DAMP} for h, rh, _ in readings]
    sources = sorted({s for _, _, s in readings if s})
    first = next((moment(h["at"]) for h in hours if h["damp"]), None)
    damp_from = None if first is None else first.strftime("%H:%M") if first.date() == today else \
        "{} {}".format(dm(first.date()), first.strftime("%H:%M"))

    arriving = {a["shipmentId"]: a["at"] for a in record.get("arrivals", [])}
    on_time = src.on_time(as_of)  # task 1: the supplier's count, "n of m" on time
    cannot, in_stock = src.expiring()  # task 4: the stock that cannot ship
    return {
        "asOf": as_of,
        "clock": at,
        "title": "Dock Door" + DOT + "{} {}".format(dm(today), today.year) + DOT + at,
        "subtitle": "Sam's orders for today",
        # expiring stock: the notice lines of today's trucks that fail the 21-day rule, received or not, and the share
        # of the stock that cannot ship (task 4, KPI ExpiringInventoryShare, as the page of the four tasks shows it)
        "expiring": {"shortLabels": short_today,
                     "pct": round(100 * cannot / in_stock, 2) if in_stock else None},
        # the company's rules, the settings of the supplier process: whom to call first, the supplier's time to answer
        # and his time after "Call first"
        "rules": rules,
        "underFloor": [{"part": name(item), "stock": s, "floor": f,
                        "onTrucks": {"qty": number(sum(q for t in trucks if t["status"] != "later"
                                                       for _, i2, q, _ in t["lines"] if i2 == item)),
                                     "trucks": len({t["id"] for t in trucks if t["status"] != "later"
                                                    for _, i2, _, _ in t["lines"] if i2 == item})}}
                       for item, (s, f) in sorted(under.items(), key=lambda u: (u[1][0] / u[1][1], u[0]))],
        "needsSam": needs,
        "overnight": {"answered": len(missing) - len(waiting), "waiting": sum(s != "with_sam" for s in waiting),
                      "handedToSam": sum(s == "with_sam" for s in waiting),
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
                # the source of the readings in SCO: "sample forecast" for the saved storm the feed replays
                "source": ", ".join(sources) or None,
                "issues": src.humidity_issues(as_of)},
        # the door's scanner: the trucks promised for today not yet in, then the lots by the door with the issue of
        # soft goods in damp air on each
        "scanner": [{"shipmentId": t["id"], "action": "scan_arrival"}
                    for t in sorted(todays, key=lambda t: (arriving.get(t["id"], "~"), t["id"]))] +
                   [{"lotNumber": x["lotNumber"], "part": name(x["item"]), "action": "scan_move",
                     "issue": dict(x["issue"], **{k: stamp(moment(x["issue"][k])) if x["issue"][k] else None
                                                  for k in ("openedAt", "moveDueBy", "handedToSamAt")})
                     if x["issue"] else None} for x in door_lots],
        "links": {"tasks": "/dock-door/tasks", "startOver": "/api/dock-door/demo/start-over"},
        "demo": demo,
    }
