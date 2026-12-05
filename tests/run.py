"""Runs every tests/test_*.py (in name order) against the running app; ./test.sh starts it.

A test file defines run(t) and reports each check with t.check or t.check_map:
  t.csv(name)        rows of <name> as dicts, from the dataset the app loaded: dataset/ (the contest snapshot of Friday
                     11 Dec) in the folder DATA (in ./test.sh: the copy the setup made in the image)
  t.as_of            the app's asOf, YYYY-MM-DD: 2026-12-11, the day of the snapshot
  t.get(path)        JSON answer of GET <app><path> (user superuser, password SYS)
  t.call(path, auth=True, method="GET", body=None)   (HTTP status, JSON answer or text) of <method> <app><path>,
                     errors included; auth: True superuser, False no login, or (user, password); body: sent as JSON
  t.check(name, expected, got)
  t.check_map(name, expected, got)   two dicts; a failure names the first keys that differ
  t.timing(name, seconds, budget)    a time apart from the result it belongs to: seconds measured (None: it never came)
                     against its budget for a four-core machine
Every check prints "ok: <name>" or "FAIL: <name>: expected ..., got ...". A time prints "time: <name>: 3.1 s (budget
10 s)", or over its budget "slow: <name>: 12.4 s (budget 10 s)": not a failure - the result of the same step is its own
check - unless STRICT_TIMING=1, which makes every time a check ("FAIL: <name>: 12.4 s, budget 10 s").
The last line: "N ok, F failed, K slow". The exit code is 0 only when no check failed. Arguments: names of test files
to run (default: all).
"""
import base64
import csv
import glob
import importlib.util
import json
import os
import sys
import traceback
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the folder with the CSV files of the dataset (dataset/): DATA_DIR, else the copy the setup made in the image
# (/opt/dock-door, where ./test.sh runs), else the clone (after python3 tools/fetch_dataset.py .)
DATA = os.environ.get("DATA_DIR") or ("/opt/dock-door" if os.path.isdir("/opt/dock-door/dataset") else ROOT)
# the web gateway of the compose project; README checks use the same paths on http://localhost:52775
APP = os.environ.get("APP_URL", "http://webgateway")
AUTH = "Basic " + base64.b64encode(b"superuser:SYS").decode()
FOLDERS = {"snapshot": "dataset"}
# the times of the checks are budgets for a four-core machine: over a budget a time is "slow", a failure only with this
STRICT_TIMING = os.environ.get("STRICT_TIMING", "") not in ("", "0")


class Checks:
    def __init__(self):
        self.ok = 0
        self.failed = 0
        self.slow = 0
        self._loaded = None

    def loaded(self):
        """(folder, asOf) of the dataset the app loaded, from GET /api/dock-door/dashboard."""
        if self._loaded is None:
            d = self.get("/api/dock-door/dashboard")
            self._loaded = (FOLDERS[d["dataset"]], d["asOf"])
        return self._loaded

    @property
    def as_of(self):
        return self.loaded()[1]

    def csv(self, name):
        with open(os.path.join(DATA, self.loaded()[0], name), newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def get(self, path):
        req = urllib.request.Request(APP + path, headers={"Authorization": AUTH})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def call(self, path, auth=True, method="GET", body=None):
        headers = {}
        if auth:
            headers["Authorization"] = AUTH if auth is True else "Basic " + base64.b64encode(":".join(auth).encode()).decode()
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        req = urllib.request.Request(APP + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode(errors="replace")

    def check(self, name, expected, got):
        if expected == got:
            self.ok += 1
            print("ok: " + name)
        else:
            self.failed += 1
            print("FAIL: {}: expected {!r}, got {!r}".format(name, expected, got))

    def check_map(self, name, expected, got):
        keys = sorted(set(expected) | set(got), key=str)
        diff = [k for k in keys if expected.get(k) != got.get(k)]
        if not diff:
            self.ok += 1
            print("ok: {} ({} keys)".format(name, len(keys)))
        else:
            self.failed += 1
            shown = "; ".join("{}: expected {!r}, got {!r}".format(k, expected.get(k), got.get(k)) for k in diff[:3])
            print("FAIL: {}: {} of {} keys differ, e.g. {}".format(name, len(diff), len(keys), shown))

    def timing(self, name, seconds, budget):
        took = "never" if seconds is None else "{:.2f} s".format(seconds)
        if seconds is not None and seconds <= budget:
            print("time: {}: {} (budget {:g} s)".format(name, took, budget))
        elif STRICT_TIMING:
            self.failed += 1
            print("FAIL: {}: {}, budget {:g} s".format(name, took, budget))
        else:
            self.slow += 1
            print("slow: {}: {} (budget {:g} s)".format(name, took, budget))


def main(names):
    files = sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))
    if names:
        files = [f for f in files if os.path.basename(f) in names or os.path.basename(f)[:-3] in names]
    t = Checks()
    for path in files:
        spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], path)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
            module.run(t)
        except Exception as e:
            t.failed += 1
            unreachable = isinstance(e, OSError) and not isinstance(e, urllib.error.HTTPError)
            hint = " (is the app running? ./setup.sh)" if unreachable else ""
            if isinstance(e, urllib.error.HTTPError):
                hint = " " + e.read().decode(errors="replace")[:300]
            print("FAIL: {}: stopped with {}: {}{}".format(os.path.basename(path), type(e).__name__, e, hint))
            if not unreachable:
                traceback.print_exc(limit=2, file=sys.stdout)
    print("{} ok, {} failed, {} slow{}{}".format(t.ok, t.failed, t.slow, " (STRICT_TIMING)" if STRICT_TIMING else "",
                                                 ", dataset {}/ (asOf {})".format(*t._loaded) if t._loaded else ""))
    return 0 if t.failed == 0 and t.ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
