/// Interactive API documentation for any REST dispatch class. A subclass of %CSP.REST that extends this class answers
/// in its web application:
/// <ul><li>GET &lt;app&gt;/docs: a page of Swagger UI for the class, with "Try it out" on each route;</li>
/// <li>GET &lt;app&gt;/openapi.json: the OpenAPI 3.0 description the page shows, built at the moment of the request from
/// the class itself. The routes come from its UrlMap, with those of the classes its Map entries forward to under
/// their prefix; for each route, from the class dictionary: the description of its method, the types of the method's
/// arguments (the path parameters), the parameters the method reads from %request.Data or %request.Get (the query
/// parameters) and whether it reads %request.Content (a JSON body). No specification is written by hand: a change of
/// the class is a change of the page. The class description, up to its first line that begins with a route,
/// describes the API.</li></ul>
/// Two lines in a class of your own:
/// <example>
/// Class My.Api Extends DockDoor.REST.Docs  // in place of %CSP.REST
/// // only if the class has an OnPreDispatch of its own, as its last line:
///     quit ##super(pUrl, pMethod, .pContinue)
/// </example>
/// The pages are answered in OnPreDispatch, after the web application has signed the user in: they need the same
/// login and rights as the routes, and an OnPreDispatch of the class decides first what it lets through. A class
/// reached through a Map entry answers its own /docs under its prefix. A method description whose first line repeats
/// its route, such as GET /lots/next?item=PART003[&amp;asOf=2026-12-11], gives the query parameters their examples, and
/// a parameter outside brackets is required. The files of Swagger UI are in the class DockDoor.REST.SwaggerUI
/// (Apache License 2.0, also served as &lt;app&gt;/docs/LICENSE); the page asks for nothing outside the web application.
Class DockDoor.REST.Docs Extends %CSP.REST [ Abstract ]
{

/// The path of the page in the web application; "" turns the page and the description off.
Parameter DOCSPATH = "/docs";

/// The path of the OpenAPI description.
Parameter OPENAPIPATH = "/openapi.json";

/// info.version of the description; empty: the day the class was compiled.
Parameter DOCSVERSION;

/// The files of Swagger UI the page asks for: name, XData block of DockDoor.REST.SwaggerUI.
Parameter DOCSFILES = "swagger-ui-bundle.js:BundleJs,swagger-ui.css:Css,LICENSE:License,NOTICE:Notice,swagger-ui-bundle.js.LICENSE.txt:BundleNotices";

ClassMethod OnPreDispatch(pUrl As %String, pMethod As %String, ByRef pContinue As %Boolean) As %Status
{
    set docs = ..#DOCSPATH, spec = ..#OPENAPIPATH
    if docs = "" quit $$$OK
    if (pUrl '= docs) && (pUrl '= spec) && ($extract(pUrl, 1, $length(docs) + 1) '= (docs_"/")) quit $$$OK
    // %CSP.REST.Login also asks a class behind a Map entry, before the user has signed in: nothing for that request
    if ($username = "UnknownUser") && '$zboolean(+$lg(%request.AppData, 2), 64, 1) quit $$$OK
    set pContinue = 0
    if pMethod '= "GET" {
        set %response.Status = ..#HTTP405METHODNOTALLOWED
        do %response.SetHeader("Allow", "GET")
        quit $$$OK
    }
    // the path before pUrl: the web application and the prefixes of the Map entries that led to this class
    set base = $extract(%request.URL, 1, $length(%request.URL) - $length(pUrl))
    if pUrl = spec quit ..DocsSpec(base)
    set file = $extract(pUrl, $length(docs) + 2, *)
    if file = "" quit ..DocsPage(base)
    quit ..DocsFile(file)
}

/// The OpenAPI 3.0 description of the class, as GET &lt;app&gt;/openapi.json answers it. <var>base</var>: the path of the
/// web application (the server of the description).
ClassMethod DocsOpenAPI(base As %String = "") As %DynamicObject
{
    set cls = $classname()
    set def = ##class(%Dictionary.CompiledClass).%OpenId(cls, 0)
    set version = ..#DOCSVERSION
    if (version = "") && $isobject(def) set version = $zdate(def.TimeChanged, 3)
    set spec = {"openapi": "3.0.3", "info": {"title": (..DocsTitle()), "version": (version)}}
    // the class description up to its first line that begins with a route (the routes have their own)
    set about = "", lines = $listfromstring(..DocsText($select($isobject(def): def.Description, 1: "")), $char(10))
    for i = 1:1:$listlength(lines) {
        set line = $list(lines, i)
        if line ? 1(1"GET",1"PUT",1"POST",1"DELETE",1"PATCH")1" /".E quit
        set about = about_$select(about '= "": $char(10), 1: "")_line
    }
    if about '= "" do spec.info.%Set("description", about)
    if base '= "" set spec.servers = [{"url": (base)}]
    // a signed-in user: the application asks for a login, the page sends it (the browser's own, or Authorize)
    if $username '= "UnknownUser" {
        set spec.components = {"securitySchemes": {"basic": {"type": "http", "scheme": "basic"}}}
        set spec.security = [{"basic": []}]
    }
    set spec.tags = [], spec.paths = {}
    do ..DocsRoutes(cls, "", spec, .seen)
    quit spec
}

/// The routes of <var>cls</var> under <var>prefix</var> into spec.paths; a Map entry adds the routes of the class it
/// forwards to, under its prefix.
ClassMethod DocsRoutes(cls As %String, prefix As %String, spec As %DynamicObject, ByRef seen) [ Internal ]
{
    if $data(seen("class", cls)) quit
    set seen("class", cls) = ""
    set sc = ##class(%CSP.REST).ParseUrlMap(cls, .routes)
    if $$$ISERR(sc) quit
    set i = ""
    for {
        set i = $order(routes(i), 1, route)
        quit:i=""
        set path = prefix
        if route.url '= $char(0) {
            for k = 2:1:$length(route.url, "/") {
                set seg = $piece(route.url, "/", k)
                set path = path_"/"_$select($extract(seg) = ":": "{"_$extract(seg, 2, *)_"}", 1: seg)
            }
        }
        if route.type = "M" {
            do ..DocsRoutes(route.forward, path, spec, .seen)
            continue
        }
        if path = "" set path = "/"
        set call = route.call, mcls = cls
        if call [ ":" set mcls = $piece(call, ":"), call = $piece(call, ":", 2)
        set item = spec.paths.%Get(path)
        if '$isobject(item) set item = {}
        set it = route.verbs.%GetIterator()
        while it.%GetNext(, .verb) {
            set verb = $zconvert(verb, "L")
            if '$listfind($listbuild("get", "put", "post", "delete", "patch"), verb) continue
            do item.%Set(verb, ..DocsOperation(mcls, call, verb, path, spec, .seen))
        }
        if item.%Size() do spec.paths.%Set(path, item)
    }
}

/// One operation: the route <var>verb</var> <var>path</var>, answered by the method <var>call</var> of <var>cls</var>.
ClassMethod DocsOperation(cls As %String, call As %String, verb As %String, path As %String, spec As %DynamicObject, ByRef seen) As %DynamicObject [ Internal ]
{
    set m = ##class(%Dictionary.CompiledMethod).%OpenId(cls_"||"_call, 0)
    set desc = $select($isobject(m): ..DocsText(m.Description), 1: "")
    set id = call, n = 1
    while $data(seen("op", id)) { set n = n + 1, id = call_"_"_n }
    set seen("op", id) = ""
    // the tag of a route: the first part of its path (the prefix of a Map entry, if any)
    set tag = $piece(path, "/", 2)
    if (tag = "") || ($extract(tag) = "{") set tag = "default"
    if '$data(seen("tag", tag)) {
        set seen("tag", tag) = ""
        do spec.tags.%Push({"name": (tag)})
    }
    set op = {"operationId": (id), "tags": [(tag)]}
    set summary = ..DocsSummary(desc)
    if summary '= "" set op.summary = summary
    if desc '= "" set op.description = desc
    set params = []
    // path parameters: the method's arguments in their order, with their types
    set formal = $select($isobject(m): m.FormalSpecParsed, 1: ""), k = 0
    for i = 2:1:$length(path, "/") {
        set seg = $piece(path, "/", i)
        continue:$extract(seg)'="{"
        set k = k + 1
        set p = {"name": ($extract(seg, 2, *-1)), "in": "path", "required": true, "schema": {"type": (..DocsType($listget($listget(formal, k), 2)))}}
        do params.%Push(p)
    }
    // query parameters: those the route in the first line of the description names (examples, required outside
    // brackets) and those the method, or a method of its class it calls, reads from %request
    set code = ..DocsCode(cls, call)
    do ..DocsSignature(desc, .names, .sig)
    set matcher = ##class(%Regex.Matcher).%New("%request\.(?:Data|Get)\(\s*""([^""]+)""", code)
    while matcher.Locate() {
        set name = matcher.Group(1)
        if '$data(sig(name)) set sig(name) = $listbuild(0, ""), names = names_$listbuild(name)
    }
    for i = 1:1:$listlength(names) {
        set name = $list(names, i)
        set p = {"name": (name), "in": "query", "schema": {"type": "string"}}
        do p.%Set("required", $list(sig(name), 1), "boolean")
        set example = $list(sig(name), 2)
        // a|b|c: the values the parameter takes
        if example [ "|" {
            set p.schema.enum = []
            for j = 1:1:$length(example, "|") { do p.schema.enum.%Push($piece(example, "|", j)) }
            set example = $piece(example, "|")
        }
        if example '= "" set p.example = example
        do params.%Push(p)
    }
    if params.%Size() set op.parameters = params
    if (verb '= "get") && (code [ "%request.Content") {
        set op.requestBody = {"content": {"application/json": {"schema": {"type": "object"}}}}
    }
    set op.responses = {"200": {"description": "OK"}}
    quit op
}

/// The code of the method <var>name</var> of <var>cls</var> and of the methods of the class it calls (..Name()).
ClassMethod DocsCode(cls As %String, name As %String) As %String [ Internal ]
{
    set code = ..DocsMethodCode(cls, name), all = code
    set matcher = ##class(%Regex.Matcher).%New("\.\.(%?[A-Za-z][A-Za-z0-9]*)\(", code)
    while matcher.Locate() {
        set other = matcher.Group(1)
        continue:(other=name)||$data(done(other))
        set done(other) = "", all = all_$char(10)_..DocsMethodCode(cls, other)
    }
    quit all
}

ClassMethod DocsMethodCode(cls As %String, name As %String) As %String [ Internal ]
{
    set m = ##class(%Dictionary.CompiledMethod).%OpenId(cls_"||"_name, 0)
    if '$isobject(m) || '$isobject(m.Implementation) quit ""
    set code = ""
    do m.Implementation.Rewind()
    while 'm.Implementation.AtEnd { set code = code_m.Implementation.ReadLine()_$char(10) }
    quit code
}

/// The query parameters of the route a description begins with ("GET /path?name=example[&amp;other=example]"): their
/// names in order and sig(name) = $listbuild(required, example).
ClassMethod DocsSignature(desc As %String, Output names As %List, Output sig) [ Internal ]
{
    set names = ""
    set line = $zconvert($piece(desc, $char(10)), "I", "HTML")
    set route = ##class(%Regex.Matcher).%New("^(?:GET|PUT|POST|DELETE|PATCH) (/\S*)", line)
    quit:'route.Locate()
    set query = route.Group(1)
    // text right after the route other than a dash or a body: the last value is words, not an example
    set after = $extract(line, route.End, route.End + 1)
    set words = (after '= "") && '$listfind($listbuild(" "_$char(8212), " -", " {"), after)
    set matcher = ##class(%Regex.Matcher).%New("(\[?)[?&]([A-Za-z_][A-Za-z0-9_]*)=([^&\[\]\s]*)", query)
    while matcher.Locate() {
        set name = matcher.Group(2), example = matcher.Group(3)
        if (example = "..") || (example = "...") || (words && (matcher.End > $length(query))) set example = ""
        if '$data(sig(name)) set names = names_$listbuild(name)
        set sig(name) = $listbuild(matcher.Group(1) = "", example)
    }
}

/// The first sentence of a description, after the route it may begin with: the summary of an operation.
ClassMethod DocsSummary(desc As %String) As %String [ Internal ]
{
    set text = $zstrip(##class(%Regex.Matcher).%New("<[^>]+>", $zconvert($translate(desc, $char(10), " "), "I", "HTML")).ReplaceAll(""), "<=>W")
    if text ? 1(1"GET",1"PUT",1"POST",1"DELETE",1"PATCH")1" /".E {
        set at = $find(text, " "_$char(8212)_" ")
        if 'at set at = $find(text, " - ")
        set text = $select(at: $extract(text, at, *), 1: "")
    }
    for end = ". ", ": " {
        set at = $find(text, end)
        if at set text = $extract(text, 1, at - 3)
    }
    if $extract(text, *) = "." set text = $extract(text, 1, *-1)
    if $length(text) > 120 set text = $extract(text, 1, 117)_"..."
    quit $zconvert($extract(text), "U")_$extract(text, 2, *)
}

/// A class or method description as Markdown: lines without their leading spaces.
ClassMethod DocsText(text As %String) As %String [ Internal ]
{
    set lines = $listfromstring($replace(text, $char(13, 10), $char(10)), $char(10)), out = ""
    for i = 1:1:$listlength(lines) { set out = out_$select(i > 1: $char(10), 1: "")_$zstrip($list(lines, i), "<W") }
    quit $zstrip(out, "<>W")
}

/// The title of the description and the page: the first sentence of the class description, before a parenthesis;
/// else the class name.
ClassMethod DocsTitle() As %String [ Internal ]
{
    set def = ##class(%Dictionary.CompiledClass).%OpenId($classname(), 0)
    set text = $select($isobject(def): $zconvert($piece($piece(def.Description, $char(13, 10)), ". "), "I", "HTML"), 1: "")
    set text = $zstrip($piece($piece(text, " ("), "."), "<>W")
    quit $select(text '= "": text, 1: $classname())
}

/// The OpenAPI type of an argument type.
ClassMethod DocsType(type As %String) As %String [ Internal ]
{
    set type = $piece(type, ".", *)
    quit $case(type, "Integer": "integer", "SmallInt": "integer", "BigInt": "integer", "TinyInt": "integer",
        "Numeric": "number", "Decimal": "number", "Double": "number", "Float": "number", "Boolean": "boolean", : "string")
}

/// The page: Swagger UI on the description of this class, its files from this web application.
ClassMethod DocsPage(base As %String) As %Status [ Internal ]
{
    set %response.ContentType = "text/html", %response.CharSet = "utf-8"
    set files = $zconvert(base_..#DOCSPATH_"/", "O", "HTML")
    // the URL of the description as a JavaScript string
    set url = $replace($extract([(base_..#OPENAPIPATH)].%ToJSON(), 2, *-1), "</", "<\/")
    write "<!DOCTYPE html>", !, "<html lang=""en"">", !, "<head>", !, "<meta charset=""utf-8"">", !
    write "<meta name=""viewport"" content=""width=device-width, initial-scale=1"">", !
    write "<title>", $zconvert(..DocsTitle(), "O", "HTML"), " - API docs</title>", !
    write "<link rel=""stylesheet"" href=""", files, "swagger-ui.css"">", !
    write "</head>", !, "<body>", !, "<div id=""swagger-ui""></div>", !
    write "<script src=""", files, "swagger-ui-bundle.js""></script>", !
    // no validator: the page asks only this web application
    write "<script>", !, "window.ui = SwaggerUIBundle({url: ", url, ", dom_id: ""#swagger-ui"", validatorUrl: null, deepLinking: true,"
    write " presets: [SwaggerUIBundle.presets.apis], layout: ""BaseLayout""});", !, "</script>", !
    write "</body>", !, "</html>", !
    quit $$$OK
}

/// A file of Swagger UI, byte for byte as in its package (DockDoor.REST.SwaggerUI keeps it gzip-compressed).
ClassMethod DocsFile(name As %String) As %Status [ Internal ]
{
    set block = ""
    for i = 1:1:$length(..#DOCSFILES, ",") {
        set entry = $piece(..#DOCSFILES, ",", i)
        if $piece(entry, ":") = name set block = $piece(entry, ":", 2)
    }
    set xdata = $select(block = "": "", 1: ##class(%Dictionary.CompiledXData).%OpenId("DockDoor.REST.SwaggerUI||"_block, 0))
    if '$isobject(xdata) {
        set %response.Status = ..#HTTP404NOTFOUND, %response.ContentType = "application/json"
        write {"error": "Not found"}.%ToJSON()
        quit $$$OK
    }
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
        set %response.ContentType = type, %response.CharSet = "utf-8", %response.NoCharSetConvert = 1
        while 'file.AtEnd { write file.Read(32000) }
        kill file
    } catch ex {
        set sc = ex.AsStatus()
    }
    do ##class(%File).Delete(gz)
    quit sc
}

/// GET &lt;app&gt;/openapi.json
ClassMethod DocsSpec(base As %String) As %Status [ Internal ]
{
    set spec = ..DocsOpenAPI(base)
    set %response.ContentType = "application/json", %response.CharSet = "utf-8"
    do spec.%ToJSON()
    quit $$$OK
}

}
