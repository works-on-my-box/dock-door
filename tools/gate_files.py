"""The files of data/gate/: the suppliers with their contacts and page tokens, the recorded supplier answers for
the trucks that missed their window, and the numbers of the dock door for the day.

Usage: python3 tools/gate_files.py [--as-of YYYY-MM-DD] [DATASET_DIR]
DATASET_DIR and asOf as in tests/gate_numbers.py (default: the contest snapshot, 2026-12-11). Writes
data/gate/suppliers.json, data/gate/recorded-answers.json and data/gate/numbers.json. No random draws: the same
dataset, day and data/gate/salt.txt give the same files, byte for byte.

- suppliers.json: the six suppliers of suppliers.csv, each with a placeholder contact (a department and an
  address at example.com, no real people) and the token of its supplier page: the first 32 hex digits of
  HMAC-SHA256 of the supplier name with the salt of data/gate/salt.txt as the key.
- recorded-answers.json: one answer for every truck that missed its window on asOf, by ANSWER_RULE.
- numbers.json: python3 tests/gate_numbers.py --json for the same day.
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


def dump(obj):
    return (json.dumps(obj, indent=1, ensure_ascii=True) + "\n").encode("ascii")


def files(folder, as_of, salt):
    """{file name in data/gate/: bytes}."""
    numbers = gate_numbers().compute(folder, as_of)
    return {"suppliers.json": dump(suppliers(numbers, salt)),
            "recorded-answers.json": dump(recorded_answers(numbers)),
            "numbers.json": dump(numbers)}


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
