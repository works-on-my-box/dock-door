# Draft: README additions for DPI-I-767 (release 1.0.1)

The blocks below go into `README.md` as they are; the places are named before each block.

## 1. Bonus Table: the row "Implement an InterSystems Community Idea"

In place of the empty row:

| Implement an InterSystems Community Idea | [DPI-I-767 "Automatically Expose Interactive API Documentation"](https://ideas.intersystems.com/ideas/DPI-I-767): `src/DockDoor/REST/Docs.cls` gives any `%CSP.REST` dispatch class `/docs`, Swagger UI with "Try it out", and `/openapi.json`, both built from the class when asked; two lines turn it on in a class, and Dock Door's API is one: http://localhost:52775/api/dock-door/docs. How it helps Sam and how to try it: [The API in Swagger UI, for any REST class](#the-api-in-swagger-ui-for-any-rest-class-docs). Check: `./test.sh test_api_docs.py` | + |

## 2. A new section, after "A truck at the door: the scanner's records become SCO facts"

## The API in Swagger UI, for any REST class: `/docs`

[DPI-I-767](https://ideas.intersystems.com/ideas/DPI-I-767) asks for a default API documentation endpoint such as `/docs`, an interactive OpenAPI (Swagger) UI generated from the class, for every class that extends `%CSP.REST`. `src/DockDoor/REST/Docs.cls` is that for any `%CSP.REST` dispatch class: a class that extends it in place of `%CSP.REST` answers in its web application

- `GET <app>/docs`: Swagger UI on the class, with "Try it out" on every route;
- `GET <app>/openapi.json`: the OpenAPI 3.0 description the page shows.

No specification is written by hand. The description is built from the class at the moment it is asked for: the routes of its `UrlMap`, with the routes of the classes its `Map` entries forward to under their prefix, and, from the class dictionary, for each route the description of its method (the summary is its first sentence), the types of the method's arguments (the path parameters), the parameters the method reads from `%request.Data` or `%request.Get` (the query parameters) and whether it reads `%request.Content` (a JSON body). A method description that begins with its route, such as `GET /lots/next?item=PART003[&asOf=2026-12-11]`, gives the parameters their examples, and a parameter outside brackets is required. Change the class, and the next request of the page shows the change.

Two lines in a class of your own:

```objectscript
Class My.Api Extends DockDoor.REST.Docs   // in place of %CSP.REST

    // only if the class has an OnPreDispatch of its own, as its last line:
    quit ##super(pUrl, pMethod, .pContinue)
```

Dock Door's API does just that (`src/DockDoor/Api/Rest.cls`). A class reached through a `Map` entry answers its own `/docs` under its prefix, for example `/myapp/v1/docs`.

**How it helps Sam.** The vendor of the door's scanners or of the warehouse system connects them to the dock API by themselves, from this page: every route with its parameters and a working "Try it out". The arrivals and moves of the door then reach SCO without anyone typing them in and without a round of emails with a developer.

**Try it.** After `./setup.sh`, open http://localhost:52775/api/dock-door/docs and sign in as `sam` / `dockdoor`. Open `GET /lots/next` and press "Try it out": the item `PART003` is already filled in from the example; "Execute" answers with the lot of task 2, and the page shows the request as `curl`.

**The same login and rights as the API.** The page and the description are answered in `OnPreDispatch`, after the web application has signed the user in: they need the login and the rights of the routes, "Try it out" calls the API with them, and an `OnPreDispatch` of the class decides first what it lets through (the scanner gets 403 on `/docs`, as on every path but his two). IRIS in SCO answers a request without a login with 401 and no login prompt (the code of the namespace `SC` cannot be read before the sign-in), so the web gateway of `docker-compose.yml` adds the browser's prompt on these paths (`webgateway/CSP.conf`). Behind another web server, add the same block there, or read the description with the login: `curl -s -u sam:dockdoor http://localhost:52775/api/dock-door/openapi.json`.

**Swagger UI 5.36.0 is part of the package**, under the Apache License 2.0: `src/DockDoor/REST/SwaggerUI.cls` keeps its files, written by `tools/swagger_ui.py` from the npm package `swagger-ui-dist`, and the page gets them byte for byte from the web application itself; its license and notices are in `src/swagger-ui/` and at `<app>/docs/LICENSE`. The page asks for nothing outside the app: no CDN, no online validator.

**Check.** `./test.sh test_api_docs.py`: the operations of the description are the routes of the `UrlMap` of `DockDoor.Api.Rest`, with their parameters and bodies; the files of the page are those of Swagger UI, byte for byte; without a login 401, the scanner 403, and Sam still cannot call what he could not call before. Then it writes two classes of another app through the Atelier API, one with three routes and one with a `Map` entry to it, gives each a web application, checks their `/docs` and `/openapi.json`, adds a route and sees it in the next description, and removes all of it. Last, it puts the gatekeeper of the online demo in front of the app: without a seat no docs, with a seat the docs ask for Sam's login, and the routes the page lists keep the rules they have without it. In a browser without a window, "Try it out" on `GET /lots/next` (Node 18 or later and Playwright, as for `tests/judge_path.js`):

```bash
NODE_PATH=$(npm root -g) node tests/docs_page.js
```

## 3. Online demo (after release 1.0.1 of the demo)

At the end of the section "Online demo": The API docs of a seat: https://dock-door.treadlehq.com/api/dock-door/docs, sign in as `sam` / `dockdoor`.

## 4. Elsewhere in README

- Bonus Table, the row "IPM Package Deployment", and "Check it." of "Or with IPM, into a fresh SCO container": `dock-door 1.0.0` becomes `dock-door 1.0.1`.
- "Check everything: `./test.sh`": the number of checks (483) becomes the number of the last full run of the release; `tests/test_api_docs.py` and the command of `tests/docs_page.js` join the list there.
- "Code": `src/DockDoor/Api/Rest.cls` - add "`/docs` and `/openapi.json` (`DockDoor.REST.Docs`)" to its routes; a new line: "`src/DockDoor/REST/Docs.cls` - `/docs` and `/openapi.json` for any `%CSP.REST` class (DPI-I-767); `src/DockDoor/REST/SwaggerUI.cls` - the files of Swagger UI 5.36.0, written by `tools/swagger_ui.py`; `src/swagger-ui/` - its license and notices"; the line of the tests: add `tests/test_api_docs.py` and `tests/docs_page.js`.
- "Acknowledgements and licenses": a new line "Swagger UI 5.36.0 by SmartBear Software, Apache License 2.0: its files in `src/DockDoor/REST/SwaggerUI.cls`, its license and notices in `src/swagger-ui/`"; the line of `webgateway/`: "one redirect for the page is added to `CSP.conf`" becomes "one redirect for the page and the login prompt of the API docs are added to `CSP.conf`".
