"""The Power BI report: the three SQL views it reads (schema DockDoor_BI) and the user dockreport it signs in as.

Read as Power BI reads them: SQL over the superserver (port 1972 of the SCO container, namespace SC) under the user
dockreport, with the DB-API of the InterSystems Python package that ships in the SCO image
(/usr/irissys/dev/python/intersystems_irispython-*.whl, unpacked for this run). The day starts over first (09:00), with
Sam's "Start over", which answers once the supplier process has caught up with the clock.
Expected numbers:
- delivered, on time and late of each supplier: the SCO KPIs of task 1 (SupplierOnTimeDelivery and
  SupplierLateDeliveries by supplier, the KPI values REST API of SCO) and the CSV files; shipments on the way and those
  more than 8 hours past their committed time at 09:00: the CSV files;
- whose truck to call first: "Missing" on Sam's page (GET /api/dock-door/door/today) - the order, the days late, the
  part under the floor each truck carries with its usable stock, floor and units, the supplier's answer - and the
  first of the table is the first truck "Call first" waits for on the page; the question as SCO keeps it follows the
  state of the page: handed to Sam, asked, answered, and "Called first by Sam" after "Call first";
- every late delivery and every shipment more than 8 hours past its committed time at 09:00, with its days late: the
  CSV files (supplyShipments.csv, suppliers.csv).
The user dockreport reads the three views and nothing else. The day starts over at the end.
"""
import glob
import os
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

VIEWS = ("Suppliers", "MissingTrucks", "LateShipments")
USER = ("dockreport", os.environ.get("REPORT_PASSWORD", "dockdoor"))
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
KPI = "/api/SC/scbi/v1/kpi/values/"
# the container of the app on the compose network (./test.sh: SCO_HOST; "sco" in its one-off container is that
# container itself); without it, as after the IPM install with tests/run.py inside the SCO container, that SCO
HOST = os.environ.get("SCO_HOST") or "localhost"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def connect(user, password):
    if "/tmp/irispy" not in sys.path:
        zipfile.ZipFile(glob.glob("/usr/irissys/dev/python/intersystems_irispython-*.whl")[0]).extractall("/tmp/irispy")
        sys.path.insert(0, "/tmp/irispy")
    import iris
    # right after ./setup.sh the superserver can leave the first connection unanswered: up to 3 tries, 5 s apart, on a
    # connection error only (any other error, and every check, fails at once)
    for attempt in range(3):
        try:
            return iris.connect(HOST, 1972, "SC", user, password)
        except Exception as e:
            if attempt == 2 or not ("COMMUNICATION LINK" in str(e) or "timed out" in str(e).lower()):
                raise
            time.sleep(5)


def rows(cur, sql):
    cur.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def ts(v):
    return datetime.fromisoformat(str(v) if len(str(v)) > 10 else str(v) + " 00:00:00")


def days(a, b):
    return Decimal((b - a).total_seconds() / 86400).quantize(Decimal("0.1"), ROUND_HALF_UP)


def number(x):
    if x is None:
        return None
    x = float(x)
    return int(x) if x == int(x) else x


def day_text(v):
    d = ts(v)
    return "{:02d} {} {}".format(d.day, MONTHS[d.month - 1], d.year)


def read(cur):
    return ({r["Supplier"]: r for r in rows(cur, "SELECT * FROM DockDoor_BI.Suppliers")},
            rows(cur, "SELECT * FROM DockDoor_BI.MissingTrucks ORDER BY CallOrder"),
            rows(cur, "SELECT * FROM DockDoor_BI.LateShipments"))


def missing_of(trucks):
    return [(r["CallOrder"], r["TruckId"], r["Supplier"], r["DaysLate"],
             (r["Part"], number(r["Usable"]), number(r["Floor"]), number(r["OnTruck"])) if r["Part"] else None,
             (str(r["NewDate"])[:10], str(r["AnsweredAt"])[:16]) if r["NewDate"] else None) for r in trucks]


def page_missing(p):
    return [(m["rank"], m["shipmentId"], m["supplier"], m["daysLate"],
             (m["covers"]["part"], m["covers"]["stock"], m["covers"]["floor"], m["covers"]["qty"]) if m["covers"] else None,
             (m["answer"]["newDate"], m["answer"]["at"].replace("T", " ")) if m["answer"] else None) for m in p["missing"]]


def question_follows(m, row):
    """The question of the view as SCO keeps it, against the state of the page's process of the truck."""
    state, p = m["process"]["state"], m["process"]
    q = row["Question"] or ""
    if m["answer"]:
        return row["IssueStatus"].lower() == "closed" and q.startswith("New date " + day_text(m["answer"]["newDate"]))
    if p["calledFirstAt"]:
        return q.startswith("Called first by Sam " + p["calledFirstAt"][11:16])
    if state == "with_sam":
        return q.startswith("Yours, Sam: ")
    if state in ("asked", "silent"):
        return " owes a date: truck " + m["shipmentId"][:8] in q
    return False


def run(t):
    # Sam's "Start over": it answers once the supplier process has caught up with the clock (DockDoor.Day.Settled), so
    # the questions keep their state while the page and the views are read
    status, _ = t.call("/api/dock-door/demo/start-over", method="POST", auth=SAM)
    t.check("Power BI report: the day starts over (09:00, the supplier process caught up)", 200, status)
    p = t.get("/api/dock-door/door/today")
    clock = datetime.fromisoformat(p["asOf"] + " " + p["clock"] + ":00")

    # --- expected from the CSV files: delivered, on time, late (SCO rule: above 8 hours), on the way and past the
    # promised time at 09:00, the late and overdue shipments with their days late
    name = {r["ID"]: r["Name"] for r in t.csv("suppliers.csv")}
    delivered, on_time, late, on_way, past = Counter(), Counter(), Counter(), Counter(), Counter()
    late_rows = {}
    for s in t.csv("supplyShipments.csv"):
        sup, promised = name[s["SupplierId"]], ts(s["CommittedDeliveryDate"])
        if not s["DeliveryDate"]:
            on_way[sup] += 1
            if (clock - promised).total_seconds() > 8 * 3600:
                past[sup] += 1
                late_rows[s["ID"]] = (sup, "On the way, past the promised time", days(promised, clock))
        else:
            delivered[sup] += 1
            if (ts(s["DeliveryDate"]) - promised).total_seconds() > 8 * 3600:
                late[sup] += 1
                late_rows[s["ID"]] = (sup, "Arrived late", days(promised, ts(s["DeliveryDate"])))
            else:
                on_time[sup] += 1

    # --- the views under the user dockreport
    started = time.time()
    conn = connect(*USER)
    try:
        cur = conn.cursor()
        suppliers, trucks, shipments = read(cur)
        t.timing("Power BI report: the three views read by dockreport", time.time() - started, 5)
        refused = {}
        for sql in ("SELECT COUNT(*) FROM SC_Data.SupplyShipment", "SELECT COUNT(*) FROM SC_Data.Issue",
                    "SELECT DockDoor_BI.Now()", "DELETE FROM DockDoor_BI.LateShipments",
                    "UPDATE DockDoor_BI.Suppliers SET Supplier = 'x'"):
            try:
                cur.execute(sql)
                refused[sql] = "allowed"
            except Exception as e:
                # a read: refused for the privilege (SQLCODE -99); a write into a view: any SQL error
                refused[sql] = "refused" if "SQLCODE: <-99>" in str(e) or not sql.startswith("SELECT") else str(e)[:120]

        # --- Suppliers = the SCO KPIs of task 1 and the CSV files
        share = {v["label"]: v["details"] for v in t.get(KPI + "SupplierOnTimeDelivery?expandDimension=supplier")["values"]}
        count = {v["label"]: v["value"] for v in t.get(KPI + "SupplierLateDeliveries?expandDimension=supplier")["values"]}
        t.check_map("Power BI report: on time, delivered and late of each supplier = KPIs SupplierOnTimeDelivery, SupplierLateDeliveries",
                    {n: (share[n]["rawValue"], share[n]["baseValue"], count[n]) for n in share},
                    {n: (r["OnTime"], r["Delivered"], r["Late"]) for n, r in suppliers.items()})
        t.check_map("Power BI report: delivered, on time, late, on the way and past the promised time at 09:00 of each supplier (CSV files)",
                    {n: (delivered[n], on_time[n], late[n], on_way[n], past[n]) for n in name.values()},
                    {n: (r["Delivered"], r["OnTime"], r["Late"], r["InTransit"], r["PastPromised"]) for n, r in suppliers.items()})

        # --- MissingTrucks = "Missing" on Sam's page; the first row = the first truck "Call first" waits for
        t.check("Power BI report: whose truck to call first = \"Missing\" on Sam's page (order, truck, supplier, days late, "
                "part under the floor with usable, floor and units on the truck, the supplier's new date)",
                page_missing(p), missing_of(trucks))
        calls = [n["shipmentId"] for n in p["needsSam"] if n["kind"] == "call_first"]
        t.check("Power BI report: the first truck of the table is the first \"Call first\" on Sam's page",
                calls[:1], [r["TruckId"] for r in trucks][:1])
        by_id = {r["TruckId"]: r for r in trucks}
        t.check_map("Power BI report: the question to each supplier as SCO keeps it follows Sam's page (asked, handed to Sam, answered)",
                    {m["shipmentId"]: True for m in p["missing"]},
                    {m["shipmentId"]: question_follows(m, by_id.get(m["shipmentId"], {})) for m in p["missing"]})

        # --- LateShipments: every late delivery and every shipment past its promised time, with its days late
        t.check_map("Power BI report: late and overdue shipments at 09:00 (supplier, state, days late)", late_rows,
                    {r["TruckId"]: (r["Supplier"], r["State"], Decimal(str(r["DaysLate"]))) for r in shipments})

        # --- "Call first" on the first truck as Sam does it: after a refresh the question reads "Called first by Sam"
        first = calls[0]
        status, _ = t.call("/api/dock-door/door/missing/{}/call-first".format(first), method="POST")
        question, waited = None, time.time()
        while time.time() - waited < 30:
            question = next(r["Question"] for r in rows(cur, "SELECT TruckId, Question FROM DockDoor_BI.MissingTrucks")
                            if r["TruckId"] == first)
            if question.startswith("Called first by Sam "):
                break
            time.sleep(1)
        after = t.get("/api/dock-door/door/today")
        _, trucks, _ = read(cur)
        t.check("Power BI report: after \"Call first\" on {} the question reads \"Called first by Sam 09:00\", the order stays that of the page".format(first[:8]),
                (status in (200, 202), True, page_missing(after)),
                (True, question.startswith("Called first by Sam 09:00: "), missing_of(trucks)))
    finally:
        conn.close()

    # --- the user dockreport: the views only
    t.check_map("Power BI report: the user dockreport gets nothing but the three views", {q: "refused" for q in refused}, refused)
    t.check("Power BI report: the user dockreport on Sam's page API: refused", True,
            t.call("/api/dock-door/door/today", auth=USER)[0] in (401, 403))
    status, _ = t.call("/api/dock-door/demo/start-over", method="POST", auth=SAM)
    t.check("Power BI report: the day starts over at the end", 200, status)
