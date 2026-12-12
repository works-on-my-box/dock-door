/// Business operation in the SCO production where the scans of the dock door become facts of SCO (the service
/// DockDoor.Gate.Service hands them over). An arrival: the supply shipment gets its actual time of arrival and the
/// status Delivered, each line becomes a lot of the SCO product inventory with its lot number, zone (location number)
/// and the expiration date of its label, and a DoorReceipt keeps the line as the door received it; a line Sam turned
/// back at the door by his order (DoorOrder refuse_at_door) becomes no lot, its receipt says so. The SCO cubes of the
/// supply shipments and of the stock and the cube of task 1 are synchronized at once, so the supplier's on-time count
/// changes within seconds; the door issue of a truck that missed its window is closed by the arrival ("Closed by
/// arrival", resolution bpl) and its process (DockDoor.Supplier.AskProcess) ends with that outcome. A move: the lot's
/// location number changes in SCO, a DoorMove keeps the scan.
/// What the scanner reads (the time, lot numbers, label dates, zones) comes in the scan, else from the door's records
/// for the day (data/gate/day.json: the arrivals, the moves and the supplier notices of the trucks in transit), else
/// from the rules of those records. The zone of a line is the forecast's (DockDoor.Gate.Damp: soft goods to the dry
/// room when the air is damp from that hour on, "damp from 10:00"), but for the scan's own and the one recorded lot put
/// by the door; a lot of soft goods by the door in damp air opens its issue, its move out closes it. Every write goes
/// through the SCO data model API, the same code as its REST routes; the answer of a scan carries what SCO itself
/// answers for the shipment, the lots and the issue before and after.
Class DockDoor.Gate.Receive Extends Ens.BusinessOperation
{

Parameter INVOCATION = "Queue";

/// The outcome of a line Sam turned back at the door.
Parameter TURNEDBACK = "turned back by Sam's order";

/// The zones of the door (data/gate/day.json): by the door, the dry room, the main floor.
Parameter ZONES = "dock,dry,main";

Method OnEvent(request As DockDoor.Gate.EventRequest, Output response As DockDoor.Gate.EventResponse) As %Status
{
    set response = ##class(DockDoor.Gate.EventResponse).%New()
    // the recorded day played from here goes straight to Arrival and Move (DockDoor.Day.PlayDoor), not to this queue
    new %DockDoorGate
    set %DockDoorGate = 1
    try {
        set body = {}.%FromJSON(request.body)
        if request.kind = "arrival" {
            set result = ..Arrival(body, request.by)
        } elseif request.kind = "move" {
            set result = ..Move(body, request.by)
        } elseif request.kind = "start-over" {
            // the day again, one at a time with the scans and in the production (POST /demo/start-over, Sam's login)
            set out = ##class(DockDoor.Day).Start()
            set result = {"code": ($select(out.error '= "": 409, 1: 200)), "body": (out)}
        } elseif request.kind = "rule" {
            // Sam's switch of the company's rule of whom to call first, in the production (POST /door/rule)
            set out = ##class(DockDoor.Setup).ProcessSettings("", "", body.callFirst)
            set result = {"code": ($select(out.error '= "": 500, 1: 200)), "body": (out)}
        } else {
            set result = ..Error(400, "badRequest", "A scan is an arrival or a move")
        }
    } catch ex {
        set result = {"code": 500, "body": {"error": (ex.DisplayString())}}
    }
    set response.code = result.code, response.body = result.body.%ToJSON()
    quit $$$OK
}

/// A truck at the door: {shipmentId[, at: YYYY-MM-DD HH:MM][, lines: [{lineNumber or lineId, lotNumber, labelDate,
/// zone}]]}. Returns {code, body}: 200 (the same arrival again: the answer of the first, changed false), 400, 404 (no
/// such truck), 409 (delivered before the door's day).
ClassMethod Arrival(body As %DynamicObject, by As %String) As %DynamicObject
{
    set ship = body.shipmentId
    if (ship = "") || ($length(ship) > 64) quit ..Error(400, "badRequest", "shipmentId is required")
    set id = "", sup = "", status = "", arrived = "", site = ""
    &sql(SELECT ID, supplierId, status, %ODBCOUT(actualTimeOfArrival), destinationLocationId
         INTO :id, :sup, :status, :arrived, :site FROM SC_Data.SupplyShipment WHERE uid = :ship)
    if SQLCODE '= 0 quit ..Error(404, "unknownTruck", "No supply shipment with this id")
    if $data(^DockDoor("gate", "arrival", ship), first) {
        set out = {}.%FromJSON(first)
        do out.%Set("changed", 0, "boolean")
        quit {"code": 200, "body": (out)}
    }
    if arrived '= "" quit ..Error(409, "delivered", "This truck was delivered on "_arrived_", before the day of the door")
    set day = ..Records(), recorded = ..Find(day.arrivals, "shipmentId", ship), notice = ..Find(day.notices, "shipmentId", ship)
    if body.at '= "" {
        set at = ##class(DockDoor.Day).Parse(body.at)
        if at = "" quit ..Error(400, "badRequest", "at must be a time like 2026-12-11 09:40")
        // a time of the day of the warehouse clock only: a scan of a later day would move the clock out of the day
        if ..OtherDay(at) quit ..Error(400, "badRequest", "at must be a time of the warehouse day, "_$piece(##class(DockDoor.Day).Now(), " "))
    } else {
        set at = $select($isobject(recorded): recorded.at, 1: ##class(DockDoor.Day).Now())
    }
    set given = $select($isobject(body.lines) && body.lines.%IsA("%DynamicArray"): body.lines, 1: [])

    // the lines as the scanner reads them
    set lines = [], asOf = ##class(DockDoor.AsOf).Date()
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT l.uid, l.lineNumber, l.productId, l.quantityShipped, l.unitOfMeasure, %EXACT(p.name) AS name"
        _" FROM SC_Data.SupplyShipmentLine l LEFT JOIN SC_Data.Product p ON p.uid = l.productId WHERE l.supplyShipmentId = ? ORDER BY l.lineNumber", ship)
    if rs.%SQLCODE < 0 quit ..Error(500, "", rs.%Message)
    while rs.%Next() {
        set n = rs.lineNumber, lineId = rs.uid
        set g = ..Find(given, "lineNumber", n)
        if '$isobject(g) set g = ..Find(given, "lineId", lineId)
        if '$isobject(g) set g = {}
        set r = $select($isobject(recorded): ..Find(recorded.lines, "lineNumber", n), 1: "")
        if '$isobject(r) set r = {}
        set note = $select($isobject(notice): ..Find(notice.lines, "lineNumber", n), 1: "")
        set supplied = ""
        &sql(SELECT %ODBCOUT(expirationDate) INTO :supplied FROM SC_Data.LineNotice WHERE uid = :lineId)
        if SQLCODE '= 0 set supplied = ""
        set label = $select(g.labelDate '= "": g.labelDate, r.labelDate '= "": r.labelDate, supplied '= "": $piece(supplied, " "), $isobject(note): note.labelDate, 1: "")
        // the zone: the scan's, else the one exception of the recorded day (a lot put by the door), else by the
        // forecast in SCO (DockDoor.Gate.Damp: soft goods to the dry room when the air is damp from this hour on)
        set rule = ##class(DockDoor.Gate.Damp).Zone(rs.productId, at)
        set zone = $select(g.zone '= "": g.zone, r.scenario && (r.zone '= ""): r.zone, 1: $list(rule, 1))
        set why = $select(g.zone '= "": "scanned", r.scenario && (r.zone '= ""): "put by the door: the exception of the recorded day", 1: $list(rule, 2))
        set lot = $select(g.lotNumber '= "": g.lotNumber, r.lotNumber '= "": r.lotNumber, 1: "LOT-"_$translate(asOf, "-")_"-"_$extract(ship, 1, 8)_"-"_n)
        set order = ""
        &sql(SELECT samOrder INTO :order FROM SC_Data.DoorOrder WHERE supplyShipmentLineId = :lineId)
        if SQLCODE '= 0 set order = ""
        do lines.%Push({"lineId": (lineId), "lineNumber": (+n), "item": (rs.productId), "part": (rs.name), "quantity": (+rs.quantityShipped),
            "uom": (rs.unitOfMeasure), "lotNumber": (lot), "labelDate": (label), "zone": (zone), "zoneWhy": (why),
            "outcome": ($select(order = "refuse_at_door": ..#TURNEDBACK, 1: "received"))})
    }
    if lines.%Size() = 0 quit ..Error(404, "noLines", "The truck has no lines in SCO")
    set bad = 0, iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        if '$listfind($listfromstring(..#ZONES), l.zone) set bad = 1
        if (l.labelDate '? 4N1"-"2N1"-"2N) || ($zdateh(l.labelDate, 3, , , , , , , -1) = -1) set bad = 1
        if $length(l.lotNumber) > 64 set bad = 1
    }
    if bad quit ..Error(400, "badLine", "Each line needs a zone (dock, dry or main), a label date like 2027-01-20 and a lot number of up to 64 characters")
    // the lot number of a line becomes the uid of a new lot: one SCO already has, or two lines of the scan with the
    // same number, are refused before anything moves (SCO itself refuses such a lot; then the clock would have moved)
    set taken = "", lots = "", iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        continue:(l.outcome '= "received")
        set num = l.lotNumber, found = ""
        &sql(SELECT ID INTO :found FROM SC_Data.ProductInventory WHERE uid = :num)
        if (SQLCODE = 0) || $listfind(lots, num) set taken = num quit
        set lots = lots_$lb(num)
    }
    if taken '= "" quit ..Error(400, "lotExists", "Lot number "_taken_" is taken: SCO has a lot with it, or another line of the scan has it")

    // the warehouse clock follows the door: an arrival later than the clock moves it there, and the recorded day up
    // to it is played first (DockDoor.Day.Advance: the answers, the arrivals and moves of the door's records)
    set clock = ""
    if '$get(^DockDoor("clock", "live")) && (at ] ##class(DockDoor.Day).Now()) {
        set moved = ##class(DockDoor.Day).Advance(at, "arrival "_ship)
        if moved.error '= "" quit ..Error(409, "clock", moved.error)
        set events = [], iter = moved.played.%GetIterator()
        while iter.%GetNext(, .p) {
            set ev = {"time": (p.time), "kind": (p.kind), "shipmentId": (p.shipmentId), "lotNumber": (p.lotNumber), "code": (p.code)}
            // a truck played first: its supplier and lines as its own scan answered (a line Sam turned back, the lots)
            if (p.kind = "arrival") && $isobject(p.result) && $isobject(p.result.lines) set ev.supplier = p.result.supplier, ev.lines = p.result.lines
            do events.%Push(ev)
        }
        set clock = {"from": (moved.from), "now": (moved.now), "played": (moved.played.%Size()), "events": (events)}
    }

    // what SCO answers before
    set kpi = ##class(DockDoor.Supplier.Window).#KPI, issue = ""
    &sql(SELECT TOP 1 uid INTO :issue FROM SC_Data.Issue WHERE triggerObjectId = :kpi AND impactedObjectId = :ship AND status <> 'closed' ORDER BY ID DESC)
    if SQLCODE '= 0 set issue = ""
    set name = ##class(DockDoor.Supplier.Window).SupplierName(sup)
    set before = ..Snapshot(ship, lines, issue), onTimeBefore = ..OnTime(name), stock = [], seen = ""
    set iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        continue:$listfind(seen, l.item)
        set seen = seen_$lb(l.item)
        do stock.%Push({"item": (l.item), "part": (l.part), "before": (..Stock(l.item, site)), "after": null, "floor": (..Floor(l.item, site))})
    }
    set times = {}.%FromJSON(##class(DockDoor.Gate.Times).Arrival(ship, at))

    // the arrival into SCO: the lots, the receipts, the shipment
    set atIso = $translate(at, " ", "T")_"Z", err = ""
    tstart
    try {
        set iter = lines.%GetIterator()
        while iter.%GetNext(, .l) {
            set inventory = ""
            if l.outcome = "received" {
                set r = ..Sco("CreateLot", "", {"uid": (l.lotNumber), "siteLocationId": (site), "productId": (l.item), "quantity": (l.quantity),
                    "quantityUom": (l.uom), "expirationDate": ($select(l.labelDate '= "": l.labelDate_"T00:00:00Z", 1: "")), "lotNumber": (l.lotNumber),
                    "locationNumber": (l.zone), "storageDate": (atIso), "status": "Received"})
                if r.uid '= l.lotNumber $$$ThrowStatus($$$ERROR($$$GeneralError, "SCO did not take the lot "_l.lotNumber_": "_r.%ToJSON()))
                set inventory = l.lotNumber
            }
            set rc = ##class(SC.Data.DoorReceipt).%New()
            set rc.uid = "RECEIPT-"_l.lineId, rc.supplyShipmentId = ship, rc.supplyShipmentLineId = l.lineId, rc.supplierId = sup
            set rc.productId = l.item, rc.quantity = l.quantity, rc.outcome = l.outcome, rc.lotNumber = l.lotNumber, rc.inventoryId = inventory
            set rc.zone = l.zone, rc.labelDate = $select(l.labelDate '= "": l.labelDate_" 00:00:00", 1: ""), rc.receivedAt = at, rc.receivedBy = by
            set rc.daysPastWindow = times.daysPastWindow, rc.daysAfterPromise = times.daysAfterPromise, rc.leadTimeDays = times.leadTimeDays
            $$$ThrowOnError(rc.%Save())
        }
        set r = ..Sco("UpdateSupplyShipment", ship, {"actualTimeOfArrival": (atIso), "status": "Delivered"})
        if r.uid '= ship $$$ThrowStatus($$$ERROR($$$GeneralError, "SCO did not take the arrival: "_r.%ToJSON()))
        set ^DockDoor("gate", "was", ship) = $lb(status, arrived)
        tcommit
    } catch ex {
        trollback:$tlevel
        set err = ex.DisplayString()
    }
    if err '= "" quit ..Error(500, "", err)

    // the door issue of the truck is closed by the arrival at once (the SCO KPI issue step, reading the windows, would
    // close it as no longer valid); its process then ends with the same outcome. Without one the windows are read again
    if issue '= "" {
        try { do ##class(DockDoor.Supplier.Ask).Close(issue, "", "Closed by arrival "_at) } catch ex { set err = ex.DisplayString() }
        if err '= "" quit ..Error(500, "", "The truck arrived, its issue did not close: "_err)
    }
    // the cubes at once: the on-time count of task 1 changes within seconds
    set cubes = ..SyncCubes()
    do ##class(DockDoor.Supplier.Service).Check(issue = "", "arrival "_$extract(ship, 1, 8))
    // soft goods by the door in damp air: the issue of each such lot (DockDoor.Gate.Damp)
    do ##class(DockDoor.Gate.Damp).Check()
    set dampFrom = ##class(DockDoor.Gate.Damp).From(at), dampIssues = []
    set iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        set state = $select(l.outcome = "received": ##class(DockDoor.Gate.Damp).State(l.lotNumber), 1: "")
        if $isobject(state) do dampIssues.%Push({"lotNumber": (l.lotNumber), "issueId": (state.issueId), "moveDueBy": (state.moveDueBy)})
    }
    set after = ..Snapshot(ship, lines, issue)
    set iter = stock.%GetIterator()
    while iter.%GetNext(, .s) { set s.after = ..Stock(s.item, site) }
    set read = {"supplyShipment": ("/api/SC/scdata/v1/supplyshipments/"_ship), "lots": []}
    set iter = lines.%GetIterator()
    while iter.%GetNext(, .l) { if l.outcome = "received" do read.lots.%Push("/api/SC/scdata/v1/productinventories/"_l.lotNumber) }
    if issue '= "" set read.issue = "/api/SC/scdata/v1/issues/"_issue
    set out = {"shipmentId": (ship), "supplier": (name), "arrivedAt": (at), "changed": true,
        "sco": {"before": (before), "after": (after), "read": (read)},
        "stock": (stock),
        "onTime": {"supplier": (name), "before": (onTimeBefore), "after": (..OnTime(name)), "kpi": "/api/SC/scbi/v1/kpi/values/SupplierOnTimeDelivery?expandDimension=supplier"},
        "lines": (lines), "times": (times), "leadTime": ({}.%FromJSON(##class(DockDoor.Gate.Times).LeadTime(sup))),
        "air": {"dampFrom": (dampFrom), "rule": (##class(DockDoor.Gate.Damp).Rule(dampFrom))}, "dampIssues": (dampIssues),
        "issue": ($select(issue '= "": issue, 1: "")), "clock": (clock), "cubes": (cubes)}
    if dampFrom = "" do out.air.%Set("dampFrom", "", "null"), out.air.%Set("rule", "", "null")
    if issue = "" do out.%Set("issue", "", "null")
    if clock = "" do out.%Set("clock", "", "null")
    set ^DockDoor("gate", "arrival", ship) = out.%ToJSON()
    quit {"code": 200, "body": (out)}
}

/// A lot moved: {lotNumber[, to: dock | dry | main][, at]}. The zone is the scan's, else the recorded move of the
/// lot (data/gate/day.json), else the zone of its item by the rule of the day (soft goods: dry, else main). The time is
/// the scan's, else the recorded move's while the clock is before it, else the clock. A move out of the door's zone
/// closes the issue of soft goods in damp air on the lot (DockDoor.Gate.Damp; the answer's issue). Returns
/// {code, body}: 200 (a lot already in that zone: changed false), 400, 404 (no lot the door received).
ClassMethod Move(body As %DynamicObject, by As %String) As %DynamicObject
{
    set lot = body.lotNumber
    if (lot = "") || ($length(lot) > 64) quit ..Error(400, "badRequest", "lotNumber is required")
    set ship = "", item = ""
    &sql(SELECT supplyShipmentId, productId INTO :ship, :item FROM SC_Data.DoorReceipt WHERE inventoryId = :lot)
    if SQLCODE '= 0 quit ..Error(404, "unknownLot", "No lot the door received with this number")
    set before = ..Sco("GetLot", lot)
    if before.uid '= lot quit ..Error(404, "unknownLot", "SCO has no lot with this number")
    set recorded = ..Find(..Records().moves, "lotNumber", lot)
    set to = $select(body.to '= "": body.to, $isobject(recorded): recorded.to, 1: ..Zone(item))
    if '$listfind($listfromstring(..#ZONES), to) quit ..Error(400, "badRequest", "to is dock, dry or main")
    if body.at '= "" {
        set at = ##class(DockDoor.Day).Parse(body.at)
        if at = "" quit ..Error(400, "badRequest", "at must be a time like 2026-12-11 11:00")
        if ..OtherDay(at) quit ..Error(400, "badRequest", "at must be a time of the warehouse day, "_$piece(##class(DockDoor.Day).Now(), " "))
    } else {
        // the recorded time while the clock is before it; a scan after it is now
        set now = ##class(DockDoor.Day).Now()
        set at = $select($isobject(recorded) && (recorded.at ] now): recorded.at, 1: now)
    }
    set from = before.locationNumber, part = ""
    &sql(SELECT %EXACT(name) INTO :part FROM SC_Data.Product WHERE uid = :item)
    set out = {"lotNumber": (lot), "item": (item), "part": (part), "shipmentId": (ship), "from": (from), "to": (to), "movedAt": null, "changed": false,
        "sco": {"before": (before), "after": (before), "read": ("/api/SC/scdata/v1/productinventories/"_lot)}}
    quit:(to = from) {"code": 200, "body": (out)}
    if '$get(^DockDoor("clock", "live")) && (at ] ##class(DockDoor.Day).Now()) {
        set moved = ##class(DockDoor.Day).Advance(at, "move "_lot)
        if moved.error '= "" quit ..Error(409, "clock", moved.error)
    }
    set err = ""
    tstart
    try {
        set r = ..Sco("UpdateLot", lot, {"locationNumber": (to)})
        if r.locationNumber '= to $$$ThrowStatus($$$ERROR($$$GeneralError, "SCO did not take the move: "_r.%ToJSON()))
        set m = ##class(SC.Data.DoorMove).%New()
        set m.uid = "MOVE-"_lot_"-"_$increment(^DockDoor("gate", "moveSeq")), m.lotNumber = lot, m.inventoryId = lot, m.productId = item
        set m.supplyShipmentId = ship, m.fromZone = from, m.toZone = to, m.movedAt = at, m.movedBy = by
        $$$ThrowOnError(m.%Save())
        tcommit
    } catch ex {
        trollback:$tlevel
        set err = ex.DisplayString()
    }
    if err '= "" quit ..Error(500, "", err)
    // out of the door's zone: the issue of soft goods in damp air on the lot is closed by the move; into it: looked at
    set closed = $select(from = "dock": ##class(DockDoor.Gate.Damp).Close(lot, at, by, from, to), 1: "")
    if to = "dock" do ##class(DockDoor.Gate.Damp).Check()
    set out.movedAt = at, out.sco.after = ..Sco("GetLot", lot)
    set out.issue = $select(closed '= "": {"issueId": (closed), "closed": ("Closed by move "_##class(DockDoor.Gate.Damp).HM(at)_": "_from_" -> "_to), "read": ("/api/SC/scdata/v1/issues/"_closed)}, 1: "")
    if closed = "" do out.%Set("issue", "", "null")
    do out.%Set("changed", 1, "boolean")
    quit {"code": 200, "body": (out)}
}

/// Undoes every scan of the door: the lots it made are removed from SCO, each truck it received is back in transit
/// with the status it had, the receipts and moves and the issues of soft goods in damp air are removed and the cubes
/// synchronized. The start of the day again (DockDoor.Day.Start). Returns {arrivals, lots, dampIssues}.
ClassMethod Undo() As %DynamicObject
{
    set out = {"arrivals": 0, "lots": 0}
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT inventoryId FROM SC_Data.DoorReceipt WHERE inventoryId IS NOT NULL")
    while rs.%Next() {
        do ..Sco("DeleteLot", rs.inventoryId)
        set out.lots = out.lots + 1
    }
    set ship = ""
    for {
        set ship = $order(^DockDoor("gate", "was", ship))
        quit:ship=""
        set id = "", was = ^DockDoor("gate", "was", ship)
        &sql(SELECT ID INTO :id FROM SC_Data.SupplyShipment WHERE uid = :ship)
        continue:SQLCODE'=0
        set s = ##class(SC.Data.SupplyShipment).%OpenId(id, 4)
        set s.status = $list(was, 1), s.actualTimeOfArrival = $list(was, 2)
        do s.%Save()
        set out.arrivals = out.arrivals + 1
    }
    try { &sql(DELETE FROM SC_Data.DoorReceipt) } catch {}
    try { &sql(DELETE FROM SC_Data.DoorMove) } catch {}
    set out.dampIssues = ##class(DockDoor.Gate.Damp).Undo()
    kill ^DockDoor("gate")
    if out.arrivals || out.lots do ..SyncCubes(''out.arrivals)
    quit out
}

/// What SCO answers for a truck at the door: the supply shipment, each lot of its lines that are not turned back
/// (the lot number is the uid of the lot) and the door issue of the truck.
ClassMethod Snapshot(ship As %String, lines As %DynamicArray, issue As %String) As %DynamicObject
{
    set out = {"supplyShipment": (..Sco("GetSupplyShipment", ship)), "lots": []}
    set iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        if l.outcome = "received" do out.lots.%Push(..Sco("GetLot", l.lotNumber))
    }
    if issue '= "" set out.issue = ..Sco("GetIssue", issue)
    quit out
}

/// Usable stock of an item at a site, by the rule of task 2: lots with a quantity above 0 that expire on or after
/// asOf + 21 days, 00:00.
ClassMethod Stock(item As %String, site As %String) As %Numeric
{
    set cutoff = $zdate($zdateh(##class(DockDoor.AsOf).Date(), 3) + ##class(DockDoor.AsOf).#MINDAYS, 3)_" 00:00:00", q = 0
    &sql(SELECT SUM(quantity) INTO :q FROM SC_Data.ProductInventory WHERE productId = :item AND siteLocationId = :site AND quantity > 0 AND expirationDate >= :cutoff)
    quit +q
}

/// The lower threshold of an item at a site ("" without one).
ClassMethod Floor(item As %String, site As %String) As %String
{
    set floor = ""
    &sql(SELECT quantityLowerThreshold INTO :floor FROM SC_Data.InventoryThreshold WHERE productId = :item AND siteLocationId = :site)
    quit $select(SQLCODE = 0: +floor, 1: "")
}

/// The on-time count of a supplier from the SCO KPI of task 1 (SupplierOnTimeDelivery by supplier): {onTime, delivered}.
ClassMethod OnTime(supplier As %String) As %DynamicObject
{
    set out = {"onTime": null, "delivered": null}
    set v = ##class(DockDoor.KpiReader).Read("SupplierOnTimeDelivery", "supplier")
    quit:'$isobject(v) out
    quit:'$isobject(v.values) out
    set iter = v.values.%GetIterator()
    while iter.%GetNext(, .x) {
        if x.label = supplier set out = {"onTime": (x.details.rawValue), "delivered": (x.details.baseValue)} quit
    }
    quit out
}

/// The zone of an item by the rule of the door's day: soft goods (Cookies, Candy) to the dry room, the rest to the
/// main floor.
ClassMethod Zone(item As %String) As %String
{
    set category = ""
    &sql(SELECT %EXACT(productCategory) INTO :category FROM SC_Data.Product WHERE uid = :item)
    quit $select($listfind($lb("Cookies", "Candy"), category): "dry", 1: "main")
}

/// Synchronizes the cubes an arrival changes: the SCO cubes of the supply shipments and of the stock, the cube of task 1
/// and the stock cube of task 4. A cube SCO is synchronizing at that moment (ERROR #20005) is tried again. With
/// <var>rebuild</var> (arrivals undone) the cube of task 1 is built again instead: a purchase order whose only delivery
/// is undone would stay in the cube without one, and the SCO KPI API answers its on-time share by purchase order with
/// a DIVIDE error.
ClassMethod SyncCubes(rebuild As %Boolean = 0) As %DynamicObject
{
    set out = {}
    for cube = "SupplierDeliveryCube", "SupplyShipmentCube", "ProductInventoryCube", "WarehouseStockCube" {
        for try = 1:1:10 {
            if rebuild && (cube = "SupplierDeliveryCube") {
                set sc = ##class(%DeepSee.Utils).%BuildCube(cube, 0, 0)
            } else {
                set sc = ##class(%DeepSee.Utils).%SynchronizeCube(cube, 0)
            }
            quit:($$$ISOK(sc) || '$system.Status.Equals(sc, 20005) || (try = 10))
            hang 0.2
        }
        do out.%Set(cube, $select('$$$ISOK(sc): $system.Status.GetErrorText(sc), rebuild && (cube = "SupplierDeliveryCube"): "built", 1: "synchronized"))
    }
    quit out
}

/// The door's records for the day: data/gate/day.json ({} without it).
ClassMethod Records() As %DynamicObject
{
    set file = $get(^DockDoor("root"), "/opt/dock-door")_"/data/gate/day.json"
    quit:'##class(%File).Exists(file) {}
    quit {}.%FromJSONFile(file)
}

/// 1 when the time of a scan (YYYY-MM-DD HH:MM:SS) is not on the day of the warehouse clock.
ClassMethod OtherDay(at As %String) As %Boolean [ Private ]
{
    quit ($piece(at, " ") '= $piece(##class(DockDoor.Day).Now(), " "))
}

/// The first object of <var>list</var> whose <var>key</var> is <var>value</var> ("" when none).
ClassMethod Find(list, key As %String, value As %String) As %DynamicObject [ Private ]
{
    quit:'$isobject(list) ""
    set iter = list.%GetIterator(), found = ""
    while iter.%GetNext(, .x) {
        if $isobject(x) && (x.%Get(key) '= "") && (x.%Get(key) = value) set found = x quit
    }
    quit found
}

ClassMethod Error(code As %Integer, reason As %String, text As %String) As %DynamicObject [ Private ]
{
    quit {"code": (code), "body": {"reason": (reason), "error": (text)}}
}

/// One call of the SCO data model API implementation, the same code as its REST route, outside a REST request:
/// the answer of SCO as an object (an error as {Status, Message}).
ClassMethod Sco(call As %String, uid As %String = "", body As %DynamicObject = "") As %DynamicObject [ Private ]
{
    new %request, %response
    set %request = ##class(%CSP.Request).%New()
    set %response = ##class(%CSP.Response).%New()
    // outside a REST request the SCO API writes what a REST answer would: sent nowhere
    set io = $io, result = "", err = ""
    open "/dev/null":"W":1
    use "/dev/null"
    try {
        if call = "GetSupplyShipment" set result = ##class(SC.Core.API.Data.SupplyShipmentApiImpl).GetSupplyShipmentById(uid)
        if call = "UpdateSupplyShipment" set result = ##class(SC.Core.API.Data.SupplyShipmentApiImpl).UpdateSupplyShipment(uid, body)
        if call = "GetLot" set result = ##class(SC.Core.API.Data.ProductInventoryApiImpl).GetProductInventoryById(uid)
        if call = "CreateLot" set result = ##class(SC.Core.API.Data.ProductInventoryApiImpl).CreateProductInventory(body)
        if call = "UpdateLot" set result = ##class(SC.Core.API.Data.ProductInventoryApiImpl).UpdateProductInventory(uid, body)
        if call = "DeleteLot" set result = ##class(SC.Core.API.Data.ProductInventoryApiImpl).DeleteProductInventory(uid)
        if call = "GetIssue" set result = ##class(SC.Core.API.Data.IssueApiImpl).GetIssueById(uid)
    } catch ex {
        set err = ex
    }
    use io
    close "/dev/null"
    if $isobject(err) quit {"Status": "Error", "Message": (err.DisplayString())}
    if '$isobject(result) && ($extract(result) = "{") try { set result = {}.%FromJSON(result) } catch {}
    quit $select($isobject(result): result, 1: {"result": (result)})
}

XData MessageMap
{
<MapItems>
<MapItem MessageType="DockDoor.Gate.EventRequest"><Method>OnEvent</Method></MapItem>
</MapItems>
}

}
