/// The OpenAPI description of a REST dispatch class (a subclass of %CSP.REST) by its name, as the API docs page
/// (ApiDocs.Page) shows it, built at the moment of the request:
/// <ul><li>a class of the spec-first way (its parameter SpecificationClass names a class with XData OpenAPI): that
/// description, with the web application as its base path (servers in OpenAPI 3);</li>
/// <li>any other class: an OpenAPI 3.0 description from the class itself. The routes come from its UrlMap, with those of
/// the classes its Map entries forward to under their prefix; for each route, from the class dictionary: the
/// description of its method, the types of the method's arguments (the path parameters), the parameters the method
/// reads from %request.Data or %request.Get (the query parameters) and whether it reads %request.Content (a JSON body).
/// No specification is written by hand: a change of the class is a change of the page. The class description, up to
/// its first line that begins with a route, describes the API. A method description whose first line repeats its
/// route, such as GET /lots/next?item=PART003[&amp;asOf=2026-12-11], gives the query parameters their examples, and a
/// parameter outside brackets is required. A class deployed without its source still gets its routes and path
/// parameters.</li></ul>
/// do ##class(ApiDocs.Spec).OpenAPI("My.Api", "/api/my").%ToJSON()
Class ApiDocs.Spec [ Abstract ]
{

/// The description of <var>cls</var> for its web application <var>base</var> (the server of the description). A class
/// that cannot be read gets a description with no routes that says why, not an error.
ClassMethod OpenAPI(cls As %String, base As %String = "") As %DynamicObject
{
    try {
        set given = $parameter(cls, "SpecificationClass")
        set spec = $select(given '= "": ..Given(given, base), 1: "")
        if '$isobject(spec) set spec = ..FromClass(cls, base)
    } catch ex {
        set spec = {"openapi": "3.0.3", "info": {"title": (cls), "version": "", "description": ("The routes of "_cls_" could not be read: "_ex.DisplayString())}, "paths": {}}
        if base '= "" set spec.servers = [{"url": (base)}]
    }
    quit spec
}

/// The description of the spec-first way: XData OpenAPI of <var>specClass</var>, its base path (Swagger 2.0) or its
/// server (OpenAPI 3) the web application <var>base</var>; "" when the class has none.
ClassMethod Given(specClass As %String, base As %String) As %DynamicObject [ Internal ]
{
    set xdata = ##class(%Dictionary.CompiledXData).%OpenId(specClass_"||OpenAPI", 0)
    quit:'$isobject(xdata) ""
    set spec = {}.%FromJSON(xdata.Data)
    if spec.swagger '= "" {
        // the page's own address and scheme: no host or schemes of the definition
        do spec.%Remove("host"), spec.%Remove("schemes")
        if base '= "" set spec.basePath = base
        if ($username '= "UnknownUser") && '$isobject(spec.securityDefinitions) {
            set spec.securityDefinitions = {"basic": {"type": "basic"}}, spec.security = [{"basic": []}]
        }
    } else {
        if base '= "" set spec.servers = [{"url": (base)}]
    }
    quit spec
}

/// OpenAPI 3.0 from the class <var>cls</var> itself.
ClassMethod FromClass(cls As %String, base As %String) As %DynamicObject [ Internal ]
{
    set def = ##class(%Dictionary.CompiledClass).%OpenId(cls, 0)
    set version = $select($isobject(def): $zdate(def.TimeChanged, 3), 1: "")
    set spec = {"openapi": "3.0.3", "info": {"title": (..Title(cls)), "version": (version)}}
    // the class description up to its first line that begins with a route (the routes have their own)
    set about = "", lines = $listfromstring(..Text($select($isobject(def): def.Description, 1: "")), $char(10))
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
    do ..Routes(cls, "", spec, .seen)
    quit spec
}

/// The routes of <var>cls</var> under <var>prefix</var> into spec.paths; a Map entry adds the routes of the class it
/// forwards to, under its prefix.
ClassMethod Routes(cls As %String, prefix As %String, spec As %DynamicObject, ByRef seen) [ Internal ]
{
    if $data(seen("class", cls)) quit
    set seen("class", cls) = ""
    set sc = ##class(%CSP.REST).ParseUrlMap(cls, .routes)
    if $$$ISERR(sc) quit
    set i = ""
    for {
        set i = $order(routes(i), 1, route)
        quit:i=""
        continue:route.disabled
        set path = prefix
        if route.url '= $char(0) {
            for k = 2:1:$length(route.url, "/") {
                set seg = $piece(route.url, "/", k)
                set path = path_"/"_$select($extract(seg) = ":": "{"_$extract(seg, 2, *)_"}", 1: seg)
            }
        }
        if route.type = "M" {
            do ..Routes(route.forward, path, spec, .seen)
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
            do item.%Set(verb, ..Operation(mcls, call, verb, path, spec, .seen))
        }
        if item.%Size() do spec.paths.%Set(path, item)
    }
}

/// One operation: the route <var>verb</var> <var>path</var>, answered by the method <var>call</var> of <var>cls</var>.
ClassMethod Operation(cls As %String, call As %String, verb As %String, path As %String, spec As %DynamicObject, ByRef seen) As %DynamicObject [ Internal ]
{
    set m = ##class(%Dictionary.CompiledMethod).%OpenId(cls_"||"_call, 0)
    set desc = $select($isobject(m): ..Text(m.Description), 1: "")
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
    set summary = ..Summary(desc)
    if summary '= "" set op.summary = summary
    if desc '= "" set op.description = desc
    set params = []
    // path parameters: the method's arguments in their order, with their types
    set formal = $select($isobject(m): m.FormalSpecParsed, 1: ""), k = 0
    for i = 2:1:$length(path, "/") {
        set seg = $piece(path, "/", i)
        continue:$extract(seg)'="{"
        set k = k + 1
        set p = {"name": ($extract(seg, 2, *-1)), "in": "path", "required": true, "schema": {"type": (..Type($listget($listget(formal, k), 2)))}}
        do params.%Push(p)
    }
    // query parameters: those the route in the first line of the description names (examples, required outside
    // brackets) and those the method, or a method of its class it calls, reads from %request
    set code = ..Code(cls, call)
    do ..Signature(desc, .names, .sig)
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
ClassMethod Code(cls As %String, name As %String) As %String [ Internal ]
{
    set code = ..MethodCode(cls, name), all = code
    set matcher = ##class(%Regex.Matcher).%New("\.\.(%?[A-Za-z][A-Za-z0-9]*)\(", code)
    while matcher.Locate() {
        set other = matcher.Group(1)
        continue:(other=name)||$data(done(other))
        set done(other) = "", all = all_$char(10)_..MethodCode(cls, other)
    }
    quit all
}

/// The source of a method; "" for a class deployed without it.
ClassMethod MethodCode(cls As %String, name As %String) As %String [ Internal ]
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
ClassMethod Signature(desc As %String, Output names As %List, Output sig) [ Internal ]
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
ClassMethod Summary(desc As %String) As %String [ Internal ]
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
ClassMethod Text(text As %String) As %String [ Internal ]
{
    set lines = $listfromstring($replace(text, $char(13, 10), $char(10)), $char(10)), out = ""
    for i = 1:1:$listlength(lines) { set out = out_$select(i > 1: $char(10), 1: "")_$zstrip($list(lines, i), "<W") }
    quit $zstrip(out, "<>W")
}

/// The title of the description and the page: the first sentence of the class description, before a parenthesis;
/// else the class name.
ClassMethod Title(cls As %String) As %String
{
    set def = ##class(%Dictionary.CompiledClass).%OpenId(cls, 0)
    set text = $select($isobject(def): $zconvert($piece($piece(def.Description, $char(13, 10)), ". "), "I", "HTML"), 1: "")
    set text = $zstrip($piece($piece(text, " ("), "."), "<>W")
    quit $select(text '= "": text, 1: cls)
}

/// The OpenAPI type of an argument type.
ClassMethod Type(type As %String) As %String [ Internal ]
{
    set type = $piece(type, ".", *)
    quit $case(type, "Integer": "integer", "SmallInt": "integer", "BigInt": "integer", "TinyInt": "integer",
        "Numeric": "number", "Decimal": "number", "Double": "number", "Float": "number", "Boolean": "boolean", : "string")
}

}
