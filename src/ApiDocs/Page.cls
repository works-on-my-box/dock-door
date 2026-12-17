/// The dispatch class of the web applications of API docs that ApiDocs.Auto makes: for a REST web application &lt;app&gt;,
/// the web application &lt;app&gt;/docs (&lt;app&gt;/apidocs where the routes of &lt;app&gt; answer /docs), with the namespace,
/// the login, the resource and the roles of &lt;app&gt;. It answers:
/// <ul><li>GET &lt;app&gt;/docs: a page of Swagger UI for the dispatch class of &lt;app&gt;, with "Try it out" on each
/// route, which calls &lt;app&gt; itself (&lt;app&gt;/docs/, with the slash, sends the browser there);</li>
/// <li>GET &lt;app&gt;/docs/openapi.json: the description the page shows, built when asked (ApiDocs.Spec);</li>
/// <li>GET &lt;app&gt;/docs/&lt;file&gt;: the files of Swagger UI (ApiDocs.SwaggerUI; Apache License 2.0, also served as
/// &lt;app&gt;/docs/LICENSE). The page asks for nothing outside this web application and &lt;app&gt;.</li></ul>
/// Before any of these, a dispatch class of &lt;app&gt; with an OnPreDispatch of its own decides on the path &lt;app&gt;/docs/...
/// as it would without the docs: what it refuses there, it refuses here.
Class ApiDocs.Page Extends %CSP.REST
{

Parameter CHARSET = "utf-8";

/// The files of Swagger UI the page asks for: name, XData block of ApiDocs.SwaggerUI.
Parameter FILES = "swagger-ui-bundle.js:BundleJs,swagger-ui.css:Css,LICENSE:License,NOTICE:Notice,swagger-ui-bundle.js.LICENSE.txt:BundleNotices";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/" Method="GET" Call="ShowPage"/>
<Route Url="/openapi.json" Method="GET" Call="ShowSpec"/>
<Route Url="/:file" Method="GET" Call="ShowFile"/>
</Routes>
}

/// The web application documented by the one of this request, $listbuild(app, dispatch class, page), from the table
/// ApiDocs.Auto keeps; <var>docs</var> is the web application of this request (page, as its name is written).
ClassMethod Documented(Output docs As %String) As %List
{
    set row = $get(^ApiDocs("app", $zconvert($zstrip(%request.Application, ">", "/"), "L")))
    set docs = $listget(row, 3)
    quit row
}

ClassMethod OnPreDispatch(pUrl As %String, pMethod As %String, ByRef pContinue As %Boolean) As %Status
{
    set app = ..Documented(.docs)
    if app = "" {
        set pContinue = 0
        quit ..NotFound("No API docs here")
    }
    set cls = $list(app, 2)
    set own = ##class(%Dictionary.CompiledMethod).%OpenId(cls_"||OnPreDispatch", 0)
    quit:'$isobject(own)||(own.Origin = "%CSP.REST") $$$OK
    // the path under <app>, as the class would get it there, with the content type it answers in
    set path = "/"_$piece(docs, "/", *)_$select(pUrl = "/": "", 1: pUrl), go = 1
    set type = %response.ContentType
    if $parameter(cls, "CONTENTTYPE") '= "" set %response.ContentType = $parameter(cls, "CONTENTTYPE")
    set sc = $classmethod(cls, "OnPreDispatch", path, pMethod, .go)
    if $$$ISERR(sc) || 'go {
        set pContinue = 0
    } else {
        set %response.ContentType = type
    }
    quit sc
}

/// GET &lt;app&gt;/docs: Swagger UI on the description of the class of &lt;app&gt;, its files from this web application.
ClassMethod ShowPage() As %Status
{
    // the page is <app>/docs without the slash at the end: a browser keeps the login it gives there for the whole
    // folder <app>/, so "Try it out" calls <app> with it (given at <app>/docs/, it would hold for that folder only)
    set script = %request.GetCgiEnv("SCRIPT_NAME")
    if $extract(script, *) = "/" {
        set query = %request.GetCgiEnv("QUERY_STRING")
        set %response.Status = "302 Found"
        do %response.SetHeader("Location", $extract(script, 1, *-1)_$select(query '= "": "?"_query, 1: ""))
        quit $$$OK
    }
    set app = ..Documented(.docs)
    set title = ##class(ApiDocs.Spec).OpenAPI($list(app, 2), $list(app)).info.title
    set %response.ContentType = "text/html"
    set files = $zconvert(docs_"/", "O", "HTML")
    // the URL of the description as a JavaScript string
    set url = $replace($extract([(docs_"/openapi.json")].%ToJSON(), 2, *-1), "</", "<\/")
    write "<!DOCTYPE html>", !, "<html lang=""en"">", !, "<head>", !, "<meta charset=""utf-8"">", !
    write "<meta name=""viewport"" content=""width=device-width, initial-scale=1"">", !
    write "<title>", $zconvert(title, "O", "HTML"), " - API docs</title>", !
    write "<link rel=""stylesheet"" href=""", files, "swagger-ui.css"">", !
    write "</head>", !, "<body>", !, "<div id=""swagger-ui""></div>", !
    write "<script src=""", files, "swagger-ui-bundle.js""></script>", !
    // no validator: the page asks only this web application
    write "<script>", !, "window.ui = SwaggerUIBundle({url: ", url, ", dom_id: ""#swagger-ui"", validatorUrl: null, deepLinking: true,"
    write " presets: [SwaggerUIBundle.presets.apis], layout: ""BaseLayout""});", !, "</script>", !
    write "</body>", !, "</html>", !
    quit $$$OK
}

/// GET &lt;app&gt;/docs/openapi.json
ClassMethod ShowSpec() As %Status
{
    set app = ..Documented()
    set spec = ##class(ApiDocs.Spec).OpenAPI($list(app, 2), $list(app))
    set %response.ContentType = "application/json"
    do spec.%ToJSON()
    quit $$$OK
}

/// A file of Swagger UI, byte for byte as in its package (ApiDocs.SwaggerUI keeps it gzip-compressed).
ClassMethod ShowFile(name As %String) As %Status
{
    set block = ""
    for i = 1:1:$length(..#FILES, ",") {
        set entry = $piece(..#FILES, ",", i)
        if $piece(entry, ":") = name set block = $piece(entry, ":", 2)
    }
    set xdata = $select(block = "": "", 1: ##class(%Dictionary.CompiledXData).%OpenId("ApiDocs.SwaggerUI||"_block, 0))
    if '$isobject(xdata) quit ..NotFound("Not found")
    set data = xdata.Data
    do data.Rewind()
    // the first line: <file name="..." type="..." sha256="...">
    set head = data.ReadLine()
    set type = $piece($piece(head, "type=""", 2), """"), etag = """"_$extract($piece($piece(head, "sha256=""", 2), """"), 1, 32)_""""
    do %response.SetHeader("ETag", etag)
    do %response.SetHeader("Cache-Control", "max-age=86400")
    if %request.GetCgiEnv("HTTP_IF_NONE_MATCH") = etag {
        set %response.Status = "304 Not Modified"
        quit $$$OK
    }
    set gz = ##class(%File).TempFilename("gz"), sc = $$$OK
    try {
        set out = ##class(%Stream.FileBinary).%New()
        $$$ThrowOnError(out.LinkToFile(gz))
        while 'data.AtEnd {
            set line = $zstrip(data.ReadLine(), "<>W")
            if (line '= "") && ($extract(line) '= "<") do out.Write($system.Encryption.Base64Decode(line))
        }
        $$$ThrowOnError(out.%Save())
        kill out
        set file = ##class(%Stream.FileBinaryGzip).%New()
        $$$ThrowOnError(file.LinkToFile(gz))
        set %response.ContentType = type, %response.NoCharSetConvert = 1
        while 'file.AtEnd { write file.Read(32000) }
        kill file
    } catch ex {
        set sc = ex.AsStatus()
    }
    do ##class(%File).Delete(gz)
    quit sc
}

/// 404 with <var>text</var> as its JSON error.
ClassMethod NotFound(text As %String) As %Status [ Internal ]
{
    set %response.Status = ..#HTTP404NOTFOUND, %response.ContentType = "application/json"
    write {"error": (text)}.%ToJSON()
    quit $$$OK
}

}
