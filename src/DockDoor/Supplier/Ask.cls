/// The company's way with a supplier who owes the warehouse a date, run by the issue analysis process AskProcess for
/// each SupplierOwesDate issue. Two reasons open such an issue: a truck missed its delivery window (the SCO KPI issue
/// step of the KPI MissedWindows, impacted object the supply shipment) and a line Sam turned back at the door from the
/// supplier's notice (Order, at the moment of Sam's order, impacted object the supply shipment line): then the
/// supplier owes the date of the replacement. Each issue is one question with its own link (Question): the link opens
/// the supplier page of that one truck, and only while the issue is open it takes an answer. The process asks, waits
/// for the silence of its setting SilentMinutes on the warehouse clock and hands the issue over to Sam; "Call first"
/// (Sam) makes it ask again at once with an answer due in CallFirstMinutes; an answer closes the issue with the
/// supplier's name. The answer itself (Record) writes the new date into the SCO supply shipment, keeps the answer with
/// the value it replaced (SupplierAnswer) and the expiration dates the supplier gave for its lines (LineNotice); an
/// answer to a turned-back line keeps the replacement date (SupplierAnswer) and leaves the truck as it is.
Class DockDoor.Supplier.Ask
{

Parameter CATEGORY = "Supplier owes a date";

/// The trigger of the issues of turned-back lines (triggerType externalEvent): Sam's order at the door.
Parameter ORDERS = "DoorOrder";

/// How far ahead a new date may be, in days.
Parameter MAXDAYSAHEAD = 30;

/// The time of a new date given as a day only: every time of arrival in the dataset is 09:00.
Parameter DAYTIME = "09:00:00";

/// The hour the supplier of a truck that missed its window is asked: 17:00 of the last day of the window, when the
/// door closes for the day.
Parameter ASKHOUR = 17;

/// The row ID of an issue by its uid ("" when there is none).
ClassMethod IssueId(uid As %String) As %String
{
    set id = ""
    &sql(SELECT ID INTO :id FROM SC_Data.Issue WHERE uid = :uid)
    quit $select(SQLCODE = 0: id, 1: "")
}

/// A date for a text: "Dec 14".
ClassMethod Day(ts As %String) As %String
{
    quit:(ts = "") ""
    quit $zdate($zdateh($piece(ts, " "), 3), 2)
}

/// The issueData of an issue as an object ({} when empty).
ClassMethod Data(issue As SC.Data.Issue) As %DynamicObject
{
    set data = {}
    try { set data = {}.%FromJSON($select(issue.issueData '= "": issue.issueData, 1: "{}")) } catch {}
    quit data
}

/// The link token of the question an issue asks: made once, at random, when the process first asks. The token opens
/// the supplier page of the issue's truck only (DockDoor.Supplier.Rest); start over (Undo) ends every token.
ClassMethod Question(uid As %String) As %String
{
    set token = $get(^DockDoor("questionOf", uid))
    if token = "" {
        set token = $zconvert(##class(%xsd.hexBinary).LogicalToXSD($system.Encryption.GenCryptRand(16)), "L")
        set ^DockDoor("question", token) = uid, ^DockDoor("questionOf", uid) = token
    }
    quit token
}

/// The address of the supplier page of an issue ("" before the process has asked): /dock-door/supplier/{token}
/// (DockDoor.Supplier.Page).
ClassMethod Page(uid As %String) As %String
{
    set token = $get(^DockDoor("questionOf", uid))
    quit $select(token '= "": "/dock-door/supplier/"_token, 1: "")
}

/// The issue as the process starts on it: its category and text, the time the supplier was asked and the time his
/// answer is due (<var>silentMinutes</var> later), and the link of the question. A truck that missed its window: asked
/// at ASKHOUR of the last day of the window. A line turned back at the door: asked at the moment of Sam's order.
/// An issue already asked (a second run of its analysis) is left as it is. Returns the due time ("" without the issue).
ClassMethod Open(uid As %String, process As %String = "", silentMinutes As %Integer = 1440) As %String
{
    set id = ..IssueId(uid)
    quit:(id = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = ..Data(issue), w = "DockDoor.Supplier.Window"
    quit:(data.askedAt '= "") $select(data.owner = "sam": "", 1: data.answerDue)
    if issue.triggerObjectId = ..#ORDERS {
        set line = issue.impactedObjectId, ship = "", product = "", qty = ""
        &sql(SELECT l.supplyShipmentId, %EXACT(p.name), l.quantityShipped INTO :ship, :product, :qty
             FROM SC_Data.SupplyShipmentLine l LEFT JOIN SC_Data.Product p ON p.uid = l.productId WHERE l.uid = :line)
        set asked = $select(data.orderedAt '= "": data.orderedAt, 1: ##class(DockDoor.Day).Now())
        set data.reason = "refused line", data.lineId = line, data.part = product, data.qty = +qty
    } else {
        set ship = issue.impactedObjectId
        set data.reason = "missed window"
    }
    set sup = "", committed = ""
    &sql(SELECT supplierId, %ODBCOUT(committedTimeOfArrival) INTO :sup, :committed FROM SC_Data.SupplyShipment WHERE uid = :ship)
    set name = $classmethod(w, "SupplierName", sup)
    if data.reason = "missed window" {
        set data.promised = $classmethod(w, "Promise", ship, committed), data.windowEnd = $classmethod(w, "End", ship, sup, committed)
        set asked = data.windowEnd_" "_$translate($justify(..#ASKHOUR, 2), " ", "0")_":00:00"
    }
    set due = ##class(DockDoor.Day).Add(asked, silentMinutes * 60)
    set data.supplyShipmentId = ship, data.supplierId = sup, data.supplier = name, data.askedAt = asked, data.answerDue = due
    do ..Question(uid)
    set issue.issueCategory = ..#CATEGORY, issue.source = "DockDoor", issue.severity = 2
    if process '= "" set issue.processName = process
    // SC.Data.Issue.description holds 128 characters, issueData 512
    if data.reason = "missed window" {
        set issue.description = $extract(name_" owes a date: truck "_$extract(ship, 1, 8)_" promised "_..Day(data.promised)_", window closed "_..Day(data.windowEnd)_"; asked on his page", 1, 128)
    } else {
        set issue.description = $extract(name_" owes a replacement date: "_data.qty_" "_data.part_" turned back at the door on truck "_$extract(ship, 1, 8)_"; asked on his page", 1, 128)
    }
    set issue.issueData = data.%ToJSON()
    $$$ThrowOnError(issue.%Save())
    quit due
}

/// What the issue waits for has happened: $lb(outcome, by, note) with outcome answered (by the supplier's name), arrived,
/// closed (closed some other way), reset (the issue is gone), ask_again (Sam asks the supplier again, the issue back
/// from him), call_first (Sam asked to call the supplier first) or silent (the due time is over on the warehouse
/// clock, or the answer came after it and the issue has not gone to Sam yet); "" while nothing has.
ClassMethod Outcome(uid As %String, due As %String = "") As %List
{
    set id = ..IssueId(uid)
    quit:(id = "") $lb("reset")
    set status = "", ship = "", trigger = ""
    &sql(SELECT status, impactedObjectId, triggerObjectId INTO :status, :ship, :trigger FROM SC_Data.Issue WHERE ID = :id)
    if $zconvert(status, "L") = "closed" {
        // the SCO KPI issue step closes the issue of a truck that arrived (no longer valid) when it reads the windows
        // before the process does: the arrival closed it
        set arrived = ""
        if trigger '= ..#ORDERS {
            &sql(SELECT %ODBCOUT(actualTimeOfArrival) INTO :arrived FROM SC_Data.SupplyShipment WHERE uid = :ship)
        }
        quit $select(arrived '= "": $lb("arrived", "", "Closed by arrival "_arrived), 1: $lb("closed"))
    }
    set by = "", at = "", eta = "", source = "", reason = ""
    &sql(SELECT TOP 1 answeredBy, %ODBCOUT(answeredAt), %ODBCOUT(newEta), source, reason
         INTO :by, :at, :eta, :source, :reason FROM SC_Data.SupplierAnswer WHERE issueId = :uid ORDER BY ID DESC)
    if SQLCODE = 0 {
        // an answer given after the due time: the supplier was silent until then, so the issue goes to Sam at the due
        // time first (HandToSam) and the answer closes it after that - the same on the recorded day whether the process
        // reaches its wait before the answer is played or after it
        if (due '= "") && (at ] due) quit $lb("silent")
        set when = " ("_source_", "_..Day(at)_" "_$extract($piece(at, " ", 2), 1, 5)_")"
        quit:(reason = "refused line") $lb("answered", by, $extract("Replacement on "_..Day(eta)_" from "_by_when_" for the line turned back at the door", 1, 512))
        // the date the truck was promised, as the question and the supplier's page give it (not the time of arrival
        // the answer replaced, which SupplierAnswer keeps)
        set promised = ..Data(##class(SC.Data.Issue).%OpenId(id, 0)).promised
        quit $lb("answered", by, $extract("New date "_..Day(eta)_" from "_by_when_", promised "_..Day(promised), 1, 512))
    }
    if trigger '= ..#ORDERS {
        set arrived = ""
        &sql(SELECT %ODBCOUT(actualTimeOfArrival) INTO :arrived FROM SC_Data.SupplyShipment WHERE uid = :ship)
        if arrived '= "" quit $lb("arrived", "", "Closed by arrival "_arrived)
    }
    quit:$data(^DockDoor("askAgain", uid)) $lb("ask_again")
    quit:$data(^DockDoor("callFirst", uid)) $lb("call_first")
    if (due '= "") && '(due ] ##class(DockDoor.Day).Now()) quit $lb("silent")
    quit ""
}

/// Sam pressed "Call first": the process asks the supplier again now, with the answer due <var>minutes</var> after the
/// moment Sam asked. The issue keeps the mark and the times (calledFirstAt, answerDue) and says so in its text.
/// Returns the new due time.
ClassMethod CallFirst(uid As %String, minutes As %Integer = 120) As %String
{
    set id = ..IssueId(uid)
    quit:(id = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = ..Data(issue), call = $get(^DockDoor("callFirst", uid))
    if data.calledFirstAt = "" {
        set data.calledFirstAt = $select(call '= "": $list(call, 1), 1: ##class(DockDoor.Day).Now())
        set data.calledFirstBy = $select(call '= "": $list(call, 2), 1: "")
        set data.answerDue = ##class(DockDoor.Day).Add(data.calledFirstAt, minutes * 60)
        set issue.issueData = data.%ToJSON()
        set issue.urgency = 1
        set issue.description = $extract("Called first by Sam "_$extract($piece(data.calledFirstAt, " ", 2), 1, 5)_": "_data.supplier_" asked again, answer due "_$extract($piece(data.answerDue, " ", 2), 1, 5)_", then Sam's", 1, 128)
        $$$ThrowOnError(issue.%Save())
    }
    kill ^DockDoor("callFirst", uid)
    quit data.answerDue
}

/// Sam pressed "Ask again" on an issue the process handed to him: the process asks the supplier again now, with the
/// answer due <var>minutes</var> later (the silence of the process), and the issue is no longer Sam's. The first time
/// the supplier was asked stays in firstAskedAt. Returns the new due time.
ClassMethod AskAgain(uid As %String, minutes As %Integer = 1440) As %String
{
    set id = ..IssueId(uid)
    quit:(id = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = ..Data(issue), call = $get(^DockDoor("askAgain", uid))
    set at = $select(call '= "": $list(call, 1), 1: ##class(DockDoor.Day).Now())
    if data.firstAskedAt = "" set data.firstAskedAt = data.askedAt
    set data.askedAt = at, data.askedAgainBy = $select(call '= "": $list(call, 2), 1: ""), data.answerDue = ##class(DockDoor.Day).Add(at, minutes * 60)
    do data.%Remove("owner"), data.%Remove("withSamSince")
    set issue.issueData = data.%ToJSON()
    set issue.severity = 2
    set issue.description = $extract("Asked again by Sam "_$extract($piece(at, " ", 2), 1, 5)_": "_data.supplier_" owes a date, answer due "_..Day(data.answerDue)_" "_$extract($piece(data.answerDue, " ", 2), 1, 5), 1, 128)
    $$$ThrowOnError(issue.%Save())
    kill ^DockDoor("askAgain", uid)
    quit data.answerDue
}

/// Hands the issue over to Sam: the supplier was silent until his answer was due. The issue stays open, now his.
ClassMethod HandToSam(uid As %String)
{
    set id = ..IssueId(uid)
    quit:(id = "")
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = ..Data(issue)
    quit:(data.owner = "sam")
    set data.owner = "sam", data.withSamSince = data.answerDue
    set issue.issueData = data.%ToJSON()
    set issue.severity = 1
    // silent since the last ask: the first one, Sam's call first or his ask again
    set called = (data.calledFirstAt '= "") && (data.calledFirstAt ] data.askedAt)
    set from = $select(called: data.calledFirstAt, 1: data.askedAt), hours = ##class(DockDoor.Day).Hours(from, data.answerDue)
    set silent = $select(hours >= 1: (hours \ 1)_" h", 1: (hours * 60 \ 1)_" min")_$select(called: " after your call", 1: "")
    if data.reason = "refused line" {
        set issue.description = $extract("Yours, Sam: "_data.supplier_" silent "_silent_" on the replacement of "_data.qty_" "_data.part_". Call them or ask again", 1, 128)
    } else {
        set issue.description = $extract("Yours, Sam: "_data.supplier_" silent "_silent_" on truck "_$extract(issue.impactedObjectId, 1, 8)_", window closed "_..Day(data.windowEnd)_". Call them or ask again", 1, 128)
    }
    $$$ThrowOnError(issue.%Save())
}

/// The state of the process of an issue as Sam's API shows it: {state, askedAt, answerDueBy, handedToSamAt,
/// calledFirstAt}. state: asked (waiting, the answer is due later), silent (due, not yet handed over), with_sam,
/// answered, arrived (the truck came), closed (some other way), opened (the process has not asked yet).
ClassMethod Process(uid As %String) As %DynamicObject
{
    set id = ..IssueId(uid)
    quit:(id = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(id, 0)
    set data = ..Data(issue)
    set out = {"state": "", "askedAt": (data.askedAt), "answerDueBy": (data.answerDue), "handedToSamAt": (data.withSamSince), "calledFirstAt": (data.calledFirstAt)}
    if $zconvert(issue.status, "L") = "closed" {
        set out.state = $case(issue.resolutionType, "bpl": $select(issue.resolutionNote [ "Closed by arrival": "arrived", 1: "answered"), : "closed")
    } elseif data.owner = "sam" {
        set out.state = "with_sam"
    } elseif data.askedAt = "" {
        set out.state = "opened"
    } else {
        set out.state = $select(data.answerDue ] ##class(DockDoor.Day).Now(): "asked", 1: "silent")
    }
    for key = "handedToSamAt", "calledFirstAt" { if out.%Get(key) = "" do out.%Set(key, "", "null") }
    quit out
}

/// Closes the issue in the SCO data model (resolution type bpl: closed by the process), with the supplier's name as
/// the resolution user and the answer as the note. The process closes it itself because the issue has no SCO workflow
/// task (it waits for a supplier outside SCO): SC.Core.Util.IssueUtil.WorkflowActionStatus answers such an issue with
/// ERROR #5001, "Issue with uid [...] is not in Workflow action triggered status".
ClassMethod Close(uid As %String, by As %String, note As %String) As %Status
{
    set sc = $$$OK
    set id = ..IssueId(uid)
    quit:(id = "") sc
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    do issue.%Reload()
    set issue.resolutionUser = $extract(by, 1, 64), issue.resolutionNote = $extract(note, 1, 512), issue.resolutionType = "bpl"
    set issue.closeTime = ##class(DockDoor.Day).Now()
    if $zconvert(issue.status, "L") '= "closed" set issue.status = "closed"
    $$$ThrowOnError(issue.%Save())
    // the new date becomes the truck's promise once its issue is closed: until then the KPI keeps the truck, so the
    // SCO KPI issue step does not close the issue as no longer valid before the supplier's name is on it
    set ship = issue.impactedObjectId
    if $data(^DockDoor("pending", ship), eta) set ^DockDoor("promise", ship) = eta kill ^DockDoor("pending", ship)
    quit sc
}

/// The issue analysis of the process for an issue (SCO: POST /api/SC/scbi/v1/runissueanalysis/{uid}).
ClassMethod RunAnalysis(uid As %String) As %DynamicObject
{
    quit ..Sco("RunIssueAnalysis", uid)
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
        if call = "RunIssueAnalysis" set result = ##class(SC.Core.API.KPI.IssueApiImpl).RunIssueAnalysis(uid, {"processName": (##class(DockDoor.Supplier.Window).#PROCESS)})
        if call = "DeleteIssue" set result = ##class(SC.Core.API.Data.IssueApiImpl).DeleteIssue(uid)
        if call = "CreateIssue" set result = ##class(SC.Core.API.Data.IssueApiImpl).CreateIssue(body)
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

/// Sam's order for one line of a truck in transit, from the supplier's notice, before the truck is unloaded:
/// refuse_at_door (the line is turned back at the door) or take. The order is kept in the SCO object DoorOrder; a
/// refusal opens at once a SupplierOwesDate issue on the line (the SCO issue API, triggerType externalEvent, trigger
/// ORDERS) and starts its process: the supplier owes the date of the replacement. The same order again changes
/// nothing; another order for the same line is refused. Returns {code, body}: 200, 400 (no such order), 404 (no such
/// line), 409 (the truck arrived, or another order was given).
ClassMethod Order(lineId As %String, order As %String, by As %String) As %DynamicObject
{
    if '$listfind($lb("refuse_at_door", "take"), order) quit {"code": 400, "body": {"reason": "badRequest", "error": "order is refuse_at_door or take"}}
    set ship = "", product = "", arrived = ""
    &sql(SELECT l.supplyShipmentId, l.productId, %ODBCOUT(s.actualTimeOfArrival) INTO :ship, :product, :arrived
         FROM SC_Data.SupplyShipmentLine l JOIN SC_Data.SupplyShipment s ON s.uid = l.supplyShipmentId WHERE l.uid = :lineId)
    if SQLCODE '= 0 quit {"code": 404, "body": {"reason": "unknownLine", "error": "No supply shipment line with this id"}}
    set oid = ""
    &sql(SELECT ID INTO :oid FROM SC_Data.DoorOrder WHERE supplyShipmentLineId = :lineId)
    if SQLCODE = 0 {
        set o = ##class(SC.Data.DoorOrder).%OpenId(oid, 0)
        if o.samOrder '= order quit {"code": 409, "body": {"reason": "orderGiven", "error": ("Sam already ordered "_o.samOrder_" for this line at "_o.orderedAt)}}
        quit {"code": 200, "body": (..OrderBody(o, 0))}
    }
    if arrived '= "" quit {"code": 409, "body": {"reason": "arrived", "error": ("The truck was unloaded on "_arrived_": an order at the door comes before it")}}
    set now = ##class(DockDoor.Day).Now()
    set o = ##class(SC.Data.DoorOrder).%New()
    set o.uid = "ORDER-"_lineId, o.supplyShipmentId = ship, o.supplyShipmentLineId = lineId, o.productId = product
    set o.samOrder = order, o.orderedBy = by, o.orderedAt = now
    $$$ThrowOnError(o.%Save())
    if order = "refuse_at_door" {
        set uid = $system.Util.CreateGUID()
        set r = ..Sco("CreateIssue", "", {"uid": (uid), "triggerType": "externalEvent", "triggerObjectId": (..#ORDERS), "impactedObjectType": "SupplyShipmentLine",
            "impactedObjectId": (lineId), "issueCategory": (..#CATEGORY), "source": "DockDoor", "severity": 2, "status": "open",
            "description": "Sam turned back a line at the door: the supplier owes a replacement date",
            "issueData": ({"reason": "refused line", "lineId": (lineId), "orderId": (o.uid), "orderedAt": (now)}.%ToJSON())})
        if r.uid '= uid quit {"code": 500, "body": {"error": ("SCO did not open the issue: "_r.%ToJSON())}}
        set o.issueId = uid
        $$$ThrowOnError(o.%Save())
        // the production starts the process of the issue (DockDoor.Supplier.Window.StartAnalyses in the operation
        // Wait): started from Sam's own login, the SCO issue analysis is not created
        do ##class(DockDoor.Supplier.Service).Check(0, "order "_o.uid, 1)
    }
    quit {"code": 200, "body": (..OrderBody(o, 1))}
}

/// A DoorOrder as the API gives it, with the issue it opened and the state of its process.
ClassMethod OrderBody(o As SC.Data.DoorOrder, changed As %Boolean) As %DynamicObject
{
    set out = {"orderId": (o.uid), "shipmentId": (o.supplyShipmentId), "lineId": (o.supplyShipmentLineId), "item": (o.productId), "order": (o.samOrder),
        "orderedBy": (o.orderedBy), "orderedAt": (o.orderedAt), "changed": (''changed)}
    if o.issueId '= "" set out.issue = o.issueId, out.process = ..Process(o.issueId), out.supplierPage = ..Page(o.issueId)
    quit out
}

/// A supplier's answer, from the link of a question (source "supplier page", <var>question</var> the issue uid) or the
/// recorded day ("recorded", by the truck): <var>body</var> {shipmentId, newDate: YYYY-MM-DD or YYYY-MM-DD HH:MM,
/// lines: [{lineId, expirationDate}]}. With a question the truck is the question's: another shipmentId gets 403, a
/// closed question 409; the answer to a turned-back line is the date of the replacement (RecordReplacement). Checks:
/// the truck is in transit, the new date is not in the past and not more than MAXDAYSAHEAD days ahead, each line is a
/// line of the truck with a date. Then, in one transaction: the estimated and the updated time of arrival of the SCO
/// supply shipment become the new date, the answer is kept with the time it replaced, each line date becomes the line's
/// notice (with the date it replaced). Returns {code, body}: 200, 400 (bad answer), 403 (not this truck), 409 (arrived,
/// or the question is closed).
ClassMethod Record(question As %String, body As %DynamicObject, source As %String, at As %String) As %DynamicObject
{
    set issue = ""
    if question '= "" {
        set iid = ..IssueId(question)
        if iid = "" quit {"code": 403, "body": {"reason": "unknownLink", "error": "This link does not open a supplier page"}}
        set i = ##class(SC.Data.Issue).%OpenId(iid, 0), data = ..Data(i)
        if (body.shipmentId '= "") && (body.shipmentId '= data.supplyShipmentId) quit {"code": 403, "body": {"reason": "notYourTruck", "error": "This link is about another truck"}}
        if $zconvert(i.status, "L") = "closed" quit {"code": 409, "body": {"reason": "questionClosed", "error": ("This question was answered and closed by "_i.resolutionUser)}}
        if data.reason = "refused line" quit ..RecordReplacement(question, data, body, source, at)
        set body.shipmentId = data.supplyShipmentId, issue = question
    }
    set ship = body.shipmentId
    if (ship = "") || ($length(ship) > 64) quit {"code": 400, "body": {"reason": "badRequest", "error": "shipmentId is required"}}
    set id = "", sup = "", committed = "", eta = "", arrived = ""
    &sql(SELECT ID, supplierId, %ODBCOUT(committedTimeOfArrival), %ODBCOUT(estimatedTimeOfArrival), %ODBCOUT(actualTimeOfArrival)
         INTO :id, :sup, :committed, :eta, :arrived FROM SC_Data.SupplyShipment WHERE uid = :ship)
    if SQLCODE '= 0 quit {"code": 403, "body": {"reason": "notYourTruck", "error": "This truck is not one of yours"}}
    if arrived '= "" quit {"code": 409, "body": {"reason": "arrived", "error": ("This truck arrived on "_arrived)}}
    set now = ##class(DockDoor.Day).Now()
    set newEta = ..NewDate(body.newDate, now, .error)
    quit:(newEta = "") error
    // the line dates: lines of this truck, each a date not before today
    set lines = $select($isobject(body.lines): body.lines, 1: [])
    if 'lines.%IsA("%DynamicArray") || (lines.%Size() > 50) quit {"code": 400, "body": {"reason": "badRequest", "error": "lines must be a list of {lineId, expirationDate}"}}
    kill dates
    set bad = 0, iter = lines.%GetIterator()
    while iter.%GetNext(, .l) {
        set lineId = $select($isobject(l): l.lineId, 1: ""), exp = $select($isobject(l): l.expirationDate, 1: ""), product = ""
        &sql(SELECT productId INTO :product FROM SC_Data.SupplyShipmentLine WHERE uid = :lineId AND supplyShipmentId = :ship)
        if SQLCODE '= 0 set bad = 1 quit
        set h = $select(exp ? 4N1"-"2N1"-"2N: $zdateh(exp, 3, , , , , , , -1), 1: -1)
        if (h = -1) || ($piece(now, " ") ] exp) set bad = 1 quit
        set dates(lineId) = $lb($zdate(h, 3), product)
    }
    if bad quit {"code": 400, "body": {"reason": "badLine", "error": "Each line needs the lineId of a line of this truck and an expiration date like 2027-01-20, not before today"}}

    set name = ##class(DockDoor.Supplier.Window).SupplierName(sup), kpi = ##class(DockDoor.Supplier.Window).#KPI
    if issue = "" {
        &sql(SELECT TOP 1 uid INTO :issue FROM SC_Data.Issue WHERE triggerObjectId = :kpi AND impactedObjectId = :ship AND status <> 'closed' ORDER BY ID DESC)
        if SQLCODE '= 0 set issue = ""
    }
    set answerId = "ANSWER-"_ship_"-"_$increment(^DockDoor("answerSeq"))
    tstart
    try {
        set s = ##class(SC.Data.SupplyShipment).%OpenId(id, 4)
        set s.estimatedTimeOfArrival = newEta, s.updatedEta = newEta
        $$$ThrowOnError(s.%Save())
        set a = ##class(SC.Data.SupplierAnswer).%New()
        set a.uid = answerId, a.supplyShipmentId = ship, a.supplierId = sup, a.answeredBy = name, a.answeredAt = at
        set a.previousEta = eta, a.newEta = newEta, a.issueId = issue, a.source = source, a.lineDates = 0, a.reason = "missed window"
        set lineId = ""
        for {
            set lineId = $order(dates(lineId))
            quit:lineId=""
            set nid = "", previous = ""
            &sql(SELECT ID, %ODBCOUT(expirationDate) INTO :nid, :previous FROM SC_Data.LineNotice WHERE uid = :lineId)
            set n = $select(SQLCODE = 0: ##class(SC.Data.LineNotice).%OpenId(nid, 4), 1: ##class(SC.Data.LineNotice).%New())
            set n.uid = lineId, n.supplyShipmentId = ship, n.supplyShipmentLineId = lineId, n.productId = $list(dates(lineId), 2)
            set n.previousExpirationDate = $select(SQLCODE = 0: previous, 1: ""), n.expirationDate = $list(dates(lineId), 1)_" 00:00:00", n.answerId = answerId
            $$$ThrowOnError(n.%Save())
            set a.lineDates = a.lineDates + 1
        }
        $$$ThrowOnError(a.%Save())
        // with an open issue the new date waits for the issue to close (Close); without one it is the promise now
        if issue '= "" { set ^DockDoor("pending", ship) = newEta } else { set ^DockDoor("promise", ship) = newEta }
        tcommit
    } catch ex {
        trollback
        quit
    }
    if $isobject($get(ex)) quit {"code": 500, "body": {"error": (ex.DisplayString())}}
    quit {"code": 200, "body": {"answerId": (answerId), "shipmentId": (ship), "supplier": (name), "answeredAt": (at), "previousEta": (eta),
        "newEta": (newEta), "lineDates": (a.lineDates), "issue": (issue), "source": (source)}}
}

/// The answer to a line Sam turned back at the door: the date of the replacement (newDate, the same checks as a new
/// date). Kept in SupplierAnswer (reason "refused line", the line, the replacement date as newEta); the truck itself
/// keeps its time of arrival. The process of the question then closes the issue with the supplier's name.
ClassMethod RecordReplacement(question As %String, data As %DynamicObject, body As %DynamicObject, source As %String, at As %String) As %DynamicObject [ Private ]
{
    set newEta = ..NewDate(body.newDate, ##class(DockDoor.Day).Now(), .error)
    quit:(newEta = "") error
    set ship = data.supplyShipmentId
    set answerId = "ANSWER-"_ship_"-"_$increment(^DockDoor("answerSeq"))
    set a = ##class(SC.Data.SupplierAnswer).%New()
    set a.uid = answerId, a.supplyShipmentId = ship, a.supplierId = data.supplierId, a.answeredBy = data.supplier, a.answeredAt = at
    set a.newEta = newEta, a.issueId = question, a.source = source, a.lineDates = 0, a.reason = "refused line", a.supplyShipmentLineId = data.lineId
    set sc = a.%Save()
    if $$$ISERR(sc) quit {"code": 500, "body": {"error": ($system.Status.GetErrorText(sc))}}
    quit {"code": 200, "body": {"answerId": (answerId), "shipmentId": (ship), "lineId": (data.lineId), "supplier": (data.supplier), "answeredAt": (at),
        "replacementDate": (newEta), "newEta": (newEta), "issue": (question), "source": (source)}}
}

/// A new date of an answer as SCO keeps it (YYYY-MM-DD HH:MM:SS), or "" with <var>error</var> {code 400, body}: not a
/// date, before today on the warehouse clock, or more than MAXDAYSAHEAD days ahead.
ClassMethod NewDate(text As %String, now As %String, Output error As %DynamicObject) As %String [ Private ]
{
    set error = ""
    set newEta = ##class(DockDoor.Day).Parse($select(text ? 4N1"-"2N1"-"2N: text_" "_..#DAYTIME, 1: text))
    if newEta = "" set error = {"code": 400, "body": {"reason": "badRequest", "error": "newDate must be a date like 2026-12-14, or 2026-12-14 14:00"}} quit ""
    if $piece(now, " ") ] $piece(newEta, " ") set error = {"code": 400, "body": {"reason": "inThePast", "error": ("The new date is before today, "_$piece(now, " "))}} quit ""
    set last = $zdate($zdateh($piece(now, " "), 3) + ..#MAXDAYSAHEAD, 3)
    if $piece(newEta, " ") ] last set error = {"code": 400, "body": {"reason": "tooFar", "error": ("The new date is more than "_..#MAXDAYSAHEAD_" days ahead, after "_last)}} quit ""
    quit newEta
}

/// Undoes every answer (the time of arrival of each truck back to what it was before its first answer, the answers
/// and line notices removed) and Sam's orders, and ends the door issues (their processes end, SCO deletes the issues,
/// their links end): the start of the day again (DockDoor.Day.Start). Returns {answers, issues}.
ClassMethod Undo() As %DynamicObject
{
    set out = {"answers": 0, "issues": 0}
    kill first
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT supplyShipmentId, %ODBCOUT(previousEta) AS was, reason FROM SC_Data.SupplierAnswer ORDER BY ID")
    while rs.%Next() {
        set out.answers = out.answers + 1
        continue:(rs.reason = "refused line")
        if '$data(first(rs.supplyShipmentId)) set first(rs.supplyShipmentId) = rs.was
    }
    set ship = ""
    for {
        set ship = $order(first(ship))
        quit:ship=""
        set id = ""
        &sql(SELECT ID INTO :id FROM SC_Data.SupplyShipment WHERE uid = :ship)
        continue:SQLCODE'=0
        set s = ##class(SC.Data.SupplyShipment).%OpenId(id, 4)
        set s.estimatedTimeOfArrival = first(ship), s.updatedEta = ""
        do s.%Save()
    }
    try { &sql(DELETE FROM SC_Data.SupplierAnswer) } catch {}
    try { &sql(DELETE FROM SC_Data.LineNotice) } catch {}
    try { &sql(DELETE FROM SC_Data.DoorOrder) } catch {}
    kill ^DockDoor("promise"), ^DockDoor("pending"), ^DockDoor("callFirst"), ^DockDoor("askAgain"), ^DockDoor("question"), ^DockDoor("questionOf")
    // the processes waiting on door issues end; then SCO deletes the issues of the KPI and of Sam's orders. SCO leaves
    // the analysis of a deleted issue in its queue, and its queue then stops on it, so an analysis not yet run is ended first
    do ##class(DockDoor.Supplier.Wait).EndAll()
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT ID, uid FROM SC_Data.Issue WHERE (triggerType = 'KPI' AND triggerObjectId = ?) OR (triggerType = 'externalEvent' AND triggerObjectId = ?)",
        ##class(DockDoor.Supplier.Window).#KPI, ..#ORDERS)
    while rs.%Next() {
        set id = rs.ID
        &sql(UPDATE SC_Core_Data_Internal.IssueAnalysis SET status = 'terminated' WHERE issueId = :id AND status = 'created')
        do ..Sco("DeleteIssue", rs.uid)
        set out.issues = out.issues + 1
    }
    quit out
}

}
