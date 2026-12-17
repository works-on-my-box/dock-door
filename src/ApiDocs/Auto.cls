/// API docs for every REST web application of a namespace, with no line in its class. For each enabled web application
/// &lt;app&gt; of this namespace whose dispatch class is compiled here and extends %CSP.REST, Sync makes the web
/// application &lt;app&gt;/docs: Swagger UI with "Try it out" and the OpenAPI description of that class, built from the
/// class when asked (ApiDocs.Page, ApiDocs.Spec), with the namespace, the ways to log in, the resource and the roles of
/// &lt;app&gt; and "(ApiDocs.Auto)" in its description. The task of the task manager that Install makes runs Sync every
/// minute: a new REST class gets its page within a minute of its web application, and the page of a web application
/// that is deleted or disabled goes within a minute too (after a start of the instance, from its first whole minute).
/// <ul><li>Where the routes of &lt;app&gt; would answer /docs themselves (a route /docs, or a pattern such as /:id) the
/// page is &lt;app&gt;/apidocs; where they answer both, or another web application has the path, &lt;app&gt; gets no page,
/// and List says why. A web application of another dispatch class is never changed, and pages are not documented.</li>
/// <li>do ##class(ApiDocs.Auto).List(): every REST web application of the namespace with its page, or why it has none.</li>
/// <li>do ##class(ApiDocs.Auto).Off(): every page goes and Sync makes none until On().
/// do ##class(ApiDocs.Auto).Exclude("/api/my"): no page for that web application; Exclude("/api/my", 0) gives it back.</li>
/// <li>Install(): the first Sync and the task (the package install calls it); Uninstall(): the task, the pages and the
/// table go.</li></ul>
/// The table of the pages is the global ^ApiDocs of the namespace: ^ApiDocs("app", page in lower case) =
/// $listbuild(app, class, page).
Class ApiDocs.Auto [ Abstract ]
{

/// In the description of every web application Sync makes.
Parameter MARK = "(ApiDocs.Auto)";

/// The paths tried under a web application, in this order.
Parameter PATHS = "docs,apidocs";

/// The properties a page takes from its web application: the namespace, the ways to log in, the resource and the roles.
Parameter SAME = "NameSpace,AutheEnabled,TwoFactorEnabled,Resource,MatchRoles,GroupById";

/// Makes the page of every REST web application of this namespace that has none, updates those whose web application
/// changed its login, resource or roles, and deletes those whose web application is gone, disabled or excluded.
/// Changes nothing when nothing changed.
ClassMethod Sync() As %Status
{
    set ns = $namespace, sc = $$$OK
    try {
        do ..Apps(.apps)
        set off = +$get(^ApiDocs("off"))
        // want(page) = $listbuild(app, class, page); why(app) = why it has no page; keys in lower case, as web
        // applications are found
        set name = ""
        for {
            set name = $order(apps(name), 1, a)
            quit:name=""
            continue:($list(a, 1) '= ns)||($list(a, 2) = "")||($list(a, 2) = "ApiDocs.Page")
            set reason = ..Reason(name, a, off, .apps, .path)
            if reason '= "" set why(name) = reason continue
            set page = $list(a, 4)_"/"_path
            set want($zconvert(page, "L")) = $listbuild($list(a, 4), $list(a, 2), page)
        }
        // the table first, then the web applications: a page never answers without its row
        set page = ""
        for {
            set page = $order(want(page), 1, row)
            quit:page=""
            if $get(^ApiDocs("app", page)) '= row set ^ApiDocs("app", page) = row
        }
        set page = ""
        for {
            set page = $order(apps(page), 1, a)
            quit:page=""
            continue:($list(a, 1) '= ns)||($list(a, 2) '= "ApiDocs.Page")||$data(want(page))
            set sc = $system.Status.AppendStatus(sc, ..Drop($list(a, 4)))
        }
        set page = ""
        for {
            set page = $order(want(page), 1, row)
            quit:page=""
            set sc = $system.Status.AppendStatus(sc, ..Make($select($data(apps(page)): $list(apps(page), 4), 1: $list(row, 3)), $list(row), $data(apps(page))))
        }
        set page = ""
        for {
            set page = $order(^ApiDocs("app", page))
            quit:page=""
            if '$data(want(page)) kill ^ApiDocs("app", page)
        }
        set name = ""
        for {
            set name = $order(^ApiDocs("why", name))
            quit:name=""
            if '$data(why(name)) kill ^ApiDocs("why", name)
        }
        set name = ""
        for {
            set name = $order(why(name))
            quit:name=""
            if $get(^ApiDocs("why", name)) '= why(name) set ^ApiDocs("why", name) = why(name)
        }
    } catch ex {
        set sc = ex.AsStatus()
    }
    quit sc
}

/// Why the web application <var>name</var> (in lower case) gets no page ("" when it gets one: its path in <var>path</var>).
ClassMethod Reason(name As %String, app As %List, off As %Boolean, ByRef apps, Output path As %String) As %String [ Internal ]
{
    set path = "", cls = $list(app, 2)
    quit:'$list(app, 3) "the web application is disabled"
    quit:'##class(%Dictionary.CompiledClass).%ExistsId(cls) "its dispatch class "_cls_" is not compiled in "_$namespace
    quit:'$classmethod(cls, "%Extends", "%CSP.REST") "its dispatch class "_cls_" does not extend %CSP.REST"
    quit:off "off: do ##class(ApiDocs.Auto).On()"
    quit:$data(^ApiDocs("exclude", name)) "excluded: do ##class(ApiDocs.Auto).Exclude("""_$list(app, 4)_""", 0)"
    set sc = ##class(%CSP.REST).ParseUrlMap(cls, .routes)
    quit:$$$ISERR(sc) "the routes of "_cls_" cannot be read: "_$system.Status.GetErrorText(sc)
    set taken = ""
    for i = 1:1:$length(..#PATHS, ",") {
        set try = $piece(..#PATHS, ",", i), other = $get(apps(name_"/"_try))
        if (other '= "") && (($list(other, 2) '= "ApiDocs.Page") || ($list(other, 1) '= $namespace)) {
            set taken = taken_$listbuild("/"_try_" is the web application "_$list(other, 4))
            continue
        }
        set route = ..Answers(.routes, "/"_try)
        if route '= "" {
            set taken = taken_$listbuild("/"_try_" is answered by its route "_route)
            continue
        }
        set path = try
        quit
    }
    quit $select(path '= "": "", 1: $listtostring(taken, "; "))
}

/// The route of <var>routes</var> (ParseUrlMap) that would answer <var>path</var> or a path under it: "" for none.
ClassMethod Answers(ByRef routes, path As %String) As %String [ Internal ]
{
    set i = "", found = ""
    for {
        set i = $order(routes(i), 1, route)
        quit:(i="")||(found'="")
        continue:route.disabled||(route.regex=$char(0))
        set matcher = ##class(%Regex.Matcher).%New(route.regex)
        for url = path, path_"/", path_"/openapi.json", path_"/swagger-ui.css" {
            if matcher.Match(url) set found = $select(route.type = "M": "Map ", 1: "")_route.url quit
        }
    }
    quit found
}

/// The web applications of the instance by their names in lower case, as a request finds them:
/// apps(name) = $listbuild(namespace, dispatch class, enabled, name as written).
ClassMethod Apps(Output apps) [ Internal ]
{
    kill apps
    new $namespace
    set $namespace = "%SYS"
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT Name, NameSpace, DispatchClass, Enabled FROM Security.Applications")
    while rs.%Next() { set apps($zconvert(rs.Name, "L")) = $listbuild($zconvert(rs.NameSpace, "U"), rs.DispatchClass, +rs.Enabled, rs.Name) }
}

/// Makes or updates the page <var>page</var> of the web application <var>app</var>. (In %SYS no method of this class
/// is called: its code is in the namespace of the install.)
ClassMethod Make(page As %String, app As %String, exists As %Boolean) As %Status [ Internal ]
{
    new $namespace
    set $namespace = "%SYS"
    set sc = ##class(Security.Applications).Get(app, .from)
    quit:$$$ISERR(sc) sc
    for i = 1:1:$length(..#SAME, ",") { set key = $piece(..#SAME, ",", i), props(key) = $get(from(key)) }
    set props("DispatchClass") = "ApiDocs.Page", props("Enabled") = 1, props("RedirectEmptyPath") = 1
    set props("Description") = "API docs of "_app_" "_..#MARK
    quit:'exists ##class(Security.Applications).Create(page, .props)
    set sc = ##class(Security.Applications).Get(page, .now)
    quit:$$$ISERR(sc) sc
    set key = "", same = 1
    for {
        set key = $order(props(key), 1, value)
        quit:key=""
        if $get(now(key)) '= value set same = 0 quit
    }
    quit:same $$$OK
    quit ##class(Security.Applications).Modify(page, .props)
}

/// Deletes the page <var>page</var>.
ClassMethod Drop(page As %String) As %Status [ Internal ]
{
    new $namespace
    set $namespace = "%SYS"
    quit ##class(Security.Applications).Delete(page)
}

/// Writes every REST web application of this namespace with its page, or why it has none.
ClassMethod List()
{
    do ..Apps(.apps)
    set name = "", n = 0
    for {
        set name = $order(apps(name), 1, a)
        quit:name=""
        continue:($list(a, 1) '= $namespace)||($list(a, 2) = "")||($list(a, 2) = "ApiDocs.Page")
        set page = ""
        for i = 1:1:$length(..#PATHS, ",") {
            set try = name_"/"_$piece(..#PATHS, ",", i)
            if $data(^ApiDocs("app", try)) && $data(apps(try)) set page = $list(apps(try), 4) quit
        }
        set n = n + 1
        write $list(a, 4), " (", $list(a, 2), "): ", $select(page '= "": page, 1: "no page, "_$get(^ApiDocs("why", name), "not synchronized yet")), !
    }
    write n, " REST web application", $select(n = 1: "", 1: "s"), " in ", $namespace, $select($get(^ApiDocs("off")): "; off", 1: ""), !
}

/// Every page goes; Sync makes none until On().
ClassMethod Off() As %Status
{
    set ^ApiDocs("off") = 1
    quit ..Sync()
}

ClassMethod On() As %Status
{
    kill ^ApiDocs("off")
    quit ..Sync()
}

/// No page for the web application <var>app</var> (<var>on</var> 0: a page again).
ClassMethod Exclude(app As %String, on As %Boolean = 1) As %Status
{
    set app = $zconvert(app, "L")
    if on { set ^ApiDocs("exclude", app) = "" } else { kill ^ApiDocs("exclude", app) }
    quit ..Sync()
}

/// The first Sync and the task that runs it every minute, in this namespace; a task made before is made again.
ClassMethod Install() As %Status
{
    set sync = ..Sync(), ns = $namespace
    write:$x !
    write "API docs (ApiDocs.Auto): ", $select($$$ISOK(sync): "synchronized", 1: $system.Status.GetErrorText(sync)), !
    do ..List()
    do ..DropTask(ns)
    set name = ..TaskName(ns)
    new $namespace
    set $namespace = "%SYS"
    set task = ##class(%SYS.Task).%New()
    set task.Name = name, task.NameSpace = ns, task.TaskClass = "ApiDocs.Task"
    set task.Description = "API docs for every REST web application of "_ns_" (ApiDocs.Auto.Sync)"
    // every minute, from today (by default the task manager starts a new task tomorrow); a run missed while the instance
    // was down, or the Docker image was being built, runs at its first minute instead of expiring
    set task.TimePeriod = 0, task.TimePeriodEvery = 1, task.DailyFrequency = 1, task.DailyFrequencyTime = 0, task.DailyIncrement = 1
    set task.DailyStartTime = 0, task.DailyEndTime = 86399, task.StartDate = +$horolog, task.Expires = 0
    set sc = task.%Save()
    write "Task ", task.Name, " (every minute): ", $select($$$ISOK(sc): "created", 1: $system.Status.GetErrorText(sc)), !
    quit $system.Status.AppendStatus(sync, sc)
}

/// The task, the pages of this namespace and the table go.
ClassMethod Uninstall() As %Status
{
    set ns = $namespace
    do ..Apps(.apps)
    do ..DropTask(ns)
    set page = "", sc = $$$OK, n = 0
    for {
        set page = $order(apps(page), 1, a)
        quit:page=""
        continue:($list(a, 1) '= ns)||($list(a, 2) '= "ApiDocs.Page")
        set sc = $system.Status.AppendStatus(sc, ..Drop($list(a, 4))), n = n + 1
    }
    kill ^ApiDocs
    write:$x !
    write "API docs (ApiDocs.Auto): the task and ", n, " page", $select(n = 1: "", 1: "s"), " deleted", !
    quit sc
}

ClassMethod TaskName(ns As %String) As %String [ Internal ]
{
    quit "ApiDocs.Auto "_ns
}

/// Deletes the task of <var>ns</var>.
ClassMethod DropTask(ns As %String) [ Internal ]
{
    set name = ..TaskName(ns)
    new $namespace
    set $namespace = "%SYS"
    set rs = ##class(%SQL.Statement).%ExecDirect(, "SELECT ID FROM %SYS.Task WHERE Name = ?", name)
    while rs.%Next() { do ##class(%SYS.Task).%DeleteId(rs.ID) }
}

}
