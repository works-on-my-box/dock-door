"""Sam's "Start over" several times in a row (POST /api/dock-door/demo/start-over, as the gatekeeper of the online demo
calls it before it gives a seat to the next visitor): right after each answer the questions of the missing trucks in
GET /api/dock-door/door/today are those of the recorded day at 09:00, the same every time, however fast the supplier
process runs next to the replay of the day. A supplier who answered after his answer was due was silent until then:
his question went to Sam at the due time and the answer closed it later, so it keeps that time (handedToSamAt) - the
recorded day has seven such answers before 09:00. The expected rows come from tests/gate_day.py (the CSV files and
data/gate/, without IRIS).
SCO's own task runs the KPI issue step every minute, at second 0, and the start of the day reads the delivery windows:
it builds the cube of the KPI MissedWindows and runs its KPI issue step. One more start over is sent for that reading
to begin at second 0, with SCO's own step: the reading waits until second 5 (DockDoor.ScoMinute), and the questions
are the same. At the end, every KPI issue step the app has kept (GET /api/dock-door/day?kpiSteps=0: the readings of
the windows, also those of the supplier process in the SCO production, and the runs of the humidity feed) began
outside SCO's minute, and not while SCO's task (SC_MasterTask) ran or 2 s after it ended."""
import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import gate_numbers  # noqa: E402
from test_task3_humidity import second_of_minute, step_fault  # noqa: E402

API = "/api/dock-door/"
SAM = ("sam", os.environ.get("SAM_PASSWORD") or "dockdoor")
RUNS = 4
STATE = {"answered": "answered", "handedToSam": "with_sam", "waiting": "asked"}
# the reading of the windows waits outside SCO's own KPI issue step: up to 7 s by the clock (2 s before second 0, 5 s
# after), and up to 3 s more after the end of SCO's task
STEP_WAIT_S = 10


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

    def questions():
        _, d = t.call(API + "door/today", auth=SAM)
        return {m["shipmentId"]: ((m.get("process") or {}).get("state"), (m.get("process") or {}).get("askedAt"),
                                  (m.get("process") or {}).get("handedToSamAt"))
                for m in (d.get("missing", []) if isinstance(d, dict) else [])}

    rows, delays = [], []
    for i in range(RUNS):
        sent = time.time()
        status, s = t.call(API + "demo/start-over", method="POST", auth=SAM)
        step = (s.get("kpiStep") if isinstance(s, dict) else None) or {}
        if step.get("at") and step.get("waited") == 0:
            # the delay from sending a start over to its reading of the windows, when the reading did not wait
            delays.append((second_of_minute(step["at"]) - sent) % 60)
        got = questions()
        rows.append(got)
        t.check("start over {} of {}: 200 at 09:00, settled".format(i + 1, RUNS), (200, day["dayStarts"], True),
                (status, s.get("now"), s.get("settled")) if isinstance(s, dict) else (status, s))
        t.check_map("start over {} of {}: right after the answer, the {} questions as the recorded day has them at 09:00 "
                    "({} with Sam since the due time, {} answered after it, handed to Sam at the due time first)".format(
                        i + 1, RUNS, len(want), with_sam, answered_late), want, got)
    t.check("start over: the rows of the questions are the same after each of the {} times".format(RUNS), True,
            all(r == rows[0] for r in rows))

    # SCO's own task runs the KPI issue step every minute at second 0; a build of the cube of the windows or a KPI issue
    # step of the app at that moment closes the issues of missed trucks as no longer valid. A start over sent for its
    # reading of the windows to begin at second 0 waits until second 5 (up to a minute of waiting for the moment to send it)
    delay = sorted(delays)[len(delays) // 2] if delays else 1.0
    aim = (time.time() + delay) // 60 * 60 + 60.0 - delay
    if aim < time.time() + 1:
        aim += 60
    time.sleep(aim - time.time())
    status, s = t.call(API + "demo/start-over", method="POST", auth=SAM)
    step = (s.get("kpiStep") if isinstance(s, dict) else None) or {}
    got = questions()
    _, issues = t.call("/api/SC/scdata/v1/issues?triggerObjectId=MissedWindows")
    closed = [i.get("impactedObjectId") for i in (issues if isinstance(issues, list) else []) if i.get("resolutionType") == "noLongerValid"]
    s_at = second_of_minute(step["at"]) if step.get("at") else None
    t.check("start over sent for its reading of the windows to begin at second 0: 200 at 09:00, settled; the reading began "
            "after second 5; the same questions; no issue of a missed truck closed as no longer valid",
            (200, day["dayStarts"], True, "after second 5", True, []),
            ((status, s.get("now"), s.get("settled")) if isinstance(s, dict) else (status, s, None))
            + ("after second 5" if s_at is not None and 5 <= s_at < 58 else "at second {}".format(s_at), got == rows[0], closed))
    t.timing("start over sent for its reading of the windows to begin at second 0: the reading waited", step.get("waited"), STEP_WAIT_S)
    # SCO's task of that minute ends about a second after its start: by second 5 it has ended more than 2 s before, and
    # the reading does not wait for it (it would while the task runs longer)
    t.timing("start over sent for its reading of the windows to begin at second 0: the reading waited for SCO's task",
             step.get("taskWaited"), STEP_WAIT_S)

    # the company's rule of whom to call first goes back to floor with either start over: the next visitor of a seat of
    # the online demo does not get the rule of the one before
    rule = lambda: ((t.call(API + "door/today", auth=SAM)[1] or {}).get("rules") or {}).get("callFirst")
    back = []
    for path, auth in (("day/start-over", True), ("demo/start-over", SAM)):
        set_late = t.call(API + "door/rule", method="POST", auth=SAM, body={"callFirst": "late"})[0]
        was = rule()
        status = t.call(API + path, method="POST", auth=auth)[0]
        back.append((path, set_late, was, status, rule()))
    t.check("start over: the company's rule of whom to call first, set to late by Sam, is floor again after "
            "day/start-over and demo/start-over",
            [("day/start-over", 200, "late", 200, "floor"), ("demo/start-over", 200, "late", 200, "floor")], back)

    # every KPI issue step the app has kept: the readings of the windows (the start of the day, the supplier process in the
    # SCO production) and the runs of the humidity feed began outside SCO's minute
    _, d = t.call(API + "day?kpiSteps=0")
    steps = d.get("kpiSteps") if isinstance(d, dict) else None
    faults = [(x.get("kind"), step_fault(x.get("kind"), x)) for x in steps or []]
    t.check("every KPI issue step the app has kept ({} of them): the reading of the windows began outside SCO's minute "
            "(not from 58 s to 5 s), the cube builds of the humidity feed too (not from 56 s), and not while SCO's task "
            "ran or 2 s after it".format(len(steps or [])),
            (True, []), (bool(steps), [x for x in faults if x[1]]))
