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
/// starts it by itself only for the issues its own minute task opens. Returns {cube, kpi, newIssue, existIssue, closedIssue, analysesStarted}.
ClassMethod Refresh() As %DynamicObject
{
    do ..Usual()
    for try = 1:1:3 {
        set sc = ##class(%DeepSee.Utils).%BuildCube(..#CUBE, 0, 0)
        quit:($$$ISOK(sc) || '$system.Status.Equals(sc, 20005) || (try = 3))
        hang 1
    }
    set out = {"cube": ($select($$$ISOK(sc): "built", 1: $system.Status.GetErrorText(sc)))}
    try {
        set step = ##class(DockDoor.KpiReader).UpdateIssues(..#KPI)
        set out.kpi = ##class(DockDoor.KpiReader).Value(..#KPI)
        set out.newIssue = step.newIssue, out.existIssue = step.existIssue, out.closedIssue = step.closedIssue
    } catch ex {
        set out.error = ex.DisplayString()
    }
    set out.analysesStarted = ..StartAnalyses()
    quit out
}

/// Starts the issue analysis (the process PROCESS) of every open door issue that has none: of the KPI, and of a line
/// Sam turned back. Returns how many.
ClassMethod StartAnalyses() As %Integer
{
    set started = 0, kpi = ..#KPI
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT i.ID, i.uid FROM SC_Data.Issue i WHERE ((i.triggerType = 'KPI' AND i.triggerObjectId = ?) OR (i.triggerType = 'externalEvent' AND i.triggerObjectId = ?))"
        _" AND i.status <> 'closed' AND NOT EXISTS (SELECT 1 FROM SC_Core_Data_Internal.IssueAnalysis a WHERE a.issueId = i.ID)", kpi, ##class(DockDoor.Supplier.Ask).#ORDERS)
    while rs.%Next() {
        set result = ##class(DockDoor.Supplier.Ask).RunAnalysis(rs.uid)
        set started = started + 1
    }
    quit started
}

}
