/// Business service in the SCO production, the timer of the supplier process: every CallInterval seconds it asks the
/// operation Wait to look at the waiting issues against the warehouse clock (a supplier silent past his due time goes
/// to Sam). On the wall clock (DockDoor.Day.Live) it also reads the windows again. Its first run after the start of
/// the production begins the recorded day when it has not begun (DockDoor.Day.Start).
Class DockDoor.Supplier.Timer Extends Ens.BusinessService
{

Parameter ADAPTER = "Ens.InboundAdapter";

Method OnProcessInput(pInput As %RegisteredObject, Output pOutput As %RegisteredObject) As %Status
{
    // not during the Docker build (iris.script): the day begins when the container runs
    quit:$get(^DockDoor("imageBuild")) $$$OK
    if '$data(^DockDoor("clock")) && '$get(^DockDoor("clock", "live")) {
        set result = ##class(DockDoor.Day).Start()
        $$$LOGINFO("The recorded day begins: "_result.%ToJSON())
        quit $$$OK
    }
    set check = ##class(DockDoor.Supplier.CheckRequest).%New()
    set check.refresh = ''$get(^DockDoor("clock", "live")), check.reason = "timer"
    quit ..SendRequestAsync("DockDoor.Supplier.Wait", check)
}

}
