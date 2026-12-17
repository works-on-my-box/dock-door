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
/// GET /door/today[?asOf=2026-12-11][&amp;at=09:00] — Sam's orders for today at the dock door (DockDoor.Door.Today).
/// GET /door/missing — the trucks that missed their delivery window and have not come: first those still missed on the
/// warehouse clock, then those whose supplier has answered (with the new date), each with its SCO issue, the state of
/// its process (asked when, answer due by when, handed to Sam when, called first when), the answer and the link of its
/// question on the supplier page; the lines Sam turned back at the door, each with its issue and link; and the answers
/// suppliers gave.
/// POST /door/missing/{shipmentId}/call-first — Sam calls the supplier of a missed truck first: the process of its
/// issue asks him again now, the answer due in two hours (the process setting CallFirstMinutes); a second call
/// changes nothing. 404 for a truck that has not missed its window, 409 when its issue is closed.
/// POST /door/missing/{shipmentId}/ask-again — Sam asks again the supplier of an issue the process handed to him:
/// asked now, the answer due SilentMinutes later, the issue no longer Sam's; an issue not with Sam changes nothing.
/// POST /door/rule {"callFirst": "floor" | "late"} — Sam's switch of the company's rule of whom to call first, the
/// setting CallFirstRule of the supplier process in the SCO production: the order of "Missing" and "Call first" on his
/// page and of GET /door/missing follow it. 400 another value; the start of the day sets it back to floor.
/// POST /door/line/{shipmentId}/order {"part": name or item, "order": "refuse_at_door" | "take"[, "lineId"]} — Sam's
/// order for a line of the truck from the supplier's notice, before the truck is unloaded; a refusal opens at once
/// the issue of the replacement date (DockDoor.Supplier.Ask.Order). lineId, when given, names the line instead of part.
/// GET /door/line/{shipmentId}/cost?part=name or item[&amp;lineId=] — the price of turning back that line at the door,
/// counted in SCO (DockDoor.Door.Cost): on paper and usable after today's trucks against the lower threshold, the
/// other trucks on the way with the item, the replacement not before asOf plus the supplier's lead time, the answer of
/// lots/next for the item and the task 4 KPI of stock that cannot ship if the line is taken; and Sam's order on it.
/// POST /demo/start-over — Sam's "Start over": the morning again, 09:00 and its own numbers, answered only once the
/// supplier process has caught up with the clock (DockDoor.Day.Settled), within START seconds; the gatekeeper of the
/// online demo calls it, with Sam's login, before it gives a seat to the next visitor. 503 when the morning is not
/// ready by then.
/// GET /day[?kpiSteps=0] — the warehouse clock, the recorded day and the settings of the supplier process (with kpiSteps,
/// the app's own KPI issue steps after that number, when each began and how long it waited). Needing the resource
/// DockDoor_Run (not Sam's): POST /day/clock?to=2026-12-11T09:30[&amp;door=1] — the clock forward, playing the recorded
/// answers up to that time; with door=1 also the door's records of the day (the arrivals and moves of
/// data/gate/day.json), else these are skipped; POST /day/start-over — the day from 09:00 again; POST /day/recorded — new recorded answers (a JSON
/// array), then the day from 09:00 again; POST /day/process?silentMinutes=1[&amp;callFirstMinutes=120] — the settings
/// of the supplier process in the production (for new questions; 1440 and 120 by default).
/// POST /gate/arrival {"shipmentId"[, "at"][, "lines"]} and POST /gate/move {"lotNumber"[, "to"][, "at"]} — the scans of
/// the dock door (DockDoor.Gate.Service, DockDoor.Gate.Receive): need the resource DockDoor_Gate (Sam, the scanner).
/// The scanner (role DockDoorScanner) may post these two and nothing else: any other path answers him 403.
/// POST /demo/seat {"seat", "seats", "leaseEndsInSeconds"} — on the online demo, the gatekeeper (gatekeeper/) tells the
/// instance which seat it is and when the visitor's lease ends: GET /door/today returns it as demo. Only with the header
/// X-DockDoor-Seat-Key equal to the variable DOCKDOOR_SEAT_KEY of the container (docker-compose.demo.yml); the gatekeeper
/// drops that header from visitors' requests and refuses them the path. Without the variable (a local install) 404.
/// GET /docs — this API in Swagger UI, with "Try it out", and GET /openapi.json — its OpenAPI description, both built
/// from this class when asked (DockDoor.REST.Docs); the same login and rights as the routes, none for the scanner.
Class DockDoor.Api.Rest Extends DockDoor.REST.Docs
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
<Route Url="/door/today" Method="GET" Call="DoorToday"/>
<Route Url="/door/missing" Method="GET" Call="Missing"/>
<Route Url="/door/missing/:shipmentId/call-first" Method="POST" Call="CallFirst"/>
<Route Url="/door/missing/:shipmentId/ask-again" Method="POST" Call="AskAgain"/>
<Route Url="/door/rule" Method="POST" Call="DoorRule"/>
<Route Url="/door/line/:shipmentId/order" Method="POST" Call="Order"/>
<Route Url="/door/line/:shipmentId/cost" Method="GET" Call="Cost"/>
<Route Url="/day" Method="GET" Call="DayNow"/>
<Route Url="/day/clock" Method="POST" Call="DayClock"/>
<Route Url="/day/start-over" Method="POST" Call="DayStartOver"/>
<Route Url="/day/recorded" Method="POST" Call="DayRecorded"/>
<Route Url="/day/process" Method="POST" Call="DayProcess"/>
<Route Url="/gate/arrival" Method="POST" Call="GateArrival"/>
<Route Url="/gate/move" Method="POST" Call="GateMove"/>
<Route Url="/demo/seat" Method="POST" Call="DemoSeat"/>
<Route Url="/demo/start-over" Method="POST" Call="DemoStartOver"/>
</Routes>
}

/// GET /lots/next?item=PART003[&amp;asOf=2026-12-11][&amp;minDays=21][&amp;location=LOC-WARE-001] — the in-stock lot
/// (quantity above 0) of the item that expires next: lots that expire before <var>asOf</var> (expired) or before
/// <var>asOf</var> + <var>minDays</var> days, 00:00 (too soon to ship) are skipped and counted; of the rest the earliest
/// expiration wins, equal ones by the smaller lot id. <var>asOf</var> defaults to the app's asOf (DockDoor.AsOf: Friday
/// 2026-12-11, the contest snapshot). Errors: 400 bad or missing parameter, 404 with reason unknownItem or noLotToShip.
ClassMethod NextLot() As %Status
{
    set result = ..NextLotAnswer($get(%request.Data("item", 1)), $get(%request.Data("asOf", 1), ##class(DockDoor.AsOf).Date()),
        $get(%request.Data("minDays", 1), ..#MINDAYS), $get(%request.Data("location", 1)))
    quit ..Reply(result.code, result.body)
}

/// The answer of GET /lots/next for these parameters as {code, body}: the same answer for the REST route and for the
/// price of turning back a line at the door (DockDoor.Door.Cost).
ClassMethod NextLotAnswer(item As %String, asOf As %String, minDays As %String, location As %String = "") As %DynamicObject
{
    if item = "" quit {"code": 400, "body": {"reason": "badRequest", "error": "item is required, e.g. /lots/next?item=PART003"}}
    set asOfH = $select(asOf ? 4N1"-"2N1"-"2N: $zdateh(asOf, 3, , , , , , , -1), 1: -1)
    if asOfH = -1 quit {"code": 400, "body": {"reason": "badRequest", "error": "asOf must be a date like 2026-12-11"}}
    if minDays '? 1.4N quit {"code": 400, "body": {"reason": "badRequest", "error": "minDays must be a whole number of days, e.g. 21"}}

    // the item as the SCO product master spells it
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT %EXACT(uid) AS uid FROM SC_Data.Product WHERE uid = ?", item)
    if 'rs.%Next() quit {"code": 404, "body": {"reason": "unknownItem", "error": ("No item "_item_" in the SCO product master"), "item": (item)}}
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
    if rs.%SQLCODE < 0 quit {"code": 500, "body": {"error": (rs.%Message)}}
    do rs.%Next()
    set skipped = {"expired": (+rs.expired), "tooSoonToShip": (+rs.tooSoon)}

    set answer = {"item": (item), "asOf": ($zdate(asOfH, 3)), "minDays": (+minDays), "shipByCutoff": ($piece(cutoff, " ")), "skippedLots": (skipped)}
    set args = args + 1, args(args) = cutoff
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 %EXACT(uid) AS uid, siteLocationId, quantity, quantityUom, expirationDate"
        _where_" AND expirationDate >= ? ORDER BY expirationDate, %EXACT(uid)", args...)
    if rs.%SQLCODE < 0 quit {"code": 500, "body": {"error": (rs.%Message)}}
    if 'rs.%Next() {
        set answer.reason = "noLotToShip"
        set answer.error = "No in-stock lot of "_item_" expires on or after "_answer.shipByCutoff_" (asOf + minDays days)"
        quit {"code": 404, "body": (answer)}
    }
    set answer.lot = {"lotId": (rs.uid), "location": (rs.siteLocationId), "quantity": (+rs.quantity), "uom": (rs.quantityUom), "expirationDate": (rs.expirationDate)}
    quit {"code": 200, "body": (answer)}
}

/// POST /humidity/run[?replay=sample|dry|dataset] — the humidity feed now. With replay, the forecast it names (a sample
/// storm, the same days dry, or the forecast of the dataset) becomes the feed's source, asked over HTTP when the service
/// has a WeatherUrl (the service weather of docker-compose.yml: /sample/v1/forecast, /dry/v1/forecast, the WeatherUrl
/// itself), else read from the saved answer files, for the days around asOf. Without replay, one run of the live
/// Open-Meteo forecast of today: the source stays, and the hourly service asks the source again. Returns the result,
/// the source, the WeatherUrl, the open humidity issues (one per very damp forecast day, raised by the SCO KPI issue
/// step), kpiStep (when the cube builds and the KPI issue step began, the seconds waited outside the moment of SCO's own
/// step and its task, and how it found the task: DockDoor.ScoMinute) and the state and last run of the feed's host in
/// the SCO production.
ClassMethod RunHumidity() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Running the humidity feed needs the resource DockDoor_Run (superuser has it; Sam reads only)"})
    set replay = $get(%request.Data("replay", 1))
    if (replay '= "") && '$listfind($lb("sample", "dry", "dataset"), replay) quit ..Reply(400, {"reason": "badRequest", "error": "replay is sample, dry or dataset"})
    if replay '= "" set ^DockDoor("weatherReplay") = $case(replay, "dataset": "", : replay)
    try {
        set result = ##class(DockDoor.Humidity.Feed).Run(, replay = "", , .step)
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
    // when the cube builds and the KPI issue step of the run began, and the seconds it waited for SCO's own step
    if $isobject($get(step)) set out.kpiStep = step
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
    // the IRIS BI dashboard opens behind the IRIS sign-in; a seat of the online demo does not let that out (its
    // gatekeeper passes only the page and the API), so there the link is null
    set out.irisBiDashboard = "/csp/dock-door/_DeepSee.UserPortal.DashboardViewer.zen?DASHBOARD=Dock%20Door/Warehouse.dashboard"
    if $system.Util.GetEnviron("DOCKDOOR_SEAT_KEY") '= "" do out.%Set("irisBiDashboard", "", "null")
    // the data loaded: files, records and rejected rows (the answer of the loader, kept by DockDoor.Setup)
    set loaded = {}.%FromJSON($get(^DockDoor("loaded"), "{}"))
    set data = {"files": 0, "records": 0, "rejected": 0}
    set iter = loaded.%GetIterator()
    while iter.%GetNext(, .t) { set data.files = data.files + 1, data.records = data.records + t.loaded, data.rejected = data.rejected + t.rejected }
    set out.data = data
    quit ..Reply(200, out)
}

/// GET /door/missing — the trucks in transit that missed their window on the warehouse clock, with their SCO issues,
/// the state of each process and the link of each question; the lines Sam turned back; the answers of suppliers.
ClassMethod Missing() As %Status
{
    set w = "DockDoor.Supplier.Window", ask = "DockDoor.Supplier.Ask", now = ##class(DockDoor.Day).Now(), today = $piece(now, " ")
    set out = {"now": (now), "missing": [], "refused": [], "answered": []}, seen = {}
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, supplierId, %ODBCOUT(committedTimeOfArrival) AS committed, %ODBCOUT(estimatedTimeOfArrival) AS eta"
        _" FROM SC_Data.SupplyShipment WHERE actualTimeOfArrival IS NULL ORDER BY committedTimeOfArrival, supplierId, uid")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        continue:($classmethod(w, "State", rs.uid, rs.supplierId, rs.committed) '= "Missed")
        set end = $classmethod(w, "End", rs.uid, rs.supplierId, rs.committed), issue = ..DoorIssue(rs.uid, now)
        set truck = {"shipmentId": (rs.uid), "supplierId": (rs.supplierId), "supplier": ($classmethod(w, "SupplierName", rs.supplierId)),
            "promised": ($classmethod(w, "Promise", rs.uid, rs.committed)), "windowEnd": (end), "daysMissed": ($zdateh(today, 3) - $zdateh(end, 3)),
            "eta": (rs.eta), "lines": (..Lines(rs.uid)), "issue": (issue)}
        set truck.process = $select($isobject(issue): $classmethod(ask, "Process", issue.uid), 1: "")
        set truck.supplierPage = $select($isobject(issue): $classmethod(ask, "Page", issue.uid), 1: "")
        do truck.%Set("answer", "", "null")
        do out.missing.%Push(truck), seen.%Set(rs.uid, 1)
    }
    // these in the order of Sam's page, by the company's rule of whom to call first (the rank of GET /door/today)
    try {
        set rank = {}, iter = {}.%FromJSON(##class(DockDoor.Door.Today).Json(today)).missing.%GetIterator()
        while iter.%GetNext(, .m) { do rank.%Set(m.shipmentId, m.rank) }
        set iter = out.missing.%GetIterator(), sorted = []
        while iter.%GetNext(.i, .x) { set order($select(rank.%IsDefined(x.shipmentId): rank.%Get(x.shipmentId), 1: 1000 + i), i) = x }
        set r = ""
        for { set r = $order(order(r)) quit:r=""  set i = "" for { set i = $order(order(r, i), 1, x) quit:i=""  do sorted.%Push(x) } }
        set out.missing = sorted
    } catch {}
    // then the trucks whose supplier has answered and that have not come: the answer moved their window, so they are
    // missed no more, but they still owe the door a truck; in the order of the answers
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT a.supplyShipmentId, a.issueId, a.answeredBy, %ODBCOUT(a.answeredAt) AS answeredAt, %ODBCOUT(a.newEta) AS newEta,"
        _" s.supplierId, %ODBCOUT(s.estimatedTimeOfArrival) AS eta FROM SC_Data.SupplierAnswer a JOIN SC_Data.SupplyShipment s ON s.uid = a.supplyShipmentId"
        _" WHERE (a.reason IS NULL OR a.reason <> 'refused line') AND a.issueId IS NOT NULL AND s.actualTimeOfArrival IS NULL ORDER BY a.answeredAt DESC, a.ID DESC")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    // the latest answer of each truck (the query runs from the latest), pushed below in the order of the answers
    set answered = []
    while rs.%Next() {
        continue:seen.%IsDefined(rs.supplyShipmentId)
        do seen.%Set(rs.supplyShipmentId, 1)
        set issue = ..DoorIssue(rs.supplyShipmentId, now), data = {}
        if $isobject(issue) set data = ##class(DockDoor.Supplier.Ask).Data(##class(SC.Data.Issue).%OpenId(##class(DockDoor.Supplier.Ask).IssueId(issue.uid), 0))
        set truck = {"shipmentId": (rs.supplyShipmentId), "supplierId": (rs.supplierId), "supplier": ($classmethod(w, "SupplierName", rs.supplierId)),
            "promised": (data.promised), "windowEnd": (data.windowEnd), "daysMissed": ($select(data.windowEnd '= "": $zdateh(today, 3) - $zdateh(data.windowEnd, 3), 1: "")),
            "eta": (rs.eta), "lines": (..Lines(rs.supplyShipmentId)), "issue": (issue)}
        set truck.process = $select($isobject(issue): $classmethod(ask, "Process", issue.uid), 1: "")
        set truck.supplierPage = $select($isobject(issue): $classmethod(ask, "Page", issue.uid), 1: "")
        set truck.answer = {"newDate": ($piece(rs.newEta, " ")), "by": (rs.answeredBy), "at": (rs.answeredAt)}
        do answered.%Push(truck)
    }
    for i = answered.%Size() - 1:-1:0 { do out.missing.%Push(answered.%Get(i)) }
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT ID FROM SC_Data.DoorOrder WHERE samOrder = 'refuse_at_door' ORDER BY orderedAt, ID")
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    while rs.%Next() {
        do out.refused.%Push($classmethod(ask, "OrderBody", ##class(SC.Data.DoorOrder).%OpenId(rs.ID, 0), 0))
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
    set out.counts = {"missing": (out.missing.%Size()), "refused": (out.refused.%Size()), "answered": (out.answered.%Size())}
    quit ..Reply(200, out)
}

/// POST /door/missing/{shipmentId}/call-first — Sam calls the supplier of a missed truck first. The process of the
/// truck's issue asks again now (outcome call_first of DockDoor.Supplier.Ask.Outcome, then Ask.CallFirst): the answer
/// due CallFirstMinutes later, the mark and the time in the issue. Answers once the issue has them (202 if the process
/// has not written them within 5 s); a second call changes nothing (changed false).
ClassMethod CallFirst(shipmentId As %String) As %Status
{
    quit ..AskNow(shipmentId, "callFirst")
}

/// POST /door/missing/{shipmentId}/ask-again — Sam asks again the supplier of an issue the process handed to him
/// (outcome ask_again, then DockDoor.Supplier.Ask.AskAgain): asked now, the answer due SilentMinutes later, the issue
/// no longer his. An issue that is not Sam's changes nothing (changed false).
ClassMethod AskAgain(shipmentId As %String) As %Status
{
    quit ..AskNow(shipmentId, "askAgain")
}

/// POST /door/rule {"callFirst": "floor" | "late"} — Sam switches the company's rule of whom to call first: the setting
/// CallFirstRule of the supplier process. It is written in the SCO production, through the gate as the scans are
/// (DockDoor.Gate.Receive): Sam himself gets no right to the production. Answers the settings of the process.
ClassMethod DoorRule() As %Status
{
    set body = ""
    try { set body = {}.%FromJSON(%request.Content) } catch {}
    set rule = $select($isobject(body) && body.%IsA("%DynamicObject"): body.callFirst, 1: "")
    if (rule '= "floor") && (rule '= "late") quit ..Reply(400, {"reason": "badRequest", "error": "callFirst is floor or late"})
    set result = ##class(DockDoor.Gate.Service).Send("rule", {"callFirst": (rule)}, $username)
    quit ..Reply(result.code, result.body)
}

/// Sam's call first (callFirst) or ask again (askAgain) on the latest issue of a missed truck: the request is left for
/// the process of the issue, which the operation Wait wakes; the answer comes once the process has written it.
ClassMethod AskNow(shipmentId As %String, kind As %String) As %Status [ Private ]
{
    set ask = "DockDoor.Supplier.Ask"
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 uid, status FROM SC_Data.Issue WHERE triggerType = 'KPI' AND triggerObjectId = ? AND impactedObjectId = ? ORDER BY ID DESC",
        ##class(DockDoor.Supplier.Window).#KPI, shipmentId)
    if rs.%SQLCODE < 0 quit ..Reply(500, {"error": (rs.%Message)})
    if 'rs.%Next() quit ..Reply(404, {"reason": "notMissing", "error": "This truck has not missed its window: the warehouse has no question to its supplier"})
    set uid = rs.uid, p = $classmethod(ask, "Process", uid)
    set out = {"shipmentId": (shipmentId), "issue": (uid), "changed": false, "process": (p), "supplierPage": ($classmethod(ask, "Page", uid))}
    if $zconvert(rs.status, "L") = "closed" set out.reason = "closed", out.error = "The issue of this truck is closed" quit ..Reply(409, out)
    // nothing to do: called first already; not Sam's, so not to be asked again
    if kind = "callFirst" { quit:(p.calledFirstAt '= "") ..Reply(200, out) }
    else { quit:(p.state '= "with_sam") ..Reply(200, out) }
    lock +^DockDoor(kind, uid):5
    if '$data(^DockDoor(kind, uid)) set ^DockDoor(kind, uid) = $lb(##class(DockDoor.Day).Now(), $username), out.changed = 1
    lock -^DockDoor(kind, uid)
    do ##class(DockDoor.Supplier.Service).Check(0, kind_" "_uid)
    // the process takes the request (and removes it) and writes the new ask and its due time within tenths of a second
    for i = 1:1:100 { quit:'$data(^DockDoor(kind, uid))  hang 0.05 }
    set done = '$data(^DockDoor(kind, uid))
    set out.process = $classmethod(ask, "Process", uid)
    do out.%Set("changed", out.changed, "boolean")
    quit ..Reply($select(done: 200, 1: 202), out)
}

/// POST /door/line/{shipmentId}/order {"part": name or item, "order": "refuse_at_door" | "take"[, "lineId"]} — Sam's
/// order for a line of the truck (DockDoor.Supplier.Ask.Order): the line is the one with lineId, else the one of the
/// item part (its SCO product id or name). After a refusal it answers once the process has asked the supplier (the
/// link and the due time are in the answer; up to 10 s, then the answer has the process state "opened").
ClassMethod Order(shipmentId As %String) As %Status
{
    set body = ""
    try { set body = {}.%FromJSON(%request.Content) } catch {}
    if '$isobject(body) || 'body.%IsA("%DynamicObject") quit ..Reply(400, {"reason": "badRequest", "error": "the body is JSON with the part and the order, refuse_at_door or take"})
    set error = ..FindLine(shipmentId, body.part, body.lineId, .lineId)
    if $isobject(error) quit ..Reply(error.code, error.body)
    set result = ##class(DockDoor.Supplier.Ask).Order(lineId, body.order, $username)
    if (result.code = 200) && (result.body.issue '= "") && result.body.changed {
        for i = 1:1:200 { quit:(##class(DockDoor.Supplier.Ask).Process(result.body.issue).askedAt '= "")  hang 0.05 }
        set oid = "", orderId = result.body.orderId
        &sql(SELECT ID INTO :oid FROM SC_Data.DoorOrder WHERE uid = :orderId)
        if SQLCODE = 0 set result.body = ##class(DockDoor.Supplier.Ask).OrderBody(##class(SC.Data.DoorOrder).%OpenId(oid, 0), 1)
    }
    if result.body.%IsDefined("changed") do result.body.%Set("changed", result.body.changed, "boolean")
    quit ..Reply(result.code, result.body)
}

/// GET /door/line/{shipmentId}/cost?part=name or item[&amp;lineId=] — the price of turning back the line at the door,
/// counted in SCO by DockDoor.Door.Cost, with Sam's order on it. 400 without part and lineId, or two lines of the part;
/// 404 no such line.
ClassMethod Cost(shipmentId As %String) As %Status
{
    set part = $get(%request.Data("part", 1)), line = $get(%request.Data("lineId", 1))
    if (part = "") && (line = "") quit ..Reply(400, {"reason": "badRequest", "error": "part (its name or SCO item id) or lineId is required, e.g. ?part=PART001"})
    set error = ..FindLine(shipmentId, part, line, .lineId)
    if $isobject(error) quit ..Reply(error.code, error.body)
    set json = "", err = ""
    try {
        set json = ##class(DockDoor.Door.Cost).Json(lineId, ..#MINDAYS)
    } catch ex {
        set err = ex.DisplayString()
    }
    if err '= "" quit ..Reply(500, {"error": (err)})
    write json
    quit $$$OK
}

/// The line of a truck named by <var>lineId</var>, else by its item <var>part</var> (SCO product id or name):
/// "" and <var>lineId</var> set, or the error as {code, body} (404 no such line, 400 two lines of the part).
ClassMethod FindLine(shipmentId As %String, part As %String, line As %String, Output lineId As %String) As %DynamicObject [ Private ]
{
    set sql = "SELECT l.uid FROM SC_Data.SupplyShipmentLine l LEFT JOIN SC_Data.Product p ON p.uid = l.productId WHERE l.supplyShipmentId = ?"
    if line '= "" {
        set rs = ##class(%SQL.Statement).%ExecDirect(, sql_" AND l.uid = ?", shipmentId, line)
    } else {
        set rs = ##class(%SQL.Statement).%ExecDirect(, sql_" AND (l.productId = ? OR %EXACT(p.name) = ?)", shipmentId, part, part)
    }
    if rs.%SQLCODE < 0 quit {"code": 500, "body": {"error": (rs.%Message)}}
    set lineId = "", n = 0
    while rs.%Next() { set lineId = rs.uid, n = n + 1 }
    if n = 0 quit {"code": 404, "body": {"reason": "unknownLine", "error": "No line of this truck with this part (or lineId)"}}
    if n > 1 quit {"code": 400, "body": {"reason": "lineIdNeeded", "error": "The truck has more than one line of this part: give lineId"}}
    quit ""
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
    // an issue the SCO KPI issue step has just opened has no issueData until its process asks
    set data = {}
    try { if rs.issueData '= "" set data = {}.%FromJSON(rs.issueData) } catch {}
    set issue = {"uid": (rs.uid), "status": (rs.status), "severity": (rs.severity), "description": (rs.description),
        "askedAt": (data.askedAt), "answerDue": (data.answerDue), "withSam": (data.owner = "sam")}
    if (data.askedAt '= "") && ($zconvert(rs.status, "L") '= "closed") set issue.silentHours = ##class(DockDoor.Day).Hours(data.askedAt, now) \ 1
    if $zconvert(rs.status, "L") = "closed" set issue.closedBy = rs.resolutionUser, issue.closeTime = rs.closeTime, issue.note = rs.resolutionNote
    quit issue
}

/// GET /day[?kpiSteps=0] — the warehouse clock, the recorded day and the settings of the supplier process; with
/// kpiSteps, the app's own KPI issue steps kept (the last 2000) after that number.
ClassMethod DayNow() As %Status
{
    set recorded = 0, played = 0, t = ""
    for { set t = $order(^DockDoor("recorded", t)) quit:t=""  set n = "" for { set n = $order(^DockDoor("recorded", t, n)) quit:n=""  set recorded = recorded + 1, played = played + ''$data(^DockDoor("played", t, n)) } }
    set out = {"now": (##class(DockDoor.Day).Now()), "live": (''$get(^DockDoor("clock", "live"))), "started": (''$data(^DockDoor("clock"))),
        "recordedEvents": (recorded), "played": (played), "waitingIssues": (..Count("waiting")), "process": (##class(DockDoor.Setup).ProcessSettings())}
    // ?kpiSteps=n: the app's own KPI issue steps after number n, with when each began, how long it waited and how it
    // found SCO's task (DockDoor.ScoMinute)
    set from = $get(%request.Data("kpiSteps", 1))
    if from ? 1.10N set out.kpiSteps = ##class(DockDoor.ScoMinute).Steps(from)
    quit ..Reply(200, out)
}

/// POST /day/process[?silentMinutes=1][&amp;callFirstMinutes=120] — the settings of the supplier process in the production.
ClassMethod DayProcess() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Changing the supplier process needs the resource DockDoor_Run"})
    set silent = $get(%request.Data("silentMinutes", 1)), call = $get(%request.Data("callFirstMinutes", 1))
    if ((silent '= "") && ((silent '? 1.5N) || (silent < 1))) || ((call '= "") && ((call '? 1.5N) || (call < 1))) {
        quit ..Reply(400, {"reason": "badRequest", "error": "silentMinutes and callFirstMinutes are whole minutes, 1 or more"})
    }
    set out = ##class(DockDoor.Setup).ProcessSettings(silent, call)
    quit ..Reply($select(out.error '= "": 500, 1: 200), out)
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
    set door = $get(%request.Data("door", 1), 0)
    if (door '= 0) && (door '= 1) quit ..Reply(400, {"reason": "badRequest", "error": "door is 0 (the recorded answers only) or 1 (the door's records of the day too)"})
    set out = ##class(DockDoor.Day).Advance($get(%request.Data("to", 1)), "", door)
    quit ..Reply($select(out.error '= "": 400, 1: 200), out)
}

/// The longest POST /demo/start-over waits for the supplier process to catch up, in seconds.
Parameter START = 40;

/// POST /demo/start-over — the morning again for Sam: the day from 09:00 (DockDoor.Day.Start, in the production through
/// the gate, one at a time with the scans), then back once the supplier process has caught up with the clock
/// (DockDoor.Day.Settled): {now, seconds, ..., kpiStep}. 503 when it has not within START seconds.
ClassMethod DemoStartOver() As %Status
{
    set t0 = $zhorolog
    set result = ##class(DockDoor.Gate.Service).Send("start-over", {}, $username)
    if result.code '= 200 quit ..Reply(result.code, result.body)
    set settled = 0
    for {
        set settled = ##class(DockDoor.Day).Settled()
        quit:settled||(($zhorolog - t0) > ..#START)
        hang 0.1
    }
    set out = {"now": (##class(DockDoor.Day).Now()), "settled": (settled), "seconds": (+$fnumber($zhorolog - t0, "", 2)),
        "undone": (result.body.undone), "played": (result.body.played.%Size())}
    do out.%Set("settled", settled, "boolean")
    // when the reading of the windows of the start began, the seconds it waited for SCO's own step and its task
    // (DockDoor.ScoMinute)
    if $isobject(result.body.refresh) set out.kpiStep = result.body.refresh.kpiStep
    if 'settled set out.error = "The supplier process has not caught up with the clock in "_..#START_" s"
    quit ..Reply($select(settled: 200, 1: 503), out)
}

/// POST /day/start-over — the day from 09:00 again (DockDoor.Day.Start).
ClassMethod DayStartOver() As %Status
{
    if '$system.Security.Check("DockDoor_Run", "USE") quit ..Reply(403, {"error": "Starting the day over needs the resource DockDoor_Run"})
    set out = ##class(DockDoor.Day).Start()
    quit ..Reply($select(out.error '= "": 400, 1: 200), out)
}

/// POST /day/recorded — replaces the recorded answers with the JSON array of the body, then the day from 09:00 again.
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

/// GET /door/today[?asOf=2026-12-11][&amp;at=09:00] — Sam's orders for today at the dock door, the answer of the page
/// /dock-door/ (DockDoor.Door.Today): under the floor, what needs Sam, overnight, due today, missing in the order to
/// call them, the air, the scanner lane. The door shows its own clock (DockDoor.Day): the questions and orders are
/// those of SCO now, so asOf and at, when given, are the day and the time of that clock (another one: 400 notTheClock;
/// the clock moves with POST /day/clock).
ClassMethod DoorToday() As %Status
{
    set now = ##class(DockDoor.Day).Now()
    set asOf = $get(%request.Data("asOf", 1), $piece(now, " "))
    set asOfH = $select(asOf ? 4N1"-"2N1"-"2N: $zdateh(asOf, 3, , , , , , , -1), 1: -1)
    if asOfH = -1 quit ..Reply(400, {"reason": "badRequest", "error": "asOf must be a date like 2026-12-11"})
    set at = $get(%request.Data("at", 1))
    if (at '= "") && ((at '? 2N1":"2N) || (+$piece(at, ":") > 23) || (+$piece(at, ":", 2) > 59)) quit ..Reply(400, {"reason": "badRequest", "error": "at must be a time like 09:00"})
    if ($zdate(asOfH, 3) '= $piece(now, " ")) || ((at '= "") && (at '= $extract($piece(now, " ", 2), 1, 5))) {
        quit ..Reply(400, {"reason": "notTheClock", "error": ("The door shows the warehouse clock, "_$extract(now, 1, 16)_"; it moves with POST /day/clock"), "clock": (now)})
    }
    set json = "", err = ""
    try {
        set json = ##class(DockDoor.Door.Today).Json($zdate(asOfH, 3))
    } catch ex {
        set err = ex.DisplayString()
    }
    if err '= "" quit ..Reply(500, {"error": (err)})
    write json
    quit $$$OK
}

/// POST /gate/arrival {"shipmentId"[, "at": "2026-12-11 09:40"][, "lines": [{"lineNumber", "lotNumber", "labelDate", "zone"}]]}
/// — a truck at the dock door (DockDoor.Gate.Receive.Arrival): its arrival, lots and receipts in SCO, with what SCO
/// answers before and after, the usable stock of its items against the lower threshold, the supplier's on-time count of
/// task 1 before and after. The same arrival again changes nothing (changed false). 404 unknown truck, 409 delivered
/// before the door's day.
ClassMethod GateArrival() As %Status
{
    quit ..Gate("arrival")
}

/// POST /gate/move {"lotNumber"[, "to": "dock" | "dry" | "main"][, "at"]} — a lot the door received moved to another
/// zone (DockDoor.Gate.Receive.Move): its location number in SCO, before and after. 404 a lot the door did not receive.
ClassMethod GateMove() As %Status
{
    quit ..Gate("move")
}

ClassMethod Gate(kind As %String) As %Status [ Private ]
{
    set body = ""
    try { set body = {}.%FromJSON(%request.Content) } catch {}
    if '$isobject(body) || 'body.%IsA("%DynamicObject") quit ..Reply(400, {"reason": "badRequest", "error": "the body is a JSON object"})
    set result = ##class(DockDoor.Gate.Service).Send(kind, body, $username)
    quit ..Reply(result.code, result.body)
}

/// POST /demo/seat {"seat": 1, "seats": 2, "leaseEndsInSeconds": 1200} — the seat of the online demo, from its
/// gatekeeper: ^DockDoor("demo") (JSON: seat, seats and leaseEndsAt, seconds since 1970 by this server's clock), which
/// DockDoor.Door.Today returns as demo with the seconds left. 404 without DOCKDOOR_SEAT_KEY, 403 without its header.
ClassMethod DemoSeat() As %Status
{
    set key = $system.Util.GetEnviron("DOCKDOOR_SEAT_KEY")
    if key = "" quit ..Reply(404, {"reason": "notADemoSeat", "error": "This instance is not a seat of the online demo"})
    if %request.GetCgiEnv("HTTP_X_DOCKDOOR_SEAT_KEY") '= key quit ..Reply(403, {"error": "Only the gatekeeper of the online demo tells a seat its number"})
    set body = ""
    try { set body = {}.%FromJSON(%request.Content) } catch {}
    if '$isobject(body) || 'body.%IsA("%DynamicObject") quit ..Reply(400, {"reason": "badRequest", "error": "the body is a JSON object: seat, seats, leaseEndsInSeconds"})
    set seat = body.seat, seats = body.seats, ends = body.leaseEndsInSeconds
    if (seat '? 1N) || (seats '? 1N) || (seat < 1) || (seat > seats) || (ends '? 1.6N) {
        quit ..Reply(400, {"reason": "badRequest", "error": "seat and seats are whole numbers with 1 <= seat <= seats, leaseEndsInSeconds whole seconds"})
    }
    set z = $ztimestamp, now = (($piece(z, ",") - 47117) * 86400) + ($piece(z, ",", 2) \ 1)
    set ^DockDoor("demo") = {"seat": (+seat), "seats": (+seats), "leaseEndsAt": (now + ends)}.%ToJSON()
    quit ..Reply(200, {"seat": (+seat), "seats": (+seats), "leaseEndsInSeconds": (+ends)})
}

/// The scans of the door need the resource DockDoor_Gate; the scanner (role DockDoorScanner) gets 403 on every other
/// path of the API.
ClassMethod OnPreDispatch(pUrl As %String, pMethod As %String, ByRef pContinue As %Boolean) As %Status
{
    set gate = ($extract(pUrl, 1, 6) = "/gate/")
    if gate && '$system.Security.Check("DockDoor_Gate", "USE") {
        set pContinue = 0
        quit ..Reply(403, {"error": "The scans of the door need the resource DockDoor_Gate"})
    }
    set roles = $listfromstring($roles)
    if 'gate && $listfind(roles, "DockDoorScanner") && '$listfind(roles, "%All") {
        set pContinue = 0
        quit ..Reply(403, {"error": "The scanner may post arrivals and moves only: POST /gate/arrival, POST /gate/move"})
    }
    quit ##super(pUrl, pMethod, .pContinue)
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
    set %response.Status = $case(code, 200: "200 OK", 202: "202 Accepted", 400: "400 Bad Request", 403: "403 Forbidden", 404: "404 Not Found", 409: "409 Conflict", 429: "429 Too Many Requests", 503: "503 Service Unavailable", : "500 Internal Server Error")
    write body.%ToJSON()
    quit $$$OK
}

}
