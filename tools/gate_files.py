"""The files of data/gate/: the suppliers with their contacts and page tokens, the recorded supplier answers for
the trucks that missed their window, the numbers of the dock door for the day and the recorded day of the door.

Usage: python3 tools/gate_files.py [--as-of YYYY-MM-DD] [DATASET_DIR]
DATASET_DIR and asOf as in tests/gate_numbers.py (default: the contest snapshot, 2026-12-11). Writes
data/gate/suppliers.json, data/gate/recorded-answers.json, data/gate/numbers.json and data/gate/day.json. No random
draws: the same dataset, day, data/gate/salt.txt and data/weather/open-meteo-sample.json give the same files, byte
for byte.

- suppliers.json: the six suppliers of suppliers.csv, each with a placeholder contact (a department and an
  address at example.com, no real people) and the token of its supplier page: the first 32 hex digits of
  HMAC-SHA256 of the supplier name with the salt of data/gate/salt.txt as the key.
- recorded-answers.json: one answer for every truck that missed its window on asOf, by ANSWER_RULE.
- numbers.json: python3 tests/gate_numbers.py --json for the same day.
- day.json: the door's own records for asOf from DAY_STARTS: a supplier notice with label dates for every truck in
  transit (LABEL_RULE, one scenario line with a short label), the arrivals of the trucks promised for asOf with
  their hours, lot numbers, label dates and zones (ARRIVAL_RULE, ZONE_RULE), one lot put by the door in a damp hour
  and moved 20 minutes later, and the damp hours of the day from the sample forecast.
"""
import hashlib
import hmac
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, "data", "gate")
SALT = os.path.join(GATE, "salt.txt")
DEPARTMENT = "Shipping desk"
FIRST_ANSWER, STEP_MINUTES = time(6, 0), 30
ANSWER_RULE = ("On asOf the supplier of every truck that missed its window answers once, in the order the windows "
               "closed (the earliest first, then by shipment id), at 06:00 plus 30 minutes for each truck answered "
               "before it, with the new date asOf plus the supplier's usual delay, at least one day.")

# the recorded day of the door
FORECAST = os.path.join(ROOT, "data", "weather", "open-meteo-sample.json")
DAMP_RH = 90  # an hour is damp from this relative humidity, as in DockDoor.Humidity.Feed
DAY_STARTS = time(9, 0)
SCENARIO_LINE = ("a4d7b9fc", "PART001", 17)  # the one short label: truck, item, days from the promised day
FIRST_HOURS = {"a4d7b9fc": time(9, 20), "cbe56f78": time(9, 40)}  # arrival hours of two trucks, by id prefix
LATER_FROM, LATER_STEP = time(10, 20), 20  # the other trucks of the day: from 10:20, every 20 minutes
MOVE_AFTER = 20  # minutes from the lot put by the door to its move scan
ZONES = {"DOOR": "by the door, draughty", "DRY": "the dry room", "MAIN": "the main floor"}
LABEL_RULE = ("label date = promised day + the longest shelf life left among the lots of that item in stock on asOf "
              "(whole days; lots of productInventory.csv with a quantity above 0). One scenario line has a short "
              "label: Candy Canes on a4d7b9fc, 17 days.")
ARRIVAL_RULE = ("The trucks promised for asOf arrive on asOf: a4d7b9fc at 09:20, cbe56f78 at 09:40, the others from "
                "10:20 every 20 minutes in shipment id order. Every line is a lot: LOT-<asOf>-<first 8 digits of the "
                "shipment id>-<line number>, with the label date of the notice.")
ZONE_RULE = ("Soft goods (Cookies, Candy) go to the dry room, the forecast of the day being damp; the rest to the main "
             "floor. One exception: the first candy lot that arrives in a damp hour is put by the door and moved to "
             "the dry room 20 minutes later.")
QUESTION_RULE = ("The supplier of a truck that missed its window is asked at 17:00 of the day the window closed (its "
                 "last day, plus the 8 hours of the on-time rule); silent for more than 24 hours, the question goes to "
                 "Sam. The answers: data/gate/recorded-answers.json.")


def gate_numbers():
    spec = importlib.util.spec_from_file_location("gate_numbers", os.path.join(ROOT, "tests", "gate_numbers.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_salt(path=SALT):
    with open(path, encoding="ascii") as f:
        salt = f.read().strip()
    if not salt:
        raise SystemExit("{} is empty: put a salt into it (any text) and run again.".format(path))
    return salt


def token(salt, name):
    return hmac.new(salt.encode(), name.encode(), hashlib.sha256).hexdigest()[:32]


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def suppliers(numbers, salt):
    return {"tokens": "first 32 hex digits of HMAC-SHA256(key: data/gate/salt.txt, message: supplier name)",
            "suppliers": [{"id": s["id"], "name": s["name"],
                           "contact": {"department": DEPARTMENT, "email": "shipping.{}@example.com".format(slug(s["name"]))},
                           "token": token(salt, s["name"])} for s in numbers["suppliers"]]}


def recorded_answers(numbers):
    today = date.fromisoformat(numbers["asOf"])
    delay = {s["id"]: s["usualDelayDays"] or 0 for s in numbers["suppliers"]}
    missed = sorted((t for t in numbers["trucks"] if t["status"] == "missed"),
                    key=lambda t: (t["windowEnd"], t["shipmentId"]))
    start = datetime.combine(today, FIRST_ANSWER)
    answers = []
    for i, t in enumerate(missed):
        answers.append({"shipmentId": t["shipmentId"], "supplierId": t["supplierId"], "supplier": t["supplier"],
                        "from": "{}, {}".format(DEPARTMENT, t["supplier"]), "promisedDate": t["promisedDate"],
                        "windowEnd": t["windowEnd"], "daysMissed": t["daysMissed"],
                        "answeredAt": (start + timedelta(minutes=STEP_MINUTES * i)).strftime("%Y-%m-%d %H:%M:%S"),
                        "newDate": (today + timedelta(days=max(1, delay[t["supplierId"]]))).isoformat()})
    return {"asOf": numbers["asOf"], "rule": ANSWER_RULE, "answers": answers}


def damp_hours(path=FORECAST):
    """The damp hours of the door day: the first day of the sample forecast, which starts the storm at 10:00."""
    with open(path, encoding="utf-8") as f:
        hourly = json.load(f)["hourly"]
    first = hourly["time"][0][:10]
    return [t[11:] for t, rh in zip(hourly["time"], hourly["relative_humidity_2m"])
            if t.startswith(first) and rh is not None and rh >= DAMP_RH]


def shelf_life_left(g, folder, today):
    """{item: the longest shelf life left on asOf, in whole days, among its lots in stock}."""
    left = {}
    for r in g.read_csv(folder, "productInventory.csv"):
        if float(r["Quantity"]) > 0:
            days = (g.day(r["ExpirationDate"]) - today).days
            left[r["ProductId"]] = max(days, left.get(r["ProductId"], days))
    return left


def recorded_day(numbers, folder, forecast=FORECAST):
    g = gate_numbers()
    today = date.fromisoformat(numbers["asOf"])
    left = shelf_life_left(g, folder, today)
    category = {r["ID"]: r["Category"] for r in g.read_csv(folder, "products.csv")}
    line_numbers = {}
    for r in g.read_csv(folder, "supplyShipmentLines.csv"):
        line_numbers.setdefault(r["ShipmentId"], []).append(int(r["lineNumber"]))

    notices = []
    for t in numbers["trucks"]:
        promised = date.fromisoformat(t["promisedDate"])
        lines = []
        for n, l in zip(sorted(line_numbers[t["shipmentId"]]), t["lines"]):
            line = {"lineNumber": n, "item": l["item"], "name": l["name"], "quantity": l["quantity"],
                    "labelDate": (promised + timedelta(days=left[l["item"]])).isoformat()}
            if t["shipmentId"].startswith(SCENARIO_LINE[0]) and l["item"] == SCENARIO_LINE[1]:
                line["labelDate"] = (promised + timedelta(days=SCENARIO_LINE[2])).isoformat()
                line["scenario"] = True
            lines.append(line)
        notices.append({"shipmentId": t["shipmentId"], "supplierId": t["supplierId"], "supplier": t["supplier"],
                        "promisedDate": t["promisedDate"], "lines": lines})

    due = [x for x in notices if x["promisedDate"] == numbers["asOf"]]
    later = sorted((x for x in due if x["shipmentId"][:8] not in FIRST_HOURS), key=lambda x: x["shipmentId"])
    hours = {x["shipmentId"]: FIRST_HOURS[x["shipmentId"][:8]] for x in due if x["shipmentId"][:8] in FIRST_HOURS}
    for i, x in enumerate(later):
        hours[x["shipmentId"]] = (datetime.combine(today, LATER_FROM) + timedelta(minutes=LATER_STEP * i)).time()
    damp = damp_hours(forecast)
    arrivals, moves = [], []
    for x in sorted(due, key=lambda x: (hours[x["shipmentId"]], x["shipmentId"])):
        at = datetime.combine(today, hours[x["shipmentId"]])
        lots = []
        for l in x["lines"]:
            lot = {"lineNumber": l["lineNumber"], "item": l["item"], "name": l["name"], "quantity": l["quantity"],
                   "lotNumber": "LOT-{:%Y%m%d}-{}-{}".format(today, x["shipmentId"][:8], l["lineNumber"]),
                   "labelDate": l["labelDate"],
                   "zone": "DRY" if category[l["item"]] in g.SOFT_CATEGORIES else "MAIN"}
            if not moves and category[l["item"]] == "Candy" and at.strftime("%H:00") in damp:
                lot["zone"], lot["scenario"] = "DOOR", True
                moves.append({"at": (at + timedelta(minutes=MOVE_AFTER)).strftime("%Y-%m-%d %H:%M:%S"),
                              "shipmentId": x["shipmentId"], "lotNumber": lot["lotNumber"], "item": l["item"],
                              "name": l["name"], "from": "DOOR", "to": "DRY", "scenario": True})
            lots.append(lot)
        arrivals.append({"shipmentId": x["shipmentId"], "supplierId": x["supplierId"], "supplier": x["supplier"],
                         "at": at.strftime("%Y-%m-%d %H:%M:%S"), "lines": lots})

    return {"asOf": numbers["asOf"], "dayStarts": datetime.combine(today, DAY_STARTS).strftime("%Y-%m-%d %H:%M:%S"),
            "rules": {"labelDate": LABEL_RULE, "arrivals": ARRIVAL_RULE, "zones": ZONE_RULE,
                      "questions": QUESTION_RULE},
            "zones": ZONES,
            "dampHours": {"source": "data/weather/open-meteo-sample.json, its first day on asOf (sample forecast), "
                                    "relative humidity {}% or more".format(DAMP_RH), "hours": damp},
            "notices": notices, "arrivals": arrivals, "moves": moves}


def dump(obj):
    return (json.dumps(obj, indent=1, ensure_ascii=True) + "\n").encode("ascii")


def files(folder, as_of, salt):
    """{file name in data/gate/: bytes}."""
    numbers = gate_numbers().compute(folder, as_of)
    return {"suppliers.json": dump(suppliers(numbers, salt)),
            "recorded-answers.json": dump(recorded_answers(numbers)),
            "numbers.json": dump(numbers),
            "day.json": dump(recorded_day(numbers, folder))}


def main(argv):
    g = gate_numbers()
    as_of, folder, args = g.SNAPSHOT_DAY, None, list(argv)
    while args:
        a = args.pop(0)
        if a == "--as-of" and args:
            as_of = args.pop(0)
        elif a.startswith("--as-of="):
            as_of = a.split("=", 1)[1]
        elif not a.startswith("-") and folder is None:
            folder = a
        else:
            sys.exit(__doc__)
    for name, data in files(folder or g.dataset_dir(), as_of, read_salt()).items():
        with open(os.path.join(GATE, name), "wb") as f:
            f.write(data)
        print("data/gate/{}: {} bytes, sha256 {}".format(name, len(data), hashlib.sha256(data).hexdigest()))


if __name__ == "__main__":
    main(sys.argv[1:])
