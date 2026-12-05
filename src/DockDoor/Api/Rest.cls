/// Dock Door REST API (web application /api/dock-door, namespace SC, password login).
/// GET /dashboard — the numbers of the page (/dock-door/) as JSON: the warehouse KPIs of tasks 1-4, the next good lot
/// of every item, the open humidity issues and the data loaded.
/// POST /humidity/run[?replay=sample|dry|dataset] — the humidity feed now: a saved forecast as its source, or one live
/// run (needs the resource DockDoor_Run, not Sam's).
/// GET /lots/next?item=PART003[&amp;asOf=2026-12-11][&amp;minDays=21][&amp;location=LOC-WARE-001]
/// returns the in-stock lot (quantity above 0) of the item that expires next: lots that expire before
/// <var>asOf</var> (expired) or before <var>asOf</var> + <var>minDays</var> days, 00:00 (too soon to ship)
/// are skipped and counted; of the rest the earliest expiration wins, equal ones by the smaller lot id.
/// <var>asOf</var> defaults to the app's asOf (DockDoor.AsOf: Friday 2026-12-11, the contest snapshot). Errors: 400 bad
/// or missing parameter, 404 with reason unknownItem or noLotToShip, 401 without a login.
/// GET /door/missing — the trucks that missed their delivery window on the warehouse clock, each with its SCO issue
/// (asked, silent for how long, with Sam) and the link of its supplier's page; and the answers suppliers gave.
/// GET /day — the warehouse clock and the recorded day. Needing the resource DockDoor_Run (not Sam's):
/// POST /day/clock?to=2026-12-11T09:30 — the clock forward, playing the recorded events up to that time;
/// POST /day/start-over — the day from 07:00 again; POST /day/recorded — new recorded answers (a JSON array), then
/// the day from 07:00 again.
Class DockDoor.Api.Rest Extends %CSP.REST
{

Parameter CONTENTTYPE = "application/json";

Parameter CHARSET = "utf-8";

Parameter MINDAYS = 21;

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/lots/next" Method="GET" Call="NextLot"/>
<Route Url="/humidity/run" Method="POST" Call="RunHumidity"/>
<Route Url="/dashboard" Method="GET" Call="Dashboard"/>
<Route Url="/door/missing" Method="GET" Call="Missing"/>
<Route Url="/day" Method="GET" Call="DayNow"/>
<Route Url="/day/clock" Method="POST" Call="DayClock"/>
<Route Url="/day/start-over" Method="POST" Call="DayStartOver"/>
<Route Url="/day/recorded" Method="POST" Call="DayRecorded"/>
</Routes>
}

ClassMethod NextLot() As %Status
{
    set item = $get(%request.Data("item", 1))
    if item = "" quit ..Reply(400, {"reason": "badRequest", "error": "item is required, e.g. /lots/next?item=PART003"})
    set asOf = $get(%request.Data("asOf", 1), ##class(DockDoor.AsOf).Date())
    set asOfH = $select(asOf ? 4N1"-"2N1"-"2N: $zdateh(asOf, 3, , , , , , , -1), 1: -1)
    if asOfH = -1 quit ..Reply(400, {"reason": "badRequest", "error": "asOf must be a date like 2026-12-11"})
    set minDays = $get(%request.Data("minDays", 1), ..#MINDAYS)
    if minDays '? 1.4N quit ..Reply(400, {"reason": "badRequest", "error": "minDays must be a whole number of days, e.g. 21"})
    set location = $get(%request.Data("location", 1))

    // the item as the SCO product master spells it
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT %EXACT(uid) AS uid FROM SC_Data.Product WHERE uid = ?", item)
    if 'rs.%Next() quit ..Reply(404, {"reason": "unknownItem", "error": ("No item "_item_" in the SCO product master"), "item": (item)})
    set item = rs.uid

    set asOfTs = $zdate(asOfH, 3)_" 00:00:00"
    set cutoff = $zdate(asOfH + minDays, 3)_" 00:00:00"
    set where = " FROM SC_Data.ProductInventory WHERE productId = ? AND quantity > 0"_$select(location '= "": " AND siteLocationId = ?", 1: "")
    kill args set args = 1, args(1) = item
    if location '= "" set args = 2, args(2) = location

    // in-stock lots skipped: expired before asOf, or expiring before the cutoff (too soon to ship)
    kill skipArgs set skipArgs = 3, skipArgs(1) = asOfTs, skipArgs(2) = asOfTs, skipArgs(3) = cutoff
    for i = 1:1:args set skipArgs = skipArgs + 1, skipArgs(skipArgs) = args(i)
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT SUM(CASE WHEN expirationDate < ? THEN 1 ELSE 0 END) AS expired,"
        _" SUM(CASE WHEN expirationDate >= ? AND expirationDate < ? THEN 1 ELSE 0 END) AS tooSoon"_where, skipArgs...)
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    do rs.%Next()
    set skipped = {"expired": (+rs.expired), "tooSoonToShip": (+rs.tooSoon)}

    set answer = {"item": (item), "asOf": ($zdate(asOfH, 3)), "minDays": (+minDays), "shipByCutoff": ($piece(cutoff, " ")), "skippedLots": (skipped)}
    set args = args + 1, args(args) = cutoff
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 %EXACT(uid) AS uid, siteLocationId, quantity, quantityUom, expirationDate"
        _where_" AND expirationDate >= ? ORDER BY expirationDate, %EXACT(uid)", args...)
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    if 'rs.%Next() {
        set answer.reason = "noLotToShip"
        set answer.error = "No in-stock lot of "_item_" expires on or after "_answer.shipByCutoff_" (asOf + minDays days)"
        quit ..Reply(404, answer)
    }
    set answer.lot = {"lotId": (rs.uid), "location": (rs.siteLocationId), "quantity": (+rs.quantity), "uom": (rs.quantityUom), "expirationDate": (rs.expirationDate)}
    quit ..Reply(200, answer)
}

/// POST /humidity/run[?replay=sample|dry|dataset] — the humidity feed now. With replay, the forecast it names (a sample
/// storm, the same days dry, or the forecast of the dataset) becomes the feed's source, asked over HTTP when the service
/// has a WeatherUrl (the service weather of docker-compose.yml: /sample/v1/forecast, /dry/v1/forecast, the WeatherUrl
/// itself), else read from the saved answer files, for the days around asOf. Without replay, one run of the live
/// Open-Meteo forecast of today: the source stays, and the hourly service asks the source again. Returns the result,
/// the source, the WeatherUrl, the open humidity issues (one per very damp forecast day, raised by the SCO KPI issue
/// step) and the state and last run of the feed's host in the SCO production.
ClassMethod RunHumidity() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Running the humidity feed needs the resource DockDoor_Run (superuser has it; Sam reads only)"})
    set replay = $get(%request.Data("replay", 1))
    if (replay '= "") && '$listfind($lb("sample", "dry", "dataset"), replay) quit ..Reply(400, {"reason": "badRequest", "error": "replay is sample, dry or dataset"})
    if replay '= "" set ^DockDoor("weatherReplay") = $case(replay, "dataset": "", : replay)
    try {
        set result = ##class(DockDoor.Humidity.Feed).Run(, replay = "")
    } catch ex {
        set result = "failed: "_ex.DisplayString()
    }
    set issues = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, description, severity, status, triggerObjectId, impactedObjectType, impactedObjectId FROM SC_Data.Issue"
        _" WHERE issueCategory = 'Humidity' AND status = 'open' ORDER BY impactedObjectId, uid")
    while rs.%Next() {
        do issues.%Push({"uid": (rs.uid), "description": (rs.description), "severity": (rs.severity), "status": (rs.status), "kpi": (rs.triggerObjectId), "impactedObjectType": (rs.impactedObjectType), "impactedObjectId": (rs.impactedObjectId)})
    }
    // the host as the production monitor sees it (status OK while the service runs)
    set host = "DockDoor.Humidity.Service"
    set service = {"host": (host), "productionRunning": (''##class(Ens.Director).IsProductionRunning()), "enabled": (''##class(Ens.Director).IsItemEnabled(host)), "status": ""}
    set stats = ##class(%ResultSet).%New("Ens.Util.Statistics:EnumerateHostStatus")
    do stats.Execute()
    while stats.Next() {
        if stats.Get("Name") = host set service.status = stats.Get("Status"), service.lastActivityUtc = stats.Get("LastActivity")
    }
    set last = $get(^DockDoor("weatherService"))
    if last '= "" set service.lastRun = {"timeUtc": ($list(last, 1)), "source": ($list(last, 2)), "result": ($list(last, 3))}
    set out = {"result": (result), "source": ($get(^DockDoor("weatherFile"))), "weatherUrl": (##class(DockDoor.Humidity.Feed).Url()), "openHumidityIssues": (issues), "service": (service)}
    quit ..Reply(200, out)
}

/// GET /dashboard — the numbers of the page, read from the SCO Business KPIs, for the app's asOf
/// (DockDoor.AsOf; the cubes of the expiring stock and late store orders KPIs are built for it).
/// The IRIS BI dashboard "Dock Door / Warehouse" shows the same numbers from the same cubes.
ClassMethod Dashboard() As %Status
{
    set asOf = ##class(DockDoor.AsOf).Date()
    set asOfH = $zdateh(asOf, 3)
    set out = {"asOf": (asOf), "dataset": ($get(^DockDoor("dataset"))), "kpis": {}}

    // % expiring inventory: units in lots that cannot ship on asOf (expired or within 3 weeks of expiry)
    set share = ##class(DockDoor.KpiReader).Read("ExpiringInventoryShare").values.%Get(0)
    set units = {}
    set iter = ##class(DockDoor.KpiReader).Read("ExpiringInventoryUnits", "reason").values.%GetIterator()
    while iter.%GetNext(, .v) { do units.%Set(v.label, v.value) }
    set out.kpis.expiringInventory = {"pct": (..Pct(share)), "units": (share.details.rawValue), "inStockUnits": (share.details.baseValue),
        "expiredUnits": (+units.%Get("Expired")), "tooSoonToShipUnits": (+units.%Get("Too soon to ship"))}
    set out.kpis.lateStoreOrders = ##class(DockDoor.KpiReader).Value("LateSalesOrders")
    set out.kpis.revenueUsd = ##class(DockDoor.KpiReader).Value("RevenueByProduct")
    set onTime = ##class(DockDoor.KpiReader).Read("SupplierOnTimeDelivery").values.%Get(0)
    set out.kpis.supplierOnTime = {"pct": (..Pct(onTime)), "onTime": (onTime.details.rawValue), "delivered": (onTime.details.baseValue),
        "late": (##class(DockDoor.KpiReader).Value("SupplierLateDeliveries"))}
    set out.kpis.veryDampHoursAhead = ##class(DockDoor.KpiReader).Value("WarehouseDampHours")

    set out.expiringByCategory = ..PctList(##class(DockDoor.KpiReader).Read("ExpiringInventoryShare", "category").values)
    set out.revenueByProduct = ##class(DockDoor.KpiReader).Read("RevenueByProduct", "product").values
    set out.supplierOnTime = ..PctList(##class(DockDoor.KpiReader).Read("SupplierOnTimeDelivery", "supplier").values)
    set out.supplierLate = ##class(DockDoor.KpiReader).Read("SupplierLateDeliveries", "supplier").values
    set out.lateOrdersByStore = ##class(DockDoor.KpiReader).Read("LateSalesOrders", "store").values
    set out.dampHoursByDay = ##class(DockDoor.KpiReader).Read("WarehouseDampHours", "day").values

    // next good lot per item: the Next-Expiring Lot rule applied to every item in stock
    set asOfTs = $zdate(asOfH, 3)_" 00:00:00", cutoff = $zdate(asOfH + ..#MINDAYS, 3)_" 00:00:00"
    set lots = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT i.productId, %EXACT(p.name) AS name,"
        _" MIN(CASE WHEN i.expirationDate >= ? THEN i.expirationDate END) AS nextGood,"
        _" SUM(CASE WHEN i.expirationDate < ? THEN i.quantity ELSE 0 END) AS expired,"
        _" SUM(CASE WHEN i.expirationDate >= ? AND i.expirationDate < ? THEN i.quantity ELSE 0 END) AS tooSoon"
        _" FROM SC_Data.ProductInventory i LEFT JOIN SC_Data.Product p ON p.uid = i.productId"
        _" WHERE i.quantity > 0 GROUP BY i.productId, %EXACT(p.name) ORDER BY i.productId", cutoff, asOfTs, asOfTs, cutoff)
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        do lots.%Push({"item": (rs.productId), "name": (rs.name), "nextGoodLotExpires": (rs.nextGood), "unitsExpired": (+rs.expired), "unitsTooSoonToShip": (+rs.tooSoon)})
    }
    set out.nextLots = lots
    // open humidity issues, one per very damp forecast day (SCO KPI issue step); severity 1 is the most critical
    set issues = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, description, severity, impactedObjectId FROM SC_Data.Issue WHERE status = 'open' AND issueCategory = 'Humidity' ORDER BY impactedObjectId")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        do issues.%Push({"uid": (rs.uid), "description": (rs.description), "severity": (rs.severity), "severityText": ($case(rs.severity, 1: "critical", 2: "high", 3: "medium", 4: "low", 5: "lowest", : "")), "day": (rs.impactedObjectId)})
    }
    set out.humidityIssues = issues
    set out.irisBiDashboard = "/csp/dock-door/_DeepSee.UserPortal.DashboardViewer.zen?DASHBOARD=Dock%20Door/Warehouse.dashboard"
    // the data loaded: files, records and rejected rows (the answer of the loader, kept by DockDoor.Setup)
    set loaded = {}.%FromJSON($get(^DockDoor("loaded"), "{}"))
    set data = {"files": 0, "records": 0, "rejected": 0}
    set iter = loaded.%GetIterator()
    while iter.%GetNext(, .t) { set data.files = data.files + 1, data.records = data.records + t.loaded, data.rejected = data.rejected + t.rejected }
    set out.data = data
    quit ..Reply(200, out)
}

/// GET /door/missing — the trucks in transit that missed their window on the warehouse clock, with their SCO issues,
/// and the answers of suppliers.
ClassMethod Missing() As %Status
{
    set w = "DockDoor.Supplier.Window", now = ##class(DockDoor.Day).Now(), today = $piece(now, " ")
    set out = {"now": (now), "missing": [], "answered": []}
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, supplierId, %ODBCOUT(committedTimeOfArrival) AS committed, %ODBCOUT(estimatedTimeOfArrival) AS eta"
        _" FROM SC_Data.SupplyShipment WHERE actualTimeOfArrival IS NULL ORDER BY committedTimeOfArrival, supplierId, uid")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        continue:($classmethod(w, "State", rs.uid, rs.supplierId, rs.committed) '= "Missed")
        set end = $classmethod(w, "End", rs.uid, rs.supplierId, rs.committed)
        set truck = {"shipmentId": (rs.uid), "supplierId": (rs.supplierId), "supplier": ($classmethod(w, "SupplierName", rs.supplierId)),
            "promised": ($classmethod(w, "Promise", rs.uid, rs.committed)), "windowEnd": (end), "daysMissed": ($zdateh(today, 3) - $zdateh(end, 3)),
            "eta": (rs.eta), "lines": (..Lines(rs.uid)), "issue": (..DoorIssue(rs.uid, now)), "supplierPage": (..SupplierPage(rs.supplierId))}
        do out.missing.%Push(truck)
    }
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT a.uid, a.supplyShipmentId, a.supplierId, a.answeredBy, %ODBCOUT(a.answeredAt) AS answeredAt,"
        _" %ODBCOUT(a.previousEta) AS previousEta, %ODBCOUT(a.newEta) AS newEta, a.lineDates, a.source, a.issueId FROM SC_Data.SupplierAnswer a ORDER BY a.answeredAt, a.ID")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        set answer = {"answerId": (rs.uid), "shipmentId": (rs.supplyShipmentId), "supplierId": (rs.supplierId), "answeredBy": (rs.answeredBy),
            "answeredAt": (rs.answeredAt), "previousEta": (rs.previousEta), "newEta": (rs.newEta), "lineDates": (+rs.lineDates), "source": (rs.source)}
        if rs.issueId '= "" set answer.issue = ..DoorIssue(rs.supplyShipmentId, now)
        do out.answered.%Push(answer)
    }
    set out.counts = {"missing": (out.missing.%Size()), "answered": (out.answered.%Size())}
    quit ..Reply(200, out)
}

/// The lines of a supply shipment: line, item, name, quantity.
ClassMethod Lines(ship As %String) As %DynamicArray [ Private ]
{
    set lines = []
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT l.uid, l.productId, %EXACT(p.name) AS name, l.quantityShipped, l.unitOfMeasure FROM SC_Data.SupplyShipmentLine l"
        _" LEFT JOIN SC_Data.Product p ON p.uid = l.productId WHERE l.supplyShipmentId = ? ORDER BY l.lineNumber", ship)
    while rs.%Next() { do lines.%Push({"lineId": (rs.uid), "item": (rs.productId), "name": (rs.name), "quantity": (+rs.quantityShipped), "uom": (rs.unitOfMeasure)}) }
    quit lines
}

/// The latest SupplierOwesDate issue of a truck as the door shows it: SCO status, asked, due, silent hours, with Sam.
ClassMethod DoorIssue(ship As %String, now As %String) As %DynamicObject [ Private ]
{
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 uid, status, severity, description, issueData, resolutionUser, resolutionNote, %ODBCOUT(closeTime) AS closeTime"
        _" FROM SC_Data.Issue WHERE triggerType = 'KPI' AND triggerObjectId = ? AND impactedObjectId = ? ORDER BY ID DESC", ##class(DockDoor.Supplier.Window).#KPI, ship)
    quit:'rs.%Next() ""
    set data = {}
    try { set data = {}.%FromJSON(rs.issueData) } catch {}
    set issue = {"uid": (rs.uid), "status": (rs.status), "severity": (rs.severity), "description": (rs.description),
        "askedAt": (data.askedAt), "answerDue": (data.answerDue), "withSam": (data.owner = "sam")}
    if (data.askedAt '= "") && ($zconvert(rs.status, "L") '= "closed") set issue.silentHours = ##class(DockDoor.Day).Hours(data.askedAt, now) \ 1
    if $zconvert(rs.status, "L") = "closed" set issue.closedBy = rs.resolutionUser, issue.closeTime = rs.closeTime, issue.note = rs.resolutionNote
    quit issue
}

/// The address of a supplier's page (the token from DockDoor.Setup.Suppliers).
ClassMethod SupplierPage(supplierId As %String) As %String [ Private ]
{
    set token = $get(^DockDoor("supplier", supplierId, "token"))
    quit $select(token '= "": "/dock-door/supplier.html?t="_token, 1: "")
}

/// GET /day — the warehouse clock and the recorded day.
ClassMethod DayNow() As %Status
{
    set recorded = 0, played = 0, t = ""
    for { set t = $order(^DockDoor("recorded", t)) quit:t=""  set n = "" for { set n = $order(^DockDoor("recorded", t, n)) quit:n=""  set recorded = recorded + 1, played = played + ''$data(^DockDoor("played", t, n)) } }
    quit ..Reply(200, {"now": (##class(DockDoor.Day).Now()), "live": (''$get(^DockDoor("clock", "live"))), "started": (''$data(^DockDoor("clock"))),
        "recordedEvents": (recorded), "played": (played), "waitingIssues": (..Count("waiting"))})
}

ClassMethod Count(node As %String) As %Integer [ Private ]
{
    set n = 0, k = ""
    for { set k = $order(^DockDoor(node, k)) quit:k=""  set n = n + 1 }
    quit n
}

/// POST /day/clock?to=... — the warehouse clock forward (DockDoor.Day.Advance).
ClassMethod DayClock() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Moving the warehouse clock needs the resource DockDoor_Run"})
    set out = ##class(DockDoor.Day).Advance($get(%request.Data("to", 1)))
    quit ..Reply($select(out.error '= "": 400, 1: 200), out)
}

/// POST /day/start-over — the day from 07:00 again (DockDoor.Day.Start).
ClassMethod DayStartOver() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Starting the day over needs the resource DockDoor_Run"})
    set out = ##class(DockDoor.Day).Start()
    quit ..Reply($select(out.error '= "": 400, 1: 200), out)
}

/// POST /day/recorded — replaces the recorded answers with the JSON array of the body, then the day from 07:00 again.
ClassMethod DayRecorded() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Changing the recorded day needs the resource DockDoor_Run"})
    try { set body = {}.%FromJSON(%request.Content) } catch { set body = "" }
    if '$isobject(body) || 'body.%IsA("%DynamicArray") quit ..Reply(400, {"reason": "badRequest", "error": "the body is a JSON array of answers: shipmentId, answeredAt, newDate"})
    set n = ##class(DockDoor.Day).Record(body)
    set out = ##class(DockDoor.Day).Start()
    set out.recorded = n
    quit ..Reply($select(out.error '= "": 400, 1: 200), out)
}

/// Exact percentage of a percentage KPI value (SCO rounds its "value" up): 100 * rawValue / baseValue.
ClassMethod Pct(v As %DynamicObject) As %Numeric [ Private ]
{
    quit:'$isobject(v) ""
    quit:'v.details.baseValue ""
    quit +$fnumber(100 * v.details.rawValue / v.details.baseValue, "", 2)
}

/// The values of an expanded percentage KPI with the exact percentage of each.
ClassMethod PctList(values As %DynamicArray) As %DynamicArray [ Private ]
{
    set out = []
    set iter = values.%GetIterator()
    while iter.%GetNext(, .v) { do out.%Push({"label": (v.label), "pct": (..Pct(v)), "part": (v.details.rawValue), "whole": (v.details.baseValue)}) }
    quit out
}

ClassMethod Reply(code As %Integer, body As %DynamicObject) As %Status
{
    set %response.Status = $case(code, 200: "200 OK", 400: "400 Bad Request", 403: "403 Forbidden", 404: "404 Not Found", 409: "409 Conflict", 429: "429 Too Many Requests", 503: "503 Service Unavailable", : "500 Internal Server Error")
    write body.%ToJSON()
    quit $$$OK
}

}
