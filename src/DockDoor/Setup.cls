/// One-step setup of the Dock Door application inside the SCO namespace (SC):
/// loads the CrunchCo data (the contest snapshot of Friday 11 Dec) and sets the app's asOf to its day, rebuilds the SCO
/// cubes and deploys the Business KPI definitions, creates Sam's user and the web applications of the page, the API and
/// IRIS BI, and adds the humidity feed to the SCO production. Usage: do ##class(DockDoor.Setup).Run("/opt/dock-door"),
/// the folder with src/, data/, tools/ and the data fetched by the Docker build (dataset/).
/// Sam's password: dockdoor; another one is set after the build by SamPassword (./setup.sh with
/// SAM_PASSWORD). The page signs in as Sam by itself unless DEMO_LOGIN is 0.
Class DockDoor.Setup
{

Parameter SAMPASSWORD = "dockdoor";

ClassMethod Run(root As %String = "/opt/dock-door") As %Status
{
    set ^DockDoor("dataset") = "snapshot"
    // the folder of the page files and the saved forecasts after setup (DemoLogin, DockDoor.Humidity.Feed)
    set ^DockDoor("root") = root
    set ^DockDoor("asOf") = $parameter("DockDoor.AsOf", "SNAPSHOTDATE")
    set loaded = ##class(DockDoor.Data.Loader).LoadAll(root_"/dataset")
    set ^DockDoor("loaded") = loaded
    write "Loading CrunchCo data (", ^DockDoor("dataset"), ", asOf ", ^DockDoor("asOf"), "): ", loaded, !
    do ..BuildCubes()
    do ..LoadKpis(root_"/src/kpi")
    do ..CreateSam(..#SAMPASSWORD)
    do ..CreateWebApp()
    do ..CreatePageApp(root_"/src/web/")
    do ..DemoLogin($system.Util.GetEnviron("DEMO_LOGIN") '= "0", ..#SAMPASSWORD)
    do ..CreateBIApp()
    do ..Weather(root_"/data/weather/open-meteo-sample.json")
    do ..AddHumidityService()
    quit $$$OK
}

/// Sets Sam's password to the environment variable SAM_PASSWORD on the running instance, and the page's
/// demo login with it unless DEMO_LOGIN is 0. ./setup.sh calls it when SAM_PASSWORD is set, so the password
/// is not a build argument of the image. Exits with code 1 when the password is not accepted.
ClassMethod SamPassword()
{
    set password = $system.Util.GetEnviron("SAM_PASSWORD")
    new $namespace
    set $namespace = "%SYS"
    set props("Password") = password
    set sc = $select(password = "": $$$ERROR($$$GeneralError, "SAM_PASSWORD is empty"), 1: ##class(Security.Users).Modify("sam", .props))
    write "Password of sam: ", $select($$$ISOK(sc): "set", 1: $system.Status.GetErrorText(sc)), !
    if '$$$ISOK(sc) do $system.Process.Terminate(, 1)
    do ..DemoLogin($system.Util.GetEnviron("DEMO_LOGIN") '= "0", password)
}

/// User sam (Sam, the warehouse manager) with the role DockDoorSam. The role itself gives no database and
/// no portal: only the resource DockDoor_App, which opens the API, and SQL SELECT on the tables the API
/// reads. The rest Sam gets inside two web applications only, as their application roles: DockDoorAPI in
/// /api/dock-door and DockDoorBI (IRIS BI dashboards, view only) in /csp/dock-door. No %All, no
/// %Development, no %Admin, no %Ens_Portal, no SQL INSERT, UPDATE or DELETE.
ClassMethod CreateSam(password As %String)
{
    new $namespace
    set $namespace = "%SYS"
    for res = "DockDoor_App", "DockDoor_Run" {
        if '##class(Security.Resources).Exists(res) do ##class(Security.Resources).Create(res, $case(res, "DockDoor_App": "Dock Door: the page API", : "Dock Door: run the humidity feed now"), "")
    }
    // the SCO KPI API and IRIS BI keep their query cache in the SC database: both application roles write there
    set roles(1) = $lb("DockDoorSam", "Sam: opens the Dock Door API; reads the tables it needs (SQL SELECT)", "DockDoor_App:U")
    set roles(2) = $lb("DockDoorAPI", "Application role of /api/dock-door for Sam", "%DB_SC:RW,%DB_IRISTEMP:RW")
    set roles(3) = $lb("DockDoorBI", "Application role of /csp/dock-door for Sam: views IRIS BI dashboards", "%DeepSee_Portal:U,%DB_SC:RW,%DB_IRISTEMP:RW")
    for i = 1:1:3 {
        set role = roles(i)
        if ##class(Security.Roles).Exists($list(role, 1)) do ##class(Security.Roles).Delete($list(role, 1))
        set sc = ##class(Security.Roles).Create($list(role, 1), $list(role, 2), $list(role, 3))
        write "Role ", $list(role, 1), ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
    }
    if ##class(Security.Users).Exists("sam") do ##class(Security.Users).Delete("sam")
    set sc = ##class(Security.Users).Create("sam", "DockDoorSam", password, "Sam, warehouse manager", "SC", "", "", 0, 1)
    write "User sam: ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
    set $namespace = "SC"
    // the tables of the dashboard KPIs and of the next-expiring lot
    set rs = ##class(%SQL.Statement).%ExecDirect(, "GRANT SELECT ON SC_Data.Product, SC_Data.ProductInventory, SC_Data.Issue,"
        _" SC_Core_Analytics_KPI.KpiDefinition, SC_Core_Analytics_KPI.DeepseeKpiSpec, SC_Core_Analytics_KPI.KpiDimension TO DockDoorSam")
    write "SQL SELECT for DockDoorSam: ", $select(rs.%SQLCODE = 0: "granted", 1: rs.%Message), !
    // and of the dock door page (GET /door/today, DockDoor.Door.Today)
    set rs = ##class(%SQL.Statement).%ExecDirect(, "GRANT SELECT ON SC_Data.Supplier, SC_Data.InventoryThreshold, SC_Data.SupplyShipment,"
        _" SC_Data.SupplyShipmentLine, SC_Data.HumidityReading TO DockDoorSam")
    write "SQL SELECT of the door page for DockDoorSam: ", $select(rs.%SQLCODE = 0: "granted", 1: rs.%Message), !
}

/// Web application of the page: /dock-door/, the page files (HTML and JS, no data) of <var>dir</var>,
/// open without a login; the page reads its numbers from /api/dock-door with Sam's login.
ClassMethod CreatePageApp(dir As %String)
{
    new $namespace
    set $namespace = "%SYS"
    set name = "/dock-door"
    if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
    set props("NameSpace") = "SC"
    set props("Path") = dir
    set props("ServeFiles") = 1
    set props("CSPZENEnabled") = 0
    set props("Recurse") = 0
    set props("AutheEnabled") = 64
    set props("Enabled") = 1
    set props("Description") = "Dock Door: the page (files only, no data)"
    set sc = ##class(Security.Applications).Create(name, .props)
    write "Web application ", name, ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
}

/// Demo login of the page: on, the page signs in as Sam by itself (config.js carries his password);
/// off, the page starts with a login form. do ##class(DockDoor.Setup).DemoLogin(0)
ClassMethod DemoLogin(on As %Boolean = 1, password As %String = {..#SAMPASSWORD}, dir As %String = {$get(^DockDoor("root"), "/opt/dock-door")_"/src/web/"})
{
    set login = $select(on: {"user": "sam", "password": (password)}, 1: "")
    set file = ##class(%Stream.FileCharacter).%New()
    do file.LinkToFile(dir_"config.js")
    do file.WriteLine("// Written by DockDoor.Setup.DemoLogin: demo login "_$select(on: "on, the page signs in as Sam by itself", 1: "off, the page starts with a login form"))
    do file.WriteLine("window.DOCKDOOR = "_{"demoLogin": (login)}.%ToJSON()_";")
    set sc = file.%Save()
    write "Demo login: ", $select('$$$ISOK(sc): $system.Status.GetErrorText(sc), on: "on", 1: "off"), !
}

/// Web application of IRIS BI for Sam: /csp/dock-door (the IRIS login form). Inside it Sam has the
/// application role DockDoorBI: he views the dashboards, he cannot edit them or open the Analyzer.
ClassMethod CreateBIApp()
{
    new $namespace
    set $namespace = "%SYS"
    set name = "/csp/dock-door"
    if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
    set props("NameSpace") = "SC"
    set props("Path") = "/usr/irissys/csp/sc/"
    set props("AutheEnabled") = 32
    set props("DeepSeeEnabled") = 1
    set props("CSPZENEnabled") = 1
    set props("MatchRoles") = "DockDoorSam:DockDoorBI"
    set props("Enabled") = 1
    set props("Description") = "Dock Door: IRIS BI dashboards for Sam"
    set sc = ##class(Security.Applications).Create(name, .props)
    write "Web application ", name, ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
}

/// Adds the custom objects in <var>dir</var> (*.json) to the SCO data model through the SCO data model API
/// (the same call as POST /api/SC/scmodel/v1/objects and "Add Custom Object" in the SCO Workbench):
/// SCO generates the class SC.Data.{objectName} and its scdata REST API. An object that exists is kept.
/// Runs before the app classes compile: the humidity cubes are built on these classes.
ClassMethod CreateModel(dir As %String)
{
    new %response
    set %response = ##class(%CSP.Response).%New()
    set rs = ##class(%File).FileSetFunc(dir, "*.json")
    while rs.%Next() {
        set body = {}.%FromJSONFile(rs.Name)
        if ##class(%Dictionary.CompiledClass).%ExistsId("SC.Data."_body.objectName) {
            write "Data model object ", body.objectName, ": exists", !
            continue
        }
        set result = ##class(SC.Core.API.Data.CustomObjectApiImpl).CreateCustomDataObject(body)
        write "Data model object ", body.objectName, ": ", $select(##class(%Dictionary.CompiledClass).%ExistsId("SC.Data."_body.objectName): "created", 1: "NOT created "_result.%ToJSON()), !
    }
}

/// The forecast of the dataset: the saved Open-Meteo answer <var>file</var>, loaded once during setup, read from the
/// file itself (during the Docker build the service weather is not running). After it the hourly service asks its
/// WeatherUrl (AddHumidityService); without that setting it replays the file.
ClassMethod Weather(file As %String)
{
    set ^DockDoor("weatherDataset") = file, ^DockDoor("weatherReplay") = ""
    write "Humidity feed (", file, "): ", ##class(DockDoor.Humidity.Feed).Run(, 0, file), !
}

/// Adds the humidity feed to the running SCO production (it fetches on start, then hourly), with the setting WeatherUrl
/// from the environment variable WEATHER_URL (docker-compose.yml: the service weather; none: the saved answer files).
ClassMethod AddHumidityService(callInterval As %Integer = 3600)
{
    set name = "DockDoor.Humidity.Service"
    set prod = ##class(Ens.Config.Production).%OpenId("SC.Core.BP.SCDefaultProduction")
    for i = prod.Items.Count():-1:1 {
        if prod.Items.GetAt(i).Name = name do prod.Items.RemoveAt(i)
    }
    set item = ##class(Ens.Config.Item).%New()
    set item.Name = name, item.ClassName = name, item.Enabled = 1, item.PoolSize = 1
    set setting = ##class(Ens.Config.Setting).%New()
    set setting.Name = "CallInterval", setting.Value = callInterval, setting.Target = "Adapter"
    do item.Settings.Insert(setting)
    set url = $system.Util.GetEnviron("WEATHER_URL")
    if url '= "" {
        set setting = ##class(Ens.Config.Setting).%New()
        set setting.Name = "WeatherUrl", setting.Value = url, setting.Target = "Host"
        do item.Settings.Insert(setting)
    }
    do prod.Items.Insert(item)
    set sc = prod.%Save()
    if $$$ISOK(sc) set sc = prod.SaveToClass()
    if $$$ISOK(sc) set sc = ##class(Ens.Director).UpdateProduction()
    write "Production host ", name, $select(url '= "": " (weather from "_url_")", 1: " (weather from the saved answer files)"), ": ", $select($$$ISOK(sc): "added", 1: $system.Status.GetErrorText(sc)), !
}

/// Web application of the API: /api/dock-door (password login, like the SCO APIs). Users need the resource
/// DockDoor_App; Sam (role DockDoorSam) gets the application role DockDoorAPI here.
ClassMethod CreateWebApp()
{
    new $namespace
    set $namespace = "%SYS"
    set name = "/api/dock-door"
    if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
    set props("NameSpace") = "SC"
    set props("DispatchClass") = "DockDoor.Api.Rest"
    set props("AutheEnabled") = 32
    set props("Resource") = "DockDoor_App"
    set props("MatchRoles") = "DockDoorSam:DockDoorAPI"
    set props("Enabled") = 1
    set props("Description") = "Dock Door: next-expiring lot API, humidity run and warehouse dashboard"
    set sc = ##class(Security.Applications).Create(name, .props)
    write "Web application ", name, ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
}

/// Rebuilds the SCO cubes the KPIs and the dashboard read from. SCO synchronizes its own cubes once a minute; a cube
/// it holds at that moment (ERROR #20005, the lock on the cube) is built again 5 s later, up to three tries.
ClassMethod BuildCubes()
{
    for cube = "SupplyShipmentCube", "SupplierDeliveryCube", "ProductInventoryCube", "WarehouseStockCube", "SalesOrderCube", "StoreOrderCube", "SalesOrderLineCube", "SalesShipmentCube", "HumidityCube", "HumidityDayCube" {
        for try = 1:1:3 {
            set sc = ##class(%DeepSee.Utils).%BuildCube(cube, 0, 0)
            quit:($$$ISOK(sc) || '$system.Status.Equals(sc, 20005) || (try = 3))
            hang 5
        }
        write "Cube ", cube, ": ", $select($$$ISOK(sc): "built", 1: $system.Status.GetErrorText(sc)), $select(try > 1: " (try "_try_": SCO was synchronizing the cube)", 1: ""), !
    }
}

/// Deploys every KPI definition in <var>dir</var> (*.json) through the SCO KPI API class,
/// replacing a definition of the same name.
ClassMethod LoadKpis(dir As %String)
{
    // the SCO API implementation reports status codes on %response
    new %response
    set %response = ##class(%CSP.Response).%New()
    set rs = ##class(%File).FileSetFunc(dir, "*.json")
    while rs.%Next() {
        set body = {}.%FromJSONFile(rs.Name)
        try {
            do ##class(SC.Core.API.KPI.KpiApiImpl).DeleteKpiDefinition(body.name)
        } catch {}
        do ##class(SC.Core.API.KPI.KpiApiImpl).CreateKpiDefinition(body)
        write "KPI ", body.name, ": ", $select(##class(SC.Core.API.KPI.KpiApiImpl).GetKpiIdByName(body.name) '= "": "deployed", 1: "NOT deployed"), !
    }
}

}
