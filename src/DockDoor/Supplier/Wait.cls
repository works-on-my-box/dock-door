/// Business operation in the SCO production where the process AskProcess waits for its issue: a WaitRequest is answered
/// at once when what the issue waits for has already happened (DockDoor.Supplier.Ask.Outcome), else its response is
/// deferred and the issue is kept in ^DockDoor("waiting"). A CheckRequest (an answer came, the warehouse clock moved,
/// the timer ticked) looks at every waiting issue again and sends the deferred response of each issue whose outcome has
/// come: the answer, the truck, or the due time passed on the warehouse clock.
Class DockDoor.Supplier.Wait Extends Ens.BusinessOperation
{

Parameter INVOCATION = "Queue";

Method OnWait(request As DockDoor.Supplier.WaitRequest, Output response As DockDoor.Supplier.WaitResponse) As %Status
{
    lock +^DockDoor("waiting"):10
    if $data(^DockDoor("waiting", request.issueId)) {
        lock -^DockDoor("waiting")
        set response = ..Response($lb("duplicate"))
        quit $$$OK
    }
    set o = ##class(DockDoor.Supplier.Ask).Outcome(request.issueId, request.due)
    if o '= "" {
        lock -^DockDoor("waiting")
        set response = ..Response(o)
        quit $$$OK
    }
    set sc = ..DeferResponse(.token)
    if $$$ISOK(sc) set ^DockDoor("waiting", request.issueId) = $lb(token, request.due)
    lock -^DockDoor("waiting")
    quit sc
}

Method OnCheck(request As DockDoor.Supplier.CheckRequest, Output response As Ens.Response) As %Status
{
    if request.refresh do ##class(DockDoor.Supplier.Window).Refresh()
    if request.start && 'request.refresh do ##class(DockDoor.Supplier.Window).StartAnalyses()
    do ..Release()
    // the timer of the production on the wall clock: soft goods by the door in damp air too (DockDoor.Gate.Damp)
    if request.reason = "timer" do ##class(DockDoor.Gate.Damp).Check()
    quit $$$OK
}

/// Sends the deferred response of every waiting issue whose outcome has come; returns how many.
ClassMethod Release() As %Integer
{
    lock +^DockDoor("waiting"):10
    set n = 0, uid = ""
    for {
        set uid = $order(^DockDoor("waiting", uid))
        quit:uid=""
        set w = ^DockDoor("waiting", uid)
        set o = ##class(DockDoor.Supplier.Ask).Outcome(uid, $list(w, 2))
        continue:o=""
        kill ^DockDoor("waiting", uid)
        do ##class(Ens.Host).SendDeferredResponse($list(w, 1), ..Response(o))
        set n = n + 1
    }
    lock -^DockDoor("waiting")
    quit n
}

/// Ends the wait of every waiting issue (outcome reset): the start of the day again.
ClassMethod EndAll() As %Integer
{
    lock +^DockDoor("waiting"):10
    set n = 0, uid = ""
    for {
        set uid = $order(^DockDoor("waiting", uid))
        quit:uid=""
        do ##class(Ens.Host).SendDeferredResponse($list(^DockDoor("waiting", uid), 1), ..Response($lb("reset")))
        set n = n + 1
    }
    kill ^DockDoor("waiting")
    lock -^DockDoor("waiting")
    quit n
}

ClassMethod Response(o As %List) As DockDoor.Supplier.WaitResponse
{
    set r = ##class(DockDoor.Supplier.WaitResponse).%New()
    set r.outcome = $list(o, 1), r.by = $listget(o, 2), r.note = $listget(o, 3)
    quit r
}

XData MessageMap
{
<MapItems>
<MapItem MessageType="DockDoor.Supplier.WaitRequest"><Method>OnWait</Method></MapItem>
<MapItem MessageType="DockDoor.Supplier.CheckRequest"><Method>OnCheck</Method></MapItem>
</MapItems>
}

}
