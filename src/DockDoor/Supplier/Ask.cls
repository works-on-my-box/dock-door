/// The company's way with a truck that missed its delivery window, run by the issue analysis process AskProcess for
/// each SupplierOwesDate issue SCO opens: the supplier is asked for a new date on his own page; an answer closes the
/// issue with his name; silence for SILENTHOURS hands the issue over to Sam. The answer itself (Record) writes the new
/// date into the SCO supply shipment, keeps the answer with the value it replaced (SupplierAnswer) and the expiration
/// dates the supplier gave for its lines (LineNotice).
Class DockDoor.Supplier.Ask
{

Parameter CATEGORY = "Supplier owes a date";

/// Hours of silence after which the issue goes to Sam.
Parameter SILENTHOURS = 24;

/// How far ahead a new date may be, in days.
Parameter MAXDAYSAHEAD = 30;

/// The time of a new date given as a day only: every time of arrival in the dataset is 09:00.
Parameter DAYTIME = "09:00:00";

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

/// The issue as the process starts on it: its category and text, the time the supplier was asked (the moment the
/// window was missed: the company asks at once) and the time his answer is due. Returns the due time ("" without the
/// issue).
ClassMethod Open(uid As %String, process As %String = "") As %String
{
    set id = ..IssueId(uid)
    quit:(id = "") ""
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set ship = issue.impactedObjectId, sup = "", committed = ""
    &sql(SELECT supplierId, %ODBCOUT(committedTimeOfArrival) INTO :sup, :committed FROM SC_Data.SupplyShipment WHERE uid = :ship)
    set w = "DockDoor.Supplier.Window"
    set name = $classmethod(w, "SupplierName", sup), promise = $classmethod(w, "Promise", ship, committed)
    set end = $classmethod(w, "End", ship, sup, committed), asked = $classmethod(w, "MissedAt", ship, sup, committed)
    set due = ##class(DockDoor.Day).Add(asked, ..#SILENTHOURS * 3600)
    set issue.issueCategory = ..#CATEGORY, issue.source = "DockDoor", issue.severity = 2
    if process '= "" set issue.processName = process
    // SC.Data.Issue.description holds 128 characters, issueData 512
    set issue.description = $extract(name_" owes a date: truck "_$extract(ship, 1, 8)_" promised "_..Day(promise)_", window closed "_..Day(end)_"; asked on the supplier page", 1, 128)
    set issue.issueData = {"supplyShipmentId": (ship), "supplierId": (sup), "supplier": (name), "promised": (promise), "windowEnd": (end),
        "askedAt": (asked), "answerDue": (due), "asked": "supplier page"}.%ToJSON()
    $$$ThrowOnError(issue.%Save())
    quit due
}

/// What the issue waits for has happened: $lb(outcome, by, note) with outcome answered (by the supplier's name), arrived,
/// silent (the due time is over on the warehouse clock), closed (closed some other way) or reset (the issue is gone);
/// "" while nothing has.
ClassMethod Outcome(uid As %String, due As %String = "") As %List
{
    set id = ..IssueId(uid)
    quit:(id = "") $lb("reset")
    set status = "", ship = ""
    &sql(SELECT status, impactedObjectId INTO :status, :ship FROM SC_Data.Issue WHERE ID = :id)
    quit:($zconvert(status, "L") = "closed") $lb("closed")
    set by = "", at = "", eta = "", was = "", source = ""
    &sql(SELECT TOP 1 answeredBy, %ODBCOUT(answeredAt), %ODBCOUT(newEta), %ODBCOUT(previousEta), source
         INTO :by, :at, :eta, :was, :source FROM SC_Data.SupplierAnswer WHERE issueId = :uid ORDER BY ID DESC)
    if SQLCODE = 0 quit $lb("answered", by, $extract("New date "_..Day(eta)_" from "_by_" ("_source_", "_..Day(at)_" "_$extract($piece(at, " ", 2), 1, 5)_"), was "_..Day(was), 1, 512))
    set arrived = ""
    &sql(SELECT %ODBCOUT(actualTimeOfArrival) INTO :arrived FROM SC_Data.SupplyShipment WHERE uid = :ship)
    if arrived '= "" quit $lb("arrived", "", "Closed by arrival "_arrived)
    if (due '= "") && '(due ] ##class(DockDoor.Day).Now()) quit $lb("silent")
    quit ""
}

/// Hands the issue over to Sam: the supplier was silent for SILENTHOURS. The issue stays open, now his.
ClassMethod HandToSam(uid As %String)
{
    set id = ..IssueId(uid)
    quit:(id = "")
    set issue = ##class(SC.Data.Issue).%OpenId(id, 4)
    set data = {}.%FromJSON($select(issue.issueData '= "": issue.issueData, 1: "{}"))
    quit:(data.owner = "sam")
    set data.owner = "sam", data.withSamSince = data.answerDue
    set issue.issueData = data.%ToJSON()
    set issue.severity = 1
    set issue.description = $extract("Yours, Sam: "_data.supplier_" silent "_..#SILENTHOURS_" h on truck "_$extract(issue.impactedObjectId, 1, 8)_", window closed "_..Day(data.windowEnd)_". Call them or ask again", 1, 128)
    $$$ThrowOnError(issue.%Save())
}

/// Closes the issue in the SCO data model (resolution type bpl: closed by the process), with the supplier's name as
/// the resolution user and the answer as the note. Not SC.Core.Util.IssueUtil.WorkflowActionStatus: it waits for an
/// SCO workflow task, and this issue has none (it waits for a supplier outside SCO), so the call never returns.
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
ClassMethod Sco(call As %String, uid As %String) [ Private ]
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
    } catch ex {
        set err = ex
    }
    use io
    close "/dev/null"
    if $isobject(err) quit {"error": (err.DisplayString())}
    quit $select($isobject(result): result, 1: {"result": (result)})
}

/// A supplier's answer for one of his trucks in transit, from his page (source "supplier page") or the recorded day
/// ("recorded"): <var>body</var> {shipmentId, newDate: YYYY-MM-DD or YYYY-MM-DD HH:MM, lines: [{lineId, expirationDate}]}.
/// <var>supplierId</var> "" takes the supplier of the shipment (the recorded day). Checks: the truck is his and in
/// transit, the new date is not in the past and not more than MAXDAYSAHEAD days ahead, each line is a line of the
/// truck with a date. Then, in one transaction: the estimated and the updated time of arrival of the SCO supply
/// shipment become the new date, the answer is kept with the time it replaced, each line date becomes the line's
/// notice (with the date it replaced). Returns {code, body}: 200, 400 (bad answer), 403 (not his truck), 409 (arrived).
ClassMethod Record(supplierId As %String, body As %DynamicObject, source As %String, at As %String) As %DynamicObject
{
    set ship = body.shipmentId
    if (ship = "") || ($length(ship) > 64) quit {"code": 400, "body": {"reason": "badRequest", "error": "shipmentId is required"}}
    set id = "", sup = "", committed = "", eta = "", arrived = ""
    &sql(SELECT ID, supplierId, %ODBCOUT(committedTimeOfArrival), %ODBCOUT(estimatedTimeOfArrival), %ODBCOUT(actualTimeOfArrival)
         INTO :id, :sup, :committed, :eta, :arrived FROM SC_Data.SupplyShipment WHERE uid = :ship)
    // a truck of another supplier and a truck that does not exist answer the same
    if (SQLCODE '= 0) || ((supplierId '= "") && (sup '= supplierId)) quit {"code": 403, "body": {"reason": "notYourTruck", "error": "This truck is not one of yours"}}
    if arrived '= "" quit {"code": 409, "body": {"reason": "arrived", "error": ("This truck arrived on "_arrived)}}
    set now = ##class(DockDoor.Day).Now(), text = body.newDate
    set newEta = ##class(DockDoor.Day).Parse($select(text ? 4N1"-"2N1"-"2N: text_" "_..#DAYTIME, 1: text))
    if newEta = "" quit {"code": 400, "body": {"reason": "badRequest", "error": "newDate must be a date like 2026-12-14, or 2026-12-14 14:00"}}
    if $piece(now, " ") ] $piece(newEta, " ") quit {"code": 400, "body": {"reason": "inThePast", "error": ("The new date is before today, "_$piece(now, " "))}}
    set last = $zdate($zdateh($piece(now, " "), 3) + ..#MAXDAYSAHEAD, 3)
    if $piece(newEta, " ") ] last quit {"code": 400, "body": {"reason": "tooFar", "error": ("The new date is more than "_..#MAXDAYSAHEAD_" days ahead, after "_last)}}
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

    set name = ##class(DockDoor.Supplier.Window).SupplierName(sup), issue = "", kpi = ##class(DockDoor.Supplier.Window).#KPI
    &sql(SELECT TOP 1 uid INTO :issue FROM SC_Data.Issue WHERE triggerObjectId = :kpi AND impactedObjectId = :ship AND status <> 'closed' ORDER BY ID DESC)
    if SQLCODE '= 0 set issue = ""
    set answerId = "ANSWER-"_ship_"-"_$increment(^DockDoor("answerSeq"))
    tstart
    try {
        set s = ##class(SC.Data.SupplyShipment).%OpenId(id, 4)
        set s.estimatedTimeOfArrival = newEta, s.updatedEta = newEta
        $$$ThrowOnError(s.%Save())
        set a = ##class(SC.Data.SupplierAnswer).%New()
        set a.uid = answerId, a.supplyShipmentId = ship, a.supplierId = sup, a.answeredBy = name, a.answeredAt = at
        set a.previousEta = eta, a.newEta = newEta, a.issueId = issue, a.source = source, a.lineDates = 0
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

/// Undoes every answer (the time of arrival of each truck back to what it was before its first answer, the answers
/// and line notices removed) and ends the door issues (their processes end, SCO deletes the issues): the start of
/// the day again (DockDoor.Day.Start). Returns {answers, issues}.
ClassMethod Undo() As %DynamicObject
{
    set out = {"answers": 0, "issues": 0}
    kill first
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT supplyShipmentId, %ODBCOUT(previousEta) AS was FROM SC_Data.SupplierAnswer ORDER BY ID")
    while rs.%Next() {
        set out.answers = out.answers + 1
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
    kill ^DockDoor("promise"), ^DockDoor("pending")
    // the processes waiting on door issues end; then SCO deletes the issues of the KPI. SCO leaves the analysis of a
    // deleted issue in its queue, and its queue then stops on it, so an analysis not yet run is ended first
    do ##class(DockDoor.Supplier.Wait).EndAll()
    set kpi = ##class(DockDoor.Supplier.Window).#KPI
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT ID, uid FROM SC_Data.Issue WHERE triggerType = 'KPI' AND triggerObjectId = ?", kpi)
    while rs.%Next() {
        set id = rs.ID
        &sql(UPDATE SC_Core_Data_Internal.IssueAnalysis SET status = 'terminated' WHERE issueId = :id AND status = 'created')
        do ..Sco("DeleteIssue", rs.uid)
        set out.issues = out.issues + 1
    }
    quit out
}

}
