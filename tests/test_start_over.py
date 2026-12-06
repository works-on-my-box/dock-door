"""Sam's "Start over" several times in a row (POST /api/dock-door/demo/start-over, as the gatekeeper of the online demo
calls it before it gives a seat to the next visitor): right after each answer the questions of the missing trucks in
GET /api/dock-door/door/today are those of the recorded day at 09:00, the same every time, however fast the supplier
process runs next to the replay of the day. A supplier who answered after his answer was due was silent until then:
his question went to Sam at the due time and the answer closed it later, so it keeps that time (handedToSamAt) - the
recorded day has seven such answers before 09:00. The expected rows come from tests/gate_day.py (the CSV files and
data/gate/, without IRIS)."""
import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import gate_numbers  # noqa: E402

API = "/api/dock-door/"
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
RUNS = 4
STATE = {"answered": "answered", "handedToSam": "with_sam", "waiting": "asked"}


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tests", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def minute(ts):
    """'2026-12-11 09:00:00' or a datetime as the page gives a time, '2026-12-11T09:00'."""
    return str(ts).replace(" ", "T")[:16]


def run(t):
    with open(os.path.join(ROOT, "data", "gate", "day.json")) as f:
        day = json.load(f)
    with open(os.path.join(ROOT, "data", "gate", "recorded-answers.json")) as f:
        answers = json.load(f)
    if t.as_of != day["asOf"]:
        print("note: start over is the day of the door's records, {}; the app's asOf is {}".format(day["asOf"], t.as_of))
        return
    gd = load("gate_day")
    p = gd.compute(gate_numbers.dataset_dir(), day, answers)
    want = {}
    for x in p["issues"]["list"]:
        due = datetime.fromisoformat(x["askedAt"]) + timedelta(hours=gd.SILENT_HOURS)
        late = x["state"] == "answered" and datetime.fromisoformat(x["answeredAt"]) > due
        want[x["shipmentId"]] = (STATE[x["state"]], minute(x["askedAt"]), minute(due) if x["state"] == "handedToSam" or late else None)
    answered_late = sum(1 for v in want.values() if v[0] == "answered" and v[2])
    with_sam = sum(1 for v in want.values() if v[0] == "with_sam")

    rows = []
    for i in range(RUNS):
        status, s = t.call(API + "demo/start-over", method="POST", auth=SAM)
        _, d = t.call(API + "door/today", auth=SAM)
        got = {m["shipmentId"]: ((m.get("process") or {}).get("state"), (m.get("process") or {}).get("askedAt"),
                                 (m.get("process") or {}).get("handedToSamAt"))
               for m in (d.get("missing", []) if isinstance(d, dict) else [])}
        rows.append(got)
        t.check("start over {} of {}: 200 at 09:00, settled".format(i + 1, RUNS), (200, day["dayStarts"], True),
                (status, s.get("now"), s.get("settled")) if isinstance(s, dict) else (status, s))
        t.check_map("start over {} of {}: right after the answer, the {} questions as the recorded day has them at 09:00 "
                    "({} with Sam since the due time, {} answered after it, handed to Sam at the due time first)".format(
                        i + 1, RUNS, len(want), with_sam, answered_late), want, got)
    t.check("start over: the rows of the questions are the same after each of the {} times".format(RUNS), True,
            all(r == rows[0] for r in rows))
