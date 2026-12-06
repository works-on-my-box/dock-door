/// SCO's own task (SC_MasterTask) runs the KPI issue step of every KPI every minute, at second 0. Two KPI issue steps
/// at the same moment, or a step while the cube of its KPI is built, close valid issues as no longer valid. The app's
/// own KPI issue steps, and its builds of a cube a KPI issue step reads, wait outside that moment: from
/// <var>before</var> seconds before the start of a minute to AFTER seconds after it.
Class DockDoor.ScoMinute
{

/// Seconds after the start of a minute the app waits for (SCO's step was seen up to 2 s after the start, its task ends
/// about 1 s after it).
Parameter AFTER = 5;

/// The steps kept in ^DockDoor("kpiStep") (Note).
Parameter KEEP = 2000;

/// Waits while the second of the minute (UTC) is from <var>before</var> seconds before the start of a minute to AFTER
/// seconds after it, until second AFTER of this minute or of the next one. Returns the seconds waited (0: no wait); at
/// most before + AFTER.
ClassMethod Wait(before As %Numeric = 2) As %Numeric
{
    set start = $zh, waited = 0
    for {
        set s = $piece($ztimestamp, ",", 2) # 60
        quit:((s >= ..#AFTER) && (s < (60 - before)))
        // a hang may end a millisecond early: the second is read again
        hang $select(s < ..#AFTER: ..#AFTER - s, 1: 60 - s + ..#AFTER)
        set waited = +$fnumber($zh - start, "", 3)
    }
    quit waited
}

/// The time now, UTC, with milliseconds: 2026-12-11T02:00:05.012Z.
ClassMethod Time() As %String
{
    quit $translate($zdatetime($ztimestamp, 3, 1, 3), " ", "T")_"Z"
}

/// Keeps a step of the app, {at, waited}, with its <var>kind</var> (windows: the delivery windows,
/// DockDoor.Supplier.Window.Refresh; humidity: the humidity feed, DockDoor.Humidity.Feed.Run), the last KEEP of them:
/// most steps run in the SCO production, where no answer carries them (GET /api/dock-door/day?kpiSteps=0).
ClassMethod Note(kind As %String, step As %DynamicObject)
{
    set n = $increment(^DockDoor("kpiStep"))
    set ^DockDoor("kpiStep", n) = {"n": (n), "kind": (kind), "at": (step.at), "waited": (step.waited)}.%ToJSON()
    kill ^DockDoor("kpiStep", n - ..#KEEP)
}

/// The steps kept after number <var>from</var>, oldest first.
ClassMethod Steps(from As %Integer = 0) As %DynamicArray
{
    set out = [], n = from
    for {
        set n = $order(^DockDoor("kpiStep", n))
        quit:n=""
        do out.%Push({}.%FromJSON(^DockDoor("kpiStep", n)))
    }
    quit out
}

}
