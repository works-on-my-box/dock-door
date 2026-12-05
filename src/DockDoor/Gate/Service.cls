/// Business service in the SCO production where the scans of the dock door come in: the scanner or the warehouse system
/// posts them to the API (POST /api/dock-door/gate/arrival and /gate/move, DockDoor.Api.Rest). The service hands each
/// scan to the operation DockDoor.Gate.Receive, which writes it into SCO in the production, and returns its result.
/// No adapter: Send hands the scan to it with Ens.Director.CreateBusinessService.
Class DockDoor.Gate.Service Extends Ens.BusinessService
{

/// How long the service waits for the operation, in seconds.
Parameter TIMEOUT = 60;

Method OnProcessInput(pInput As DockDoor.Gate.EventRequest, Output pOutput As DockDoor.Gate.EventResponse) As %Status
{
    quit ..SendRequestSync("DockDoor.Gate.Receive", pInput, .pOutput, ..#TIMEOUT)
}

/// A scan through the service: {code, body}. <var>kind</var>: arrival or move.
ClassMethod Send(kind As %String, body As %DynamicObject, by As %String) As %DynamicObject
{
    set sc = ##class(Ens.Director).CreateBusinessService("DockDoor.Gate.Service", .service)
    if $$$ISERR(sc) quit {"code": 503, "body": {"error": ("The gate service is not running: "_$system.Status.GetErrorText(sc))}}
    set request = ##class(DockDoor.Gate.EventRequest).%New()
    set request.kind = kind, request.body = body.%ToJSON(), request.by = by
    set sc = service.ProcessInput(request, .response)
    if $$$ISERR(sc) || '$isobject($get(response)) quit {"code": 500, "body": {"error": ($system.Status.GetErrorText(sc))}}
    quit {"code": (response.code), "body": ({}.%FromJSON(response.body))}
}

}
