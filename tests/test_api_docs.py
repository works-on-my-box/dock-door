"""The API docs: GET /docs (Swagger UI) and GET /openapi.json of any REST dispatch class that extends
DockDoor.REST.Docs, the description built from the class when asked.

1. Dock Door's API (DockDoor.Api.Rest), as Sam: the operations of the description are the routes of its UrlMap
   (src/DockDoor/Api/Rest.cls), each named by the method it calls; the path parameters, the query parameters the
   methods read, their examples and the JSON bodies; the page and its files, byte for byte the files of Swagger UI
   (their SHA-256 in src/DockDoor/REST/SwaggerUI.cls), with nothing from outside the app.
2. The same rights as the routes: no login, 401 (with the browser's login prompt, which the web gateway of
   docker-compose.yml adds); the scanner, 403; Sam still cannot call what he could not call before.
3. Another app: the test writes two classes of its own through the Atelier API (superuser), DocsCheck.Shelf - three
   routes - and DocsCheck.Store - one route and a Map entry /v1 to the shelf class - and a web application for each;
   both answer /docs and /openapi.json, the store's /v1/docs is the shelf class's under its prefix, and a route added
   to the class is in the description of the next request. Everything it wrote is removed at the end.
4. The online demo: the gatekeeper (gatekeeper/gatekeeper.py) in front of this app as its only seat. A visitor without a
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
ATELIER = "/api/atelier/v1/SC/"
# IRIS in SCO answers a request without a login with 401 and no login prompt; the web gateway of docker-compose.yml adds
# the prompt (WWW-Authenticate: Basic) on the paths of the docs (webgateway/CSP.conf), another web server may not
PROMPT = "Basic" if APP == "http://webgateway" else None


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


def operations(spec):
    return sorted((verb, path) for path, item in spec["paths"].items() for verb in item)


def files_of_swagger_ui():
    """name -> (Content-Type, SHA-256) of the files src/DockDoor/REST/SwaggerUI.cls keeps."""
    with open(os.path.join(ROOT, "src", "DockDoor", "REST", "SwaggerUI.cls"), encoding="ascii") as f:
        return {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(r'<file name="([^"]+)" type="([^"]+)" sha256="([0-9a-f]{64})">', f.read())}


def dock_door(t):
    with open(os.path.join(ROOT, "src", "DockDoor", "Api", "Rest.cls"), encoding="utf-8") as f:
        routes = re.findall(r'<Route Url="([^"]+)" Method="([^"]+)" Call="([^"]+)"/>', f.read())
    expected = sorted((m.lower(), re.sub(r":(\w+)", r"{\1}", url)) for url, methods, _ in routes for m in methods.split(","))
    status, head, raw = call(API + "/openapi.json", SAM)
    spec = json.loads(raw)
    t.check("Sam: GET /openapi.json, 200 JSON, OpenAPI 3.0, the server /api/dock-door, a login (basic), the title and the "
            "description of the API from the class description (up to its first route)",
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

    status, head, raw = call(API + "/docs", SAM)
    page = raw.decode()
    t.check("Sam: GET /docs, 200 HTML: Swagger UI on /api/dock-door/openapi.json, its files from /api/dock-door/docs/, nothing from outside",
            [200, "text/html", True, True, True, []],
            [status, head.get("content-type", "").split(";")[0], '"/api/dock-door/openapi.json"' in page,
             'src="/api/dock-door/docs/swagger-ui-bundle.js"' in page, 'href="/api/dock-door/docs/swagger-ui.css"' in page,
             re.findall(r"https?://", page)])
    files = files_of_swagger_ui()
    got = {}
    for name in files:
        status, head, raw = call(API + "/docs/" + name, SAM)
        got[name] = (status, head.get("content-type", "").split(";")[0], hashlib.sha256(raw).hexdigest())
    t.check_map("the files of Swagger UI, byte for byte: 200, their type, the SHA-256 of the package",
                {n: (200, ctype, sha) for n, (ctype, sha) in files.items()}, got)
    status, head, raw = call(API + "/docs/LICENSE", SAM)
    t.check("GET /docs/LICENSE: the Apache License 2.0 of Swagger UI", True, b"Apache License" in raw and b"Version 2.0" in raw)
    etag = call(API + "/docs/swagger-ui.css", SAM)[1].get("etag")
    t.check("a file asked again with its ETag: 304", 304, call(API + "/docs/swagger-ui.css", SAM, headers={"If-None-Match": etag})[0])
    t.check("Sam: another file under /docs/, /docs/swagger-ui.css/x, POST /docs: 404, 404, 405",
            [404, 404, 405], [call(API + "/docs/nothing.js", SAM)[0], call(API + "/docs/swagger-ui.css/x", SAM)[0],
                              call(API + "/docs", SAM, method="POST", body={})[0]])
    return spec


def rights(t):
    no_login = [call(API + p, None) for p in ("/docs", "/openapi.json", "/docs/swagger-ui.css")]
    t.check("no login: /docs, /openapi.json and a file of the page, 401" + (" with the browser's login prompt (Basic)" if PROMPT else ""),
            [(401, PROMPT)] * 3, [(s, h.get("www-authenticate", "").split(" ")[0] if PROMPT else None) for s, h, _ in no_login])
    t.check("the scanner (posts arrivals and moves only): /docs and /openapi.json, 403",
            [403, 403], [call(API + "/docs", SCANNER)[0], call(API + "/openapi.json", SCANNER)[0]])
    t.check("Sam, with the page as without it: POST /day/clock (resource DockDoor_Run, not his) 403",
            403, call(API + "/day/clock?to=2026-12-11T09:30", SAM, method="POST")[0])


SHELF = '''/// A shelf API of another app, three routes.
Class DocsCheck.Shelf Extends DockDoor.REST.Docs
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
Class DocsCheck.Store Extends DockDoor.REST.Docs
{

Parameter CONTENTTYPE = "application/json";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/ping" Method="GET" Call="Ping"/>
<Map Prefix="/v1" Forward="DocsCheck.Shelf"/>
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

# the web applications of the two classes (password login, namespace SC), made and removed with SQL by superuser
APPS = '''/// The web applications of DocsCheck.Shelf and DocsCheck.Store, while tests/test_api_docs.py runs.
Class DocsCheck.Apps
{

ClassMethod Mount() As %Integer [ SqlProc ]
{
    new $namespace
    set $namespace = "%SYS", sc = $$$OK
    for app = "/api/docs-shelf:DocsCheck.Shelf", "/api/docs-store:DocsCheck.Store" {
        set name = $piece(app, ":")
        kill props
        set props("DispatchClass") = $piece(app, ":", 2), props("NameSpace") = "SC", props("AutheEnabled") = 32, props("Enabled") = 1
        if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
        set sc = $system.Status.AppendStatus(sc, ##class(Security.Applications).Create(name, .props))
    }
    quit $$$ISOK(sc)
}

ClassMethod Unmount() As %Integer [ SqlProc ]
{
    new $namespace
    set $namespace = "%SYS"
    for name = "/api/docs-shelf", "/api/docs-store" {
        if ##class(Security.Applications).Exists(name) do ##class(Security.Applications).Delete(name)
    }
    quit 1
}

}
'''


def atelier(t, method, path, body=None):
    status, _, raw = call(ATELIER + path, SU, method=method, body=body)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode(errors="replace")


def put_class(name, text):
    status, answer = atelier(None, "PUT", "doc/{}.cls?ignoreConflict=1".format(name), {"enc": False, "content": text.split("\n")})
    if status not in (200, 201):
        raise RuntimeError("PUT {}.cls: HTTP {} {}".format(name, status, answer))


def compile_classes(names):
    status, answer = atelier(None, "POST", "action/compile?flags=cuk", ["{}.cls".format(n) for n in names])
    errors = answer.get("status", {}).get("errors") if isinstance(answer, dict) else answer
    if status != 200 or errors:
        raise RuntimeError("compile {}: HTTP {} {} {}".format(names, status, errors, answer.get("console") if isinstance(answer, dict) else ""))


def sql(query):
    status, answer = atelier(None, "POST", "action/query", {"query": query})
    errors = answer.get("status", {}).get("errors") if isinstance(answer, dict) else answer
    if status != 200 or errors:
        raise RuntimeError("{}: HTTP {} {}".format(query, status, errors))
    return answer["result"]["content"]


def remove_classes():
    if atelier(None, "GET", "doc/DocsCheck.Apps.cls")[0] == 200:
        sql("SELECT DocsCheck.Apps_Unmount() AS done")
    for name in ("DocsCheck.Store", "DocsCheck.Shelf", "DocsCheck.Apps"):
        atelier(None, "DELETE", "doc/{}.cls".format(name))


def another_app(t):
    remove_classes()
    try:
        put_class("DocsCheck.Shelf", SHELF % "")
        put_class("DocsCheck.Store", STORE)
        put_class("DocsCheck.Apps", APPS)
        compile_classes(["DocsCheck.Shelf", "DocsCheck.Store", "DocsCheck.Apps"])
        t.check("another app: the web applications /api/docs-shelf and /api/docs-store", [{"done": 1}],
                sql("SELECT DocsCheck.Apps_Mount() AS done"))
        shelf = "/api/docs-shelf"
        status, _, raw = call(shelf + "/openapi.json")
        spec = json.loads(raw)
        t.check("DocsCheck.Shelf (three routes): GET /openapi.json, 200, its server, its three routes by their methods",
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
        status, head, raw = call(shelf + "/docs")
        t.check("DocsCheck.Shelf: GET /docs, 200 HTML on /api/docs-shelf/openapi.json and the files of /api/docs-shelf/docs/",
                [200, "text/html", True, True], [status, head.get("content-type", "").split(";")[0],
                                                 b'"/api/docs-shelf/openapi.json"' in raw, b'src="/api/docs-shelf/docs/swagger-ui-bundle.js"' in raw])
        bundle = files_of_swagger_ui()["swagger-ui-bundle.js"][1]
        status, _, raw = call(shelf + "/docs/swagger-ui-bundle.js")
        t.check("DocsCheck.Shelf: the bundle of Swagger UI, byte for byte", [200, bundle], [status, hashlib.sha256(raw).hexdigest()])
        t.check("DocsCheck.Shelf: its routes answer as before; /docs without a login, 401",
                [200, {"id": 7}, {"id": 7, "item": "salt"}, 401],
                [call(shelf + "/shelves")[0], json.loads(call(shelf + "/shelves/7")[2]),
                 json.loads(call(shelf + "/shelves/7/items", method="POST", body={"item": "salt"})[2]), call(shelf + "/docs", None)[0]])

        store = "/api/docs-store"
        spec = json.loads(call(store + "/openapi.json")[2])
        t.check("DocsCheck.Store (a route and a Map entry /v1 to the shelf class): its route and the shelf's under /v1",
                [("get", "/ping"), ("get", "/v1/shelves"), ("get", "/v1/shelves/{id}"), ("post", "/v1/shelves/{id}/items")],
                operations(spec))
        status, _, raw = call(store + "/v1/docs")
        inner = json.loads(call(store + "/v1/openapi.json")[2])
        t.check("DocsCheck.Store: /v1/docs and /v1/openapi.json are the shelf class's, under the prefix (server /api/docs-store/v1)",
                [200, True, [{"url": store + "/v1"}], [("get", "/shelves"), ("get", "/shelves/{id}"), ("post", "/shelves/{id}/items")], {"id": 7}],
                [status, b'"/api/docs-store/v1/openapi.json"' in raw, inner.get("servers"), operations(inner),
                 json.loads(call(store + "/v1/shelves/7")[2])])
        t.check("DocsCheck.Store: /v1/docs without a login, 401", 401, call(store + "/v1/docs", None)[0])

        put_class("DocsCheck.Shelf", SHELF % '<Route Url="/shelves/:id" Method="DELETE" Call="RemoveShelf"/>\n')
        compile_classes(["DocsCheck.Shelf"])
        spec = json.loads(call(shelf + "/openapi.json")[2])
        t.check("a route added to DocsCheck.Shelf (DELETE /shelves/:id): in the description of the next request, nothing else changed",
                [("delete", "/shelves/{id}"), ("get", "/shelves"), ("get", "/shelves/{id}"), ("post", "/shelves/{id}/items")],
                operations(spec))
    finally:
        remove_classes()
    t.check("another app removed: /api/docs-shelf/docs no longer answers 200", True, call("/api/docs-shelf/docs")[0] != 200)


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
        status, _, raw = stranger.request("GET", API + "/docs", page=True, auth=SAM)
        t.check("a visitor without a seat: GET /docs as a page is the page of the claim, no docs; GET /openapi.json 409",
                [200, True, False, 409], [status, b'data-gk="claim"' in raw, b"swagger-ui" in raw,
                                          stranger.request("GET", API + "/openapi.json", auth=SAM)[0]])
        v = Visitor(port)
        claim = v.request("POST", "/_gk/claim", body=json.dumps({"path": API + "/docs"}).encode())
        t.check("the visitor claims a seat from the page of the claim", 1, json.loads(claim[2]).get("seat"))
        status, head, _ = v.request("GET", API + "/docs", page=True)
        t.check("with a seat, without a login: GET /docs is 401" + (" with the browser's login prompt" if PROMPT else ""),
                [401, PROMPT], [status, head.get("www-authenticate", "").split(" ")[0] if PROMPT else None])
        status, _, raw = v.request("GET", API + "/docs", page=True, auth=SAM)
        through = json.loads(v.request("GET", API + "/openapi.json", auth=SAM)[2])
        bundle = v.request("GET", API + "/docs/swagger-ui-bundle.js", auth=SAM)
        t.check("with a seat and Sam's login: the page (with the gatekeeper's signal), the same description, the bundle byte for byte",
                [200, True, True, operations(spec), 200, files_of_swagger_ui()["swagger-ui-bundle.js"][1]],
                [status, b"swagger-ui-bundle.js" in raw, b'<script src="/_gk/beat.js"></script>' in raw, operations(through),
                 bundle[0], hashlib.sha256(bundle[2]).hexdigest()])
        listed = ("post", "/demo/seat") in operations(through) and ("post", "/day/clock") in operations(through)
        t.check("routes the page lists keep their rules through the gatekeeper: POST demo/seat 403 by the gatekeeper, POST day/clock 403 for Sam",
                [True, 403, True, 403], [listed, v.request("POST", API + "/demo/seat", auth=SAM, body=b"{}")[0],
                                         True, v.request("POST", API + "/day/clock?to=2026-12-11T09:30", auth=SAM, body=b"")[0]])
    finally:
        p.terminate()
        p.wait(10)


def run(t):
    spec = dock_door(t)
    rights(t)
    another_app(t)
    online_demo(t, spec)
