/// The warehouse clock of the door and the recorded day. Now() is the time every door rule reads. On the recorded day
/// (the default) it is a time of the day asOf that moves only forward and only when Advance moves it, never with the
/// wall clock; Live(1) switches to the wall clock of the server. The recorded day is a list of events with their
/// times, for now the answers of suppliers (data/gate/recorded-answers.json): Advance(to) plays every event up to that
/// time in time order, each at its own time, through the same service a live answer goes through, so the answers of
/// other suppliers arrive by themselves as the day goes on. Start() begins the day again: the clock at 09:00 of asOf
/// (every time in the contest data is 09:00), every event before it played.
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

/// Begins the day again: the clock at the first recorded event or STARTHOUR, whichever comes first, then forward to
/// STARTHOUR playing the events before it. The scans of the door (DockDoor.Gate.Receive.Undo), the answers given on
/// the supplier page, Sam's orders and the door issues are undone first (DockDoor.Supplier.Ask.Undo).
ClassMethod Start() As %DynamicObject
{
    lock +^DockDoor("clock"):30
    else  quit {"error": "the clock is busy"}
    // the scans of the door first: the trucks it received are in transit again
    set gate = ##class(DockDoor.Gate.Receive).Undo()
    set undone = ##class(DockDoor.Supplier.Ask).Undo()
    set undone.gate = gate
    kill ^DockDoor("played")
    set morning = ..Morning(), first = $order(^DockDoor("recorded", ""))
    set ^DockDoor("clock") = $select((first '= "") && (morning ] first): first, 1: morning)
    lock -^DockDoor("clock")
    set out = ..Advance(morning)
    set out.undone = undone
    quit out
}

/// Moves the clock forward to <var>to</var>: every recorded event up to it is played at its own time, the delivery
/// windows are read again at that time (DockDoor.Supplier.Window.Refresh: the SCO KPI issue step), the supplier
/// process checks its timers and the lots by the door are looked at against the air (DockDoor.Gate.Damp.Check).
/// Returns what was played.
ClassMethod Advance(to As %String) As %DynamicObject
{
    set to = ..Parse(to)
    quit:(to = "") {"error": "to must be a time like 2026-12-11 09:30"}
    lock +^DockDoor("clock"):30
    else  quit {"error": "the clock is busy"}
    set from = ..Now()
    if from ] to lock -^DockDoor("clock") quit {"error": "the clock only moves forward", "now": (from)}
    set played = []
    set t = ""
    for {
        set t = $order(^DockDoor("recorded", t))
        quit:(t = "")||(t ] to)
        set n = ""
        for {
            set n = $order(^DockDoor("recorded", t, n))
            quit:n=""
            continue:$data(^DockDoor("played", t, n))
            // the event at its own time (an event before the clock, at the start of the day, at the clock)
            if t ] ..Now() set ^DockDoor("clock") = t
            do ##class(DockDoor.Supplier.Window).Refresh()
            set a = {}.%FromJSON(^DockDoor("recorded", t, n))
            set result = ##class(DockDoor.Supplier.Service).Answer("", a, "recorded", ..Now())
            set ^DockDoor("played", t, n) = result.code
            do played.%Push({"time": (..Now()), "shipmentId": (a.shipmentId), "newDate": (a.newDate), "code": (result.code), "answer": (result.body)})
        }
    }
    set ^DockDoor("clock") = to
    set refresh = ##class(DockDoor.Supplier.Window).Refresh()
    lock -^DockDoor("clock")
    do ##class(DockDoor.Supplier.Service).Check()
    // soft goods by the door in damp air: issues opened, moves overdue handed to Sam
    set damp = ##class(DockDoor.Gate.Damp).Check()
    quit {"from": (from), "now": (to), "played": (played), "refresh": (refresh), "damp": (damp)}
}

}
