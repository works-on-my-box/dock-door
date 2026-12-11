"""The numbers of the dock door and the files of data/gate/, checked without IRIS.

Run alone: python3 tests/test_gate_numbers.py (exit code 0 when every check is "ok"); ./test.sh runs it too.
The dataset: as in tests/gate_numbers.py (DATA_DIR/dataset, the copy in the image, or dataset/ of the clone).

1. The numbers are counted again here from the CSV files, a second way: with timestamps, the 8 hours of the on-time
   rule at the end of every window, the delivery cut at the end of asOf, and the 80th percentile as the smallest
   delay that covers 4 of 5 deliveries. They must equal data/gate/numbers.json, and so must tests/gate_numbers.py.
2. On the contest snapshot (every file matches tools/dataset.sha256): the numbers of the dock door design for
   Friday 11 Dec, written down before this code.
3. data/gate/: tools/gate_files.py gives the same bytes as the files on disk; the tokens, the contacts and every
   recorded answer follow their rules.
"""
import csv
import hashlib
import hmac
import importlib.util
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows(folder, name):
    with open(os.path.join(folder, name), newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def ts(text):
    return datetime.fromisoformat(text)


def recount(folder, as_of):
    """The numbers counted again, the second way."""
    day_start = ts(as_of)
    day_end = day_start + timedelta(days=1)
    products = {r["ID"]: r for r in rows(folder, "products.csv")}
    shipments = rows(folder, "supplyShipments.csv")
    lines = defaultdict(list)
    for r in rows(folder, "supplyShipmentLines.csv"):
        lines[r["ShipmentId"]].append(r)
    done = lambda s: bool(s["DeliveryDate"]) and ts(s["DeliveryDate"]) < day_end
    delivered = [s for s in shipments if done(s)]
    on_road = [s for s in shipments if ts(s["ShipDate"]) < day_end and not done(s)]

    late_hours, on_time = defaultdict(list), defaultdict(int)
    for s in delivered:
        h = (ts(s["DeliveryDate"]) - ts(s["CommittedDeliveryDate"])).total_seconds() / 3600
        late_hours[s["SupplierId"]].append(h)
        on_time[s["SupplierId"]] += h <= 8
    usual = {}
    for sid, hours in late_hours.items():
        days = sorted(h / 24 for h in hours)
        usual[sid] = max(0, int(next(d for d in days if 5 * sum(x <= d for x in days) >= 4 * len(days))))

    status = {}
    for s in on_road:
        committed = ts(s["CommittedDeliveryDate"])
        opens = committed.replace(hour=0, minute=0, second=0)
        closes = committed + timedelta(days=usual[s["SupplierId"]], hours=8)
        if closes < day_start:
            status[s["ID"]] = ("missed", (day_start - closes.replace(hour=0, minute=0, second=0)).days)
        elif opens >= day_end:
            status[s["ID"]] = ("later", None)
        else:
            status[s["ID"]] = ("inWindow", None)
    windows = {k: sum(v[0] == k for v in status.values()) for k in ("inWindow", "missed", "later")}
    windows["promisedDatePassed"] = sum(ts(s["CommittedDeliveryDate"]) < day_start for s in on_road)
    windows["promisedToday"] = sum(day_start <= ts(s["CommittedDeliveryDate"]) < day_end for s in on_road)

    cutoff = day_start + timedelta(days=21)
    usable = defaultdict(float)
    for r in rows(folder, "productInventory.csv"):
        if float(r["Quantity"]) > 0 and ts(r["ExpirationDate"]) >= cutoff:
            usable[r["ProductId"]] += float(r["Quantity"])
    below = {}
    for r in rows(folder, "inventoryThresholds.csv"):
        item = r["ProductId"]
        if products[item]["Type"] == "Part" and usable[item] < float(r["LowerThreshold"]):
            on_way = [(s["ID"], float(l["Quantity"])) for s in on_road for l in lines[s["ID"]] if l["ProductId"] == item]
            below[item] = (usable[item], float(r["LowerThreshold"]), sum(q for _, q in on_way),
                           sum(q for i, q in on_way if status[i][0] != "later"))

    soft = {p for p, r in products.items() if r["Type"] == "Part" and r["Category"] in ("Cookies", "Candy")}
    soft_units, soft_trucks = defaultdict(float), defaultdict(set)
    for s in on_road:
        for l in lines[s["ID"]]:
            if l["ProductId"] in soft:
                soft_units[l["ProductId"]] += float(l["Quantity"])
                soft_trucks[l["ProductId"]].add(s["ID"])
    return {"delivered": len(delivered), "deliveredOnTime": sum(on_time.values()), "inTransit": len(on_road),
            "inTransitLines": sum(len(lines[s["ID"]]) for s in on_road), "windows": windows,
            "suppliers": {sid: (on_time[sid], len(late_hours[sid]), usual[sid]) for sid in late_hours},
            "trucks": status, "below": below,
            "soft": {i: (soft_units[i], len(soft_trucks[i])) for i in soft_units}}


def summary(n):
    """The same shape as recount(), from the JSON of tests/gate_numbers.py."""
    return {"delivered": n["delivered"], "deliveredOnTime": n["deliveredOnTime"], "inTransit": n["inTransit"],
            "inTransitLines": n["inTransitLines"], "windows": n["windows"],
            "suppliers": {s["id"]: (s["onTime"], s["delivered"], s["usualDelayDays"]) for s in n["suppliers"]},
            "trucks": {t["shipmentId"]: (t["status"], t.get("daysMissed")) for t in n["trucks"]},
            "below": {b["item"]: (float(b["usable"]), float(b["lowerThreshold"]), float(b["inTransit"]),
                                  float(b["dueByAsOf"])) for b in n["belowThreshold"]},
            "soft": {i["item"]: (float(i["quantity"]), i["trucks"]) for i in n["softGoods"]["inTransit"]}}


def is_snapshot(folder):
    with open(os.path.join(ROOT, "tools", "dataset.sha256"), encoding="ascii") as f:
        sums = dict(reversed(line.split()) for line in f if line.strip())
    for name, want in sums.items():
        with open(os.path.join(folder, name), "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != want:
                return False
    return True


# The numbers of the dock door design for Friday 11 Dec (counted from the contest files before this code)
FRIDAY = {
    "inTransit": 110, "inTransitLines": 184, "delivered": 1667, "deliveredOnTime": 994,
    "suppliers": {"North Pole Confections": (169, 304, 2), "Golden Oven Bakery": (165, 292, 2),
                  "Cocoa Ridge Chocolatiers": (185, 276, 1), "Harvest Hollow Nut Co.": (160, 259, 2),
                  "Prairie Crunch Snacks": (153, 267, 2), "Ribbon & Box Packaging": (162, 269, 2)},
    "windows": {"inWindow": 11, "missed": 16, "later": 83, "promisedDatePassed": 22, "promisedToday": 5},
    "below": {"PART001": (70, 700), "PART004": (303, 580), "PART005": (480, 950), "PART008": (380, 620)},
    "candyCanesDue": [210, 430, 440],
    "soft": ["PART001", "PART002", "PART003", "PART004", "PART005", "PART006"],
}


def check_friday(t, n, folder):
    t.check("gate: Friday: in transit, lines, delivered, on time (8 h)",
            (FRIDAY["inTransit"], FRIDAY["inTransitLines"], FRIDAY["delivered"], FRIDAY["deliveredOnTime"]),
            (n["inTransit"], n["inTransitLines"], n["delivered"], n["deliveredOnTime"]))
    t.check_map("gate: Friday: suppliers on time of delivered, usual delay", FRIDAY["suppliers"],
                {s["name"]: (s["onTime"], s["delivered"], s["usualDelayDays"]) for s in n["suppliers"]})
    t.check_map("gate: Friday: windows", FRIDAY["windows"], n["windows"])
    t.check_map("gate: Friday: parts below the lower threshold", FRIDAY["below"],
                {b["item"]: (b["usable"], b["lowerThreshold"]) for b in n["belowThreshold"]})
    candy = next(b for b in n["belowThreshold"] if b["item"] == "PART001")
    t.check("gate: Friday: Candy Canes on trucks whose window is open or missed",
            FRIDAY["candyCanesDue"], sorted(x["quantity"] for x in candy["trucks"] if x["status"] != "later"))
    t.check("gate: Friday: soft goods", FRIDAY["soft"], n["softGoods"]["items"])
    times = {r[k][11:] for r in rows(folder, "supplyShipments.csv")
             for k in ("ShipDate", "ETA", "DeliveryDate", "CommittedDeliveryDate", "RequestedDeliveryDate") if r[k]}
    t.check("gate: Friday: every time in supplyShipments.csv is 09:00 (no arrival hours in the data)",
            {"09:00:00"}, times)
    # the label date of every notice line on the trucks due or overdue today against the 21-day rule of task 2 (the
    # door checks each one): the sentence of README.md says how many lines on how many trucks, and that one fails
    with open(os.path.join(GATE, "day.json"), encoding="ascii") as f:
        notices = {x["shipmentId"]: x["lines"] for x in json.load(f)["notices"]}
    due = [x["shipmentId"] for x in n["trucks"] if x["status"] != "later"]
    lines = [l for s in due for l in notices.get(s, [])]
    cutoff = (datetime.fromisoformat(n["asOf"]) + timedelta(days=21)).date().isoformat()
    fails = [l for l in lines if l["labelDate"] < cutoff]
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    said = "against the 21-day rule of task 2: {} lines on {} trucks. One line fails, and it is marked as a scenario.".format(len(lines), len(due))
    t.check("gate: Friday: {} notice lines on the {} trucks due or overdue today ({} in their window, {} missed), every line with"
            " a label date; one fails the 21-day rule, the scenario line; README.md says so".format(len(lines), len(due), n["windows"]["inWindow"], n["windows"]["missed"]),
            (n["windows"]["inWindow"] + n["windows"]["missed"], len(lines), 1, True, True),
            (len(due), len([l for l in lines if l.get("labelDate")]), len(fails), all(l.get("scenario") for l in fails), said in readme))


def check_files(t, n, folder, as_of, files):
    gen = load("gate_files", os.path.join(ROOT, "tools", "gate_files.py"))
    made = gen.files(folder, as_of, gen.read_salt())
    for name in sorted(made):
        with open(os.path.join(GATE, name), "rb") as f:
            on_disk = f.read()
        t.check("gate: data/gate/{} is what tools/gate_files.py makes, byte for byte".format(name),
                hashlib.sha256(made[name]).hexdigest(), hashlib.sha256(on_disk).hexdigest())

    sup = files["suppliers.json"]["suppliers"]
    names = [r["Name"] for r in rows(folder, "suppliers.csv")]
    salt = gen.read_salt().encode()
    t.check("gate: suppliers.json: the suppliers of suppliers.csv", names, [s["name"] for s in sup])
    t.check("gate: suppliers.json: tokens are HMAC-SHA256 of the name with the salt, 32 hex digits, all different",
            [hmac.new(salt, s.encode(), hashlib.sha256).hexdigest()[:32] for s in names] + [len(names)],
            [s["token"] for s in sup] + [len({s["token"] for s in sup})])
    t.check("gate: suppliers.json: contacts are departments at example.com",
            [True] * len(sup), [s["contact"]["email"].endswith("@example.com") and bool(s["contact"]["department"])
                                for s in sup])

    rec = files["recorded-answers.json"]
    missed = sorted((t_ for t_ in n["trucks"] if t_["status"] == "missed"), key=lambda x: (x["windowEnd"], x["shipmentId"]))
    t.check("gate: recorded-answers.json: one answer for every truck that missed its window, in window order",
            [(x["shipmentId"], x["daysMissed"]) for x in missed],
            [(a["shipmentId"], a["daysMissed"]) for a in rec["answers"]])
    delay = {s["id"]: s["usualDelayDays"] for s in n["suppliers"]}
    day0 = ts(as_of)
    t.check("gate: recorded-answers.json: 06:00 plus 30 minutes a truck, new date asOf plus the usual delay",
            [((day0 + timedelta(hours=6, minutes=30 * i)).isoformat(" "),
              (day0 + timedelta(days=max(1, delay[x["supplierId"]]))).date().isoformat()) for i, x in enumerate(missed)],
            [(a["answeredAt"], a["newDate"]) for a in rec["answers"]])
    t.check("gate: recorded-answers.json: every answer comes after the window closed and promises a later day",
            [True] * len(rec["answers"]),
            [ts(a["answeredAt"]) >= ts(a["windowEnd"]) + timedelta(days=1) and a["newDate"] > as_of for a in rec["answers"]])


def run(t):
    g = load("gate_numbers", os.path.join(ROOT, "tests", "gate_numbers.py"))
    folder = g.dataset_dir()
    with open(os.path.join(GATE, "numbers.json"), encoding="ascii") as f:
        saved = json.load(f)
    as_of = saved["asOf"]
    files = {}
    for name in ("suppliers.json", "recorded-answers.json"):
        with open(os.path.join(GATE, name), encoding="ascii") as f:
            files[name] = json.load(f)

    n = g.compute(folder, as_of)
    again = recount(folder, as_of)
    t.check_map("gate: tests/gate_numbers.py gives data/gate/numbers.json ({})".format(as_of), saved, n)
    mine = summary(saved)
    for key in ("delivered", "deliveredOnTime", "inTransit", "inTransitLines", "windows", "suppliers", "trucks",
                "below", "soft"):
        if isinstance(again[key], dict):
            t.check_map("gate: counted again: " + key, again[key], mine[key])
        else:
            t.check("gate: counted again: " + key, again[key], mine[key])
    if as_of == g.SNAPSHOT_DAY and is_snapshot(folder):
        check_friday(t, saved, folder)
    else:
        print("note: the Friday numbers of the design are checked only on the contest snapshot at 2026-12-11")
    check_files(t, saved, folder, as_of, files)


if __name__ == "__main__":
    runner = load("run", os.path.join(ROOT, "tests", "run.py"))
    checks = runner.Checks()
    run(checks)
    print("{} ok, {} failed".format(checks.ok, checks.failed))
    sys.exit(0 if checks.failed == 0 and checks.ok > 0 else 1)
