# Dock Door (working name)

**TL;DR.** The four tasks of the contest on InterSystems Supply Chain Orchestrator (SCO), on the CrunchCo data: supplier on-time delivery as Business KPIs on an SCO cube, an API that gives the next lot of an item to pack, humidity alerts from a weather source outside IRIS as SCO issues, and a warehouse dashboard in IRIS BI. Install with Docker only, no keys or logins: `git clone <this repository> dock-door && cd dock-door && ./setup.sh`. Then open http://localhost:52775/dock-door/ (no login window) and run `./test.sh`, which recomputes every number from the data files and compares it with the app.

## Install

Requires Docker with Compose, nothing else: no keys, no logins, no local InterSystems installation (the check commands in the table below use `curl`; `./setup.sh` and `./test.sh` do not).

```bash
git clone <this repository> dock-door && cd dock-door
./setup.sh
```

> **sudo: the app needs none.** Only if your Docker itself needs root (`docker ps` fails without `sudo`), run `sudo ./setup.sh` and `sudo ./test.sh`.

**Platform.** Tested on Ubuntu 24.04 (x86-64) inside WSL 2 on Windows 11, Docker Engine 29.1 and Docker Compose 2.37. Memory of the running app: about 0.75 GB. The app's image is 5.0 GB, of it the SCO image 3.9 GB.

`./setup.sh` builds the app and waits until the API answers; it ends with `Ready.` and the address of the page. Once the images are downloaded it took 73 seconds here. The first run also downloads `intersystems/supplychainorchestrator-community:2026.1-1.7.3` (3.9 GB) and the InterSystems Web Gateway (0.3 GB) from containers.intersystems.com without a login.

The data is not in this repository: the build downloads the 17 CSV files of the CrunchCo snapshot (4.6 MB) from the `dataset/` folder of the contest template [sc-developer-contest-setup](https://github.com/isc-chlangle/sc-developer-contest-setup) on GitHub, at a fixed commit, and checks each file against its SHA-256 in `tools/dataset.sha256` before anything is loaded (`tools/fetch_dataset.py`). Without network for the data: put the 17 CSV files into `dataset/` of the clone before `./setup.sh`; the build checks their SHA-256 and uses them. Another address of the files: `DATASET_URL=<address of a folder with the 17 files> ./setup.sh`.

`setup.sh` runs `docker compose up -d --build` (the compose project `dock-door`: containers `dock-door-sco-1`, `dock-door-weather-1`, `dock-door-webgateway-1`). The build adds two custom objects to the SCO data model (`src/model/`), compiles the app into the `SC` namespace, loads the 17 CrunchCo CSV files, rebuilds the SCO cubes and the app cubes, deploys the KPIs, creates Sam's user, the web applications of the page, the API and IRIS BI, loads the IRIS BI dashboard and adds the humidity feed to the SCO production. Other ports: `WEB_PORT=52776 SUPERSERVER_PORT=1976 ./setup.sh` (defaults 52775 and 1975).

Stop: `docker compose stop -t 60` (data kept). Remove: `docker compose down`.

## The four tasks

All numbers are for today = `asOf`, the date of the contest snapshot, Friday 2026-12-11 (not the day the cubes were built; another day: `do ##class(DockDoor.AsOf).Set("2026-12-14")` in the `SC` namespace).

| Task | What it is | Check |
|---|---|---|
| 1. Supplier Performance KPI | A delivered supply shipment is on time when it arrives no more than 8 hours after its committed time of arrival (the SCO rule of the cube `SupplyShipmentCube`; early counts as on time). The KPIs `SupplierOnTimeDelivery` (share on time) and `SupplierLateDeliveries` (number of late deliveries) split this by supplier and by purchase order, the one each shipment delivers according to its lines (cube `SupplierDeliveryCube`, built on `SupplyShipmentCube`). On the snapshot: 994 of 1,667 deliveries on time, 59.6%, 673 late | `curl -s -u superuser:SYS "http://localhost:52775/api/SC/scbi/v1/kpi/values/SupplierOnTimeDelivery?expandDimension=supplier"`; `curl -s -u superuser:SYS "http://localhost:52775/api/SC/scbi/v1/kpi/values/SupplierLateDeliveries?expandDimension=supplier"` (`expandDimension=purchaseOrder` for orders) |
| 2. Next-Expiring Lot API | `GET /api/dock-door/lots/next?item=PART003` returns the lot in stock (quantity above 0) that expires next, skipping lots that expire before `asOf` (expired) or before `asOf` + 21 days, 00:00 (too soon to ship), with the number skipped for each reason; equal expiration dates go to the smaller lot id. Optional: `asOf` (default the app's today), `minDays` (default 21) and `location`; a missing or bad parameter gives 400, an unknown item 404 `unknownItem`, an item with no lot to ship 404 `noLotToShip` | `curl -s -u superuser:SYS "http://localhost:52775/api/dock-door/lots/next?item=PART003"` |
| 3. Humidity Alerts | Data Integration: every hour the business service `DockDoor.Humidity.Service` in the SCO interoperability production asks a weather source outside IRIS over HTTP, with the [Open-Meteo](https://open-meteo.com) forecast request for the warehouse coordinates (`SC_Data.Location`), the day before `asOf` to six days after, and loads the answer into two custom objects of the SCO data model, `HumidityReading` (each hour) and `HumidityDay` (forecast hours at 90% or more for each day). The source is the setting `WeatherUrl` of the service, `WEATHER_URL` of `./setup.sh`. By default it is the container `weather` of `docker-compose.yml` (`tools/weather_server.py`, no port on the host), which answers with a saved Open-Meteo forecast moved to those days (`data/weather/open-meteo-sample.json`, a storm), so every reading is marked as a sample forecast; the live forecast: `WEATHER_URL=https://api.open-meteo.com/v1/forecast ./setup.sh` (no key). During the build, while the container `weather` is not running yet, the first load reads the same saved forecast from the file. Business KPI: `WarehouseDampHours` adds up those hours on the cube `HumidityDayCube`. Issue Management: the SCO KPI issue step opens one issue for each very damp day (category `Humidity`, the hours and the peak of the day in the text) and closes it as no longer valid when the forecast clears; a repeated run updates the open issue and opens no second one | `curl -s -u superuser:SYS -X POST "http://localhost:52775/api/dock-door/humidity/run?replay=sample"` (`replay=dry`: the same days dry; `replay=dataset`: back to `WeatherUrl`; without `replay`: one run of the live Open-Meteo forecast of today); `curl -s -u superuser:SYS "http://localhost:52775/api/SC/scdata/v1/issues?triggerObjectId=WarehouseDampHours&status=open"` |
| 4. Warehouse Dashboard | **% expiring inventory** (KPI `ExpiringInventoryShare`, with `ExpiringInventoryUnits` for its two parts): units in stock in lots that cannot ship by the task 2 rule, expired or expiring within 3 weeks — 66,280 of 122,783 units, 54.0% (5,091 expired, 61,189 too soon to ship). **# of late sales orders** (KPI `LateSalesOrders`): store orders delivered more than 24 hours after the committed delivery date, the SCO rule, or expected so on `asOf` (ETA of a shipment in transit; what has not arrived by `asOf` arrives no earlier than `asOf`) — 1,042. **Total revenue by product** (KPI `RevenueByProduct`): the value of active sales order lines — $361,968.39. Analytics Cube: the SCO cube `SalesOrderLineCube` and four app cubes on SCO cubes or the SCO data model, `WarehouseStockCube` (on `ProductInventoryCube`), `StoreOrderCube` (on `SalesOrderCube`), `SupplierDeliveryCube` (on `SupplyShipmentCube`) and `HumidityDayCube` (on the object `HumidityDay`). Dashboard: the IRIS BI dashboard "Dock Door / Warehouse" with six widgets, http://localhost:52775/csp/dock-door/_DeepSee.UserPortal.DashboardViewer.zen?DASHBOARD=Dock%20Door/Warehouse.dashboard (IRIS login form: `sam` / `dockdoor`), and the page http://localhost:52775/dock-door/ with the same numbers (it reads `/api/dock-door/dashboard` as `sam`). SCO Workbench tiles, optional: `src/dashboard/workbench-layout.json` | `curl -s -u superuser:SYS "http://localhost:52775/api/dock-door/dashboard"`; page: http://localhost:52775/dock-door/ |

## A truck that missed its window: the supplier's answer

The window of a truck in transit runs from the date its supplier promised to that date plus the supplier's usual delay (the 80th percentile of how many days late his delivered trucks came; `tests/gate_numbers.py` counts the same from the CSV files). When the window is over and the truck has not come, the KPI `MissedWindows` picks it and the SCO KPI issue step opens an issue on the supply shipment, category "Supplier owes a date". The issue analysis process of the KPI, `DockDoor.Supplier.AskProcess` in the SCO production, is the company's way with such a truck: the supplier is asked on his own page, an answer closes the issue with his name, and 24 hours of silence hand the issue over to Sam. The supplier's page opens from a link with his token (`data/gate/suppliers.json`), without a login: http://localhost:52775/dock-door/supplier.html?t=cfd83f301b63c33b6ff2919f7e54e667 (Prairie Crunch Snacks). It shows his on-time count and place among the six suppliers, his trucks on the way and a form for a new date and the expiration date of each line. The answer writes the new date into the estimated and the updated time of arrival of the SCO supply shipment and keeps who answered, when, and the date it replaced (custom SCO objects `SupplierAnswer` and `LineNotice`).

The clock of the door is the warehouse clock of a recorded day (`DockDoor.Day`): Friday 2026-12-11 from 07:00, moved only forward; the recorded answers of the other suppliers (`data/gate/recorded-answers.json`) arrive by themselves when the clock passes their time. Checks:

| What | Check |
|---|---|
| Trucks that missed their window, their issues, the links of their suppliers' pages | `curl -s -u superuser:SYS "http://localhost:52775/api/dock-door/door/missing"`; in SCO: `curl -s -u superuser:SYS "http://localhost:52775/api/SC/scdata/v1/issues?triggerObjectId=MissedWindows"` |
| The supplier's page and answer, no login | `curl -s "http://localhost:52775/api/dock-door/supplier/cfd83f301b63c33b6ff2919f7e54e667"`; `curl -s -X POST -H "Content-Type: application/json" -d '{"shipmentId":"<a truck of his>","newDate":"2026-12-14"}' "http://localhost:52775/api/dock-door/supplier/cfd83f301b63c33b6ff2919f7e54e667/answer"`; then `curl -s -u superuser:SYS "http://localhost:52775/api/SC/scdata/v1/supplyshipments/<the truck>"` |
| The clock forward, the day again | `curl -s -u superuser:SYS -X POST "http://localhost:52775/api/dock-door/day/clock?to=2026-12-11T09:30"`; `curl -s -u superuser:SYS -X POST "http://localhost:52775/api/dock-door/day/start-over"` |

The supplier's link opens only his own trucks: an unknown link or another supplier's truck gets 403, a new date before today or more than 30 days ahead 400, more than 30 requests a minute from one link 429; the web application of the page API (`/api/dock-door/supplier`) has no login and no SCO REST API.

Sam's user: `sam`, password `dockdoor` (another one: `SAM_PASSWORD=... ./setup.sh`). He reads the page, its API and the IRIS BI dashboard; he cannot use the Management Portal, `/api/atelier` or the SCO REST API, cannot run the humidity feed and has no SQL writes. `DEMO_LOGIN=0 ./setup.sh` makes the page start with a login form instead of signing in by itself.

## Check everything: `./test.sh`

```bash
./test.sh
```

`./test.sh` checks the running app: it computes the expected numbers itself, from the CSV files of the data the app loaded (the copy in the image, `/opt/dock-door/dataset/`) for tasks 1, 2 and 4, and from the saved Open-Meteo answer `data/weather/open-meteo-sample.json` for task 3 (it also checks that the humidity service asked the container `weather` over HTTP and that this container has no port on the host), and compares them with the answers of the checks above; the door checks (`tests/test_door_supplier_answer.py`) take the trucks and windows from `tests/gate_numbers.py`, answer as a supplier, move the warehouse clock and read everything back from the SCO REST API, then begin the recorded day again. One `ok` or `FAIL` line per check (168 checks; `time:` lines give the time of a step against its budget), exit code 0 only when all checks are `ok`. It needs only Docker: it runs with the Python of the SCO image in a one-off container next to the app. One file: `./test.sh test_task2_next_lot.py`.

## Code

- `Dockerfile`, `iris.script`, `docker-compose.yml`, `setup.sh` — the build and the one-step install; `webgateway/` — the web gateway configuration.
- `src/DockDoor/Setup.cls` — the install steps inside SCO: data, cubes, KPIs, Sam's user and roles, web applications, the humidity service in the production; the data model objects first.
- `src/DockDoor/Data/Loader.cls` — loads the CSV files into the SCO data model (`SC_Data`) with an explicit column map: the CSV headers differ from the SCO column names (`LocationId` → `siteLocationId`, `DeliveryDate` → `actualTimeOfArrival`, …).
- `src/model/*.json` — the custom objects `HumidityReading`, `HumidityDay`, `SupplierAnswer` and `LineNotice` of the SCO data model, added through the SCO data model API.
- `src/DockDoor/Data/*Cube.cls` — the app cubes, each on an SCO cube or SCO data model object: `SupplierDeliveryCube` (task 1), `WarehouseStockCube` and `StoreOrderCube` (task 4), `HumidityCube` and `HumidityDayCube` (task 3).
- `src/DockDoor/AsOf.cls` — "today" of the app (`asOf`) and the rules that depend on it: the status of a lot by the next-expiring lot rule and the lateness of a store order.
- `src/kpi/*.json` — Business KPI definitions, deployed through the SCO KPI API (`DockDoor.Setup.LoadKpis`); `src/DockDoor/KpiReader.cls` — reads KPI values and runs the SCO KPI issue step through the SCO KPI API.
- `src/DockDoor/Api/Rest.cls` — REST API: `/lots/next`, `/humidity/run`, `/dashboard`, `/door/missing`, `/day`.
- `src/DockDoor/Day.cls` — the warehouse clock and the recorded day; `src/DockDoor/Supplier/` — the delivery window and the cube `MissedWindowCube` (`Window.cls`, `src/DockDoor/Data/MissedWindowCube.cls`, KPI `src/kpi/MissedWindows.json`), the process in the SCO production (`AskProcess.cls`, the operation `Wait.cls`, the services `Service.cls` and `Timer.cls`, the rules in `Ask.cls`), the supplier page API (`Rest.cls`); `src/web/supplier.*` — the supplier page; `data/gate/` — the suppliers' tokens, the recorded answers and the numbers of the door (`tools/gate_files.py`).
- `src/DockDoor/Humidity/` — humidity feed and the production service (setting `WeatherUrl`); `tools/weather_server.py` — the container `weather` of `docker-compose.yml`, the weather source outside IRIS that answers the Open-Meteo forecast request with a saved answer; `data/weather/open-meteo-sample.json` — that saved Open-Meteo answer (a storm), `open-meteo-dry.json` — the same days dry (`tools/dry_weather.py`).
- `src/bi/DockDoorWarehouse.xml` — the IRIS BI dashboard and its pivot tables; `src/web/` — the page of tasks 1–4; `src/dashboard/workbench-layout.json` — the same KPIs as tiles for the SCO Workbench dashboard page.
- `tools/fetch_dataset.py` — fetches the 17 files of the contest snapshot into `dataset/`, each checked against `tools/dataset.sha256`.
- `test.sh`, `tests/run.py` (runner and helpers), `tests/test_task*.py` (one file per task).

## Acknowledgements and licenses

- The app: MIT, see `LICENSE`.
- The CrunchCo data (`dataset/`, downloaded by the setup) and `CONTEST_DESCRIPTION.md` come from the contest template [sc-developer-contest-setup](https://openexchange.intersystems.com/package/sc-developer-contest-setup) by InterSystems Corporation, MIT.
- `webgateway/` comes from [sco-community-setup-example](https://openexchange.intersystems.com/package/sco-community-setup-example) by InterSystems Developer Community, MIT; one redirect for the page is added to `CSP.conf`.
- Weather data by [Open-Meteo.com](https://open-meteo.com), CC BY 4.0: the live feed and `data/weather/open-meteo-sample.json`.
- InterSystems Supply Chain Orchestrator Community Edition and the InterSystems Web Gateway are InterSystems container images under their own terms; `./setup.sh` downloads them, they are not part of this repository.
