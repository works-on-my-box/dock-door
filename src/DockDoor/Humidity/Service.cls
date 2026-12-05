/// Interoperability business service in the SCO production: runs the humidity feed
/// every CallInterval seconds (default one hour).
Class DockDoor.Humidity.Service Extends Ens.BusinessService
{

Parameter ADAPTER = "Ens.InboundAdapter";

Property LocationId As %String [ InitialExpression = "LOC-WARE-001" ];

/// The weather source the feed asks over HTTP, an Open-Meteo forecast address: http://weather:8080/v1/forecast (the
/// service weather of docker-compose.yml, the default of ./setup.sh) or https://api.open-meteo.com/v1/forecast. Empty:
/// the saved Open-Meteo answer of the app's files (DockDoor.Humidity.Feed).
Property WeatherUrl As %String(MAXLEN = 500);

Parameter SETTINGS = "LocationId:Basic,WeatherUrl:Basic";

Method OnProcessInput(pInput As %RegisteredObject, Output pOutput As %RegisteredObject) As %Status
{
    // not during the Docker build (iris.script): the service weather is not running yet, the setup reads the file
    quit:$get(^DockDoor("imageBuild")) $$$OK
    set source = ""
    try {
        set source = ##class(DockDoor.Humidity.Feed).Source(..WeatherUrl)
        set result = ##class(DockDoor.Humidity.Feed).Run(..LocationId, 0, source)
    } catch ex {
        set result = "failed: "_ex.DisplayString()
    }
    // the last run of the service: time (UTC), source and result (POST /api/dock-door/humidity/run shows it)
    set ^DockDoor("weatherService") = $lb($zdatetime($ztimestamp, 3), source, result)
    if $extract(result, 1, 7) = "failed:" $$$LOGERROR("Humidity feed "_result) quit $$$OK
    $$$LOGINFO(result)
    quit $$$OK
}

}
