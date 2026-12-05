/// Loads the CrunchCo "Holiday Rush" CSV files into the SCO data model (SC_Data tables).
/// The CSV headers do not match the SC_Data column names one to one (for example
/// <var>LocationId</var> vs <var>siteLocationId</var>, <var>DeliveryDate</var> vs
/// <var>actualTimeOfArrival</var>), so every file has an explicit column map below.
/// Usage: write ##class(DockDoor.Data.Loader).LoadAll("/opt/dock-door/dataset")
Class DockDoor.Data.Loader
{

/// Deletes the rows of the 17 dataset tables and loads every CSV again.
/// Returns a JSON string: rows loaded and rows rejected per table.
ClassMethod LoadAll(dir As %String = "/opt/dock-door/dataset") As %String [ Language = python ]
{
import csv, json, os, iris

def ts(v):
    # SC_Data dates are timestamps; the CSVs mix "2026-12-10" and "2026-12-10 09:00:00"
    return v + " 00:00:00" if len(v) == 10 else v

def yes(v):
    return 1 if v.strip().upper() in ("YES", "Y", "TRUE", "1") else 0

# supplyShipments.csv has no purchase order column; every shipment delivers one purchase order,
# named on its lines, so SC_Data.SupplyShipment.purchaseOrder is filled from supplyShipmentLines.csv
with open(os.path.join(dir, "supplyShipmentLines.csv"), newline="", encoding="utf-8-sig") as f:
    order_of_shipment = {r["ShipmentId"]: r["OrderId"] for r in csv.DictReader(f)}

# (table, file, [(csv column, SC_Data column, transform)]) in foreign-key order
PLAN = [
    ("Location", "locations.csv", [("ID", "uid", None), ("Name", "name", None), ("Type", "type", None),
        ("Status", "status", None), ("Street", "street", None), ("City", "city", None),
        ("State", "stateProvince", None), ("Country", "country", None), ("Zip", "postalCode", None),
        ("Coordinates", "coordinates", None)]),
    ("Carrier", "carriers.csv", [("ID", "uid", None), ("Name", "name", None), ("Type", "type", None), ("Status", "status", None)]),
    ("Supplier", "suppliers.csv", [("ID", "uid", None), ("Name", "name", None), ("Type", "type", None),
        ("Status", "status", None), ("PrimaryLocation", "primaryLocationId", None)]),
    ("Customer", "customers.csv", [("ID", "uid", None), ("Name", "name", None), ("Type", "type", None),
        ("Status", "status", None), ("PrimaryLocation", "primaryLocationId", None)]),
    ("Product", "products.csv", [("ID", "uid", None), ("Name", "name", None), ("Type", "type", None),
        ("Brand", "productBrand", None), ("Category", "productCategory", None), ("Family", "productFamily", None)]),
    ("BOM", "BOM.csv", [("bomid", "uid", None), ("ProductId", "productId", None), ("ItemId", "itemId", None),
        ("Parent Item Id", "parentItemId", None), ("Quantity", "quantity", None),
        ("Unit of Measure", "unitOfMeasure", None), ("Is Alternate", "isAlternate", yes),
        ("SubstituteFor", "substituteFor", None)]),
    ("DemandPlan", "demandPlan.csv", [("ID", "uid", None), ("Product", "productId", None), ("Location", "locationId", None),
        ("StartDate", "startDate", ts), ("PeriodLength", "timeFrameDays", None), ("Quantity", "quantity", None),
        ("QuantityUOM", "quantityUom", None)]),
    ("InventoryThreshold", "inventoryThresholds.csv", [("id", "uid", None), ("LocationId", "siteLocationId", None),
        ("ProductId", "productId", None), ("UpperThreshold", "quantityUpperThreshold", None),
        ("LowerThreshold", "quantityLowerThreshold", None)]),
    ("ProductInventory", "productInventory.csv", [("id", "uid", None), ("LocationId", "siteLocationId", None),
        ("ProductId", "productId", None), ("Quantity", "quantity", None), ("UoM", "quantityUom", None),
        ("ExpirationDate", "expirationDate", ts)]),
    ("PurchaseOrder", "purchaseOrders.csv", [("ID", "uid", None), ("SupplierId", "supplierId", None),
        ("Status", "orderStatus", None), ("PlacedDate", "orderPlacedDate", ts), ("ShipTo", "shipToLocationId", None),
        ("OrderValue", "orderValue", None), ("ValueCurrency", "orderCurrency", None),
        ("RequestShipDate", "requestedShipDate", ts), ("RequestedDeliveryDate", "requestedDeliveryDate", ts)]),
    ("PurchaseOrderLine", "purchaseOrderLines.csv", [("ID", "uid", None), ("OrderId", "purchaseOrderId", None),
        ("lineNumber", "lineNumber", None), ("ProductId", "productId", None), ("Quantity", "quantity", None),
        ("UoM", "unitOfMeasure", None), ("Status", "status", None), ("Value", "value", None), ("Currency", "valueCurrency", None)]),
    ("SupplyShipment", "supplyShipments.csv", [("ID", "uid", None), ("ID", "purchaseOrder", lambda v: order_of_shipment.get(v, "")),
        ("SupplierId", "supplierId", None),
        ("Status", "status", None), ("CarrierID", "carrierId", None), ("OriginId", "originLocationId", None),
        ("DestinationId", "destinationLocationId", None), ("ShipDate", "actualShipDate", ts),
        ("ETA", "estimatedTimeOfArrival", ts), ("DeliveryDate", "actualTimeOfArrival", ts),
        ("RequestedDeliveryDate", "requestedTimeOfArrival", ts), ("CommittedDeliveryDate", "committedTimeOfArrival", ts),
        ("TransportMode", "transportMode", None), ("LatestCoordinate", "latestCoordinate", None)]),
    ("SupplyShipmentLine", "supplyShipmentLines.csv", [("ID", "uid", None), ("ShipmentId", "supplyShipmentId", None),
        ("lineNumber", "lineNumber", None), ("OrderLineId", "purchaseOrderLineId", None), ("OrderId", "purchaseOrderId", None),
        ("OrderLineNumber", "purchaseOrderLineNumber", None), ("ProductId", "productId", None),
        ("Quantity", "quantityShipped", None), ("UoM", "unitOfMeasure", None)]),
    ("SalesOrder", "salesOrders.csv", [("ID", "uid", None), ("CustomerId", "customerId", None),
        ("Status", "orderStatus", None), ("PlacedDate", "orderPlacedDate", ts), ("ShipTo", "shipToLocationId", None),
        ("OrderValue", "orderValue", None), ("ValueCurrency", "orderCurrency", None),
        ("RequestShipDate", "requestedShipDate", ts), ("RequestedDeliveryDate", "requestedDeliveryDate", ts),
        ("CommittedShipDate", "committedShipDate", ts), ("CommittedDeliveryDate", "committedDeliveryDate", ts)]),
    ("SalesOrderLine", "salesOrderLines.csv", [("ID", "uid", None), ("OrderId", "salesOrderId", None),
        ("lineNumber", "lineNumber", None), ("ProductId", "productId", None), ("Quantity", "quantity", None),
        ("UoM", "unitOfMeasure", None), ("Status", "status", None), ("Value", "value", None), ("Currency", "valueCurrency", None)]),
    ("SalesShipment", "salesShipments.csv", [("ID", "uid", None), ("CustomerId", "customerId", None),
        ("Status", "status", None), ("CarrierID", "carrierId", None), ("OriginId", "originLocationId", None),
        ("DestinationId", "destinationLocationId", None), ("ShipDate", "actualShipDate", ts),
        ("ETA", "estimatedTimeOfArrival", ts), ("DeliveryDate", "actualTimeOfArrival", ts),
        ("RequestedDeliveryDate", "requestedTimeOfArrival", ts), ("CommittedDeliveryDate", "committedTimeOfArrival", ts),
        ("TransportMode", "transportMode", None), ("LatestCoordinate", "latestCoordinate", None)]),
    ("SalesShipmentLine", "salesShipmentLines.csv", [("ID", "uid", None), ("ShipmentId", "salesShipmentId", None),
        ("lineNumber", "lineNumber", None), ("OrderLineId", "salesOrderLineId", None), ("OrderId", "salesOrderId", None),
        ("OrderLineNumber", "salesOrderLineNumber", None), ("ProductId", "productId", None),
        ("Quantity", "quantityShipped", None), ("UoM", "unitOfMeasure", None)]),
]

for table, _, _ in reversed(PLAN):
    try:
        iris.sql.exec(f"DELETE FROM SC_Data.{table}")
    except Exception:
        pass  # an empty table answers SQLCODE 100, which Python sees as an error

report = {}
for table, fname, cols in PLAN:
    sql = "INSERT INTO SC_Data.{} ({}) VALUES ({})".format(
        table, ", ".join(c[1] for c in cols), ", ".join("?" for _ in cols))
    stmt = iris.sql.prepare(sql)
    ok, bad, first_error = 0, 0, None
    with open(os.path.join(dir, fname), newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            values = []
            for src, _, fn in cols:
                v = (row.get(src) or "").strip()
                # "" is SQL NULL here; Python None in a timestamp parameter fails with <ILLEGAL VALUE>
                values.append("" if v == "" else (fn(v) if fn else v))
            try:
                stmt.execute(*values)
                ok += 1
            except Exception as e:
                bad += 1
                first_error = first_error or str(e)[:300]
    report[table] = {"loaded": ok, "rejected": bad}
    if first_error:
        report[table]["firstError"] = first_error
return json.dumps(report)
}

}
