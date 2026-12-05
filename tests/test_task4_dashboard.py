"""Task 4, Warehouse Dashboard: the three KPIs, the page without a login window, Sam's rights, IRIS BI.

Expected numbers come from the CSV files of the dataset the app loaded, computed for its asOf, 00:00 (2026-12-11, the
day of the snapshot):
- % expiring inventory: units in stock in lots that cannot ship by the Next-Expiring Lot rule (expired:
  expire before asOf; too soon to ship: expire before asOf + 21 days) over all units in stock;
- late store orders: the SCO rule of SalesOrderCube (latest delivery of the order's shipments, the ETA for a
  shipment in transit; more than 24 hours after the committed delivery date is late), where what has not
  arrived by asOf arrives no earlier than asOf (a shipment in transit at max(ETA, asOf), an order with no
  shipment at asOf);
- total revenue by product: the value of active sales order lines (every line of the dataset is active).
Actual numbers: the SCO KPI values REST API, the page API /api/dock-door/dashboard with Sam's login, and
the pivot tables of the IRIS BI dashboard "Dock Door / Warehouse" (IRIS BI REST API, PivotExecute).
"""
import base64
import http.cookiejar
import json
import os
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta

KPI = "/api/SC/scbi/v1/kpi/values/"
BI = "/api/deepsee/v3/SC/Data/"
DASHBOARD = "Dock Door/Warehouse.dashboard"
APP = os.environ.get("APP_URL", "http://webgateway")


def lot_status(expiration, as_of):
    d = datetime.fromisoformat(expiration)
    return "Expired" if d < as_of else "Too soon to ship" if d < as_of + timedelta(days=21) else "Can ship"


def num(v):
    return float(v) if v not in ("", None) else 0.0


def pivot(t, name):
    """{row caption: [cell values]} of a pivot table of the IRIS BI dashboard."""
    status, r = t.call(BI + "PivotExecute", method="POST", body={"PIVOT": name})
    if status != 200 or not isinstance(r, dict) or "Result" not in r or r["Info"].get("Error"):
        raise RuntimeError("PivotExecute {}: {} {}".format(name, status, str(r)[:300]))
    axes, cells = r["Result"]["Axes"], r["Result"]["CellData"]
    n = len(axes[0]["Tuples"])
    rows = [t_["Members"][0]["Name"] for t_ in axes[1]["Tuples"]] if len(axes) > 1 else []
    return {row: [num(c.get("ValueLogical")) for c in cells[i * n:(i + 1) * n]] for i, row in enumerate(rows)}


def sam_login(t):
    """Sam's user and password as the page gets them: config.js of the page when the demo login is on."""
    status, text = t.call("/dock-door/config.js", auth=False)
    if status == 200 and "window.DOCKDOOR = " in str(text):
        login = json.loads(text.split("window.DOCKDOOR = ", 1)[1].strip().rstrip(";")).get("demoLogin")
        if login:
            return login["user"], login["password"]
    return "sam", os.environ.get("SAM_PASSWORD", "dockdoor")


def iris_page(path, login):
    """(HTTP status, title) of an IRIS page (not REST) under a login. Such a page keeps its session, and one of
    the 8 connections of the license, for up to 15 minutes: the session is ended right after."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    headers = {"Authorization": "Basic " + base64.b64encode(":".join(login).encode()).decode()} if login else {}
    try:
        with opener.open(urllib.request.Request(APP + path, headers=headers), timeout=60) as r:
            status, html = r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        status, html = e.code, e.read().decode(errors="replace")
    try:
        opener.open(APP + path.split("?")[0] + "?IRISLogout=end", timeout=60).read()
    except urllib.error.HTTPError:
        pass
    return status, title(html)


def title(html):
    html = str(html)
    return html.split("<title>", 1)[1].split("<", 1)[0].strip() if "<title>" in html else ""


def run(t):
    as_of = datetime.fromisoformat(t.as_of)
    products = {r["ID"]: r for r in t.csv("products.csv")}
    stores = {r["ID"]: r["Name"] for r in t.csv("customers.csv")}

    # --- expected: % expiring inventory
    units, by_item, by_cat_part, by_cat_whole = Counter(), defaultdict(Counter), Counter(), Counter()
    for lot in t.csv("productInventory.csv"):
        q = float(lot["Quantity"])
        if q <= 0 or lot["LocationId"] != "LOC-WARE-001":
            continue
        s, cat = lot_status(lot["ExpirationDate"], as_of), products[lot["ProductId"]]["Category"]
        units[s] += q
        by_item[lot["ProductId"]][s] += q
        by_cat_whole[cat] += q
        by_cat_part[cat] += q if s != "Can ship" else 0
    in_stock = sum(units.values())
    expiring = units["Expired"] + units["Too soon to ship"]

    # --- expected: late store orders on asOf
    shipments = {s["ID"]: s for s in t.csv("salesShipments.csv")}
    ships_of = defaultdict(set)
    for line in t.csv("salesShipmentLines.csv"):
        ships_of[line["OrderId"]].add(line["ShipmentId"])
    late_by_store, late_by_status = Counter(), Counter()
    for o in t.csv("salesOrders.csv"):
        arrivals = []
        for sid in ships_of.get(o["ID"], ()):
            s = shipments[sid]
            arrivals.append(datetime.fromisoformat(s["DeliveryDate"]) if s["DeliveryDate"]
                            else max(datetime.fromisoformat(s["ETA"]) if s["ETA"] else as_of, as_of))
        hours = (max(arrivals or [as_of]) - datetime.fromisoformat(o["CommittedDeliveryDate"])).total_seconds() / 3600
        if hours > 24:
            late_by_store[stores[o["CustomerId"]]] += 1
            late_by_status["Closed" if o["Status"] == "Closed" else "Open"] += 1
    late = sum(late_by_store.values())

    # --- expected: revenue by product
    revenue = Counter()
    for line in t.csv("salesOrderLines.csv"):
        if line["Status"] == "Active":
            revenue[products[line["ProductId"]]["Name"]] += float(line["Value"])
    revenue = {k: round(v, 2) for k, v in revenue.items()}

    # --- the three KPIs in SCO
    share = t.get(KPI + "ExpiringInventoryShare")["values"][0]["details"]
    t.check("task 4: % expiring inventory on asOf: units expired or too soon to ship / units in stock",
            (expiring, in_stock), (share["rawValue"], share["baseValue"]))
    got = {v["label"]: v["value"] for v in t.get(KPI + "ExpiringInventoryUnits?expandDimension=reason")["values"] if v["value"]}
    t.check_map("task 4: expiring inventory units by reason", {k: units[k] for k in ("Expired", "Too soon to ship")}, got)
    got = {v["label"]: (v["details"]["rawValue"], v["details"]["baseValue"]) for v in t.get(KPI + "ExpiringInventoryShare?expandDimension=category")["values"]}
    t.check_map("task 4: % expiring inventory by category", {c: (by_cat_part[c], by_cat_whole[c]) for c in by_cat_whole}, got)
    t.check("task 4: late store orders on asOf", late, t.get(KPI + "LateSalesOrders")["values"][0]["value"])
    got = {v["label"]: v["value"] for v in t.get(KPI + "LateSalesOrders?expandDimension=store")["values"] if v["value"]}
    t.check_map("task 4: late store orders by store", dict(late_by_store), got)
    got = {v["label"]: v["value"] for v in t.get(KPI + "LateSalesOrders?expandDimension=orderStatus")["values"] if v["value"]}
    t.check_map("task 4: late store orders by order status", dict(late_by_status), got)
    t.check("task 4: total revenue", round(sum(revenue.values()), 2), round(t.get(KPI + "RevenueByProduct")["values"][0]["value"], 2))
    got = {v["label"]: round(v["value"], 2) for v in t.get(KPI + "RevenueByProduct?expandDimension=product")["values"]}
    t.check_map("task 4: revenue by product", revenue, got)

    # --- the page: open without a login, the API under Sam's login
    status, html = t.call("/dock-door/tasks", auth=False)
    t.check("task 4: the page /dock-door/tasks opens without a login", (200, "Dock Door - the four contest tasks"), (status, title(html)))
    sam = sam_login(t)
    t.check("task 4: page API without a login: 401", 401, t.call("/api/dock-door/dashboard", auth=False)[0])
    status, page = t.call("/api/dock-door/dashboard", auth=sam)
    t.check("task 4: page API with Sam's login: 200", 200, status)
    k = page["kpis"]
    ex = k["expiringInventory"]
    t.check("task 4: page: expiring inventory", (round(100 * expiring / in_stock, 2), expiring, in_stock, units["Expired"], units["Too soon to ship"]),
            (ex["pct"], ex["units"], ex["inStockUnits"], ex["expiredUnits"], ex["tooSoonToShipUnits"]))
    t.check("task 4: page: late store orders and revenue", (late, round(sum(revenue.values()), 2)), (k["lateStoreOrders"], round(k["revenueUsd"], 2)))
    on_time = t.get(KPI + "SupplierOnTimeDelivery")["values"][0]["details"]
    t.check("task 4: page: supplier on-time delivery = KPI SupplierOnTimeDelivery",
            (on_time["rawValue"], on_time["baseValue"], t.get(KPI + "SupplierLateDeliveries")["values"][0]["value"]),
            (k["supplierOnTime"]["onTime"], k["supplierOnTime"]["delivered"], k["supplierOnTime"]["late"]))
    t.check("task 4: page: very damp hours ahead = KPI WarehouseDampHours", t.get(KPI + "WarehouseDampHours")["values"][0]["value"], k["veryDampHoursAhead"])
    t.check_map("task 4: page: units expired and too soon to ship of each item",
                {i: (c["Expired"], c["Too soon to ship"]) for i, c in by_item.items()},
                {l["item"]: (l["unitsExpired"], l["unitsTooSoonToShip"]) for l in page["nextLots"]})

    # --- Sam reads only
    t.check("task 4: Sam on /api/atelier/: refused", 401, t.call("/api/atelier/", auth=sam)[0])
    t.check("task 4: Sam on the SCO REST API: refused", 403, t.call(KPI + "LateSalesOrders", auth=sam)[0])
    t.check("task 4: Sam cannot run the humidity feed: 403", 403, t.call("/api/dock-door/humidity/run?replay=sample", auth=sam, method="POST")[0])
    portal = {
        "System Operation": "/csp/sys/op/%25CSP.UI.Portal.Dashboard.zen",
        "System Explorer, SQL": "/csp/sys/exp/%25CSP.UI.Portal.SQL.Home.zen",
        "System Explorer, classes": "/csp/sys/exp/%25CSP.UI.Portal.ClassList.zen",
        "System Administration": "/csp/sys/mgr/%25CSP.UI.Portal.Config.Memory.zen",
        "Security, users": "/csp/sys/sec/%25CSP.UI.Portal.Users.zen",
        "Interoperability": "/csp/sc/EnsPortal.ProductionConfig.zen",
        "Analytics in /csp/sc": "/csp/sc/_DeepSee.UserPortal.Home.zen",
    }
    got = {}
    for area, path in portal.items():
        status, name = iris_page(path, sam)
        got[area] = "refused" if status in (401, 403) or name == "Login IRIS" else "{} {}".format(status, name)
    t.check_map("task 4: Sam in the Management Portal: every area refused", {a: "refused" for a in portal}, got)

    # --- IRIS BI: the login form of IRIS, then the dashboard under Sam's login
    viewer = "/csp/dock-door/_DeepSee.UserPortal.DashboardViewer.zen?DASHBOARD=" + DASHBOARD.replace(" ", "%20")
    t.check("task 4: IRIS BI without a login: the IRIS login form", (200, "Login IRIS"), iris_page(viewer, None))
    t.check("task 4: IRIS BI under Sam's login: the dashboard viewer", (200, "Dashboard Viewer"), iris_page(viewer, sam))
    status, d = t.call(BI + "GetDashboard/" + DASHBOARD.replace(" ", "%20"))
    sources = sorted(w["dataSource"] for w in d["Result"]["widgets"]) if status == 200 and "Result" in d else [status, str(d)[:200]]
    names = ["Expiring stock", "Late store orders", "Revenue by product", "Stock by item", "Supplier on time delivery", "Very damp hours"]
    t.check("task 4: IRIS BI dashboard Dock Door / Warehouse: six widgets", ["Dock Door/{}.pivot".format(n) for n in names], sources)

    # --- the same numbers on the page and in IRIS BI
    p = pivot(t, "Dock Door/Expiring stock.pivot")
    all_ = p.pop("All categories")
    t.check("task 4: IRIS BI = page: expiring inventory (%, expired, too soon, in stock)",
            (round(ex["pct"], 2), ex["expiredUnits"], ex["tooSoonToShipUnits"], ex["inStockUnits"]), (round(all_[0], 2), all_[1], all_[2], all_[3]))
    t.check_map("task 4: IRIS BI = page: expiring inventory by category",
                {c["label"]: (round(c["pct"], 2), c["part"], c["whole"]) for c in page["expiringByCategory"]},
                {c: (round(v[0], 2), v[1] + v[2], v[3]) for c, v in p.items()})
    p = pivot(t, "Dock Door/Stock by item.pivot")
    t.check_map("task 4: IRIS BI = page: units expired and too soon to ship of each item",
                {l["item"]: (l["unitsExpired"], l["unitsTooSoonToShip"]) for l in page["nextLots"]}, {i: (v[0], v[1]) for i, v in p.items()})
    p = pivot(t, "Dock Door/Late store orders.pivot")
    t.check("task 4: IRIS BI = page: late store orders", k["lateStoreOrders"], p.pop("All stores")[0])
    t.check_map("task 4: IRIS BI = page: late store orders by store", {s["label"]: s["value"] for s in page["lateOrdersByStore"] if s["value"]}, {s: v[0] for s, v in p.items()})
    p = pivot(t, "Dock Door/Revenue by product.pivot")
    t.check("task 4: IRIS BI = page: total revenue", round(k["revenueUsd"], 2), round(p.pop("All products")[0], 2))
    t.check_map("task 4: IRIS BI = page: revenue by product", {r["label"]: round(r["value"], 2) for r in page["revenueByProduct"]}, {r: round(v[0], 2) for r, v in p.items()})
    p = pivot(t, "Dock Door/Supplier on time delivery.pivot")
    so = k["supplierOnTime"]
    all_ = p.pop("All suppliers")
    t.check("task 4: IRIS BI = page: supplier on-time delivery (%, late, delivered)", (round(so["pct"], 2), so["late"], so["delivered"]), (round(all_[0], 2), all_[1], all_[2]))
    late_of = {s["label"]: s["value"] for s in page["supplierLate"]}
    t.check_map("task 4: IRIS BI = page: on-time delivery by supplier",
                {s["label"]: (round(s["pct"], 2), late_of[s["label"]], s["whole"]) for s in page["supplierOnTime"]},
                {s: (round(v[0], 2), v[1], v[2]) for s, v in p.items()})
    p = pivot(t, "Dock Door/Very damp hours.pivot")
    t.check("task 4: IRIS BI = page: very damp hours ahead", k["veryDampHoursAhead"] or 0, p.get("All days", [0])[0])
