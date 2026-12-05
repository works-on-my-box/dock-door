"""The recorded day of the dock door (data/gate/day.json) and the numbers of the judge's path, checked without IRIS.

Run alone: python3 tests/test_gate_day.py (exit code 0 when every check is "ok"); ./test.sh runs it too.
The dataset: as in tests/gate_numbers.py. tests/test_gate_numbers.py checks that day.json is what
tools/gate_files.py makes, byte for byte.

1. day.json follows its rules, checked from the CSV files: a notice for every truck in transit with the label
   date of the rule and one scenario line with a short label; the trucks promised for asOf arrive at their hours,
   each line a lot with the label date of its notice and a zone; the first candy lot in a damp hour of the sample
   forecast is put by the door and moved 20 minutes later. The scenario facts (the short line on a4d7b9fc, the
   hours of a4d7b9fc and cbe56f78) are checked on the contest snapshot only.
2. The five groups of numbers of the judge's path are counted again here, a second way (timestamps, exact
   fractions, the windows and usual delays of tests/test_gate_numbers.py), and must equal tests/gate_day.py: the
   price of turning back the short label, whom to call first and what each missing truck brings, the questions
   at 09:00, usable stock against the floor after each arrival, "back above the floor on".
3. On the contest snapshot: the numbers of the dock door design for Friday 11 Dec, written down before this code.
"""
import csv
import importlib.util
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")
FORECAST = os.path.join(ROOT, "data", "weather", "open-meteo-sample.json")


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


def read_gate(name):
    with open(os.path.join(GATE, name), encoding="ascii") as f:
        return json.load(f)


def check_day(t, day, folder, as_of, status, snapshot):
    """1. The records of day.json against their rules; the scenario facts on the contest snapshot only."""
    start = ts(as_of)
    products = {r["ID"]: r for r in rows(folder, "products.csv")}
    shipments = {r["ID"]: r for r in rows(folder, "supplyShipments.csv")}
    lines = defaultdict(list)
    for r in rows(folder, "supplyShipmentLines.csv"):
        lines[r["ShipmentId"]].append((int(r["lineNumber"]), r["ProductId"], float(r["Quantity"])))
    longest = {}
    for r in rows(folder, "productInventory.csv"):
        if float(r["Quantity"]) > 0:
            left = (ts(r["ExpirationDate"][:10]) - start).days
            longest[r["ProductId"]] = max(left, longest.get(r["ProductId"], left))

    notices = {x["shipmentId"]: x for x in day["notices"]}
    t.check("day: a notice for every truck in transit, with its lines", sorted((i, sorted(lines[i])) for i in status),
            sorted((i, sorted((l["lineNumber"], l["item"], float(l["quantity"])) for l in x["lines"]))
                   for i, x in notices.items()))
    labels, short = {}, []
    for i, x in notices.items():
        promised = ts(shipments[i]["CommittedDeliveryDate"][:10])
        for l in x["lines"]:
            days = (ts(l["labelDate"]) - promised).days
            if l.get("scenario"):
                short.append((i[:8], l["item"], days))
            else:
                labels[(i, l["lineNumber"])] = (days, longest[l["item"]])
    t.check_map("day: label date = promised day + the longest shelf life left among the lots in stock on asOf",
                {k: v[1] for k, v in labels.items()}, {k: v[0] for k, v in labels.items()})
    if snapshot:
        t.check("day: one scenario line with a short label: Candy Canes on a4d7b9fc, 17 days",
                [("a4d7b9fc", "PART001", 17)], short)

    due = sorted(i for i in status if ts(shipments[i]["CommittedDeliveryDate"]).date() == start.date())
    arrivals = day["arrivals"]
    t.check("day: the trucks promised for asOf arrive, each once", due, sorted(a["shipmentId"] for a in arrivals))
    hours = {a["shipmentId"][:8]: ts(a["at"]) for a in arrivals}
    if snapshot:
        t.check("day: a4d7b9fc at 09:20, cbe56f78 at 09:40, the others after 10:00 on asOf",
                [start.replace(hour=9, minute=20), start.replace(hour=9, minute=40)] + [True] * (len(hours) - 2),
                [hours.get("a4d7b9fc"), hours.get("cbe56f78")] +
                [start.replace(hour=10) < h < start + timedelta(days=1) for k, h in sorted(hours.items())
                 if k not in ("a4d7b9fc", "cbe56f78")])
    else:
        t.check("day: every truck arrives on asOf after the day starts", [True] * len(hours),
                [ts(day["dayStarts"]) < h < start + timedelta(days=1) for h in hours.values()])
    lots = [(a, l) for a in arrivals for l in a["lines"]]
    t.check("day: every line of an arriving truck is a lot with its own number and the label date of its notice",
            [(a["shipmentId"], l["lineNumber"], l["quantity"],
              next(n["labelDate"] for n in notices[a["shipmentId"]]["lines"] if n["lineNumber"] == l["lineNumber"]))
             for a, l in lots] + [len(lots)],
            [(a["shipmentId"], l["lineNumber"], l["quantity"], l["labelDate"]) for a, l in lots] +
            [len({l["lotNumber"] for _, l in lots})])

    with open(FORECAST, encoding="utf-8") as f:
        hourly = json.load(f)["hourly"]
    damp = [h[11:] for h, rh in zip(hourly["time"], hourly["relative_humidity_2m"])
            if h[:10] == hourly["time"][0][:10] and rh is not None and rh >= 90]
    t.check("day: damp hours = the first day of the sample forecast at 90% or more", damp, day["dampHours"]["hours"])
    soft = lambda item: products[item]["Category"] in ("Cookies", "Candy")
    door = [(a, l) for a, l in lots if l["zone"] == "dock"]
    # the first candy lot of the day that arrives in a damp hour (on the snapshot: Peppermint Bark of 7ccb5465)
    want = [(a, l) for a, l in sorted(lots, key=lambda x: (x[0]["at"], x[0]["shipmentId"], x[1]["lineNumber"]))
            if products[l["item"]]["Category"] == "Candy" and ts(a["at"]).strftime("%H:00") in damp][:1]
    t.check("day: soft goods in the dry room, the rest on the main floor, but for the lot by the door",
            [("dry" if soft(l["item"]) else "main") for a, l in lots if l["zone"] != "dock"] + [len(want)],
            [l["zone"] for a, l in lots if l["zone"] != "dock"] + [len(door)])
    t.check("day: the lot by the door is the first candy lot in a damp hour, scenario, moved to the dry room 20 min later",
            [(l["lotNumber"], True, (ts(a["at"]) + timedelta(minutes=20)).isoformat(" "), l["lotNumber"], "dock",
              "dry", True) for a, l in want] + [len(want)],
            [(l["lotNumber"], l.get("scenario"), m["at"], m["lotNumber"], m["from"], m["to"], m.get("scenario"))
             for (a, l), m in zip(door, day["moves"])] + [len(day["moves"])])
    flags = sum(1 for x in day["notices"] for l in x["lines"] if "scenario" in l) + \
        sum(1 for _, l in lots if "scenario" in l) + sum(1 for m in day["moves"] if "scenario" in m)
    t.check("day: scenario marks only on the short label, the lot by the door and its move (3 on the snapshot)",
            len(short) + 2 * len(want), flags)


def recount(folder, day, answers, part1):
    """2. The numbers of the judge's path, counted again: the same shape as summary()."""
    as_of = day["asOf"]
    start, clock = ts(as_of), ts(day["dayStarts"])
    cutoff = start + timedelta(days=21)
    status = part1["trucks"]
    names = {r["ID"]: r["Name"] for r in rows(folder, "products.csv")}
    floor = {r["ProductId"]: Fraction(r["LowerThreshold"]) for r in rows(folder, "inventoryThresholds.csv")}
    now = defaultdict(Fraction)
    for r in rows(folder, "productInventory.csv"):
        if Fraction(r["Quantity"]) > 0 and ts(r["ExpirationDate"]) >= cutoff:
            now[r["ProductId"]] += Fraction(r["Quantity"])
    ok = lambda line: ts(line["labelDate"]) >= cutoff
    on_road = defaultdict(list)
    for r in rows(folder, "supplyShipmentLines.csv"):
        if r["ShipmentId"] in status:
            on_road[r["ProductId"]].append((r["ShipmentId"], Fraction(r["Quantity"])))

    arriving = [l for a in day["arrivals"] for l in a["lines"]]
    paper = lambda item: now[item] + sum(Fraction(l["quantity"]) for l in arriving if l["item"] == item)
    tonight = lambda item: now[item] + sum(Fraction(l["quantity"]) for l in arriving if l["item"] == item and ok(l))
    refusal = []
    for x in day["notices"]:
        for l in x["lines"]:
            if not ok(l):
                others = sorted((i, q) for i, q in on_road[l["item"]]
                                if i != x["shipmentId"] and status[i][0] != "later")
                refusal.append((x["shipmentId"], l["item"], l["quantity"], (ts(l["labelDate"]) - start).days,
                                paper(l["item"]), tonight(l["item"]), floor[l["item"]], others, l["quantity"]))

    notice = {x["shipmentId"]: x["lines"] for x in day["notices"]}
    answer = {a["shipmentId"]: a for a in answers["answers"]}
    missed = [i for i, s in status.items() if s[0] == "missed"]
    keyed = []
    for i in missed:
        under = [(now[l["item"]] / floor[l["item"]], l) for l in notice[i]
                 if l["item"] in floor and now[l["item"]] < floor[l["item"]] and ok(l)]
        share, l = min(under, key=lambda u: u[0]) if under else (None, None)
        closes = l is not None and tonight(l["item"]) + Fraction(l["quantity"]) >= floor[l["item"]]
        keyed.append(((share is None, share or 0, not closes, -status[i][1], i), i, l))
    call, back = [], {}
    for _, i, l in sorted(keyed):
        if l is None:
            call.append((i, None))
            continue
        brings = tonight(l["item"]) + Fraction(l["quantity"])
        call.append((i, (l["item"], brings, brings >= floor[l["item"]])))
        if brings >= floor[l["item"]] and i in answer:
            d = ts(answer[i]["newDate"])
            back[i] = "{} back above the floor on {} {}: {} of {}".format(names[l["item"]], d.day, d.strftime("%b"),
                                                                        brings, floor[l["item"]])

    shipments = {r["ID"]: r for r in rows(folder, "supplyShipments.csv")}
    usual = {sid: v[2] for sid, v in part1["suppliers"].items()}
    issues = {}
    for i in missed:
        s = shipments[i]
        asked = ts(s["CommittedDeliveryDate"]) + timedelta(days=usual[s["SupplierId"]], hours=8)
        a = answer.get(i)
        state = "answered" if a and ts(a["answeredAt"]) <= clock else \
            "handedToSam" if clock - asked > timedelta(hours=24) else "waiting"
        issues[i] = (state, asked.isoformat(" "), (clock - asked).total_seconds() / 3600)

    count = {sid: [v[0], v[1]] for sid, v in part1["suppliers"].items()}
    stock, after = dict(now), []
    for a in sorted(day["arrivals"], key=lambda a: (a["at"], a["shipmentId"])):
        parts = []
        for l in a["lines"]:
            before = stock[l["item"]]
            stock[l["item"]] = before + (Fraction(l["quantity"]) if ok(l) else 0)
            parts.append((l["item"], before, stock[l["item"]], floor[l["item"]]))
        c = count[a["supplierId"]]
        was = "{} of {}".format(*c)
        late = ts(a["at"]) - ts(shipments[a["shipmentId"]]["CommittedDeliveryDate"])
        c[0], c[1] = c[0] + (late <= timedelta(hours=8)), c[1] + 1
        after.append((a["shipmentId"], a["at"], parts, (was, "{} of {}".format(*c))))
    return {"refusal": refusal, "callFirst": call, "back": back, "issues": issues, "arrivals": after}


def summary(p):
    """The same shape as recount(), from tests/gate_day.py."""
    return {"refusal": [(r["shipmentId"], r["item"], r["quantity"], r["daysLeft"], r["paper"], r["usable"], r["floor"],
                         sorted((o["shipmentId"], o["quantity"]) for o in r["otherOnTheWay"]), r["expiringIfTaken"])
                        for r in p["refusal"]],
            "callFirst": [(m["shipmentId"], None if not m["covers"] else
                           (m["covers"]["item"], m["covers"]["withThisTruck"], m["covers"]["closesGap"]))
                          for m in p["callFirst"]],
            "back": {m["shipmentId"]: m["covers"]["backAboveFloor"]["text"] for m in p["callFirst"]
                     if m["covers"] and "backAboveFloor" in m["covers"]},
            "issues": {i["shipmentId"]: (i["state"], i["askedAt"], i["hoursSinceAsked"]) for i in p["issues"]["list"]},
            "arrivals": [(a["shipmentId"], a["at"], [(x["item"], x["before"], x["after"], x["floor"]) for x in a["parts"]],
                          tuple(a["supplierCount"])) for a in p["arrivals"]]}


# The numbers of the judge's path in the dock door design (s218-v), for Friday 11 Dec 09:00, written before this code
PATH = {
    "refusal": ("a4d7b9fc", "PART001", 430, 17, 710, 280, 700, [("cbe56f78", 210), ("d9882c88", 440)], 430),
    "firstToCall": ("d9882c88", "PART001", 720, True),
    "carryBelowFloor": 5,
    "issues": {"answered": 7, "handedToSam": 5, "waiting": 4},
    "silentHours": {"handedToSam": {40.0}, "waiting": {16.0}},
    "waitingIncludes": "d9882c88",
    "afterCbe56f78": {"PART001": (280, 700), "PART005": (740, 950)},
    "harvestHollow": ("160 of 259", "161 of 260"),
    "back": "Candy Canes (12 ct) back above the floor on 12 Dec: 720 of 700",
    "cocoaRidgeMissing": 6,
}
# by the rule of tests/gate_day.py (the design names only the first truck): the trucks that carry a part below
# its floor, in the order to call them; on a tie of one part (Dark Chocolate Santas) the truck that brings it back
# above the floor (7754ad7c, 830 of 620) goes before the one that is later (311be9a4, 490 of 620)
CALL_ORDER = ["d9882c88", "a9666c60", "c7ebaac4", "7754ad7c", "311be9a4"]


def check_path(t, p):
    """3. The numbers of the design on the contest snapshot."""
    r = p["refusal"]
    t.check("path: price of turning back Candy Canes 430: label 17 days, on paper 710 of 700, usable 280 whatever "
            "Sam decides, 210 + 440 on the way, 430 that cannot ship if taken",
            [PATH["refusal"]], [(x["shipmentId"][:8], x["item"], x["quantity"], x["daysLeft"], x["paper"], x["usable"],
                                 x["floor"], sorted((o["shipmentId"][:8], o["quantity"]) for o in x["otherOnTheWay"]),
                                 x["expiringIfTaken"]) for x in r])
    covering = [m for m in p["callFirst"] if m["covers"]]
    first = p["callFirst"][0]
    t.check("path: call first d9882c88 (440 Candy Canes, back above the floor: 720 of 700); five trucks carry a part "
            "below its floor", (PATH["firstToCall"], PATH["carryBelowFloor"]),
            ((first["shipmentId"][:8], first["covers"]["item"], first["covers"]["withThisTruck"],
              first["covers"]["closesGap"]), len(covering)))
    t.check("path: the order of the five (rule of tests/gate_day.py)", CALL_ORDER,
            [m["shipmentId"][:8] for m in covering])
    i = p["issues"]
    t.check("path: the 16 questions at 09:00: 7 answered, 5 handed to Sam (silent 40 h), 4 waiting (16 h) with d9882c88",
            (PATH["issues"], PATH["silentHours"], True),
            ({k: i[k] for k in PATH["issues"]},
             {s: {x["hoursSinceAsked"] for x in i["list"] if x["state"] == s} for s in ("handedToSam", "waiting")},
             any(x["shipmentId"].startswith(PATH["waitingIncludes"]) and x["state"] == "waiting" for x in i["list"])))
    a = next(x for x in p["arrivals"] if x["shipmentId"].startswith("cbe56f78"))
    t.check("path: after cbe56f78 at 09:40: Candy Canes 280 of 700, House Kit 740 of 950; Harvest Hollow 160 of 259 "
            "-> 161 of 260", (PATH["afterCbe56f78"], PATH["harvestHollow"]),
            ({x["item"]: (x["after"], x["floor"]) for x in a["parts"] if x["item"] in PATH["afterCbe56f78"]},
             tuple(a["supplierCount"])))
    t.check("path: Candy Canes back above the floor on 12 Dec: 720 of 700",
            PATH["back"], first["covers"].get("backAboveFloor", {}).get("text"))
    t.check("path: Cocoa Ridge has 6 of the 16 missing trucks", (PATH["cocoaRidgeMissing"], 16),
            (p["missingBySupplier"].get("Cocoa Ridge Chocolatiers"), len(p["callFirst"])))


def run(t):
    g = load("gate_numbers", os.path.join(ROOT, "tests", "gate_numbers.py"))
    gd = load("gate_day", os.path.join(ROOT, "tests", "gate_day.py"))
    tn = load("test_gate_numbers", os.path.join(ROOT, "tests", "test_gate_numbers.py"))
    folder = g.dataset_dir()
    day, answers = read_gate("day.json"), read_gate("recorded-answers.json")
    as_of = day["asOf"]
    part1 = tn.recount(folder, as_of)
    snapshot = as_of == g.SNAPSHOT_DAY and tn.is_snapshot(folder)
    check_day(t, day, folder, as_of, part1["trucks"], snapshot)

    p = gd.compute(folder, day, answers)
    again, mine = recount(folder, day, answers, part1), summary(p)
    for key in ("refusal", "callFirst", "back", "issues", "arrivals"):
        if isinstance(again[key], dict):
            t.check_map("path: counted again: " + key, again[key], mine[key])
        else:
            t.check("path: counted again: " + key, again[key], mine[key])
    if snapshot:
        check_path(t, p)
    else:
        print("note: the numbers of the judge's path are checked only on the contest snapshot at 2026-12-11")


if __name__ == "__main__":
    runner = load("run", os.path.join(ROOT, "tests", "run.py"))
    checks = runner.Checks()
    run(checks)
    print("{} ok, {} failed".format(checks.ok, checks.failed))
    sys.exit(0 if checks.failed == 0 and checks.ok > 0 else 1)
