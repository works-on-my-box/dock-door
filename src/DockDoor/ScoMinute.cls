/// SCO's own task (SC_MasterTask) runs the KPI issue step of every KPI every minute, at second 0. Two KPI issue steps
/// at the same moment, or a step while the cube of its KPI is built, close valid issues as no longer valid. The app's
/// own KPI issue steps, and its builds of a cube a KPI issue step reads, wait outside that moment: from
/// <var>before</var> seconds before the start of a minute to AFTER seconds after it, while SCO's task runs (it runs
/// longer while SCO closes an issue, about 5 s each, and when the machine is busy) and TASKGAP seconds after it ends.
Class DockDoor.ScoMinute
{

/// Seconds after the start of a minute the app waits for (SCO's step was seen up to 2 s after the start, its task ends
/// about 1 s after it).
Parameter AFTER = 5;

/// Seconds after the end of SCO's task the app waits for (its record has whole seconds: the step begins when the second
/// of its end is more than TASKGAP seconds back).
Parameter TASKGAP = 2;

/// The most seconds a call waits for SCO's task and TASKGAP after it; then the step goes (task: timeout).
Parameter TASKMAX = 10;

/// The same while the Docker image is built (^DockDoor("imageBuild")): SCO's task runs longer then.
Parameter TASKMAXBUILD = 60;

/// The steps kept in ^DockDoor("kpiStep") (Note).
Parameter KEEP = 2000;

/// Waits while the second of the minute (UTC) is from <var>before</var> seconds before the start of a minute to AFTER
/// seconds after it, while SCO's task runs and until TASKGAP seconds after it ends (for the task at most TASKMAX
/// seconds, TASKMAXBUILD during the build of the image); after every wait all three are read again. Returns the seconds
/// waited (0: no wait). <var>task</var>: idle (the task had ended, no wait for it), waited (the call waited for its end
/// or TASKGAP after it), timeout (it ran longer than the limit: the step goes), unknown (its record was not read: only
/// the clock counts). <var>afterTask</var>: whole seconds from its end to the step ("" with timeout and unknown).
/// <var>taskWaited</var>: the seconds waited for the task, part of the seconds returned.
ClassMethod Wait(before As %Numeric = 2, Output task As %String, Output afterTask As %Integer, Output taskWaited As %Numeric) As %Numeric
{
    set start = $zh, waited = 0, task = "idle", afterTask = "", taskWaited = 0
    set max = $select($get(^DockDoor("imageBuild")): ..#TASKMAXBUILD, 1: ..#TASKMAX)
    for {
        set s = $piece($ztimestamp, ",", 2) # 60
        if (s >= ..#AFTER) && (s < (60 - before)) {
            // outside SCO's minute by the clock: then SCO's task, unless its record was not read or it ran too long
            quit:(task="unknown")||(task="timeout")
            set afterTask = ..AfterTask()
            if afterTask = "" { set task = "unknown" quit }
            quit:afterTask>..#TASKGAP
            if taskWaited >= max { set task = "timeout", afterTask = "" quit }
            set task = "waited", t = $zh
            hang 0.5
            set taskWaited = +$fnumber(taskWaited + $zh - t, "", 3)
        } else {
            // a hang may end a millisecond early: the second is read again
            hang $select(s < ..#AFTER: ..#AFTER - s, 1: 60 - s + ..#AFTER)
        }
        set waited = +$fnumber($zh - start, "", 3)
    }
    quit waited
}

/// Waits as Wait(<var>before</var>) and returns the step that begins now: {at, waited, task, afterTask, taskWaited},
/// the time (UTC) and what Wait found.
ClassMethod Step(before As %Numeric = 2) As %DynamicObject
{
    set waited = ..Wait(before, .task, .afterTask, .taskWaited)
    set step = {"at": (..Time()), "waited": (waited), "task": (task)}
    if afterTask '= "" set step.afterTask = afterTask
    set step.taskWaited = taskWaited
    quit step
}

/// Whole seconds from the end of SCO's task SC_MasterTask to now, by its record in %SYS.Task (the task manager writes
/// $horolog): -1 while it runs (LastFinished is 0 then), "" when the record is not read.
ClassMethod AfterTask() As %String
{
    set after = ""
    try {
        set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT LastFinished FROM %SYS.Task WHERE Name = 'SC_MasterTask'")
        if rs.%Next() {
            set end = rs.LastFinished, now = $horolog
            set after = $select(+end = 0: -1, 1: (+now - +end) * 86400 + $piece(now, ",", 2) - $piece(end, ",", 2))
        }
    } catch ex {
        set after = ""
    }
    quit after
}

/// The time now, UTC, with milliseconds: 2026-12-11T02:00:05.012Z.
ClassMethod Time() As %String
{
    quit $translate($zdatetime($ztimestamp, 3, 1, 3), " ", "T")_"Z"
}

/// Keeps a step of the app, {at, waited, task, afterTask, taskWaited} (Step), with its <var>kind</var> (windows: the
/// delivery windows, DockDoor.Supplier.Window.Refresh; humidity: the humidity feed, DockDoor.Humidity.Feed.Run), the
/// last KEEP of them: most steps run in the SCO production, where no answer carries them (GET
/// /api/dock-door/day?kpiSteps=0).
ClassMethod Note(kind As %String, step As %DynamicObject)
{
    set n = $increment(^DockDoor("kpiStep"))
    set kept = {"n": (n), "kind": (kind)}, iter = step.%GetIterator()
    while iter.%GetNext(.key, .value) { do kept.%Set(key, value) }
    set ^DockDoor("kpiStep", n) = kept.%ToJSON()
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
