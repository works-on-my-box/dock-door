/// Soft goods in damp air at the dock door. The air is the forecast of task 3 in SCO: the humidity readings of the
/// warehouse (HumidityReading, written by the humidity feed DockDoor.Humidity.Feed); an hour is damp at the feed's
/// THRESHOLD% or more. At an arrival the soft goods (Cookies, Candy) go to the dry room when the air of the day is damp
/// from the hour of the arrival on ("damp from 10:00"), else to the main floor (Zone). A lot of soft goods by the door
/// (zone dock) in a damp hour or in the hour before one opens an issue "Soft goods in damp air" on the lot (the SCO
/// issue API, triggerType externalEvent, trigger TRIGGER, impacted object the lot); the scan of its move out of the
/// door's zone closes it ("Closed by move", Close); not moved within MOVEMINUTES on the warehouse clock, the issue is
/// handed over to Sam (Check, run by the receiving, every move of the clock and the timer of the production). Start
/// over removes these issues (Undo).
Class DockDoor.Gate.Damp
{

Parameter CATEGORY = "Soft goods in damp air";

/// The trigger of the issues (triggerType externalEvent): a lot of soft goods by the door in damp air.
Parameter TRIGGER = "DoorDampAir";

/// How long a lot of soft goods may stay by the door in damp air before its issue is Sam's, minutes.
Parameter MOVEMINUTES = 60;

/// The categories of soft goods (the words of task 3: cookies and candy canes).
Parameter SOFT = "Cookies,Candy";

/// Soft goods: the product category of the item is Cookies or Candy.
ClassMethod Soft(item As %String) As %Boolean
{
    set category = ""
    &sql(SELECT %EXACT(productCategory) INTO :category FROM SC_Data.Product WHERE uid = :item)
    quit (SQLCODE = 0) && ''$listfind($listfromstring(..#SOFT), category)
}

/// The hour of a reading is damp in SCO: relative humidity at THRESHOLD% or more. <var>hour</var> YYYY-MM-DD HH:00:00.
ClassMethod Damp(hour As %String) As %Boolean
{
    set loc = ##class(DockDoor.Humidity.Feed).#LOCATION, rh = ""
    &sql(SELECT relativeHumidity INTO :rh FROM SC_Data.HumidityReading WHERE locationId = :loc AND readingTime = :hour)
    quit (SQLCODE = 0) && (rh '= "") && (rh >= ##class(DockDoor.Humidity.Feed).#THRESHOLD)
}

/// The first damp hour from the hour of <var>at</var> to the end of its day, "HH:MM" ("" when there is none).
ClassMethod From(at As %String) As %String
{
    set loc = ##class(DockDoor.Humidity.Feed).#LOCATION, threshold = ##class(DockDoor.Humidity.Feed).#THRESHOLD
    set hour = $extract(at, 1, 13)_":00:00", end = $piece(at, " ")_" 23:59:59", first = ""
    &sql(SELECT TOP 1 %ODBCOUT(readingTime) INTO :first FROM SC_Data.HumidityReading
         WHERE locationId = :loc AND readingTime >= :hour AND readingTime <= :end AND relativeHumidity >= :threshold ORDER BY readingTime)
    quit $select(SQLCODE = 0: ..HM(first), 1: "")
}

/// The words of the rule for a day damp from <var>from</var>.
ClassMethod Rule(from As %String) As %String
{
    quit $select(from '= "": "damp from "_from_": soft goods go to the dry zone", 1: "")
}

/// The zone of an item arriving at <var>at</var>, by the forecast: $lb(zone, why). Soft goods go to the dry room when
/// the air is damp from that hour to the end of the day (why: "damp from 10:00"), else to the main floor (why: "no damp
/// hour today"); other goods to the main floor (why: "").
ClassMethod Zone(item As %String, at As %String) As %List
{
    quit:'..Soft(item) $lb("main", "")
    set from = ..From(at)
    quit $select(from '= "": $lb("dry", "damp from "_from), 1: $lb("main", "no damp hour today"))
}

/// Damp now or within the hour: the damp hour of <var>t</var> or the next hour (YYYY-MM-DD HH:00:00), "" when neither is.
ClassMethod Near(t As %String) As %String
{
    set h = $extract(t, 1, 13)_":00:00", next = ##class(DockDoor.Day).Add(h, 3600)
    quit $select(..Damp(h): h, ..Damp(next): next, 1: "")
}

/// The first moment from <var>since</var> to <var>now</var> when a lot by the door is in damp air or within the hour
/// before it ("" when there is none).
ClassMethod RiskFrom(since As %String, now As %String) As %String
{
    set t = since, found = ""
    while '(t ] now) {
        if ..Near(t) '= "" set found = t quit
        set t = ##class(DockDoor.Day).Add($extract(t, 1, 13)_":00:00", 3600)
    }
    quit found
}

/// Since when a lot is by the door: its arrival, or its last move into the door's zone.
ClassMethod Since(lot As %String, received As %String) As %String
{
    set moved = ""
    &sql(SELECT TOP 1 %ODBCOUT(movedAt) INTO :moved FROM SC_Data.DoorMove WHERE lotNumber = :lot AND toZone = 'dock' ORDER BY movedAt DESC)
    quit $select((SQLCODE = 0) && (moved ] received): moved, 1: received)
}

/// The open issue of a lot ("" when there is none).
ClassMethod IssueOf(lot As %String) As %String
{
    set trigger = ..#TRIGGER, uid = ""
    &sql(SELECT TOP 1 uid INTO :uid FROM SC_Data.Issue
         WHERE triggerType = 'externalEvent' AND triggerObjectId = :trigger AND impactedObjectId = :lot AND status <> 'closed' ORDER BY ID DESC)
    quit $select(SQLCODE = 0: uid, 1: "")
}

/// Opens the issue of a lot of soft goods by the door in damp air at <var>at</var> (an open one stays): the SCO issue
/// API; the move is due MOVEMINUTES later. Returns the issue uid.
ClassMethod Open(lot As %String, at As %String) As %String
{
    set uid = ..IssueOf(lot)
    quit:(uid '= "") uid
    set item = "", ship = "", part = ""
    &sql(SELECT productId, supplyShipmentId INTO :item, :ship FROM SC_Data.DoorReceipt WHERE inventoryId = :lot)
    &sql(SELECT %EXACT(name) INTO :part FROM SC_Data.Product WHERE uid = :item)
    set from = ..From(at), due = ##class(DockDoor.Day).Add(at, ..#MOVEMINUTES * 60), uid = $system.Util.CreateGUID()
    set data = {"lotNumber": (lot), "item": (item), "part": (part), "shipmentId": (ship), "zone": "dock", "dampFrom": (from),
        "openedAt": (at), "moveDueBy": (due)}
    // SC.Data.Issue.description holds 128 characters, issueData 512
    set r = ..Sco("CreateIssue", "", {"uid": (uid), "triggerType": "externalEvent", "triggerObjectId": (..#TRIGGER),
        "impactedObjectType": "ProductInventory", "impactedObjectId": (lot), "issueCategory": (..#CATEGORY), "source": "DockDoor",
        "severity": 2, "status": "open",
        "description": ($extract(..Part(part)_" lot "_lot_" by the door at "_..HM(at)_", damp from "_from_": move it to the dry room by "_..HM(due), 1, 128)),
        "issueData": (data.%ToJSON())})
    if r.uid '= uid $$$ThrowStatus($$$ERROR($$$GeneralError, "SCO did not open the issue of lot "_lot_": "_r.%ToJSON()))
    quit uid
}

/// Hands the issue over to Sam when its move is due on <var>now</var>: the lot is still by the door. Returns 1 when it
/// did now.
ClassMethod HandToSam(uid As %String, now As %String) As %Boolean
{
    set id = ##class(DockDoor.Supplier.Ask).IssueId(uid)
    quit:(id = "") 0
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = ##class(DockDoor.Supplier.Ask).Data(issue)
    quit:((data.owner = "sam") || (data.moveDueBy = "") || (data.moveDueBy ] now)) 0
    set data.owner = "sam", data.withSamSince = data.moveDueBy
    set issue.issueData = data.%ToJSON(), issue.severity = 1
    set issue.description = $extract("Yours, Sam: "_..Part(data.part)_" lot "_data.lotNumber_" by the door in damp air since "_..HM(data.openedAt)_", not moved in "_..#MOVEMINUTES_" min", 1, 128)
    $$$ThrowOnError(issue.%Save())
    quit 1
}

/// The scan of a move took a lot out of the door's zone at <var>at</var>: its issue is closed (resolution bpl: closed by
/// the door's service, the scan's user, "Closed by move"). Returns the issue uid ("" without one).
ClassMethod Close(lot As %String, at As %String, by As %String, from As %String, to As %String) As %String
{
    set uid = ..IssueOf(lot)
    quit:(uid = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(##class(DockDoor.Supplier.Ask).IssueId(uid), 4)
    set data = ##class(DockDoor.Supplier.Ask).Data(issue)
    set data.movedAt = at, data.movedTo = to
    set issue.issueData = data.%ToJSON()
    set issue.status = "closed", issue.resolutionType = "bpl", issue.resolutionUser = $extract(by, 1, 64), issue.closeTime = at
    set issue.resolutionNote = "Closed by move "_..HM(at)_": "_from_" -> "_to
    $$$ThrowOnError(issue.%Save())
    quit uid
}

/// Looks at the lots by the door against the warehouse clock: a lot of soft goods by the door that came into damp air
/// (or the hour before it) gets its issue, opened at that moment; an issue whose move is due is Sam's. Returns
/// {opened: [uid], handedToSam: [uid]}.
ClassMethod Check() As %DynamicObject
{
    set out = {"opened": [], "handedToSam": []}
    lock +^DockDoor("damp"):10
    else  quit out
    try {
        set now = ##class(DockDoor.Day).Now()
        set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT r.inventoryId, r.productId, %ODBCOUT(r.receivedAt) AS receivedAt FROM SC_Data.DoorReceipt r"
            _" JOIN SC_Data.ProductInventory p ON p.uid = r.inventoryId WHERE p.locationNumber = 'dock' ORDER BY r.receivedAt, r.inventoryId")
        while rs.%Next() {
            continue:'..Soft(rs.productId)
            continue:(..IssueOf(rs.inventoryId) '= "")
            set at = ..RiskFrom(..Since(rs.inventoryId, rs.receivedAt), now)
            continue:(at = "")
            do out.opened.%Push(..Open(rs.inventoryId, at))
        }
        set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid FROM SC_Data.Issue WHERE triggerType = 'externalEvent' AND triggerObjectId = ? AND status <> 'closed'", ..#TRIGGER)
        while rs.%Next() {
            if ..HandToSam(rs.uid, now) do out.handedToSam.%Push(rs.uid)
        }
    } catch ex {
        set out.error = ex.DisplayString()
    }
    lock -^DockDoor("damp")
    quit out
}

/// Removes every issue of soft goods in damp air: the start of the day again (DockDoor.Gate.Receive.Undo). Returns how many.
ClassMethod Undo() As %Integer
{
    set n = 0
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid FROM SC_Data.Issue WHERE triggerType = 'externalEvent' AND triggerObjectId = ?", ..#TRIGGER)
    while rs.%Next() {
        do ..Sco("DeleteIssue", rs.uid)
        set n = n + 1
    }
    quit n
}

/// The state of the issue of a lot as Sam's page shows it: {issueId, state (open, with_sam), openedAt, moveDueBy,
/// handedToSamAt, dampFrom} ("" without an open issue).
ClassMethod State(lot As %String) As %DynamicObject
{
    set uid = ..IssueOf(lot)
    quit:(uid = "") ""
    set data = ##class(DockDoor.Supplier.Ask).Data(##class(SC.Data.Issue).%OpenId(##class(DockDoor.Supplier.Ask).IssueId(uid), 0))
    quit {"issueId": (uid), "state": ($select(data.owner = "sam": "with_sam", 1: "open")), "openedAt": (data.openedAt),
        "moveDueBy": (data.moveDueBy), "handedToSamAt": ($select(data.withSamSince '= "": data.withSamSince, 1: "")), "dampFrom": (data.dampFrom)}
}

/// "HH:MM" of a time YYYY-MM-DD HH:MM:SS.
ClassMethod HM(ts As %String) As %String
{
    quit $extract($piece(ts, " ", 2), 1, 5)
}

/// A part as Sam says it: without the pack size of the product master ("Peppermint Bark (8 oz)" -> "Peppermint Bark").
ClassMethod Part(name As %String) As %String
{
    quit $piece(name, " (")
}

/// One call of the SCO issue API implementation, the same code as its REST route, outside a REST request.
ClassMethod Sco(call As %String, uid As %String, body As %DynamicObject = "") [ Private ]
{
    new %request, %response
    set %request = ##class(%CSP.Request).%New()
    set %response = ##class(%CSP.Response).%New()
    // outside a REST request the SCO API writes what a REST answer would: sent nowhere
    set io = $io, result = "", err = ""
    open "/dev/null":"W":1
    use "/dev/null"
    try {
        if call = "CreateIssue" set result = ##class(SC.Core.API.Data.IssueApiImpl).CreateIssue(body)
        if call = "DeleteIssue" set result = ##class(SC.Core.API.Data.IssueApiImpl).DeleteIssue(uid)
    } catch ex {
        set err = ex
    }
    use io
    close "/dev/null"
    if $isobject(err) quit {"error": (err.DisplayString())}
    // CreateIssue answers with the JSON text of the issue
    if '$isobject(result) && ($extract(result) = "{") try { set result = {}.%FromJSON(result) } catch {}
    quit $select($isobject(result): result, 1: {"result": (result)})
}

}
