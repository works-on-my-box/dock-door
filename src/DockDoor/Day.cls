/// The warehouse clock of the door and the recorded day. Now() is the time every door rule reads. On the recorded day
/// (the default) it is a time of the day asOf that moves only forward and only when Advance moves it, never with the
/// wall clock; Live(1) switches to the wall clock of the server. The recorded day is a list of events with their
/// times: the answers of suppliers (data/gate/recorded-answers.json) and the door's own records of the day
/// (data/gate/day.json: the arrivals of the trucks promised for it and the moves of lots). Advance(to) plays every
/// event up to that time in time order, each at its own time, through the same service a live one goes through: an
/// answer through the supplier service, an arrival or a move through the gate (DockDoor.Gate.Service). A scan at the
/// door at a later hour moves the clock there, so the day plays up to the hour of the action first: the scan of
/// cbe56f78 at 09:40 finds a4d7b9fc arrived at 09:20 (with Sam's order on its lines) and the answers given by 09:40.
/// Start() begins the day again: the clock at 09:00 of asOf (every time in the contest data is 09:00), every event
/// before it played. Settled() says when the supplier process has caught up with the clock.
Class DockDoor.Day
{

/// The hour the door day starts.
Parameter STARTHOUR = 9;

/// The time on the warehouse clock, YYYY-MM-DD HH:MM:SS.
ClassMethod Now() As %String
{
    if $get(^DockDoor("clock", "live")) quit $zdatetime($horolog, 3)
    quit $get(^DockDoor("clock"), ..Morning())
}

/// The start of the door day: STARTHOUR of the day asOf.
ClassMethod Morning() As %String
{
    quit ##class(DockDoor.AsOf).Date()_" "_$translate($justify(..#STARTHOUR, 2), " ", "0")_":00:00"
}

/// Wall clock (1) or the recorded day (0).
ClassMethod Live(on As %Boolean = 1)
{
    set ^DockDoor("clock", "live") = ''on
}

/// <var>ts</var> moved by <var>seconds</var> (YYYY-MM-DD HH:MM:SS both ways).
ClassMethod Add(ts As %String, seconds As %Numeric) As %String
{
    set h = $zdatetimeh(ts, 3)
    set s = (+h * 86400) + $piece(h, ",", 2) + (seconds \ 1)
    quit $zdatetime((s \ 86400)_","_(s # 86400), 3)
}

/// Hours from <var>from</var> to <var>to</var>.
ClassMethod Hours(from As %String, to As %String) As %Numeric
{
    set a = $zdatetimeh(from, 3), b = $zdatetimeh(to, 3)
    quit (($piece(b, ",") - $piece(a, ",")) * 86400 + $piece(b, ",", 2) - $piece(a, ",", 2)) / 3600
}

/// A time as the API takes it: YYYY-MM-DD HH:MM[:SS] or YYYY-MM-DDTHH:MM[:SS]; "" when it is not one.
ClassMethod Parse(text As %String) As %String
{
    set text = $translate(text, "T", " ")
    if text ? 4N1"-"2N1"-"2N1" "2N1":"2N set text = text_":00"
    quit:(text '? 4N1"-"2N1"-"2N1" "2N1":"2N1":"2N) ""
    set h = $zdatetimeh(text, 3, , , , , , , , -1)
    quit:(h = -1) ""
    quit $zdatetime(h, 3)
}

/// Replaces the recorded events with <var>answers</var> (a JSON array of answers: shipmentId, answeredAt, newDate and
/// optionally lines, each with lineId and expirationDate).
ClassMethod Record(answers As %DynamicArray) As %Integer
{
    kill ^DockDoor("recorded")
    set n = 0, iter = answers.%GetIterator()
    while iter.%GetNext(, .a) {
        set t = ..Parse(a.answeredAt)
        continue:t=""
        set n = n + 1, ^DockDoor("recorded", t, n) = a.%ToJSON()
    }
    quit n
}

/// Loads the recorded answers of the file, when it exists; returns the number loaded.
ClassMethod LoadFile(file As %String) As %Integer
{
    quit:'##class(%File).Exists(file) 0
    set data = {}.%FromJSONFile(file)
    quit ..Record($select(data.%IsA("%DynamicArray"): data, 1: data.answers))
}

/// Loads the door's own records of the day into the recorded day: each arrival of data/gate/day.json at its time
/// (key "arrival" and the shipment id) and each move (key "move" and the lot number). Returns how many.
ClassMethod LoadDoor() As %Integer
{
    kill ^DockDoor("recordedDoor")
    set day = ##class(DockDoor.Gate.Receive).Records(), n = 0
    for kind = "arrivals", "moves" {
        set list = day.%Get(kind)
        continue:'$isobject(list)
        set iter = list.%GetIterator()
        while iter.%GetNext(, .x) {
            set t = ..Parse(x.at)
            continue:t=""
            if kind = "arrivals" {
                set ^DockDoor("recordedDoor", t, "arrival "_x.shipmentId) = {"kind": "arrival", "shipmentId": (x.shipmentId)}.%ToJSON()
            } else {
                set ^DockDoor("recordedDoor", t, "move "_x.lotNumber) = {"kind": "move", "lotNumber": (x.lotNumber), "shipmentId": (x.shipmentId)}.%ToJSON()
            }
            set n = n + 1
        }
    }
    quit n
}

/// Begins the day again: the clock at the first recorded event or STARTHOUR, whichever comes first, then forward to
/// STARTHOUR playing the events before it. The scans of the door (DockDoor.Gate.Receive.Undo), the answers given on
/// the supplier page, Sam's orders and the door issues are undone first (DockDoor.Supplier.Ask.Undo); the door's
/// records of the day are loaded again (LoadDoor). The company's rule of whom to call first goes back to floor.
ClassMethod Start() As %DynamicObject
{
    // the company's rule of whom to call first back to its default, before the locks of the day: the next visitor of
    // a seat of the online demo does not get the rule of the one before (nothing is written when it is floor already)
    do ##class(DockDoor.Setup).ProcessSettings("", "", "floor")
    // no reading of the windows from before the start runs in the middle of it (DockDoor.Supplier.Window.Refresh)
    lock +^DockDoor("windows"):30
    else  quit {"error": "the windows are being read"}
    set out = ..Begin()
    lock -^DockDoor("windows")
    quit out
}

ClassMethod Begin() As %DynamicObject [ Private ]
{
    lock +^DockDoor("clock"):30
    else  quit {"error": "the clock is busy"}
    // the scans of the door first: the trucks it received are in transit again
    set gate = ##class(DockDoor.Gate.Receive).Undo()
    set undone = ##class(DockDoor.Supplier.Ask).Undo()
    set undone.gate = gate
    kill ^DockDoor("played")
    do ..LoadDoor()
    set morning = ..Morning(), first = $order(^DockDoor("recorded", ""))
    set ^DockDoor("clock") = $select((first '= "") && (morning ] first): first, 1: morning)
    lock -^DockDoor("clock")
    // the issues are gone: the windows are read before anything else
    set out = ..Advance(morning, "", 1, 1)
    set out.undone = undone
    quit out
}

/// Moves the clock forward to <var>to</var>: every recorded event up to it is played at its own time, in time order -
/// the answers of suppliers and, with <var>door</var>, the door's own records (with door 0 those up to <var>to</var>
/// are skipped: they do not happen). <var>except</var> is the key of the door's record that the scan calling this is
/// itself ("arrival <shipment id>" or "move <lot number>"): it is not played again. On a new day, and first of all
/// with <var>read</var>, the delivery windows are read again (DockDoor.Supplier.Window.Refresh: the SCO KPI issue step;
/// within a day every answer and arrival has the windows read again by itself); then the supplier process checks its
/// timers and the lots by the door are looked at against the air (DockDoor.Gate.Damp.Check). Returns what was played
/// and refresh, the last reading of the windows of this call (null when there was none).
ClassMethod Advance(to As %String, except As %String = "", door As %Boolean = 1, read As %Boolean = 0) As %DynamicObject
{
    set to = ..Parse(to)
    quit:(to = "") {"error": "to must be a time like 2026-12-11 09:30"}
    lock +^DockDoor("clock"):30
    else  quit {"error": "the clock is busy"}
    set from = ..Now()
    if from ] to lock -^DockDoor("clock") quit {"error": "the clock only moves forward", "now": (from)}
    // the day the windows were read on, and the last reading of this call
    set readDay = $select(read: "", 1: $piece(from, " ")), refresh = ""
    // the events up to the time: the answers first at a time, then the door's records
    kill events
    for g = "recorded", "recordedDoor" {
        set t = ""
        for {
            set t = $order(^DockDoor(g, t))
            quit:(t = "")||(t ] to)
            set n = ""
            for {
                set n = $order(^DockDoor(g, t, n))
                quit:n=""
                continue:$data(^DockDoor("played", t, n))
                set events(t, g, n) = ""
            }
        }
    }
    set played = []
    set t = ""
    for {
        set t = $order(events(t))
        quit:t=""
        set g = ""
        for {
            set g = $order(events(t, g))
            quit:g=""
            set n = ""
            for {
                set n = $order(events(t, g, n))
                quit:n=""
                set e = {}.%FromJSON(^DockDoor(g, t, n))
                if (g = "recordedDoor") && ((n = except) || 'door) {
                    set ^DockDoor("played", t, n) = $select(n = except: "scanned", 1: "skipped")
                    continue
                }
                // the event at its own time (an event before the clock, at the start of the day, at the clock)
                if t ] ..Now() set ^DockDoor("clock") = t
                if $piece(..Now(), " ") '= readDay set refresh = ##class(DockDoor.Supplier.Window).Refresh(), readDay = $piece(..Now(), " ")
                if g = "recorded" {
                    set result = ##class(DockDoor.Supplier.Service).Answer("", e, "recorded", ..Now())
                    set ^DockDoor("played", t, n) = result.code
                    do played.%Push({"time": (..Now()), "kind": "answer", "shipmentId": (e.shipmentId), "newDate": (e.newDate), "code": (result.code), "answer": (result.body)})
                } else {
                    set result = ..PlayDoor(e)
                    set ^DockDoor("played", t, n) = result.code
                    do played.%Push({"time": (..Now()), "kind": (e.kind), "shipmentId": (e.shipmentId), "lotNumber": (e.lotNumber), "code": (result.code), "result": (result.body)})
                }
            }
        }
    }
    set ^DockDoor("clock") = to
    if $piece(to, " ") '= readDay set refresh = ##class(DockDoor.Supplier.Window).Refresh()
    lock -^DockDoor("clock")
    do ##class(DockDoor.Supplier.Service).Check()
    // soft goods by the door in damp air: issues opened, moves overdue handed to Sam
    set damp = ##class(DockDoor.Gate.Damp).Check()
    set out = {"from": (from), "now": (to), "played": (played), "refresh": (refresh), "damp": (damp)}
    if refresh = "" do out.%Set("refresh", "", "null")
    quit out
}

/// A record of the door played at the clock, as the scanner would post it: through the gate (DockDoor.Gate.Service),
/// or, when the gate itself is playing the day (a scan at a later hour), straight in its own job. Returns {code, body}.
ClassMethod PlayDoor(e As %DynamicObject) As %DynamicObject
{
    set body = $select(e.kind = "arrival": {"shipmentId": (e.shipmentId)}, 1: {"lotNumber": (e.lotNumber)})
    quit:'$get(%DockDoorGate) ##class(DockDoor.Gate.Service).Send(e.kind, body, "scanner")
    quit $select(e.kind = "arrival": ##class(DockDoor.Gate.Receive).Arrival(body, "scanner"), 1: ##class(DockDoor.Gate.Receive).Move(body, "scanner"))
}

/// The door's day has caught up with its clock: every truck that has missed its window on the clock has its door
/// issue (the SCO KPI issue step), every open door issue (of the KPI and of Sam's orders) has been asked by its
/// process and none is past its due time without having gone to Sam, and every supplier answer has closed its issue.
/// POST /api/dock-door/demo/start-over answers only then.
ClassMethod Settled() As %Boolean
{
    set ask = "DockDoor.Supplier.Ask", w = "DockDoor.Supplier.Window", kpi = ##class(DockDoor.Supplier.Window).#KPI, settled = 1
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, supplierId, %ODBCOUT(committedTimeOfArrival) AS committed FROM SC_Data.SupplyShipment WHERE actualTimeOfArrival IS NULL")
    quit:(rs.%SQLCODE < 0) 0
    while rs.%Next() {
        continue:($classmethod(w, "State", rs.uid, rs.supplierId, rs.committed) '= "Missed")
        set ship = rs.uid, issue = ""
        &sql(SELECT TOP 1 uid INTO :issue FROM SC_Data.Issue WHERE triggerObjectId = :kpi AND impactedObjectId = :ship AND status <> 'closed')
        if SQLCODE '= 0 set settled = 0 quit
    }
    quit:'settled 0
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid FROM SC_Data.Issue WHERE status <> 'closed' AND ((triggerType = 'KPI' AND triggerObjectId = ?)"
        _" OR (triggerType = 'externalEvent' AND triggerObjectId = ?))", kpi, $parameter(ask, "ORDERS"))
    quit:(rs.%SQLCODE < 0) 0
    while rs.%Next() {
        set p = $classmethod(ask, "Process", rs.uid)
        if '$isobject(p) || (p.state = "opened") || (p.state = "silent") set settled = 0 quit
    }
    quit:'settled 0
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT TOP 1 a.uid FROM SC_Data.SupplierAnswer a JOIN SC_Data.Issue i ON i.uid = a.issueId WHERE i.status <> 'closed'")
    quit:(rs.%SQLCODE < 0) 0
    quit 'rs.%Next()
}

}
