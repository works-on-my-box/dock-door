/// Humidity Alerts: pulls hourly relative humidity for the warehouse from a weather source into the SCO data
/// model (objects HumidityReading and HumidityDay), rebuilds the humidity cubes and runs the SCO KPI issue step
/// for the WarehouseDampHours KPI: SCO raises one issue for each very damp forecast day of the location and
/// closes the issue of a day that is no longer damp. The feed then writes the day's numbers into the issue.
/// Weather source (Source): the setting WeatherUrl of the service DockDoor.Humidity.Service, an Open-Meteo forecast
/// address outside IRIS asked over HTTP for the days of the screen (docker-compose.yml: the service weather,
/// tools/weather_server.py, which answers with a saved Open-Meteo answer moved to those days; or Open-Meteo itself).
/// Without the setting (during the Docker build), a saved Open-Meteo answer file, the forecast of the dataset set by
/// DockDoor.Setup, moved to the day of the screen here. Either way "now" is asOf 07:00 at the warehouse, and the
/// readings are marked "saved" when the answer keeps its own days, "sample forecast" when it is moved, "open-meteo" when
/// it is a live forecast. The days asked begin on asOf: a saved answer starts with its storm (its first day is damp
/// from 10:00), so on the day of the door the air is damp from 10:00 and Sam hears of it at 09:00, before it comes.
/// A live Open-Meteo forecast of today is also one run: Run(, 1); the hourly service asks its source again.
/// Usage: write ##class(DockDoor.Humidity.Feed).Run()
Class DockDoor.Humidity.Feed
{

Parameter LOCATION = "LOC-WARE-001";

/// Relative humidity, percent, at which an hour counts as very damp.
Parameter THRESHOLD = 90;

Parameter KPI = "WarehouseDampHours";

/// The hour of the screen's day a saved forecast is replayed at (07:00 at the warehouse).
Parameter REPLAYHOUR = 7;

/// The saved forecasts: a sample storm and the same days dry (tools/dry_weather.py), in the folder of the app's files
/// (^DockDoor("root"), set by DockDoor.Setup: /opt/dock-door in the Docker image).
Parameter SAMPLEFILE As COSEXPRESSION = "$get(^DockDoor(""root""), ""/opt/dock-door"")_""/data/weather/open-meteo-sample.json""";

Parameter DRYFILE As COSEXPRESSION = "$get(^DockDoor(""root""), ""/opt/dock-door"")_""/data/weather/open-meteo-dry.json""";

/// The service weather of docker-compose.yml: the saved forecasts sample and dry at /sample/v1/forecast and /dry/v1/forecast.
Parameter SAVEDURL = "http://weather:8080";

/// One run of the feed from <var>source</var> (a saved answer file or an Open-Meteo forecast address; default: Source()),
/// or of the live Open-Meteo forecast of today; the source of the run is kept in ^DockDoor("weatherFile").
/// <var>step</var>: {at, waited, task, afterTask, taskWaited}, the time the cube builds and the KPI issue step began
/// (UTC), the seconds the run waited for them outside the moment of SCO's own KPI issue step and its task, and how it
/// found the task (DockDoor.ScoMinute).
ClassMethod Run(locationId As %String = {..#LOCATION}, live As %Boolean = 0, source As %String = "", Output step As %DynamicObject) As %String
{
    set coords = ""
    &sql(SELECT coordinates INTO :coords FROM SC_Data.Location WHERE uid = :locationId)
    if SQLCODE '= 0 quit "location "_locationId_" not found"
    if 'live set:source="" source = ..Source() set ^DockDoor("weatherFile") = source
    set loaded = ..Fetch(locationId, coords, $select(live: "", 1: source), ..#THRESHOLD, ##class(DockDoor.AsOf).Date(), ..#REPLAYHOUR)
    // SCO's task of every minute runs the KPI issue step at second 0, also for WarehouseDampHours: the builds of its cubes
    // and the step of Evaluate (about a second together) begin outside that moment and SCO's task (DockDoor.ScoMinute)
    set step = ##class(DockDoor.ScoMinute).Step(4)
    do ##class(DockDoor.ScoMinute).Note("humidity", step)
    for cube = "HumidityCube", "HumidityDayCube" {
        set sc = ##class(%DeepSee.Utils).%BuildCube(cube, 0, 0)
        if $$$ISERR(sc) quit
    }
    if $$$ISERR(sc) quit loaded_"; cube build failed: "_$system.Status.GetErrorText(sc)
    quit loaded_"; "_..Evaluate(locationId)
}

/// The source of the feed now: the forecast of the dataset, or the saved forecast the switch ^DockDoor("weatherReplay")
/// names ("sample" or "dry", POST /api/dock-door/humidity/run?replay=...). With <var>url</var> (the setting WeatherUrl
/// of the service) it is asked over HTTP: the forecast of the dataset at url, the saved ones at the service weather;
/// without it, the saved answer files of the app.
ClassMethod Source(url As %String = {..Url()}) As %String
{
    set replay = $get(^DockDoor("weatherReplay"))
    if url = "" quit $case(replay, "sample": ..#SAMPLEFILE, "dry": ..#DRYFILE, : $get(^DockDoor("weatherDataset"), ..#SAMPLEFILE))
    quit $case(replay, "sample": ..#SAVEDURL_"/sample/v1/forecast", "dry": ..#SAVEDURL_"/dry/v1/forecast", : url)
}

/// The setting WeatherUrl of the service DockDoor.Humidity.Service in the SCO production ("" when it is not set).
ClassMethod Url() As %String
{
    set prod = ##class(Ens.Config.Production).%OpenId("SC.Core.BP.SCDefaultProduction"), url = ""
    for i = 1:1:prod.Items.Count() {
        set item = prod.Items.GetAt(i)
        continue:item.Name'="DockDoor.Humidity.Service"
        for j = 1:1:item.Settings.Count() {
            if item.Settings.GetAt(j).Name = "WeatherUrl" set url = item.Settings.GetAt(j).Value
        }
    }
    quit url
}

/// Replaces the hourly readings of the location with those of the forecast (live: the last day and the next 3 days; a
/// forecast address, <var>replayFile</var> starting with http: the days from asOf to asOf + 7, "now" asOf at
/// <var>replayHour</var>; a saved answer file: all its days, moved so that its first day, the start of its storm, is
/// asOf, "now" the same), and writes one HumidityDay per day with forecast hours (an existing day keeps its record, a
/// day that is gone is removed).
ClassMethod Fetch(locationId As %String, coordinates As %String, replayFile As %String, threshold As %Integer, asOf As %String = "", replayHour As %Integer = 7) As %String [ Language = python ]
{
import json, urllib.error, urllib.request, datetime, iris
lat, lon = [c.strip() for c in coordinates.split(",")]
asked = replayFile.startswith(("http://", "https://"))
if asked:
    # the Open-Meteo forecast request for the days of the screen, from asOf: the service weather moves a saved answer
    # so that its first day is the first day asked, and says so
    day0 = datetime.date.fromisoformat(asOf)
    url = ("{}?latitude={}&longitude={}&hourly=relative_humidity_2m&timezone=auto&start_date={}&end_date={}").format(
        replayFile, lat, lon, day0, day0 + datetime.timedelta(days=7))
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError("{} answered HTTP {}: {}".format(replayFile, e.code, e.read().decode(errors="replace")[:300]))
    saved = data.get("saved")
    source = "open-meteo" if not saved else "saved" if saved.get("movedDays") == 0 else "sample forecast"
    now = datetime.datetime.combine(day0, datetime.time(int(replayHour)))
elif replayFile:
    data = json.load(open(replayFile))
    source = "sample forecast"
else:
    url = ("https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}"
           "&hourly=relative_humidity_2m&past_days=1&forecast_days=3&timezone=auto").format(lat, lon)
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    source = "open-meteo"
if not asked:
    offset = datetime.timedelta(seconds=data.get("utc_offset_seconds", 0))
    now = datetime.datetime.utcnow() + offset
times = data["hourly"]["time"]
if replayFile and not asked:
    # a saved answer replayed with its first day, the start of its storm, on the screen's day; "now" asOf at replayHour
    day0 = datetime.date.fromisoformat(asOf)
    shift = day0 - datetime.date.fromisoformat(times[0][:10])
    now = datetime.datetime.combine(day0, datetime.time(int(replayHour)))
    source = "saved" if shift.days == 0 else "sample forecast"
    times = [(datetime.datetime.fromisoformat(t) + shift).strftime("%Y-%m-%dT%H:%M") for t in times]
now_local = now.strftime("%Y-%m-%dT%H:00")
try:
    iris.sql.exec("DELETE FROM SC_Data.HumidityReading WHERE locationId = ?", locationId)
except Exception:
    pass  # nothing to delete
stmt = iris.sql.prepare("INSERT INTO SC_Data.HumidityReading (uid, locationId, readingTime, relativeHumidity, kind, source) VALUES (?,?,?,?,?,?)")
days = {}
n = 0
for t, rh in zip(times, data["hourly"]["relative_humidity_2m"]):
    if rh is None:
        continue
    kind = "forecast" if t > now_local else "observed"
    stmt.execute(locationId + "-" + t[:13], locationId, t.replace("T", " ") + ":00", int(rh), kind, source)
    n += 1
    if kind == "forecast":
        day = days.setdefault(t[:10], {"damp": 0, "first": None, "peak": 0})
        day["peak"] = max(day["peak"], int(rh))
        if rh >= threshold:
            day["damp"] += 1
            day["first"] = day["first"] or t.replace("T", " ") + ":00"
upsert = iris.sql.prepare("INSERT OR UPDATE INTO SC_Data.HumidityDay (uid, locationId, forecastDay, veryDampHours, firstDampHour, peakHumidity) VALUES (?,?,CAST(? AS DATE),?,?,?)")
# None into a timestamp column stops IRIS with <ILLEGAL VALUE>: a day without damp hours sets NULL in SQL
upsert_dry = iris.sql.prepare("INSERT OR UPDATE INTO SC_Data.HumidityDay (uid, locationId, forecastDay, veryDampHours, firstDampHour, peakHumidity) VALUES (?,?,CAST(? AS DATE),?,NULL,?)")
uids = []
for d, v in sorted(days.items()):
    uid = "HUMIDITY-" + locationId + "-" + d
    if v["first"]:
        upsert.execute(uid, locationId, d, v["damp"], v["first"], v["peak"])
    else:
        upsert_dry.execute(uid, locationId, d, v["damp"], v["peak"])
    uids.append(uid)
for row in list(iris.sql.exec("SELECT uid FROM SC_Data.HumidityDay WHERE locationId = ?", locationId)):
    if row[0] not in uids:
        iris.sql.exec("DELETE FROM SC_Data.HumidityDay WHERE uid = ?", row[0])
return "{} readings from {}{}, {} forecast days".format(n, source, " (" + replayFile + ")" if asked else "", len(uids))
}

/// Runs the SCO KPI issue step for the KPI, then writes the numbers of each very damp day into its issue.
/// An issue SCO closed as no longer valid is opened again when its day is very damp again.
ClassMethod Evaluate(locationId As %String) As %String
{
    set hours = +##class(DockDoor.KpiReader).Value(..#KPI)
    set update = ##class(DockDoor.KpiReader).UpdateIssues(..#KPI)
    if '$isobject(update) || 'update.%IsDefined("newIssue") quit "KPI "_..#KPI_" = "_hours_"; SCO KPI issue step failed: "_$select($isobject(update): update.%ToJSON(), 1: update)
    set out = "KPI "_..#KPI_" = "_hours_"; SCO KPI issues: "_update.newIssue_" new, "_update.existIssue_" kept, "_update.closedIssue_" closed"

    set kpi = ..#KPI
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT uid, %ODBCOUT(forecastDay) AS isoDay, veryDampHours, firstDampHour, peakHumidity"
        _" FROM SC_Data.HumidityDay WHERE locationId = ? AND veryDampHours > 0 ORDER BY forecastDay", locationId)
    while rs.%Next() {
        set id = "", dayUid = rs.uid
        &sql(SELECT TOP 1 ID INTO :id FROM SC_Data.Issue WHERE triggerType = 'KPI' AND triggerObjectId = :kpi AND impactedObjectId = :dayUid ORDER BY ID DESC)
        if id = "" { set out = out_"; no SCO issue for "_dayUid continue }
        set issue = ##class(SC.Data.Issue).%OpenId(id)
        set reopened = (issue.status = "closed") && (issue.resolutionType = "noLongerValid")
        if reopened set issue.status = "open", issue.resolutionType = "", issue.resolutionUser = "", issue.closeTime = ""
        set day = $zdate($zdateh(rs.isoDay, 3), 11)_" "_rs.isoDay
        // SC.Data.Issue.description holds 128 characters; the details go to issueData
        set issue.description = $extract("Damp air on "_day_": "_rs.veryDampHours_" h at "_..#THRESHOLD_"%+ from "_$extract(rs.firstDampHour, 12, 16)_", peak "_rs.peakHumidity_"%. Cover the cookies and candy canes before the first damp hour.", 1, 128)
        set issue.issueCategory = "Humidity"
        set issue.source = "DockDoor"
        set issue.severity = $select(rs.veryDampHours >= 6: 1, 1: 2)
        set issue.issueData = {"locationId": (locationId), "forecastDay": (rs.isoDay), "veryDampHours": (rs.veryDampHours), "firstDampHour": (rs.firstDampHour), "peakHumidity": (rs.peakHumidity), "advice": "Cover the cookies and candy canes before the first damp hour and check them before packing."}.%ToJSON()
        set sc = issue.%Save()
        set out = out_"; "_dayUid_": issue "_issue.uid_" "_$select($$$ISERR(sc): $system.Status.GetErrorText(sc), reopened: "opened again", 1: "updated")
    }
    quit out
}

}
