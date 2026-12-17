"""The API docs (ApiDocs): every REST web application of the namespace SC gets its page by itself, with no line in its
class. ApiDocs.Auto makes for each the web application <app>/docs (ApiDocs.Page), with the namespace, the login, the
resource and the roles of <app>: Swagger UI at <app>/docs, the description at <app>/docs/openapi.json, built from the
class when asked (ApiDocs.Spec), and the files of Swagger UI; its task runs ApiDocs.Auto.Sync every minute.

1. Dock Door's API (DockDoor.Api.Rest extends %CSP.REST and says nothing about docs), as Sam: the page with and without
   the slash at the end; the operations of the description are the routes of its UrlMap, each named by the method it
   calls; the path parameters, the query parameters the methods read, their examples and the JSON bodies; the files of
   the page byte for byte the files of Swagger UI (their SHA-256 in src/ApiDocs/SwaggerUI.cls), nothing from outside.
2. The same rights as the routes: no login, 401 (with the browser's login prompt, which the web gateway of
   docker-compose.yml adds); the scanner, 403 (the API's own OnPreDispatch decides on the path /docs); Sam still cannot
   call what he could not call before.
3. Other apps, written by the test through the Atelier API (superuser) with their web applications, in the package
   OtherApp, not a line about docs in them:
   (b) OtherApp.Late and its web application, no Sync called: its page comes by itself within 70 s (the task);
   (a) OtherApp.Shelf, three routes: after Sync its /docs and /docs/openapi.json answer, with its routes, parameters
       and body; its routes answer as before; OtherApp.Store, a route and a Map entry /v1 to the shelf class: its page
       has both under the prefix; a route added to a class is in the description of the next request;
   (c) a class of the spec-first way (%REST.API CreateApplication from a Swagger 2.0 description): its page shows that
       description, with the web application as its base path;
   (d) OtherApp.Bin with the route /docs: its page is /apidocs, its own /docs answers as before; OtherApp.Any with the
       route /:id: no page (List says why), its /docs and /apidocs answer as before;
   (e) a web application deleted: its page goes with the next Sync.
   Everything the test wrote is removed at the end.
4. SCO's own REST web applications of SC: each has its page, which answers with its description, or a reason.
5. The online demo: the gatekeeper (gatekeeper/gatekeeper.py) in front of this app as its only seat. A visitor without a
   seat gets the page of the claim or 409, not the docs; with a seat, the docs ask for Sam's login; with it, the page,
   the description and the files go through, and the routes the description lists keep the rules they have without
   the page (POST demo/seat: the gatekeeper's 403; POST day/clock: 403 for Sam).
"""
import base64
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get("APP_URL", "http://webgateway")
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
SCANNER = ("scanner", "dockscan")
SU = ("superuser", "SYS")
API = "/api/dock-door"
DOCS = API + "/docs"
ATELIER = "/api/atelier/v1/SC/"
# IRIS in SCO answers a request without a login with 401 and no login prompt; the web gateway of docker-compose.yml adds
# the prompt (WWW-Authenticate: Basic) on the paths of the docs (webgateway/CSP.conf), another web server may not
PROMPT = "Basic" if APP == "http://webgateway" else None
# the task of ApiDocs.Auto runs every minute: a new web application gets its page within this many seconds
TASK_S = 70


def call(path, auth=SU, method="GET", body=None, headers=None, base=APP):
    """(status, headers with lowercase names, raw body) of a request; auth None: no login."""
    h = dict(headers or {})
    if auth:
        h["Authorization"] = "Basic " + base64.b64encode(":".join(auth).encode()).decode()
    data = None
    if body is not None:
        data, h["Content-Type"] = (body if isinstance(body, bytes) else json.dumps(body).encode()), "application/json"
    req = urllib.request.Request(base + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def answer(path, auth=SU):
    """(status, JSON or text) of GET path."""
    status, _, raw = call(path, auth)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode(errors="replace")[:80]


def operations(spec):
    return sorted((verb, path) for path, item in spec["paths"].items() for verb in item)


def files_of_swagger_ui():
    """name -> (Content-Type, SHA-256) of the files src/ApiDocs/SwaggerUI.cls keeps."""
    with open(os.path.join(ROOT, "src", "ApiDocs", "SwaggerUI.cls"), encoding="ascii") as f:
        return {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r'<file name="([^"]+)" type="([^"]+)" sha256="([0-9a-f]{64})">', f.read())}


def dock_door(t):
    with open(os.path.join(ROOT, "src", "DockDoor", "Api", "Rest.cls"), encoding="utf-8") as f:
        source = f.read()
    routes = re.findall(r'<Route Url="([^"]+)" Method="([^"]+)" Call="([^"]+)"/>', source)
    t.check("DockDoor.Api.Rest extends %CSP.REST and has not a word about docs or ApiDocs",
            [True, []], ["Class DockDoor.Api.Rest Extends %CSP.REST\n" in source, re.findall(r"(?i)docs|swagger|openapi", source)])
    expected = sorted((m.lower(), re.sub(r":(\w+)", r"{\1}", url)) for url, methods, _ in routes for m in methods.split(","))
    status, head, raw = call(DOCS + "/openapi.json", SAM)
    spec = json.loads(raw)
    t.check("Sam: GET /docs/openapi.json, 200 JSON, OpenAPI 3.0, the server /api/dock-door, a login (basic), the title and "
            "the description of the API from the class description (up to its first route)",
            [200, "application/json", "3.0", [{"url": API}], [{"basic": []}], "Dock Door REST API",
             "Dock Door REST API (web application /api/dock-door, namespace SC, password login)."],
            [status, head.get("content-type", "").split(";")[0], spec["openapi"][:3], spec.get("servers"), spec.get("security"),
             spec["info"]["title"], spec["info"].get("description")])
    t.check("the operations are the routes of the UrlMap of DockDoor.Api.Rest ({})".format(len(expected)), expected, operations(spec))
    calls = {(m.lower(), re.sub(r":(\w+)", r"{\1}", url)): c for url, methods, c in routes for m in methods.split(",")}
    t.check("each operation is named by the method of its route",
            calls, {(v, p): op["operationId"] for p, item in spec["paths"].items() for v, op in item.items()})
    lots = spec["paths"]["/lots/next"]["get"]
    t.check("GET /lots/next: its query parameters as the method reads them, item required with the example of the description",
            [("item", "query", True, "PART003"), ("asOf", "query", False, "2026-12-11"), ("minDays", "query", False, "21"),
             ("location", "query", False, "LOC-WARE-001")],
            [(p["name"], p["in"], p["required"], p.get("example")) for p in lots["parameters"]])
    order = spec["paths"]["/door/line/{shipmentId}/order"]["post"]
    t.check("POST /door/line/{shipmentId}/order: the path parameter shipmentId, a JSON body",
            [[("shipmentId", "path", True, "string")], True],
            [[(p["name"], p["in"], p["required"], p["schema"]["type"]) for p in order["parameters"]], "application/json" in order.get("requestBody", {}).get("content", {})])
    t.check("summaries from the method descriptions: GET /door/today, POST /door/missing/{shipmentId}/call-first",
            ["Sam's orders for today at the dock door, the answer of the page /dock-door/ (DockDoor.Door.Today)",
             "Sam calls the supplier of a missed truck first"],
            [spec["paths"]["/door/today"]["get"].get("summary"), spec["paths"]["/door/missing/{shipmentId}/call-first"]["post"].get("summary")])
    replay = spec["paths"]["/humidity/run"]["post"]["parameters"][0]
    t.check("POST /humidity/run: replay=sample|dry|dataset of the description, its three values",
            ["replay", ["sample", "dry", "dataset"], False], [replay["name"], replay["schema"].get("enum"), replay["required"]])

    host = APP.split("://", 1)[1]
    conn = http.client.HTTPConnection(host.split(":")[0], int(host.split(":")[1]) if ":" in host else 80, timeout=60)
    conn.request("GET", DOCS + "/?x=1", headers={"Authorization": "Basic " + base64.b64encode(":".join(SAM).encode()).decode()})
    r = conn.getresponse()
    r.read()
    conn.close()
    t.check("Sam: GET /docs/?x=1, with the slash: 302 to /docs?x=1 (the login a browser gives there holds for the whole "
            "/api/dock-door/, for Try it out)", [302, DOCS + "?x=1"], [r.status, r.getheader("Location")])
    pages = [call(DOCS + end, SAM) for end in ("", "/")]
    t.check("Sam: GET /docs and /docs/ (after its redirect), 200 HTML: Swagger UI on /api/dock-door/docs/openapi.json, "
            "its files from /api/dock-door/docs/, nothing from outside",
            [[200, "text/html", True, True, True, []]] * 2,
            [[status, head.get("content-type", "").split(";")[0], b'"/api/dock-door/docs/openapi.json"' in raw,
              b'src="/api/dock-door/docs/swagger-ui-bundle.js"' in raw, b'href="/api/dock-door/docs/swagger-ui.css"' in raw,
              re.findall(rb"https?://", raw)] for status, head, raw in pages])
    files = files_of_swagger_ui()
    got = {}
    for name in files:
        status, head, raw = call(DOCS + "/" + name, SAM)
        got[name] = (status, head.get("content-type", "").split(";")[0], hashlib.sha256(raw).hexdigest())
    t.check_map("the files of Swagger UI, byte for byte: 200, their type, the SHA-256 of the package",
                {n: (200, ctype, sha) for n, (ctype, sha) in files.items()}, got)
    status, head, raw = call(DOCS + "/LICENSE", SAM)
    t.check("GET /docs/LICENSE: the Apache License 2.0 of Swagger UI", True, b"Apache License" in raw and b"Version 2.0" in raw)
    etag = call(DOCS + "/swagger-ui.css", SAM)[1].get("etag")
    t.check("a file asked again with its ETag: 304", 304, call(DOCS + "/swagger-ui.css", SAM, headers={"If-None-Match": etag})[0])
    t.check("Sam: another file under /docs/, /docs/swagger-ui.css/x, POST /docs: 404, 404, 405",
            [404, 404, 405], [call(DOCS + "/nothing.js", SAM)[0], call(DOCS + "/swagger-ui.css/x", SAM)[0],
                              call(DOCS, SAM, method="POST", body={})[0]])
    return spec


def rights(t):
    no_login = [call(DOCS + p, None) for p in ("", "/openapi.json", "/swagger-ui.css")]
    t.check("no login: /docs, /docs/openapi.json and a file of the page, 401" + (" with the browser's login prompt (Basic)" if PROMPT else ""),
            [(401, PROMPT)] * 3, [(s, h.get("www-authenticate", "").split(" ")[0] if PROMPT else None) for s, h, _ in no_login])
    t.check("the scanner (posts arrivals and moves only): /docs, /docs/ and /docs/openapi.json, 403",
            [403, 403, 403], [call(DOCS, SCANNER)[0], call(DOCS + "/", SCANNER)[0], call(DOCS + "/openapi.json", SCANNER)[0]])
    t.check("Sam, with the page as without it: POST /day/clock (resource DockDoor_Run, not his) 403",
            403, call(API + "/day/clock?to=2026-12-11T09:30", SAM, method="POST")[0])


SHELF = '''/// A shelf API of another app, three routes.
Class OtherApp.Shelf Extends %%CSP.REST
{

Parameter CONTENTTYPE = "application/json";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/shelves" Method="GET" Call="Shelves"/>
<Route Url="/shelves/:id" Method="GET" Call="Shelf"/>
<Route Url="/shelves/:id/items" Method="POST" Call="AddItem"/>
%s</Routes>
}

/// GET /shelves[?q=dry] - the shelves, those whose name has q.
ClassMethod Shelves() As %%Status
{
    write {"shelves": ["dry", "cold"], "q": ($get(%%request.Data("q", 1)))}.%%ToJSON()
    quit $$$OK
}

/// GET /shelves/{id} - one shelf.
ClassMethod Shelf(id As %%Integer) As %%Status
{
    write {"id": (+id)}.%%ToJSON()
    quit $$$OK
}

/// POST /shelves/{id}/items - puts the item of the JSON body on the shelf.
ClassMethod AddItem(id As %%Integer) As %%Status
{
    set body = {}.%%FromJSON(%%request.Content)
    write {"id": (+id), "item": (body.item)}.%%ToJSON()
    quit $$$OK
}

/// DELETE /shelves/{id} - takes the shelf away.
ClassMethod RemoveShelf(id As %%Integer) As %%Status
{
    write {"removed": (+id)}.%%ToJSON()
    quit $$$OK
}

}
'''

STORE = '''/// A store API whose /v1 is the shelf API, through a Map entry.
Class OtherApp.Store Extends %CSP.REST
{

Parameter CONTENTTYPE = "application/json";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/ping" Method="GET" Call="Ping"/>
<Map Prefix="/v1" Forward="OtherApp.Shelf"/>
</Routes>
}

/// GET /ping - the store answers.
ClassMethod Ping() As %Status
{
    write {"ok": 1}.%ToJSON()
    quit $$$OK
}

}
'''

# a REST class with one route of the given URL, answering {"<name>": <what it matched>}
ONE = '''/// {title}
Class OtherApp.{name} Extends %CSP.REST
{{

Parameter CONTENTTYPE = "application/json";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{{
<Routes>
<Route Url="{url}" Method="GET" Call="Answer"/>
<Route Url="/items" Method="GET" Call="Items"/>
</Routes>
}}

/// GET {url} - says what it got.
ClassMethod Answer(id As %String = "") As %Status
{{
    write {{"{name}": ($select(id '= "": id, 1: "{url}"))}}.%ToJSON()
    quit $$$OK
}}

/// GET /items - the items.
ClassMethod Items() As %Status
{{
    write {{"items": [1, 2]}}.%ToJSON()
    quit $$$OK
}}

}}
'''

# a description written first, for the spec-first way (%REST.API CreateApplication writes OtherApp.Given.spec, .disp
# and .impl from it)
GIVEN = {"swagger": "2.0", "info": {"title": "Given shelf API", "version": "2.1", "description": "Written before its classes."},
         "basePath": "/api/other-given", "schemes": ["https"], "host": "shelves.example",
         "paths": {"/shelves": {"get": {"operationId": "listShelves", "summary": "The shelves", "responses": {"200": {"description": "OK"}}}},
                   "/shelves/{id}": {"get": {"operationId": "getShelf", "parameters": [{"name": "id", "in": "path", "required": True, "type": "integer"}],
                                             "responses": {"200": {"description": "OK"}}}}}}

# the web applications of the test (password login, namespace SC) and ApiDocs.Auto, called with SQL by superuser
HELPER = '''/// The web applications of tests/test_api_docs.py while it runs, and the calls it makes.
Class OtherApp.Helper
{

/// list: "name:class,name:class"
ClassMethod Mount(list As %String) As %Integer [ SqlProc ]
{
    new $namespace
    set $namespace = "%SYS", sc = $$$OK
    for i = 1:1:$length(list, ",") {
        set app = $piece(list, ",", i), name = $piece(app, ":")
        kill props
        set props("DispatchClass") = $piece(app, ":", 2), props("NameSpace") = "SC", props("AutheEnabled") = 32, props("Enabled") = 1
        if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
        set sc = $system.Status.AppendStatus(sc, ##class(Security.Applications).Create(name, .props))
    }
    quit $$$ISOK(sc)
}

ClassMethod Unmount(list As %String) As %Integer [ SqlProc ]
{
    new $namespace
    set $namespace = "%SYS"
    for i = 1:1:$length(list, ",") {
        set name = $piece($piece(list, ",", i), ":")
        if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
    }
    quit 1
}

/// The web applications of list that exist: "name,name"
ClassMethod Existing(list As %String) As %String [ SqlProc ]
{
    new $namespace
    set $namespace = "%SYS", out = ""
    for i = 1:1:$length(list, ",") {
        set name = $piece(list, ",", i)
        if ##class(Security.Applications).Exists(name) set out = out_$select(out = "": "", 1: ",")_name
    }
    quit out
}

ClassMethod Sync() As %String [ SqlProc ]
{
    set sc = ##class(ApiDocs.Auto).Sync()
    quit $select($$$ISOK(sc): "ok", 1: $system.Status.GetErrorText(sc))
}

/// Why the web application has no page ("" when it has one).
ClassMethod Why(name As %String) As %String [ SqlProc ]
{
    quit $get(^ApiDocs("why", $zconvert(name, "L")))
}

/// The pages of the namespace and the web applications they document: JSON {page: app}
ClassMethod Pages() As %String [ SqlProc ]
{
    set out = {}, page = ""
    for {
        set page = $order(^ApiDocs("app", page), 1, row)
        quit:page=""
        do out.%Set($list(row, 3), $list(row))
    }
    quit out.%ToJSON()
}

ClassMethod Given(spec As %String) As %String [ SqlProc ]
{
    set sc = ##class(%REST.API).CreateApplication("OtherApp.Given", {}.%FromJSON(spec), , .new, .internal)
    quit $select($$$ISOK(sc): "ok", 1: $system.Status.GetErrorText(sc))
}

ClassMethod DropGiven() As %Integer [ SqlProc ]
{
    quit +##class(%REST.API).DeleteApplication("OtherApp.Given")
}

}
'''

APPS = "/api/other-shelf:OtherApp.Shelf,/api/other-store:OtherApp.Store,/api/other-given:OtherApp.Given.disp,/api/other-bin:OtherApp.Bin,/api/other-any:OtherApp.Any"
LATE = "/api/other-late:OtherApp.Late"
CLASSES = ("OtherApp.Shelf", "OtherApp.Store", "OtherApp.Bin", "OtherApp.Any", "OtherApp.Late", "OtherApp.Helper")


def atelier(method, path, body=None):
    status, _, raw = call(ATELIER + path, SU, method=method, body=body)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode(errors="replace")


def put_class(name, text):
    status, answer_ = atelier("PUT", "doc/{}.cls?ignoreConflict=1".format(name), {"enc": False, "content": text.split("\n")})
    if status not in (200, 201):
        raise RuntimeError("PUT {}.cls: HTTP {} {}".format(name, status, answer_))


def compile_classes(names):
    status, answer_ = atelier("POST", "action/compile?flags=cuk", ["{}.cls".format(n) for n in names])
    errors = answer_.get("status", {}).get("errors") if isinstance(answer_, dict) else answer_
    if status != 200 or errors:
        raise RuntimeError("compile {}: HTTP {} {} {}".format(names, status, errors, answer_.get("console") if isinstance(answer_, dict) else ""))


def sql(query, *params):
    status, answer_ = atelier("POST", "action/query", {"query": query, "parameters": list(params)})
    errors = answer_.get("status", {}).get("errors") if isinstance(answer_, dict) else answer_
    if status != 200 or errors:
        raise RuntimeError("{}: HTTP {} {}".format(query, status, errors))
    return answer_["result"]["content"][0]["v"]


def sync():
    return sql("SELECT OtherApp.Helper_Sync() AS v")


def pages_now():
    """{page: web application} of ApiDocs.Auto (the Atelier API may give the JSON text of the value already parsed)."""
    pages = sql("SELECT OtherApp.Helper_Pages() AS v")
    return pages if isinstance(pages, dict) else json.loads(pages)


def remove_all():
    if atelier("GET", "doc/OtherApp.Helper.cls")[0] == 200:
        sql("SELECT OtherApp.Helper_Unmount(?) AS v", APPS + "," + LATE)
        sql("SELECT OtherApp.Helper_DropGiven() AS v")
        sync()
    for name in CLASSES:
        atelier("DELETE", "doc/{}.cls".format(name))


def other_apps(t):
    remove_all()
    try:
        t.check("OtherApp.Shelf, the class of another app: not a line about docs in it", [], re.findall(r"(?i)docs|swagger|openapi", SHELF))
        put_class("OtherApp.Helper", HELPER)
        put_class("OtherApp.Late", ONE.format(name="Late", title="A late API.", url="/late"))
        compile_classes(["OtherApp.Helper", "OtherApp.Late"])
        late = "/api/other-late"

        # (b) the task alone: the web application, no Sync, the page comes by itself
        before = answer(late + "/docs")[0]
        sql("SELECT OtherApp.Helper_Mount(?) AS v", LATE)
        start, status = time.time(), None
        while time.time() - start < TASK_S + 20:
            status = call(late + "/docs")[0]
            if status == 200:
                break
            time.sleep(1)
        took = time.time() - start
        print("time: the page of a new web application by the task alone: {:.1f} s".format(took))
        spec = json.loads(call(late + "/docs/openapi.json")[2])
        t.check("(b) OtherApp.Late and its web application, no Sync called: /docs 404 before, then 200 within {} s by the task, "
                "with its two routes".format(TASK_S), [404, 200, True, [("get", "/items"), ("get", "/late")]],
                [before, status, took <= TASK_S, operations(spec)])

        # (a) another app of three routes, and a Map entry
        put_class("OtherApp.Shelf", SHELF % "")
        put_class("OtherApp.Store", STORE)
        put_class("OtherApp.Bin", ONE.format(name="Bin", title="An API with its own /docs.", url="/docs"))
        put_class("OtherApp.Any", ONE.format(name="Any", title="An API with a route of any name.", url="/:id"))
        compile_classes(["OtherApp.Shelf", "OtherApp.Store", "OtherApp.Bin", "OtherApp.Any"])
        t.check("(c) the spec-first classes OtherApp.Given.* from a Swagger 2.0 description (%REST.API CreateApplication)", "ok",
                sql("SELECT OtherApp.Helper_Given(?) AS v", json.dumps(GIVEN)))
        shelf, store, given, bin_, any_ = "/api/other-shelf", "/api/other-store", "/api/other-given", "/api/other-bin", "/api/other-any"
        sql("SELECT OtherApp.Helper_Mount(?) AS v", APPS)
        t.check("before Sync: OtherApp.Bin answers its /docs itself, OtherApp.Any answers /docs and /apidocs as ids",
                [{"Bin": "/docs"}, {"Any": "docs"}, {"Any": "apidocs"}],
                [answer(bin_ + "/docs")[1], answer(any_ + "/docs")[1], answer(any_ + "/apidocs")[1]])
        t.check("ApiDocs.Auto.Sync", "ok", sync())
        status, _, raw = call(shelf + "/docs/openapi.json")
        spec = json.loads(raw)
        t.check("(a) OtherApp.Shelf (three routes): GET /docs/openapi.json, 200, its server, its three routes by their methods",
                [200, [{"url": shelf}], [("get", "/shelves"), ("get", "/shelves/{id}"), ("post", "/shelves/{id}/items")],
                 ["Shelves", "Shelf", "AddItem"], "A shelf API of another app, three routes"],
                [status, spec.get("servers"), operations(spec),
                 [spec["paths"][p][v]["operationId"] for v, p in [("get", "/shelves"), ("get", "/shelves/{id}"), ("post", "/shelves/{id}/items")]],
                 spec["info"]["title"]])
        one, items, many = spec["paths"]["/shelves/{id}"]["get"], spec["paths"]["/shelves/{id}/items"]["post"], spec["paths"]["/shelves"]["get"]
        t.check("its parameters and body from the class: id an integer (id As %Integer), q of GET /shelves with its example, the JSON body of POST",
                [[("id", "path", "integer")], [("q", "query", False, "dry")], True, "One shelf", "Puts the item of the JSON body on the shelf"],
                [[(p["name"], p["in"], p["schema"]["type"]) for p in one["parameters"]],
                 [(p["name"], p["in"], p["required"], p.get("example")) for p in many["parameters"]],
                 "application/json" in items.get("requestBody", {}).get("content", {}), one.get("summary"), items.get("summary")])
        pages = [call(shelf + end) for end in ("/docs", "/docs/")]
        t.check("OtherApp.Shelf: GET /docs and /docs/, 200 HTML on /api/other-shelf/docs/openapi.json and the files of /api/other-shelf/docs/",
                [[200, "text/html", True, True]] * 2,
                [[status, head.get("content-type", "").split(";")[0], b'"/api/other-shelf/docs/openapi.json"' in raw,
                  b'src="/api/other-shelf/docs/swagger-ui-bundle.js"' in raw] for status, head, raw in pages])
        bundle = files_of_swagger_ui()["swagger-ui-bundle.js"][1]
        status, _, raw = call(shelf + "/docs/swagger-ui-bundle.js")
        t.check("OtherApp.Shelf: the bundle of Swagger UI, byte for byte", [200, bundle], [status, hashlib.sha256(raw).hexdigest()])
        t.check("OtherApp.Shelf: its routes answer as before; /docs without a login, 401",
                [200, {"id": 7}, {"id": 7, "item": "salt"}, 401],
                [call(shelf + "/shelves")[0], json.loads(call(shelf + "/shelves/7")[2]),
                 json.loads(call(shelf + "/shelves/7/items", method="POST", body={"item": "salt"})[2]), call(shelf + "/docs", None)[0]])
        spec = json.loads(call(store + "/docs/openapi.json")[2])
        t.check("OtherApp.Store (a route and a Map entry /v1 to the shelf class): its route and the shelf's under /v1, its server",
                [[("get", "/ping"), ("get", "/v1/shelves"), ("get", "/v1/shelves/{id}"), ("post", "/v1/shelves/{id}/items")], [{"url": store}], {"id": 7}],
                [operations(spec), spec.get("servers"), json.loads(call(store + "/v1/shelves/7")[2])])

        # (c) the spec-first way: the description as written, the web application its base path
        spec = json.loads(call(given + "/docs/openapi.json")[2])
        t.check("(c) the spec-first class OtherApp.Given.disp: its page shows its own Swagger 2.0 description, base path "
                "/api/other-given, no host or schemes of its own; the page 200",
                ["2.0", GIVEN["info"], given, None, None, GIVEN["paths"], 200],
                [spec.get("swagger"), spec.get("info"), spec.get("basePath"), spec.get("host"), spec.get("schemes"),
                 {p: {v: {k: x for k, x in op.items() if not k.startswith("x-")} for v, op in item.items()} for p, item in spec.get("paths", {}).items()},
                 call(given + "/docs")[0]])

        # (d) /docs or both paths taken by the routes of the web application
        spec = json.loads(call(bin_ + "/apidocs/openapi.json")[2])
        t.check("(d) OtherApp.Bin with the route /docs: its page is /apidocs (with its two routes), its own /docs answers as before",
                [200, [("get", "/docs"), ("get", "/items")], {"Bin": "/docs"}, "", True],
                [call(bin_ + "/apidocs")[0], operations(spec), answer(bin_ + "/docs")[1], sql("SELECT OtherApp.Helper_Why(?) AS v", bin_),
                 "/api/other-bin/apidocs" in pages_now()])
        t.check("(d) OtherApp.Any with the route /:id: no page, the reason; /docs and /apidocs answer as before, as ids",
                ["/docs is answered by its route /:id; /apidocs is answered by its route /:id", {"Any": "docs"}, {"Any": "apidocs"}],
                [sql("SELECT OtherApp.Helper_Why(?) AS v", any_), answer(any_ + "/docs")[1], answer(any_ + "/apidocs")[1]])

        put_class("OtherApp.Shelf", SHELF % '<Route Url="/shelves/:id" Method="DELETE" Call="RemoveShelf"/>\n')
        compile_classes(["OtherApp.Shelf"])
        spec = json.loads(call(shelf + "/docs/openapi.json")[2])
        t.check("a route added to OtherApp.Shelf (DELETE /shelves/:id): in the description of the next request, nothing else changed",
                [("delete", "/shelves/{id}"), ("get", "/shelves"), ("get", "/shelves/{id}"), ("post", "/shelves/{id}/items")],
                operations(spec))

        # (e) a web application deleted: its page goes with the next Sync
        sql("SELECT OtherApp.Helper_Unmount(?) AS v", "/api/other-shelf")
        sync()
        t.check("(e) /api/other-shelf deleted: after Sync its page /api/other-shelf/docs is gone too, the other pages stay",
                ["", "/api/other-store/docs"],
                [sql("SELECT OtherApp.Helper_Existing(?) AS v", "/api/other-shelf,/api/other-shelf/docs"),
                 sql("SELECT OtherApp.Helper_Existing(?) AS v", "/api/other-store/docs")])
    finally:
        remove_all()
    status, raw = answer("/api/mgmnt/v1/SC/restapps")
    t.check("everything of the test removed, the pages with it: no class OtherApp.Helper, no REST web application /api/other-*",
            [404, []], [call(ATELIER + "doc/OtherApp.Helper.cls")[0],
                        [a.get("name") for a in raw if a.get("name", "").startswith("/api/other-")] if isinstance(raw, list) else raw])


def sco_apps(t):
    """SCO's own REST web applications of SC (IRIS lists them at /api/mgmnt/v1/SC/restapps) and their pages."""
    status, raw = answer("/api/mgmnt/v1/SC/restapps")
    names = sorted(a["name"] for a in raw if a.get("name", "").lower().startswith("/api/sc/")
                   and a.get("dispatchClass") != "ApiDocs.Page") if isinstance(raw, list) else []
    got = {}
    for name in names:
        page = call(name + "/docs")[0]
        spec_status, spec = answer(name + "/docs/openapi.json")
        got[name] = (page, spec_status, isinstance(spec, dict) and spec.get("basePath") == name and bool(spec.get("paths")))
    t.check("SCO's own REST web applications of SC ({}): each page 200, its description 200 with the web application as "
            "its base path and its paths".format(len(names)), {n: (200, 200, True) for n in names}, got)
    t.check("SCO's own REST web applications of SC: six of them (scai, scbi, sccs, scdata, scmodel, scsam)", 6, len(names))


class Visitor:
    """A browser through the gatekeeper: its cookies, Sam's login when given."""

    def __init__(self, port):
        self.port, self.jar = port, {}

    def request(self, method, path, page=False, auth=None, body=None):
        h = {"Accept": "text/html" if page else "application/json", "Sec-Fetch-Mode": "navigate" if page else "cors"}
        if self.jar:
            h["Cookie"] = "; ".join(k + "=" + v for k, v in self.jar.items())
        if auth:
            h["Authorization"] = "Basic " + base64.b64encode(":".join(auth).encode()).decode()
        if body is not None:
            h["Content-Type"] = "application/json"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        try:
            conn.request(method, path, body=body, headers=h)
            r = conn.getresponse()
            data = r.read()
            got = {}
            for k, v in r.getheaders():
                got[k.lower()] = v
                if k.lower() == "set-cookie":
                    name, _, rest = v.partition("=")
                    self.jar[name] = rest.split(";", 1)[0]
            return r.status, got, data
        finally:
            conn.close()


def online_demo(t, spec):
    env = dict(os.environ, SEATS=APP, HOST="127.0.0.1", PORT="0", SEAT_AUTH=":".join(SAM), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.Popen([sys.executable, "-B", os.path.join(ROOT, "gatekeeper", "gatekeeper.py")], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = [p.stdout.readline()]
    threading.Thread(target=lambda: lines.extend(p.stdout), daemon=True).start()
    try:
        m = re.search(r"listening on [\d.]+:(\d+)", lines[0])
        if not m:
            raise RuntimeError("the gatekeeper did not start: " + "".join(lines))
        port = int(m.group(1))
        start, ready = time.time(), False
        while time.time() - start < 120 and not ready:
            health = json.loads(Visitor(port).request("GET", "/_gk/health")[2])
            ready = health.get("ready") == 1
            if not ready:
                time.sleep(0.5)
        t.check("the gatekeeper in front of this app as its only seat: the seat started over and ready", True, ready)
        print("time: the seat started over: {:.1f} s".format(time.time() - start))
        stranger = Visitor(port)
        status, _, raw = stranger.request("GET", DOCS, page=True, auth=SAM)
        t.check("a visitor without a seat: GET /docs as a page is the page of the claim, no docs; GET /docs/openapi.json 409",
                [200, True, False, 409], [status, b'data-gk="claim"' in raw, b"swagger-ui" in raw,
                                          stranger.request("GET", DOCS + "/openapi.json", auth=SAM)[0]])
        v = Visitor(port)
        claim = v.request("POST", "/_gk/claim", body=json.dumps({"path": DOCS}).encode())
        t.check("the visitor claims a seat from the page of the claim", 1, json.loads(claim[2]).get("seat"))
        status, head, _ = v.request("GET", DOCS, page=True)
        t.check("with a seat, without a login: GET /docs is 401" + (" with the browser's login prompt" if PROMPT else ""),
                [401, PROMPT], [status, head.get("www-authenticate", "").split(" ")[0] if PROMPT else None])
        status, _, raw = v.request("GET", DOCS, page=True, auth=SAM)
        through = json.loads(v.request("GET", DOCS + "/openapi.json", auth=SAM)[2])
        bundle = v.request("GET", DOCS + "/swagger-ui-bundle.js", auth=SAM)
        t.check("with a seat and Sam's login: the page (with the gatekeeper's signal), the same description, the bundle byte for byte",
                [200, True, True, operations(spec), 200, files_of_swagger_ui()["swagger-ui-bundle.js"][1]],
                [status, b"swagger-ui-bundle.js" in raw, b'<script src="/_gk/beat.js"></script>' in raw, operations(through),
                 bundle[0], hashlib.sha256(bundle[2]).hexdigest()])
        listed = ("post", "/demo/seat") in operations(through) and ("post", "/day/clock") in operations(through)
        t.check("routes the page lists keep their rules through the gatekeeper: POST demo/seat 403 by the gatekeeper, POST day/clock 403 for Sam",
                [True, 403, True, 403], [listed, v.request("POST", API + "/demo/seat", auth=SAM, body=b"{}")[0],
                                         True, v.request("POST", API + "/day/clock?to=2026-12-11T09:30", auth=SAM, body=b"")[0]])
        t.check("SCO's own pages are not on the demo: /api/SC/scbi/v1/docs through the gatekeeper, 404",
                404, v.request("GET", "/api/SC/scbi/v1/docs", page=True, auth=SU)[0])
    finally:
        p.terminate()
        p.wait(10)


def run(t):
    spec = dock_door(t)
    rights(t)
    other_apps(t)
    sco_apps(t)
    online_demo(t, spec)
