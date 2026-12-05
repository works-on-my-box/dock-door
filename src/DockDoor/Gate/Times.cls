/// The times of a truck at the door, counted in Embedded Python from the SCO data model: how late it came against its
/// delivery window and the supplier's lead time from the purchase order to the arrival (the receiving of
/// DockDoor.Gate.Receive keeps both in DoorReceipt; the usual lead time of a supplier is what a replacement waits for).
Class DockDoor.Gate.Times
{

/// A truck arriving at <var>arrivedAt</var> (YYYY-MM-DD HH:MM:SS) as JSON: promised (the date the supplier promises
/// now: his last new date, else the committed one), windowEnd (promised plus his usual delay, DockDoor.Supplier.Window),
/// daysPastWindow (whole days after the last day of the window, 0 within it), daysAfterPromise (below 0 when early),
/// orderPlaced and leadTimeDays (days from the purchase order the truck delivers to the arrival).
ClassMethod Arrival(shipmentId As %String, arrivedAt As %String) As %String [ Language = python ]
{
import datetime, json, iris
day = lambda v: datetime.date.fromisoformat(str(v)[:10])
rows = list(iris.sql.exec("SELECT supplierId, %ODBCOUT(committedTimeOfArrival), purchaseOrder FROM SC_Data.SupplyShipment WHERE uid = ?", shipmentId))
if not rows:
    return json.dumps({})
sid, committed, po = rows[0]
window = iris.cls("DockDoor.Supplier.Window")
promised = day(window.Promise(shipmentId, committed or ""))
end = promised + datetime.timedelta(days=window.UsualDays(sid))
arrived = day(arrivedAt)
out = {"promised": promised.isoformat(), "windowEnd": end.isoformat(), "daysPastWindow": max(0, (arrived - end).days),
       "daysAfterPromise": (arrived - promised).days, "orderPlaced": None, "leadTimeDays": None}
placed = list(iris.sql.exec("SELECT %ODBCOUT(orderPlacedDate) FROM SC_Data.PurchaseOrder WHERE uid = ?", po or ""))
if placed and placed[0][0]:
    out["orderPlaced"] = str(placed[0][0])[:10]
    out["leadTimeDays"] = (arrived - day(placed[0][0])).days
return json.dumps(out)
}

/// The usual lead time of a supplier as JSON: the median (nearest rank) of the days from the purchase order to the
/// arrival of his supply shipments delivered by asOf (default the app's asOf), with how many there were.
ClassMethod LeadTime(supplierId As %String, asOf As %String = "") As %String [ Language = python ]
{
import datetime, json, math, iris
asOf = asOf or iris.cls("DockDoor.AsOf").Date()
last = datetime.date.fromisoformat(asOf)
days = []
rows = iris.sql.exec("SELECT %ODBCOUT(s.actualTimeOfArrival), %ODBCOUT(p.orderPlacedDate) FROM SC_Data.SupplyShipment s"
                     " JOIN SC_Data.PurchaseOrder p ON p.uid = s.purchaseOrder WHERE s.supplierId = ? AND s.actualTimeOfArrival IS NOT NULL", supplierId)
for arrived, placed in rows:
    a = datetime.date.fromisoformat(str(arrived)[:10])
    if placed and a <= last:
        days.append((a - datetime.date.fromisoformat(str(placed)[:10])).days)
days.sort()
usual = days[math.ceil(len(days) / 2) - 1] if days else None
return json.dumps({"supplierId": supplierId, "asOf": asOf, "deliveries": len(days), "usualDays": usual,
                   "rule": "median of the days from the purchase order to the arrival, deliveries by asOf"})
}

}
