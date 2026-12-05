/// The price of turning back one line of a truck at the dock door, from the supplier's notice, before the truck is
/// unloaded (Sam's order, DockDoor.Supplier.Ask.Order): the answer of GET /api/dock-door/door/line/{shipmentId}/cost,
/// counted in Embedded Python from SCO itself. Four facts stand beside the line:
/// 1. On paper and usable after today's trucks, against the lower threshold of the item at the truck's warehouse. On
///    paper: the usable stock now plus every unit of the item on the trucks promised for today that are still on the
///    way. Usable: the usable stock now plus those of their units whose label date lots/next would ship - the same
///    whatever Sam decides. Usable as in task 2: on or after the cutoff of the answer of lots/next for the item
///    (asOf + 21 days, 00:00); that answer is part of the answer here.
/// 2. If the line is taken, its units join the stock that cannot ship: the lot status of the task 4 KPI
///    ExpiringInventoryUnits for its label date (DockDoor.AsOf.LotStatus, the rule of the KPI's cube), next to the
///    value the KPI gives for the item now.
/// 3. The replacement comes not before asOf plus the supplier's usual lead time from the purchase order to the arrival
///    (DockDoor.Gate.Times.LeadTime).
/// 4. The other trucks on the way with the item whose window is open (due today) or missed (days late) on the
///    warehouse clock (DockDoor.Supplier.Window).
/// The label date of a line: the supplier's notice kept in SCO (LineNotice), else the door's records of the day
/// (data/gate/day.json). tests/test_door_cost.py checks the numbers against tests/gate_day.py and the SCO answers.
/// Usage: write ##class(DockDoor.Door.Cost).Json(lineId)
Class DockDoor.Door.Cost
{

/// The answer for the supply shipment line <var>lineId</var> as a JSON string (ASCII); <var>minDays</var> of the
/// Next-Expiring Lot rule (task 2).
ClassMethod Json(lineId As %String, minDays As %Integer = 21) As %String [ Language = python ]
{
import datetime, json, os, iris
q = lambda sql, *a: [list(r) for r in iris.sql.exec(sql, *a)]
day = lambda v: datetime.date.fromisoformat(str(v)[:10])


def num(x):
    x = float(x)
    return int(x) if x == int(x) else x


window = iris.cls("DockDoor.Supplier.Window")
as_of = iris.cls("DockDoor.AsOf").Date()
today = day(iris.cls("DockDoor.Day").Now())
ship, item, qty = q("SELECT supplyShipmentId, productId, quantityShipped FROM SC_Data.SupplyShipmentLine WHERE uid = ?", lineId)[0]
sid, site, arrived = q("SELECT supplierId, destinationLocationId, %ODBCOUT(actualTimeOfArrival) FROM SC_Data.SupplyShipment"
                       " WHERE uid = ?", ship)[0]
name = q("SELECT name FROM SC_Data.Product WHERE uid = ?", item)[0][0]

# the label date of a line: the supplier's notice kept in SCO, else the door's records of the day
root = iris.gref("^DockDoor").get(["root"], "/opt/dock-door") or "/opt/dock-door"
path, records = os.path.join(root, "data", "gate", "day.json"), {}
if os.path.exists(path):
    with open(path, encoding="ascii") as f:
        records = json.load(f)
noted = {(x["shipmentId"], l["lineNumber"]): l["labelDate"] for x in records.get("notices", []) for l in x["lines"]} \
    if records.get("asOf") == as_of else {}
kept = {r[0]: str(r[1])[:10] for r in q("SELECT supplyShipmentLineId, %ODBCOUT(expirationDate) FROM SC_Data.LineNotice")}
label = lambda line, s, n: kept.get(line) or noted.get((s, int(n)))

# lots/next for the item at the truck's warehouse: its cutoff is the rule of "usable"
lots = json.loads(iris.cls("DockDoor.Api.Rest").NextLotAnswer(item, as_of, str(minDays), site)._ToJSON())["body"]
cutoff = day(lots["shipByCutoff"])
ships = lambda lab: lab is None or day(lab) >= cutoff
own = label(lineId, ship, q("SELECT lineNumber FROM SC_Data.SupplyShipmentLine WHERE uid = ?", lineId)[0][0])

stock = sum(float(r[0]) for r in q("SELECT quantity FROM SC_Data.ProductInventory WHERE productId = ? AND siteLocationId = ?"
                                   " AND quantity > 0 AND expirationDate >= ?", item, site, cutoff.isoformat() + " 00:00:00"))
floor = q("SELECT quantityLowerThreshold FROM SC_Data.InventoryThreshold WHERE productId = ? AND siteLocationId = ?", item, site)

# the trucks on the way with the item: today's (promised for the day of the clock) and the others in their window or late
paper, usable, others = stock, stock, []
for s, sup, committed, shipped, line, n, quantity in q(
        "SELECT s.uid, s.supplierId, %ODBCOUT(s.committedTimeOfArrival), %ODBCOUT(s.actualShipDate), l.uid, l.lineNumber,"
        " l.quantityShipped FROM SC_Data.SupplyShipment s JOIN SC_Data.SupplyShipmentLine l ON l.supplyShipmentId = s.uid"
        " WHERE l.productId = ? AND s.destinationLocationId = ? AND s.actualTimeOfArrival IS NULL", item, site):
    if not shipped or day(shipped) > today:
        continue
    if day(window.Promise(s, committed or "")) == today:
        paper += float(quantity)
        usable += float(quantity) if ships(label(line, s, n)) else 0
    state = window.State(s, sup, committed or "")
    if s != ship and state in ("In window", "Missed"):
        end = day(window.End(s, sup, committed or ""))
        others.append(((state != "In window", end, s), dict({"qty": num(quantity), "supplier": window.SupplierName(sup)},
                                                            **({"due": "today"} if state == "In window" else
                                                               {"lateDays": (today - end).days}))))

# task 4: the units that cannot ship if the line is taken, and the KPI for the item now
status = iris.cls("DockDoor.AsOf").LotStatus(own + " 00:00:00") if own else "Can ship"
expiring = num(qty) if status != "Can ship" else 0
kpi = json.loads(iris.cls("DockDoor.KpiReader").Read("ExpiringInventoryUnits", "item")._ToJSON())
now = next((num(v["value"]) for v in kpi.get("values", []) if v.get("label") in (item, name)), 0)

lead = json.loads(iris.cls("DockDoor.Gate.Times").LeadTime(sid, as_of))
order = q("SELECT samOrder, %ODBCOUT(orderedAt) FROM SC_Data.DoorOrder WHERE supplyShipmentLineId = ?", lineId)
out = {
    "asOf": as_of, "shipmentId": ship, "supplier": window.SupplierName(sid), "lineId": lineId, "item": item, "part": name,
    "qty": num(qty), "labelDate": own, "daysLeft": (day(own) - day(as_of)).days if own else None,
    "arrivedAt": arrived or None, "samOrder": order[0][0] if order else None,
    "samOrderAt": str(order[0][1])[:16].replace(" ", "T") if order else None,
    "cost": {"paper": num(paper), "usable": num(usable), "floor": num(floor[0][0]) if floor else None,
             "otherOnTheWay": [o for _, o in sorted(others, key=lambda o: o[0])],
             "replacementNotBefore": (day(as_of) + datetime.timedelta(days=lead["usualDays"])).isoformat()
             if lead.get("usualDays") is not None else None,
             "lotsNext": "lots/next will not ship a lot with less than {} days".format(lots["minDays"]) if not ships(own)
             else "lots/next will ship it: {} days or more left".format(lots["minDays"]),
             "expiringIfTaken": expiring},
    "sco": {"lotsNext": lots, "lineShips": ships(own),
            "expiringUnits": {"kpi": "ExpiringInventoryUnits", "item": item, "now": now, "ifTaken": num(now + expiring),
                              "lineStatus": status},
            "leadTime": lead},
}
return json.dumps(out, ensure_ascii=True)
}

}
