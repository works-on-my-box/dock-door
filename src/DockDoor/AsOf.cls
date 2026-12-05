/// "Today" of the app: the day the warehouse numbers are computed for (asOf), not the day the cubes were built.
/// Default: the date of the contest data snapshot, Friday 2026-12-11 (DockDoor.Setup sets it). Another day:
/// do ##class(DockDoor.AsOf).Set("2026-12-14") — stores it and rebuilds the cubes that depend on it.
/// The day starts at 00:00, as in the Next-Expiring Lot rule.
Class DockDoor.AsOf
{

Parameter SNAPSHOTDATE = "2026-12-11";

/// Days before expiry under which a lot is too soon to ship (the Next-Expiring Lot rule).
Parameter MINDAYS = 21;

/// asOf as YYYY-MM-DD.
ClassMethod Date() As %String
{
    quit $get(^DockDoor("asOf"), ..#SNAPSHOTDATE)
}

/// Stores another asOf and rebuilds the cubes computed for it.
ClassMethod Set(asOf As %String) As %Status
{
    set h = $select(asOf ? 4N1"-"2N1"-"2N: $zdateh(asOf, 3, , , , , , , -1), 1: -1)
    if h = -1 quit $$$ERROR($$$GeneralError, "asOf must be a date like 2026-12-11")
    set ^DockDoor("asOf") = $zdate(h, 3)
    set sc = $$$OK
    for cube = "WarehouseStockCube", "StoreOrderCube" {
        set sc = $system.Status.AppendStatus(sc, ##class(%DeepSee.Utils).%BuildCube(cube, 0, 0))
    }
    quit sc
}

/// A lot on asOf by the Next-Expiring Lot rule: "Expired" (expires before asOf 00:00),
/// "Too soon to ship" (expires before asOf + 21 days, 00:00) or "Can ship".
ClassMethod LotStatus(expirationDate As %TimeStamp) As %String
{
    quit:(expirationDate = "") "Can ship"
    set asOfH = $zdateh(..Date(), 3)
    if ($zdate(asOfH, 3)_" 00:00:00") ] expirationDate quit "Expired"
    if ($zdate(asOfH + ..#MINDAYS, 3)_" 00:00:00") ] expirationDate quit "Too soon to ship"
    quit "Can ship"
}

/// Hours a store (sales) order is late against its committed delivery date on asOf. The SCO rule of
/// SalesOrderCube (latest delivery of the order's shipments, ETA for a shipment in transit; above 24 hours
/// is late), with asOf as today: what has not arrived by asOf arrives no earlier than asOf 00:00 — a
/// shipment in transit at max(ETA, asOf), an order with no shipment yet at asOf.
ClassMethod StoreOrderHoursLate(orderId As %String, committed As %TimeStamp) As %Numeric
{
    quit:(committed = "") ""
    set asOf = ..Date()_" 00:00:00", latest = "", n = 0
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT s.actualTimeOfArrival AS delivered, s.estimatedTimeOfArrival AS eta"
        _" FROM SC_Data.SalesShipment s WHERE s.uid IN (SELECT l.salesShipmentId FROM SC_Data.SalesShipmentLine l WHERE l.salesOrderId = ?)", orderId)
    while rs.%Next() {
        set n = n + 1
        set t = rs.delivered
        if t = "" { set t = rs.eta  if (t = "") || (asOf ] t) set t = asOf }
        if (latest = "") || (t ] latest) set latest = t
    }
    if n = 0 set latest = asOf
    quit ..Hours(committed, latest)
}

/// Hours from <var>from</var> to <var>to</var> (timestamps YYYY-MM-DD HH:MM:SS).
ClassMethod Hours(from As %TimeStamp, to As %TimeStamp) As %Numeric [ Private ]
{
    set a = $zdatetimeh(from, 3), b = $zdatetimeh(to, 3)
    quit (($piece(b, ",") - $piece(a, ",")) * 86400 + $piece(b, ",", 2) - $piece(a, ",", 2)) / 3600
}

}
