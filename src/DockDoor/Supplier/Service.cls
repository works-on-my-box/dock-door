/// Business service in the SCO production where a supplier's answer comes in: from his page (the supplier page API,
/// DockDoor.Supplier.Rest) and from the recorded day (DockDoor.Day). It writes the answer into SCO at once
/// (DockDoor.Supplier.Ask.Record: the new date of the supply shipment, the answer, the line notices) and sends the
/// operation Wait a CheckRequest with refresh: the windows are read again (the truck leaves the missed ones) and the
/// process waiting on the truck's issue gets the answer and closes the issue. A CheckRequest given to the service is
/// passed on as it is, and so is an issue analysis to run (to SCO's runner, Run). No adapter: Answer, Check and Run
/// hand their input to it with Ens.Director.CreateBusinessService.
Class DockDoor.Supplier.Service Extends Ens.BusinessService
{

Method OnProcessInput(pInput As %RegisteredObject, Output pOutput As %RegisteredObject) As %Status
{
    if pInput.%IsA("DockDoor.Supplier.AnswerRequest") {
        set result = ##class(DockDoor.Supplier.Ask).Record(pInput.question, {}.%FromJSON(pInput.body), pInput.source, pInput.at)
        set pOutput = ##class(DockDoor.Supplier.AnswerResponse).%New()
        set pOutput.code = result.code, pOutput.body = result.body.%ToJSON()
        quit:(result.code '= 200) $$$OK
        set check = ##class(DockDoor.Supplier.CheckRequest).%New()
        set check.refresh = 1, check.reason = "answer "_result.body.answerId
        quit ..SendRequestAsync("DockDoor.Supplier.Wait", check)
    }
    if pInput.%IsA("DockDoor.Supplier.CheckRequest") quit ..SendRequestAsync("DockDoor.Supplier.Wait", pInput)
    if pInput.%IsA("SC.Core.BP.Message.RunIssueAnalysisRequest") quit ..SendRequestAsync(..#RUNNER, pInput)
    quit $$$ERROR($$$GeneralError, "not an answer, a check or an issue analysis to run")
}

/// SCO's runner of the issue analyses in its production.
Parameter RUNNER = "Run Issue Analysis";

/// Hands the queued issue analysis of an issue (<var>issueRowId</var>, the row ID of SC_Data.Issue) to SCO's runner
/// at once, as SCO's own queue does one a second: only while the analysis is still queued (status created).
ClassMethod Run(issueRowId As %String) As %Status
{
    set status = ""
    &sql(SELECT TOP 1 status INTO :status FROM SC_Core_Data_Internal.IssueAnalysis WHERE issueId = :issueRowId ORDER BY ID DESC)
    quit:((SQLCODE '= 0) || (status '= "created")) $$$OK
    set sc = ##class(Ens.Director).CreateBusinessService("DockDoor.Supplier.Service", .service)
    quit:$$$ISERR(sc) sc
    set request = ##class(SC.Core.BP.Message.RunIssueAnalysisRequest).%New()
    set request.issueId = issueRowId
    quit service.ProcessInput(request)
}

/// A supplier's answer through the service: {code, body}. <var>question</var>: the issue uid of the link, "" on the
/// recorded day.
ClassMethod Answer(question As %String, body As %DynamicObject, source As %String, at As %String) As %DynamicObject
{
    set sc = ##class(Ens.Director).CreateBusinessService("DockDoor.Supplier.Service", .service)
    if $$$ISERR(sc) quit {"code": 503, "body": {"error": ("The supplier service is not running: "_$system.Status.GetErrorText(sc))}}
    set request = ##class(DockDoor.Supplier.AnswerRequest).%New()
    set request.question = question, request.body = body.%ToJSON(), request.source = source, request.at = at
    set sc = service.ProcessInput(request, .response)
    if $$$ISERR(sc) || '$isobject($get(response)) quit {"code": 500, "body": {"error": ($system.Status.GetErrorText(sc))}}
    quit {"code": (response.code), "body": ({}.%FromJSON(response.body))}
}

/// Asks the operation Wait to look at every waiting issue (refresh: read the windows again first; start: start the
/// process of every door issue that has none).
ClassMethod Check(refresh As %Boolean = 0, reason As %String = "", start As %Boolean = 0) As %Status
{
    set sc = ##class(Ens.Director).CreateBusinessService("DockDoor.Supplier.Service", .service)
    quit:$$$ISERR(sc) sc
    set check = ##class(DockDoor.Supplier.CheckRequest).%New()
    set check.refresh = refresh, check.reason = reason, check.start = start
    quit service.ProcessInput(check)
}

}
