"""The numbers of the judge's path on the dock door day, from the CSV files of the CrunchCo dataset and the door's
own records (data/gate/day.json, data/gate/recorded-answers.json), without IRIS.

Usage: python3 tests/gate_day.py [--json] [DATASET_DIR]
A short table by default, the whole result as JSON with --json. DATASET_DIR as in tests/gate_numbers.py; the day is
the asOf of data/gate/day.json.

The rules (the numbers of tests/gate_numbers.py for asOf, the clock at dayStarts of day.json, 09:00):
- Usable, as in task 2: a lot in stock is usable when it expires on or after asOf + 21 days, 00:00; a line on a
  truck when its label date is on or after asOf + 21 days. Today's trucks: the arrivals of day.json.
- The price of turning back a line with a short label (a notice line that is not usable): on paper, usable stock
  now plus every unit of the item on today's trucks; usable, usable stock now plus the usable units on today's
  trucks - the same whatever Sam decides; the other units of the item on trucks whose window is open or missed;
  the units that join the stock that cannot be shipped (task 4) if the line is taken.
- Whom to call first: the trucks that missed their window. First those that carry a part below its floor, the part
  furthest below its floor first (usable stock now as a share of the floor; of two such parts on one truck, the
  lower share counts); on a tie, the truck that brings its part back above the floor first, then the truck that
  is later; among the others, the truck that is later first; then by shipment id. That is the company's rule
  "floor"; by its rule "late" (callFirstLate) the truck most days past its window first, then by shipment id.
- A truck brings its part back above the floor when usable stock after today's trucks plus the truck's usable
  units of the part reach the floor; "back above the floor on" the new date of its recorded answer.
- The question about a truck that missed its window: asked at 17:00 of the last day of its window. At the clock it
  is answered when its recorded answer came by then; else handed to Sam when asked more than 24 hours before (at
  the question plus 24 hours); else waiting, the answer due 24 hours after the question.
- After each arrival, in time order: usable stock against the floor of every part it brings (a line with a short
  label adds nothing usable, refused or taken), and the supplier's count of deliveries on time (at most 8 hours
  after the committed date).
"""
import importlib.util
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")
ASK_AT = time(17, 0)
SILENT_HOURS = 24


def gate_numbers():
    spec = importlib.util.spec_from_file_location("gate_numbers", os.path.join(ROOT, "tests", "gate_numbers.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_gate(name):
    with open(os.path.join(GATE, name), encoding="ascii") as f:
        return json.load(f)


def stamp(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def short_date(text):
    d = date.fromisoformat(text)
    return "{} {:%b}".format(d.day, d)


def compute(folder, day, answers):
    """The numbers of the judge's path, as one dict (the JSON of --json)."""
    g = gate_numbers()
    n = g.compute(folder, day["asOf"])
    today = date.fromisoformat(day["asOf"])
    clock = datetime.fromisoformat(day["dayStarts"])
    cutoff = today + timedelta(days=g.MIN_DAYS)
    good = lambda line: date.fromisoformat(line["labelDate"]) >= cutoff
    names = {r["ID"]: r["Name"] for r in g.read_csv(folder, "products.csv")}
    floor = {r["ProductId"]: g.number(r["LowerThreshold"]) for r in g.read_csv(folder, "inventoryThresholds.csv")}
    now = defaultdict(float)
    for r in g.read_csv(folder, "productInventory.csv"):
        if float(r["Quantity"]) > 0 and g.day(r["ExpirationDate"]) >= cutoff:
            now[r["ProductId"]] += float(r["Quantity"])
    usable_now = {item: g.number(now[item]) for item in floor}

    arrivals = sorted(day["arrivals"], key=lambda a: (a["at"], a["shipmentId"]))
    paper, tonight = dict(usable_now), dict(usable_now)
    for a in arrivals:
        for l in a["lines"]:
            paper[l["item"]] += l["quantity"]
            tonight[l["item"]] += l["quantity"] if good(l) else 0

    # the price of turning back a short label
    refusal = []
    for x in day["notices"]:
        for l in (l for l in x["lines"] if not good(l)):
            others = [{"shipmentId": t["shipmentId"], "supplier": t["supplier"], "quantity": tl["quantity"],
                       "status": t["status"], "daysMissed": t.get("daysMissed"),
                       "promisedToday": t["promisedDate"] == day["asOf"]}
                      for t in n["trucks"] if t["shipmentId"] != x["shipmentId"] and t["status"] != "later"
                      for tl in t["lines"] if tl["item"] == l["item"]]
            refusal.append({"shipmentId": x["shipmentId"], "supplier": x["supplier"], "lineNumber": l["lineNumber"],
                            "item": l["item"], "name": l["name"], "quantity": l["quantity"],
                            "labelDate": l["labelDate"], "daysLeft": (date.fromisoformat(l["labelDate"]) - today).days,
                            "floor": floor[l["item"]], "usableNow": usable_now[l["item"]], "paper": paper[l["item"]],
                            "usable": tonight[l["item"]], "otherOnTheWay": others, "expiringIfTaken": l["quantity"]})

    # whom to call first, and what each missing truck brings
    notice = {x["shipmentId"]: x for x in day["notices"]}
    answer = {a["shipmentId"]: a for a in answers["answers"]}
    missing = []
    for t in (t for t in n["trucks"] if t["status"] == "missed"):
        covers = None
        for l in notice[t["shipmentId"]]["lines"]:
            item = l["item"]
            if item in floor and usable_now[item] < floor[item] and good(l):
                share = usable_now[item] / floor[item]
                if covers is None or share < covers["share"]:
                    after = tonight[item] + l["quantity"]
                    covers = {"item": item, "name": names[item], "usable": usable_now[item], "floor": floor[item],
                              "share": share, "quantity": l["quantity"], "afterTodaysTrucks": tonight[item],
                              "withThisTruck": after, "closesGap": after >= floor[item]}
        a = answer.get(t["shipmentId"])
        if covers and covers["closesGap"] and a:
            covers["backAboveFloor"] = {"on": a["newDate"], "text": "{} back above the floor on {}: {} of {}".format(
                covers["name"], short_date(a["newDate"]), covers["withThisTruck"], covers["floor"])}
        missing.append({"shipmentId": t["shipmentId"], "supplierId": t["supplierId"], "supplier": t["supplier"],
                        "windowEnd": t["windowEnd"], "daysMissed": t["daysMissed"], "covers": covers})
    missing.sort(key=lambda m: (m["covers"] is None, m["covers"]["share"] if m["covers"] else 0,
                                not (m["covers"] and m["covers"]["closesGap"]), -m["daysMissed"], m["shipmentId"]))
    for i, m in enumerate(missing):
        m["rank"] = i + 1
    # the same trucks by the company's other rule of whom to call first, "late": the truck longest overdue first
    late = [m["shipmentId"] for m in sorted(missing, key=lambda m: (-m["daysMissed"], m["shipmentId"]))]

    # the questions of the missing trucks at the clock
    issues = []
    for m in sorted(missing, key=lambda m: (m["windowEnd"], m["shipmentId"])):
        asked = datetime.combine(date.fromisoformat(m["windowEnd"]), ASK_AT)
        due = asked + timedelta(hours=SILENT_HOURS)
        a = answer.get(m["shipmentId"])
        issue = {"shipmentId": m["shipmentId"], "supplier": m["supplier"], "askedAt": stamp(asked),
                 "hoursSinceAsked": (clock - asked).total_seconds() / 3600}
        if a and datetime.fromisoformat(a["answeredAt"]) <= clock:
            issue.update(state="answered", answeredAt=a["answeredAt"], newDate=a["newDate"])
        elif clock > due:
            issue.update(state="handedToSam", handedToSamAt=stamp(due))
        else:
            issue.update(state="waiting", answerDueBy=stamp(due))
        issues.append(issue)

    # usable stock against the floor and the supplier's count after each arrival
    committed = {r["ID"]: r["CommittedDeliveryDate"] for r in g.read_csv(folder, "supplyShipments.csv")}
    count = {s["id"]: [s["onTime"], s["delivered"]] for s in n["suppliers"]}
    stock, after_arrivals = dict(usable_now), []
    for a in arrivals:
        parts = []
        for l in a["lines"]:
            before = stock[l["item"]]
            stock[l["item"]] += l["quantity"] if good(l) else 0
            parts.append({"item": l["item"], "name": l["name"], "floor": floor[l["item"]], "before": before,
                          "after": stock[l["item"]], "belowFloor": stock[l["item"]] < floor[l["item"]]})
        c = count[a["supplierId"]]
        was = "{} of {}".format(*c)
        on_time = g.hours_between(committed[a["shipmentId"]], a["at"]) <= g.ON_TIME_HOURS
        c[0] += on_time
        c[1] += 1
        after_arrivals.append({"shipmentId": a["shipmentId"], "supplier": a["supplier"], "at": a["at"],
                               "parts": parts, "onTime": on_time, "supplierCount": [was, "{} of {}".format(*c)]})

    state = lambda s: sum(i["state"] == s for i in issues)
    missed_by = defaultdict(int)
    for m in missing:
        missed_by[m["supplier"]] += 1
    return {"asOf": day["asOf"], "clock": day["dayStarts"], "refusal": refusal, "callFirst": missing, "callFirstLate": late,
            "missingBySupplier": dict(sorted(missed_by.items())),
            "issues": {"answered": state("answered"), "handedToSam": state("handedToSam"),
                       "waiting": state("waiting"), "list": issues},
            "arrivals": after_arrivals}


def table(p):
    out = ["Dock door, {}: the judge's path.".format(p["clock"]), "", "Turning back a short label:"]
    for r in p["refusal"]:
        out.append("  {} {} {} {}, label {} ({} days): on paper {} of {}, usable {} of {} whatever Sam decides; "
                   "taken: {} more that cannot ship".format(r["shipmentId"][:8], r["supplier"], r["quantity"], r["name"],
                                                            r["labelDate"], r["daysLeft"], r["paper"], r["floor"],
                                                            r["usable"], r["floor"], r["expiringIfTaken"]))
        for o in r["otherOnTheWay"]:
            out.append("    also on the way: {} on {} {} ({}{})".format(
                o["quantity"], o["shipmentId"][:8], o["supplier"], o["status"],
                ", {} d".format(o["daysMissed"]) if o["daysMissed"] else ", due today" if o["promisedToday"] else ""))
    out += ["", "Whom to call first ({} missing):".format(len(p["callFirst"]))]
    for m in p["callFirst"]:
        c = m["covers"]
        what = "" if not c else "  {} {} of {}, brings {}: {} of {}{}".format(
            c["name"], c["usable"], c["floor"], c["quantity"], c["withThisTruck"], c["floor"],
            "  -> back above the floor" if c["closesGap"] else "")
        out.append("  {:>2}. {} {:<26} missed by {} d{}".format(m["rank"], m["shipmentId"][:8], m["supplier"],
                                                               m["daysMissed"], what))
        if c and "backAboveFloor" in c:
            out.append("      " + c["backAboveFloor"]["text"])
    out.append("  missing by supplier: " + ", ".join("{} {}".format(k, v) for k, v in p["missingBySupplier"].items()))
    i = p["issues"]
    out += ["", "The questions at {}: {} answered, {} handed to Sam, {} waiting.".format(
        p["clock"][11:16], i["answered"], i["handedToSam"], i["waiting"])]
    for x in i["list"]:
        out.append("  {} {:<26} asked {} ({:.0f} h ago): {}".format(
            x["shipmentId"][:8], x["supplier"], x["askedAt"][:16], x["hoursSinceAsked"],
            {"answered": "answered {} -> {}".format(x.get("answeredAt", "")[11:16], x.get("newDate")),
             "handedToSam": "handed to Sam {}".format(x.get("handedToSamAt", "")[:16]),
             "waiting": "answer due by {}".format(x.get("answerDueBy", "")[:16])}[x["state"]]))
    out += ["", "After each arrival:"]
    for a in p["arrivals"]:
        out.append("  {} {} {:<26} {} -> {}; {}".format(
            a["at"][11:16], a["shipmentId"][:8], a["supplier"], a["supplierCount"][0], a["supplierCount"][1],
            ", ".join("{} {} -> {} of {}{}".format(x["name"], x["before"], x["after"], x["floor"],
                                                   " (below)" if x["belowFloor"] else "") for x in a["parts"])))
    return "\n".join(out)


def main(argv):
    as_json, folder = False, None
    for a in argv:
        if a == "--json":
            as_json = True
        elif not a.startswith("-") and folder is None:
            folder = a
        else:
            sys.exit(__doc__)
    p = compute(folder or gate_numbers().dataset_dir(), read_gate("day.json"), read_gate("recorded-answers.json"))
    print(json.dumps(p, indent=1, ensure_ascii=True) if as_json else table(p))


if __name__ == "__main__":
    main(sys.argv[1:])
