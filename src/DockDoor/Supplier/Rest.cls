/// The supplier page API: web application /api/dock-door/supplier, no login. The token in the address is the
/// supplier (DockDoor.Setup.Suppliers): it opens only his own trucks, and an unknown token or a truck of another
/// supplier gets 403. The application runs with the application role DockDoorSupplier only: its own database and SQL
/// SELECT on the tables this class reads; no SCO REST API, no portal. At most RATELIMIT requests a minute per token
/// (all unknown tokens together count as one), then 429.
/// GET /{token} — the supplier, his on-time count and place among the suppliers (the SCO KPI SupplierOnTimeDelivery),
/// his usual delay, the rules of an answer, his trucks in transit: window, state, lines with the dates he gave, the
/// SCO issue of a truck that missed its window.
/// POST /{token}/answer {shipmentId, newDate, lines: [{lineId, expirationDate}]} — his answer, through the service
/// DockDoor.Supplier.Service in the SCO production (DockDoor.Supplier.Ask.Record): 200 with the time of arrival it
/// replaced, 400 (a date in the past, more than 30 days ahead, a bad line), 403, 409 (the truck arrived).
Class DockDoor.Supplier.Rest Extends %CSP.REST
{

Parameter CONTENTTYPE = "application/json";

Parameter CHARSET = "utf-8";

/// Requests a minute per token.
Parameter RATELIMIT = 30;

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/:token" Method="GET" Call="Show"/>
<Route Url="/:token/answer" Method="POST" Call="Answer"/>
</Routes>
}

/// The token checked and counted: 200 with the supplier, 403 unknown, 429 over the limit.
ClassMethod Gate(token As %String, Output supplierId As %String) As %Integer
{
    set supplierId = ""
    set known = ($length(token) <= 64) && (token ? 1.64AN) && ($data(^DockDoor("token", token)) # 2)
    set key = $select(known: token, 1: "unknown"), minute = ($piece($horolog, ",") * 1440) + ($piece($horolog, ",", 2) \ 60)
    // the counts of the minutes before this one go
    set m = ""
    for { set m = $order(^DockDoor("rate", key, m)) quit:(m = "")||(m >= minute)  kill ^DockDoor("rate", key, m) }
    quit:($increment(^DockDoor("rate", key, minute)) > ..#RATELIMIT) 429
    quit:'known 403
    set supplierId = ^DockDoor("token", token)
    quit 200
}

ClassMethod Refuse(code As %Integer) As %Status
{
    quit ##class(DockDoor.Api.Rest).Reply(code, $case(code, 429: {"reason": "tooManyRequests", "error": ("More than "_..#RATELIMIT_" requests a minute from this link; try again in a minute")},
        : {"reason": "unknownLink", "error": "This link does not open a supplier page"}))
}

/// GET /{token} — the supplier page.
ClassMethod Show(token As %String) As %Status
{
    set code = ..Gate(token, .sup)
    quit:(code '= 200) ..Refuse(code)
    set w = "DockDoor.Supplier.Window", now = ##class(DockDoor.Day).Now(), today = $piece(now, " ")
    set out = {"supplier": {"id": (sup), "name": ($classmethod(w, "SupplierName", sup))}, "now": (now), "usualDelayDays": ($classmethod(w, "UsualDays", sup)),
        "rules": {"newDateFrom": (today), "newDateTo": ($zdate($zdateh(today, 3) + ##class(DockDoor.Supplier.Ask).#MAXDAYSAHEAD, 3)), "expirationFrom": (today)}}
    // on time: the SCO KPI by supplier; the place by share of deliveries on time among the suppliers
    set rows = [], iter = ##class(DockDoor.KpiReader).Read("SupplierOnTimeDelivery", "supplier").values.%GetIterator()
    while iter.%GetNext(, .v) {
        if v.details.baseValue do rows.%Push({"name": (v.label), "onTime": (v.details.rawValue), "delivered": (v.details.baseValue), "share": (v.details.rawValue / v.details.baseValue)})
    }
    set mine = "", place = 1, iter = rows.%GetIterator()
    while iter.%GetNext(, .r) { if r.name = out.supplier.name set mine = r }
    if $isobject(mine) {
        set iter = rows.%GetIterator()
        while iter.%GetNext(, .r) { if r.share > mine.share set place = place + 1 }
        set out.onTime = {"onTime": (mine.onTime), "delivered": (mine.delivered), "pct": (+$fnumber(100 * mine.share, "", 2)), "place": (place), "of": (rows.%Size())}
    }
    set trucks = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, %ODBCOUT(committedTimeOfArrival) AS committed, %ODBCOUT(estimatedTimeOfArrival) AS eta"
        _" FROM SC_Data.SupplyShipment WHERE supplierId = ? AND actualTimeOfArrival IS NULL ORDER BY committedTimeOfArrival, uid", sup)
    if rs.%SQLCODE < 0 quit ##class(DockDoor.Api.Rest).Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        set truck = {"shipmentId": (rs.uid), "promised": ($classmethod(w, "Promise", rs.uid, rs.committed)), "committed": ($piece(rs.committed, " ")), "eta": (rs.eta),
            "windowEnd": ($classmethod(w, "End", rs.uid, sup, rs.committed)), "state": ($classmethod(w, "State", rs.uid, sup, rs.committed)), "lines": (..Lines(rs.uid))}
        set issue = ..Issue(rs.uid)
        if $isobject(issue) set truck.issue = issue
        do trucks.%Push(truck)
    }
    set out.trucks = trucks
    quit ##class(DockDoor.Api.Rest).Reply(200, out)
}

/// The lines of a truck with the expiration date the supplier gave for each (LineNotice).
ClassMethod Lines(ship As %String) As %DynamicArray [ Private ]
{
    set lines = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT l.uid, l.productId, %EXACT(p.name) AS name, l.quantityShipped, l.unitOfMeasure, %ODBCOUT(n.expirationDate) AS expirationDate"
        _" FROM SC_Data.SupplyShipmentLine l LEFT JOIN SC_Data.Product p ON p.uid = l.productId LEFT JOIN SC_Data.LineNotice n ON n.uid = l.uid"
        _" WHERE l.supplyShipmentId = ? ORDER BY l.lineNumber", ship)
    while rs.%Next() {
        do lines.%Push({"lineId": (rs.uid), "item": (rs.productId), "name": (rs.name), "quantity": (+rs.quantityShipped), "uom": (rs.unitOfMeasure), "expirationDate": ($piece(rs.expirationDate, " "))})
    }
    quit lines
}

/// The latest SupplierOwesDate issue of a truck, as the supplier sees it.
ClassMethod Issue(ship As %String) As %DynamicObject [ Private ]
{
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 uid, status, issueData, resolutionUser FROM SC_Data.Issue WHERE triggerType = 'KPI' AND triggerObjectId = ? AND impactedObjectId = ? ORDER BY ID DESC",
        ##class(DockDoor.Supplier.Window).#KPI, ship)
    quit:'rs.%Next() ""
    set data = {}
    try { set data = {}.%FromJSON(rs.issueData) } catch {}
    set issue = {"uid": (rs.uid), "status": (rs.status), "askedAt": (data.askedAt), "answerDue": (data.answerDue), "withSam": (data.owner = "sam")}
    if $zconvert(rs.status, "L") = "closed" set issue.closedBy = rs.resolutionUser
    quit issue
}

/// POST /{token}/answer — the supplier's answer.
ClassMethod Answer(token As %String) As %Status
{
    set code = ..Gate(token, .sup)
    quit:(code '= 200) ..Refuse(code)
    set body = ""
    if $isobject(%request.Content) && (%request.Content.Size <= 20000) {
        try { set body = {}.%FromJSON(%request.Content) } catch {}
    }
    if '$isobject(body) || 'body.%IsA("%DynamicObject") quit ##class(DockDoor.Api.Rest).Reply(400, {"reason": "badRequest", "error": "the body is JSON: {shipmentId, newDate, lines}"})
    set result = ##class(DockDoor.Supplier.Service).Answer(sup, body, "supplier page", ##class(DockDoor.Day).Now())
    quit ##class(DockDoor.Api.Rest).Reply(result.code, result.body)
}

}
