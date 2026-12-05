"""The numbers of the dock door for a day, from the CSV files of the CrunchCo dataset, without IRIS.

Usage: python3 tests/gate_numbers.py [--json] [--as-of YYYY-MM-DD] [DATASET_DIR]
A short table by default, the whole result as JSON with --json. DATASET_DIR is the folder with the 17 CSV files
(default: DATA_DIR/dataset, else /opt/dock-door/dataset in the image, else dataset/ of the clone after
python3 tools/fetch_dataset.py .). asOf defaults to 2026-12-11, the day of the contest snapshot.

The rules:
- The day asOf includes its own deliveries, as the snapshot of 11 Dec does: a supply shipment is delivered on asOf
  when its DeliveryDate falls on asOf or earlier; it is in transit when it shipped by asOf and is not delivered.
- On time, as in task 1 (SupplyShipmentCube of SCO): delivered at most 8 hours after the committed delivery date.
  The supplier's count is "N of M": on time of delivered by asOf; the percentage is rounded up, as SCO shows it.
- The supplier's usual delay: the 80th percentile (nearest rank) of the days between the committed date and the
  delivery of its shipments delivered by asOf, at least 0.
- The window of a shipment in transit: from its committed date to the committed date plus its supplier's usual
  delay, whole days (every time in the data is 09:00, so the 8 hours of the on-time rule never move a day).
  On asOf it is in its window, has missed it (by asOf minus the last day of the window), or is due later.
  The promised date has passed when the committed date is before asOf.
- Usable stock, as in task 2: lots of productInventory.csv with a quantity above 0 that expire on or after
  asOf + 21 days, 00:00. Below the threshold: a part whose usable stock is under LowerThreshold of
  inventoryThresholds.csv for the same location (only parts come through the door; baskets have no lots).
  With it: what is on the way, all of it and the part on trucks whose window is open or missed.
- Soft goods: parts of products.csv with Category Cookies or Candy (cookies and candy canes in the contest text).
"""
import csv
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT_DAY = "2026-12-11"
ON_TIME_HOURS = 8
USUAL_DELAY_SHARE = (4, 5)  # the 80th percentile
MIN_DAYS = 21
SOFT_CATEGORIES = ("Cookies", "Candy")


def dataset_dir():
    data = os.environ.get("DATA_DIR") or ("/opt/dock-door" if os.path.isdir("/opt/dock-door/dataset") else ROOT)
    return os.path.join(data, "dataset")


def read_csv(folder, name):
    with open(os.path.join(folder, name), newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def day(ts):
    return date.fromisoformat(ts[:10])


def hours_between(start, end):
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 3600


def number(text):
    x = float(text)
    return int(x) if x == int(x) else x


def pct_up(part, whole):
    return -(-100 * part // whole) if whole else None


def nearest_rank(values, share):
    v = sorted(values)
    return v[math.ceil(len(v) * share[0] / share[1]) - 1]


def compute(folder, as_of=SNAPSHOT_DAY):
    """Every number of the dock door on asOf, as one dict (the JSON of --json)."""
    today = date.fromisoformat(as_of)
    suppliers = read_csv(folder, "suppliers.csv")
    shipments = read_csv(folder, "supplyShipments.csv")
    lines = read_csv(folder, "supplyShipmentLines.csv")
    products = {r["ID"]: r for r in read_csv(folder, "products.csv")}
    soft = sorted(p for p, r in products.items() if r["Type"] == "Part" and r["Category"] in SOFT_CATEGORIES)
    lines_of = defaultdict(list)
    for r in lines:
        lines_of[r["ShipmentId"]].append(r)

    delivered = [s for s in shipments if s["DeliveryDate"] and day(s["DeliveryDate"]) <= today]
    in_transit = [s for s in shipments if day(s["ShipDate"]) <= today
                  and not (s["DeliveryDate"] and day(s["DeliveryDate"]) <= today)]

    # suppliers: on-time count and usual delay from what they delivered by asOf
    delays, on_time = defaultdict(list), defaultdict(int)
    for s in delivered:
        delays[s["SupplierId"]].append((day(s["DeliveryDate"]) - day(s["CommittedDeliveryDate"])).days)
        on_time[s["SupplierId"]] += hours_between(s["CommittedDeliveryDate"], s["DeliveryDate"]) <= ON_TIME_HOURS
    usual = {sid: max(0, nearest_rank(v, USUAL_DELAY_SHARE)) for sid, v in delays.items()}
    supplier_rows, name_of = [], {}
    for r in suppliers:
        sid, n, ok = r["ID"], len(delays.get(r["ID"], [])), on_time.get(r["ID"], 0)
        name_of[sid] = r["Name"]
        supplier_rows.append({"id": sid, "name": r["Name"], "onTime": ok, "delivered": n,
                              "onTimeCount": "{} of {}".format(ok, n), "onTimePct": pct_up(ok, n),
                              "usualDelayDays": usual.get(sid)})

    # shipments in transit and their windows
    trucks = []
    for s in sorted(in_transit, key=lambda s: (s["CommittedDeliveryDate"], s["SupplierId"], s["ID"])):
        start = day(s["CommittedDeliveryDate"])
        end = start + timedelta(days=usual.get(s["SupplierId"], 0))
        status = "inWindow" if start <= today <= end else "missed" if end < today else "later"
        truck = {"shipmentId": s["ID"], "supplierId": s["SupplierId"], "supplier": name_of[s["SupplierId"]],
                 "promisedDate": start.isoformat(), "eta": s["ETA"][:10], "windowStart": start.isoformat(),
                 "windowEnd": end.isoformat(), "status": status, "promisedDatePassed": start < today,
                 "lines": [{"item": l["ProductId"], "name": products[l["ProductId"]]["Name"],
                            "quantity": number(l["Quantity"]), "soft": l["ProductId"] in soft}
                           for l in sorted(lines_of[s["ID"]], key=lambda l: int(l["lineNumber"]))]}
        if status == "missed":
            truck["daysMissed"] = (today - end).days
        if status == "later":
            truck["daysToWindow"] = (start - today).days
        trucks.append(truck)

    # usable stock against the lower threshold
    cutoff = "{} 00:00:00".format((today + timedelta(days=MIN_DAYS)).isoformat())
    usable = defaultdict(float)
    for r in read_csv(folder, "productInventory.csv"):
        if float(r["Quantity"]) > 0 and r["ExpirationDate"] >= cutoff:
            usable[(r["LocationId"], r["ProductId"])] += float(r["Quantity"])
    coming = defaultdict(list)
    for t in trucks:
        for l in t["lines"]:
            coming[l["item"]].append((t, l["quantity"]))
    below = []
    for r in read_csv(folder, "inventoryThresholds.csv"):
        if products[r["ProductId"]]["Type"] != "Part":
            continue  # baskets have no lots in productInventory.csv: they are assembled from parts, not delivered
        have, floor = number(usable[(r["LocationId"], r["ProductId"])]), number(r["LowerThreshold"])
        if have < floor:
            due = [(t, q) for t, q in coming[r["ProductId"]] if t["status"] != "later"]
            below.append({"item": r["ProductId"], "name": products[r["ProductId"]]["Name"], "location": r["LocationId"],
                          "usable": have, "lowerThreshold": floor,
                          "inTransit": sum(q for _, q in coming[r["ProductId"]]),
                          "dueByAsOf": sum(q for _, q in due), "dueByAsOfTrucks": len(due),
                          "trucks": [{"shipmentId": t["shipmentId"], "supplier": t["supplier"], "quantity": q,
                                      "status": t["status"], "windowStart": t["windowStart"],
                                      "windowEnd": t["windowEnd"]} for t, q in coming[r["ProductId"]]]})

    soft_lines = [(t, l) for t in trucks for l in t["lines"] if l["soft"]]
    soft_items = {}
    for t, l in soft_lines:
        e = soft_items.setdefault(l["item"], {"item": l["item"], "name": l["name"],
                                              "category": products[l["item"]]["Category"], "quantity": 0, "trucks": 0})
        e["quantity"] += l["quantity"]
        e["trucks"] += 1

    count = lambda status: sum(t["status"] == status for t in trucks)
    return {
        "asOf": today.isoformat(),
        "delivered": len(delivered),
        "deliveredOnTime": sum(on_time.values()),
        "inTransit": len(trucks),
        "inTransitLines": sum(len(t["lines"]) for t in trucks),
        "windows": {"inWindow": count("inWindow"), "missed": count("missed"), "later": count("later"),
                    "promisedDatePassed": sum(t["promisedDatePassed"] for t in trucks),
                    "promisedToday": sum(t["promisedDate"] == today.isoformat() for t in trucks)},
        "suppliers": supplier_rows,
        "belowThreshold": below,
        "softGoods": {"items": soft, "inTransit": [soft_items[i] for i in sorted(soft_items)],
                      "trucks": len({t["shipmentId"] for t, _ in soft_lines}), "lines": len(soft_lines),
                      "units": sum(l["quantity"] for _, l in soft_lines)},
        "trucks": trucks,
    }


def carries(t):
    return ", ".join("{} {}".format(l["quantity"], l["name"]) for l in t["lines"])


def table(n):
    out = ["Dock door on {}: {} shipments in transit ({} lines); {} delivered, {} of them on time (8 h rule)."
           .format(n["asOf"], n["inTransit"], n["inTransitLines"], n["delivered"], n["deliveredOnTime"]),
           "Windows: {inWindow} in their window today, {missed} missed their window, {later} due later; "
           "promised date passed: {promisedDatePassed}; promised for today: {promisedToday}.".format(**n["windows"]),
           "", "Suppliers (on time / delivered, usual delay = 80th percentile):"]
    for s in n["suppliers"]:
        out.append("  {:<28} {:>11}  {:>3} %  usual delay {} d".format(s["name"], s["onTimeCount"], s["onTimePct"],
                                                                     s["usualDelayDays"]))
    for status, title in (("inWindow", "In their window today"), ("missed", "Missed their window")):
        out += ["", title + ":"]
        for t in (t for t in n["trucks"] if t["status"] == status):
            out.append("  {} {:<26} window {} .. {}{}  {}".format(
                t["shipmentId"][:8], t["supplier"], t["windowStart"], t["windowEnd"],
                "  missed by {} d".format(t["daysMissed"]) if status == "missed" else "", carries(t)))
    out += ["", "Parts with usable stock below the lower threshold (task 2 rule), what is on the way:"]
    for b in n["belowThreshold"]:
        out.append("  {} {:<30} {:>4} / {:<4} in transit {} on {} trucks; window open or missed: {} on {} ({})".format(
            b["item"], b["name"], b["usable"], b["lowerThreshold"], b["inTransit"], len(b["trucks"]),
            b["dueByAsOf"], b["dueByAsOfTrucks"],
            ", ".join("{} {}".format(x["quantity"], x["status"]) for x in b["trucks"] if x["status"] != "later")))
    g = n["softGoods"]
    out += ["", "Soft goods in transit ({}): {} units on {} lines of {} trucks.".format(
        ", ".join(g["items"]), g["units"], g["lines"], g["trucks"])]
    for i in g["inTransit"]:
        out.append("  {} {:<30} {:<8} {:>6} on {} trucks".format(i["item"], i["name"], i["category"], i["quantity"],
                                                                 i["trucks"]))
    return "\n".join(out)


def main(argv):
    as_of, as_json, folder = SNAPSHOT_DAY, False, None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--json":
            as_json = True
        elif a == "--as-of" and args:
            as_of = args.pop(0)
        elif a.startswith("--as-of="):
            as_of = a.split("=", 1)[1]
        elif not a.startswith("-") and folder is None:
            folder = a
        else:
            sys.exit(__doc__)
    n = compute(folder or dataset_dir(), as_of)
    print(json.dumps(n, indent=1, ensure_ascii=True) if as_json else table(n))


if __name__ == "__main__":
    main(sys.argv[1:])
