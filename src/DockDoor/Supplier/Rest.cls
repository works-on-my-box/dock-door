/// The supplier page API: web application /api/dock-door/supplier, no login. The token in the address is one question
/// of the warehouse, one SupplierOwesDate issue (DockDoor.Supplier.Ask.Question): it opens the page of that issue's
/// truck only, takes an answer while the issue is open and shows it read-only once the issue is closed; an unknown
/// token (or one of a day begun again) gets 403. The application runs with the application role DockDoorSupplier
/// only: its own database and SQL SELECT on the tables this class reads; no SCO REST API, no portal. At most RATELIMIT
/// requests a minute per token (all unknown tokens together count as one), then 429.
/// GET /{token} — the question (why the warehouse asks, when it asked, by when it waits, whether Sam called first,
/// the answer once given), the supplier with his on-time count and place among the suppliers (the SCO KPI
/// SupplierOnTimeDelivery) and his usual delay, the rules of an answer, and the one truck: window, state, lines with
/// the expiration dates of the supplier's notice.
/// POST /{token}/answer {newDate[, lines: [{lineId, expirationDate}]]} — his answer, through the service
/// DockDoor.Supplier.Service in the SCO production (DockDoor.Supplier.Ask.Record): 200 with the time of arrival it
/// replaced (or the replacement date of a turned-back line), 400 (a date in the past, more than 30 days ahead, a bad
/// line), 403 (another truck), 409 (the question is closed, the truck arrived).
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

/// The token checked and counted: 200 with the question (issue uid), 403 unknown, 429 over the limit.
ClassMethod Gate(token As %String, Output question As %String) As %Integer
{
    set question = ""
    set known = ($length(token) <= 64) && (token ? 1.64AN) && ($data(^DockDoor("question", token)) # 2)
    set key = $select(known: token, 1: "unknown"), minute = ($piece($horolog, ",") * 1440) + ($piece($horolog, ",", 2) \ 60)
    // the counts of the minutes before this one go
    set m = ""
    for { set m = $order(^DockDoor("rate", key, m)) quit:(m = "")||(m >= minute)  kill ^DockDoor("rate", key, m) }
    quit:($increment(^DockDoor("rate", key, minute)) > ..#RATELIMIT) 429
    quit:'known 403
    set question = ^DockDoor("question", token)
    quit:(##class(DockDoor.Supplier.Ask).IssueId(question) = "") 403
    quit 200
}

ClassMethod Refuse(code As %Integer) As %Status
{
    quit ##class(DockDoor.Api.Rest).Reply(code, $case(code, 429: {"reason": "tooManyRequests", "error": ("More than "_..#RATELIMIT_" requests a minute from this link; try again in a minute")},
        : {"reason": "unknownLink", "error": "This link does not open a supplier page"}))
}

/// GET /{token} — the supplier page of one question.
ClassMethod Show(token As %String) As %Status
{
    set code = ..Gate(token, .question)
    quit:(code '= 200) ..Refuse(code)
    set ask = "DockDoor.Supplier.Ask", w = "DockDoor.Supplier.Window", now = ##class(DockDoor.Day).Now(), today = $piece(now, " ")
    set issue = ##class(SC.Data.Issue).%OpenId($classmethod(ask, "IssueId", question), 0), data = $classmethod(ask, "Data", issue)
    set sup = data.supplierId, ship = data.supplyShipmentId, closed = ($zconvert(issue.status, "L") = "closed")
    set q = {"reason": (data.reason), "status": (issue.status), "askedAt": (data.askedAt), "answerDue": (data.answerDue), "calledFirstAt": (data.calledFirstAt),
        "promised": (data.promised), "windowEnd": (data.windowEnd)}
    do q.%Set("readOnly", closed, "boolean"), q.%Set("withSam", data.owner = "sam", "boolean")
    if data.reason = "refused line" set q.line = {"lineId": (data.lineId), "name": (data.part), "quantity": (data.qty), "orderedAt": (data.orderedAt)}
    if closed set q.closedBy = issue.resolutionUser, q.closedAt = issue.closeTime, q.note = issue.resolutionNote
    set out = {"supplier": {"id": (sup), "name": (data.supplier)}, "now": (now), "usualDelayDays": ($classmethod(w, "UsualDays", sup)), "question": (q),
        "rules": {"newDateFrom": (today), "newDateTo": ($zdate($zdateh(today, 3) + $parameter(ask, "MAXDAYSAHEAD"), 3)), "expirationFrom": (today)}}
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
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, %ODBCOUT(committedTimeOfArrival) AS committed, %ODBCOUT(estimatedTimeOfArrival) AS eta,"
        _" %ODBCOUT(actualTimeOfArrival) AS arrived FROM SC_Data.SupplyShipment WHERE uid = ?", ship)
    if rs.%SQLCODE < 0 quit ##class(DockDoor.Api.Rest).Reply(500, {"error": (rs.%Message)})
    if rs.%Next() {
        set out.truck = {"shipmentId": (rs.uid), "promised": ($classmethod(w, "Promise", rs.uid, rs.committed)), "committed": ($piece(rs.committed, " ")), "eta": (rs.eta),
            "arrived": (rs.arrived), "windowEnd": ($classmethod(w, "End", rs.uid, sup, rs.committed)),
            "state": ($select(rs.arrived '= "": "Arrived", 1: $classmethod(w, "State", rs.uid, sup, rs.committed))), "lines": (..Lines(rs.uid))}
    }
    quit ##class(DockDoor.Api.Rest).Reply(200, out)
}

/// The lines of a truck with the expiration date of the supplier's notice for each (LineNotice).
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

/// POST /{token}/answer — the supplier's answer to the question of the link.
ClassMethod Answer(token As %String) As %Status
{
    set code = ..Gate(token, .question)
    quit:(code '= 200) ..Refuse(code)
    set body = ""
    if $isobject(%request.Content) && (%request.Content.Size <= 20000) {
        try { set body = {}.%FromJSON(%request.Content) } catch {}
    }
    if '$isobject(body) || 'body.%IsA("%DynamicObject") quit ##class(DockDoor.Api.Rest).Reply(400, {"reason": "badRequest", "error": "the body is JSON: {newDate, lines}"})
    set result = ##class(DockDoor.Supplier.Service).Answer(question, body, "supplier page", ##class(DockDoor.Day).Now())
    quit ##class(DockDoor.Api.Rest).Reply(result.code, result.body)
}

}
