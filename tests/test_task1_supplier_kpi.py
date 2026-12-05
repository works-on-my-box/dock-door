"""Task 1, Supplier Performance KPI: on-time share and late deliveries by supplier and by purchase order.

Expected numbers come from the CSV files of the dataset the app loaded, with the SCO rule of SupplyShipmentCube
(dimension actualVsCommittedDelivery): hours late = DeliveryDate - CommittedDeliveryDate of the supply shipment;
Early below -8 h, OnTime from -8 to +8 h, Late above +8 h. Only delivered shipments count; on time is
Early or OnTime. The purchase order of a shipment is the OrderId on its lines (supplyShipmentLines.csv).
SCO reports a percentage rounded up (60.22 % -> 61). Actual numbers: the KPI values REST API of SCO,
as in the README check.
"""
from collections import Counter
from datetime import datetime

KPI = "/api/SC/scbi/v1/kpi/values/"


def hours_late(committed, delivered):
    return (datetime.fromisoformat(delivered) - datetime.fromisoformat(committed)).total_seconds() / 3600


def pct_up(part, whole):
    return -(-100 * part // whole)


def run(t):
    supplier_name = {r["ID"]: r["Name"] for r in t.csv("suppliers.csv")}
    order_of = {r["ShipmentId"]: r["OrderId"] for r in t.csv("supplyShipmentLines.csv")}

    delivered, on_time, late = Counter(), Counter(), Counter()
    po_delivered, po_on_time, po_late = Counter(), Counter(), Counter()
    for s in t.csv("supplyShipments.csv"):
        if not s["DeliveryDate"]:
            continue  # still in transit
        h = hours_late(s["CommittedDeliveryDate"], s["DeliveryDate"])
        name, po = supplier_name[s["SupplierId"]], order_of.get(s["ID"], "None")
        for key, d, o, l in ((name, delivered, on_time, late), (po, po_delivered, po_on_time, po_late)):
            d[key] += 1
            o[key] += h <= 8
            l[key] += h > 8

    # whole company
    total = t.get(KPI + "SupplierOnTimeDelivery")["values"][0]
    n, ok = sum(delivered.values()), sum(on_time.values())
    t.check("task 1: all suppliers: on time / delivered", (ok, n),
            (total["details"]["rawValue"], total["details"]["baseValue"]))
    t.check("task 1: all suppliers: on-time %", pct_up(ok, n), total["value"])
    t.check("task 1: all suppliers: late deliveries", sum(late.values()),
            t.get(KPI + "SupplierLateDeliveries")["values"][0]["value"])

    # by supplier
    share = {v["label"]: v for v in t.get(KPI + "SupplierOnTimeDelivery?expandDimension=supplier")["values"]}
    count = {v["label"]: v["value"] for v in t.get(KPI + "SupplierLateDeliveries?expandDimension=supplier")["values"]}
    t.check("task 1: suppliers in the KPI", sorted(delivered), sorted(share))
    for name in sorted(delivered):
        v = share.get(name, {"details": {}})
        t.check("task 1: {}: on time / delivered".format(name), (on_time[name], delivered[name]),
                (v["details"].get("rawValue"), v["details"].get("baseValue")))
        t.check("task 1: {}: on-time %".format(name), pct_up(on_time[name], delivered[name]), v.get("value"))
        t.check("task 1: {}: late deliveries".format(name), late[name], count.get(name))

    # by purchase order: the shipment-to-order link from the shipment lines
    share = t.get(KPI + "SupplierOnTimeDelivery?expandDimension=purchaseOrder")["values"]
    count = t.get(KPI + "SupplierLateDeliveries?expandDimension=purchaseOrder")["values"]
    t.check_map("task 1: on time / delivered by purchase order",
                {po: (po_on_time[po], po_delivered[po]) for po in po_delivered},
                {v["label"]: (v["details"]["rawValue"], v["details"]["baseValue"]) for v in share})
    t.check_map("task 1: late deliveries by purchase order", dict(po_late), {v["label"]: v["value"] for v in count})
