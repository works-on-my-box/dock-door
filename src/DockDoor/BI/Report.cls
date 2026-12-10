/// The Power BI report (bi/dock-door/, bi/dock-door.pbix): Sam picks a supplier, sees its late trucks and decides whose
/// missing truck to call first today at the door. Power BI reads three SQL views of the schema DockDoor_BI over ODBC
/// (superserver port 1975 of ./setup.sh, 1972 in the container; namespace SC), import mode: Suppliers (one row per
/// supplier: the task 1 KPI), MissingTrucks (one row per truck that missed its window: whom to call first, the part
/// under its floor the truck carries, the question to the supplier as SCO keeps it) and LateShipments (one row per late
/// or overdue shipment). "Today" is the day of the warehouse clock (DockDoor.Day), as on Sam's page. The report signs in
/// as the user dockreport (CreateUser): SQL over ODBC and SELECT on the three views only. ./test.sh test_bi_report.py
/// checks the views against Sam's page, the SCO KPIs and the CSV files, and the user and its rights.
Class DockDoor.BI.Report [ Abstract ]
{

Parameter USER = "dockreport";

Parameter PASSWORD = "dockdoor";

Parameter ROLE = "DockDoorReport";

/// The warehouse clock, YYYY-MM-DD HH:MM:SS (SQL: DockDoor_BI.Now()).
ClassMethod Now() As %TimeStamp [ SqlName = Now, SqlProc ]
{
    quit ##class(DockDoor.Day).Now()
}

/// The day of the warehouse clock, 00:00: "today" of the report views, as of Sam's page (SQL: DockDoor_BI.Today()).
ClassMethod Today() As %TimeStamp [ SqlName = Today, SqlProc ]
{
    quit $piece(##class(DockDoor.Day).Now(), " ")_" 00:00:00"
}

/// User dockreport with the role DockDoorReport: SQL through the superserver (the service %Service_Bindings, ODBC
/// and JDBC, with its resource %Service_SQL), read access to the SC database and SQL SELECT on the three report views;
/// no SQL on the tables themselves, no web application, no portal, no writes. Its own name, so that it does not replace
/// the user of another app's report in the same SCO.
ClassMethod CreateUser(password As %String = {..#PASSWORD})
{
    new $namespace
    set $namespace = "%SYS"
    set role = ..#ROLE
    if ##class(Security.Roles).Exists(role) do ##class(Security.Roles).Delete(role)
    set sc = ##class(Security.Roles).Create(role, "Dock Door: the Power BI report, SQL over ODBC on the report views only", "%Service_SQL:U,%DB_SC:R")
    write "Role ", role, ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
    if ##class(Security.Users).Exists(..#USER) do ##class(Security.Users).Delete(..#USER)
    set sc = ##class(Security.Users).Create(..#USER, role, password, "Power BI report of Dock Door", "SC", "", "", 0, 1)
    write "User ", ..#USER, ": ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
    set $namespace = "SC"
    set rs = ##class(%SQL.Statement).%ExecDirect(, "GRANT SELECT ON DockDoor_BI.Suppliers, DockDoor_BI.MissingTrucks, DockDoor_BI.LateShipments TO "_role)
    write "SQL SELECT for ", role, ": ", $select(rs.%SQLCODE >= 0: "granted", 1: rs.%SQLCODE_" "_rs.%Message), !
}

}
