/// The delivery window of a supply shipment in transit: from the date the supplier promised (the committed time of
/// arrival, or the new date of his last answer, DockDoor.Supplier.Ask) to that date plus the supplier's usual delay,
/// whole days. The usual delay is the 80th percentile (nearest rank) of the days between the committed date and the
/// delivery of the supplier's shipments delivered by asOf, at least 0 (tests/gate_numbers.py counts the same without
/// IRIS). On the day of the warehouse clock (DockDoor.Day) a truck is in its window, has missed it (the last day of
/// the window is over) or is due later. The cube MissedWindowCube carries the state, the KPI MissedWindows counts the
/// missed trucks, and the SCO KPI issue step opens a SupplierOwesDate issue for each of them (Refresh).
Class DockDoor.Supplier.Window
{

Parameter KPI = "MissedWindows";

Parameter CUBE = "MissedWindowCube";

/// The issue analysis process of the KPI (and of the issues of lines Sam turned back) in the SCO production: ask the
/// supplier, wait, hand over to Sam.
Parameter PROCESS = "DockDoor.Supplier.AskProcess";

/// The usual delay of each supplier in days on asOf (default the app's asOf), kept in ^DockDoor("usual", supplierId)
/// for the cube build.
ClassMethod Usual(asOf As %String = "") [ Language = python ]
{
import datetime, math, iris
g = iris.gref("^DockDoor")
asOf = asOf or iris.cls("DockDoor.AsOf").Date()
day0 = datetime.date.fromisoformat(asOf)
delays = {}
rows = iris.sql.exec("SELECT supplierId, %ODBCOUT(committedTimeOfArrival), %ODBCOUT(actualTimeOfArrival) FROM SC_Data.SupplyShipment"
                     " WHERE actualTimeOfArrival IS NOT NULL AND committedTimeOfArrival IS NOT NULL")
for sid, committed, actual in rows:
    delivered = datetime.date.fromisoformat(str(actual)[:10])
    if delivered <= day0:
        delays.setdefault(sid, []).append((delivered - datetime.date.fromisoformat(str(committed)[:10])).days)
g.kill(["usual"])
for sid, v in delays.items():
    v.sort()
    g[["usual", sid]] = max(0, v[math.ceil(len(v) * 4 / 5) - 1])
g[["usual"]] = asOf
}

/// The usual delay of a supplier in days.
ClassMethod UsualDays(supplierId As %String) As %Integer
{
    if $get(^DockDoor("usual")) '= ##class(DockDoor.AsOf).Date() do ..Usual()
    quit +$get(^DockDoor("usual", supplierId))
}

/// The date the supplier promises now: the new date of his last answer for the shipment, else the committed one.
ClassMethod Promise(uid As %String, committed As %String) As %String
{
    quit $piece($get(^DockDoor("promise", uid), committed), " ")
}

/// The last day of the window (YYYY-MM-DD).
ClassMethod End(uid As %String, supplierId As %String, committed As %String) As %String
{
    quit $zdate($zdateh(..Promise(uid, committed), 3) + ..UsualDays(supplierId), 3)
}

/// The state of a truck in transit on the day of the warehouse clock: Missed, In window or Later.
ClassMethod State(uid As %String, supplierId As %String, committed As %String) As %String
{
    quit:(committed = "") "No date"
    set today = $piece(##class(DockDoor.Day).Now(), " "), from = ..Promise(uid, committed)
    quit:(today ] ..End(uid, supplierId, committed)) "Missed"
    quit:(from ] today) "Later"
    quit "In window"
}

/// The name of a supplier in the SCO supplier master.
ClassMethod SupplierName(supplierId As %String) As %String
{
    set name = ""
    &sql(SELECT name INTO :name FROM SC_Data.Supplier WHERE uid = :supplierId)
    quit $select(SQLCODE = 0: name, 1: supplierId)
}

/// Reads the windows again on the warehouse clock: the cube is built again (SCO keeps only its own cubes current),
/// the SCO KPI issue step opens an issue for every truck that has newly missed its window, and the issue analysis
/// (the process PROCESS) is started for every open issue of the KPI, and of a line Sam turned back, that has none: SCO
/// starts it by itself only for the issues its own minute task opens. SCO's task of every minute runs the KPI issue
/// step at second 0: the build and the step wait outside that moment and SCO's task (DockDoor.ScoMinute). Returns
/// {cube, kpi, newIssue, existIssue, closedIssue, analysesStarted, kpiStep}: kpiStep {at, waited, task, afterTask,
/// taskWaited}, the time the build and the step began (UTC), the seconds they waited and how they found SCO's task.
ClassMethod Refresh() As %DynamicObject
{
    // one reading at a time, and none in the middle of the start of the day (DockDoor.Day.Start holds the lock while
    // it undoes the day and reads the windows again): a reading of the cube before the start must not close the
    // issues the start has opened
    lock +^DockDoor("windows"):30
    set locked = $test
    do ..Usual()
    // a build empties the cube until it ends, and SCO's own KPI issue step at second 0 of each minute would then close
    // the issues of the trucks it misses as no longer valid: the build and the step (well under 2 s) begin outside it,
    // and not while SCO's task runs or 2 s after it
    set kpiStep = ##class(DockDoor.ScoMinute).Step(2)
    do ##class(DockDoor.ScoMinute).Note("windows", kpiStep)
    // a build already running in another job (ERROR #20005): tried again every 0.1 s, at most 3 s
    for try = 1:1:30 {
        set sc = ##class(%DeepSee.Utils).%BuildCube(..#CUBE, 0, 0)
        quit:($$$ISOK(sc) || '$system.Status.Equals(sc, 20005) || (try = 30))
        hang 0.1
    }
    set out = {"cube": ($select($$$ISOK(sc): "built", 1: $system.Status.GetErrorText(sc)))}
    try {
        set step = ##class(DockDoor.KpiReader).UpdateIssues(..#KPI)
        set out.kpi = ##class(DockDoor.KpiReader).Value(..#KPI)
        set out.newIssue = step.newIssue, out.existIssue = step.existIssue, out.closedIssue = step.closedIssue
    } catch ex {
        set out.error = ex.DisplayString()
    }
    set out.analysesStarted = ..StartAnalyses(), out.kpiStep = kpiStep
    if locked lock -^DockDoor("windows")
    quit out
}

/// Starts the issue analysis (the process PROCESS) of every open door issue that has none: of the KPI, and of a line
/// Sam turned back. SCO queues the analysis and its own queue (the service Queue Issue Analysis) takes one a second;
/// each one is handed at once to SCO's runner of the analyses (Run Issue Analysis), so that sixteen issues of a new
/// morning are asked within a second or two, not sixteen (DockDoor.Supplier.Service.Run). Returns how many.
ClassMethod StartAnalyses() As %Integer
{
    set started = 0, kpi = ..#KPI
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT i.ID, i.uid FROM SC_Data.Issue i WHERE ((i.triggerType = 'KPI' AND i.triggerObjectId = ?) OR (i.triggerType = 'externalEvent' AND i.triggerObjectId = ?))"
        _" AND i.status <> 'closed' AND NOT EXISTS (SELECT 1 FROM SC_Core_Data_Internal.IssueAnalysis a WHERE a.issueId = i.ID)", kpi, ##class(DockDoor.Supplier.Ask).#ORDERS)
    while rs.%Next() {
        set result = ##class(DockDoor.Supplier.Ask).RunAnalysis(rs.uid)
        do ##class(DockDoor.Supplier.Service).Run(rs.ID)
        set started = started + 1
    }
    quit started
}

}
