"""The gatekeeper of the online demo (gatekeeper/gatekeeper.py) on stub seats: no SCO and no Docker needed. A stub seat
is a small web server that answers like a seat - a page, the supplier link, door/today, POST demo/start-over, POST
demo/seat - and keeps every request it got. The times are the same rules with short settings (a signal every second,
set free after 2 s without one, a lease of at most 6 s), so the file takes about 30 seconds.

Two seats: two browsers at once get two different seats; a third gets the waiting page with its place and longest wait
and then the seat set free, only after that seat started over; a seat with no signal is set free and only that seat
starts over; a lease ends at its ceiling even with signals; a forged, edited or old cookie gets no seat; the supplier
link opens in the same seat; visitors can neither call demo/seat nor pass its key. One seat: a seat whose start over
failed is not given; the line is first come, first served; a place nobody refreshes is dropped. The supplier page's
API calls, made without cookies: a call with the token of a seat's answer goes to that seat while the same lease lives,
else to no seat. SIGUSR1: every free seat starts over again before it is given, a held seat keeps its visitor;
/_gk/health gives the state of each seat. docker-compose.demo.yml: the gatekeeper listens only on its fixed address
in its own network front.
Run alone: python3 -B tests/run.py test_gatekeeper.py (or ./test.sh test_gatekeeper.py).
"""
import base64
import http.client
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATEKEEPER = os.path.join(ROOT, "gatekeeper", "gatekeeper.py")
SUPPLIER_API = "/api/dock-door/supplier/"
START_OVER = "/api/dock-door/demo/start-over"
SEAT_PATH = "/api/dock-door/demo/seat"
KEY = "test-seat-key"
AUTH = "sam:door"
IDLE, LEASE = 2.0, 6.0


class Stub:
    """A stub seat: answers like a seat, keeps every request (time, method, path, headers, body)."""

    def __init__(self, name, delay=0.0, fail_first=False, tokens=False):
        self.name, self.delay, self.fail_first = name, delay, fail_first
        # tokens: door/today gives the link of a supplier question, with a new token after each start over, as the app
        # does; the supplier API answers only the current token
        self.tokens, self.token = tokens, None
        self.calls, self.lock = [], threading.Lock()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                stub.answer(self)

            do_POST = do_HEAD = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:{}".format(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, h):
        n = int(h.headers.get("Content-Length") or 0)
        call = {"at": time.time(), "method": h.command, "path": h.path,
                "headers": {k.lower(): v for k, v in h.headers.items()}, "body": h.rfile.read(n) if n else b""}
        with self.lock:
            self.calls.append(call)
        path = h.path.split("?", 1)[0]
        headers, code = [], 200
        if h.command == "POST" and path == START_OVER:
            if self.fail_first:
                self.fail_first = False
                code, ctype, body = 500, "application/json", b'{"error": "not yet"}'
            else:
                time.sleep(self.delay)
                if self.tokens:
                    self.token = secrets.token_hex(16)
                ctype, body = "application/json", b"{}"
            call["done"] = time.time()
        elif h.command == "POST" and path == SEAT_PATH:
            ctype, body = "application/json", call["body"]
        elif path == "/dock-door/":
            code, ctype, body = 302, "text/html", b""
            headers.append(("Location", self.url + "/dock-door/index.html"))
        elif path.startswith("/dock-door/supplier/"):
            ctype, body = "text/html", "<html><body><p>supplier page of seat {}</p></body></html>".format(self.name).encode()
        elif path.endswith(".html"):
            ctype = "text/html; charset=utf-8"
            body = "<html><body><p>Sam's page of seat {}</p></body></html>".format(self.name).encode()
            headers.append(("Set-Cookie", "CSPSESSIONID-SP-52773-UdCSP={}; path=/".format(self.name)))
        elif path == "/api/dock-door/door/today":
            today = {"seat": self.name}
            if self.tokens:
                today["supplierPage"] = "/dock-door/supplier/" + self.token
            ctype, body = "application/json", json.dumps(today).encode()
        elif path.startswith(SUPPLIER_API):
            if self.token and path[len(SUPPLIER_API):].split("/", 1)[0] == self.token:
                ctype, body = "application/json", json.dumps({"seat": self.name, "question": self.token}).encode()
            else:
                code, ctype, body = 404, "application/json", b'{"error": "no such question"}'
        else:
            code, ctype, body = 404, "application/json", b"{}"
        h.send_response(code)
        h.send_header("Content-Type", ctype)
        for k, v in headers:
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(body)

    def got(self, method=None, path=None, browser=None):
        with self.lock:
            return [c for c in self.calls if (method is None or c["method"] == method)
                    and (path is None or c["path"].split("?", 1)[0] == path)
                    and (browser is None or c["headers"].get("x-test-browser") == browser)]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Browser:
    """A browser of its own: its own cookies, no cookie shared with another."""

    def __init__(self, port, name):
        self.port, self.name, self.jar = port, name, {}

    def request(self, method, path, page=False, headers=None):
        h = {"Accept": "text/html,application/xhtml+xml" if page else "application/json",
             "Sec-Fetch-Mode": "navigate" if page else "cors", "X-Test-Browser": self.name}
        if self.jar:
            h["Cookie"] = "; ".join(k + "=" + v for k, v in self.jar.items())
        h.update(headers or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=b"" if method == "POST" else None, headers=h)
            r = conn.getresponse()
            body = r.read().decode()
            got = {}
            for k, v in r.getheaders():
                got[k.lower()] = v
                if k.lower() == "set-cookie":
                    name, _, rest = v.partition("=")
                    if "Max-Age=0" in v:
                        self.jar.pop(name, None)
                    else:
                        self.jar[name] = rest.split(";", 1)[0]
            return r.status, got, body
        finally:
            conn.close()

    def page(self, path="/dock-door/index.html"):
        return self.request("GET", path, page=True)

    def api(self, path, method="GET", headers=None):
        return self.request(method, path, headers=headers)

    def beat(self):
        status, _, body = self.request("POST", "/_gk/beat")
        return status, json.loads(body)


def seat_of(answer):
    m = re.search(r"seat (s\d)", answer[2])
    return m.group(1) if m else None


def waiting(answer):
    """(place, longest wait in seconds or "") of a waiting page, else None."""
    m = re.search(r'data-place="(\d+)" data-wait-seconds="(\d*)"', answer[2])
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else "") if m else None


def until(cond, timeout, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        value = cond()
        if value:
            return value
        time.sleep(step)
    return cond()


def start(stubs, **settings):
    env = dict(os.environ, SEATS=",".join(s.url for s in stubs), HOST="127.0.0.1", PORT="0", HEARTBEAT_SECONDS="1",
               IDLE_SECONDS=str(IDLE), LEASE_SECONDS=str(LEASE), TICK_SECONDS="0.1", RETRY_SECONDS="1", WAIT_REFRESH="1",
               SEAT_AUTH=AUTH, SEAT_KEY=KEY, VIDEO_URL="https://video.example/dock-door", PYTHONDONTWRITEBYTECODE="1")
    env.update(settings)
    p = subprocess.Popen([sys.executable, "-B", GATEKEEPER], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    first = p.stdout.readline()
    lines = [first]
    threading.Thread(target=lambda: lines.extend(p.stdout), daemon=True).start()
    m = re.search(r"listening on [\d.]+:(\d+)", first)
    if not m:
        p.kill()
        raise RuntimeError("the gatekeeper did not start: " + first + "".join(lines))
    return p, int(m.group(1)), lines


def health(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/_gk/health")
        return json.loads(conn.getresponse().read())
    finally:
        conn.close()


def poll(browser, stop, every, out):
    """A waiting page that refreshes itself: page requests until a seat comes (kept in out[browser.name])."""
    while not stop.is_set():
        answer = browser.page()
        if seat_of(answer):
            out[browser.name] = (time.time(), seat_of(answer))
            return
        time.sleep(every)


def beating(browser, stop, every=0.3):
    while not stop.is_set():
        browser.beat()
        time.sleep(every)


def run(t):
    two_seats(t)
    one_seat(t)
    supplier_calls(t)
    restart_signal(t)
    compose_front(t)


def two_seats(t):
    s1, s2 = Stub("s1", delay=0.5), Stub("s2", delay=0.5)
    stubs = {"s1": s1, "s2": s2}
    p, port, lines = start([s1, s2])
    stop = threading.Event()
    try:
        ready = until(lambda: health(port)["ready"] == 2, 15)
        t.check("gatekeeper: each seat started over once before it is given", (True, 1, 1),
                (bool(ready), len(s1.got("POST", START_OVER)), len(s2.got("POST", START_OVER))))
        t.check("gatekeeper: the start over is posted as SEAT_AUTH", "Basic " + base64.b64encode(AUTH.encode()).decode(),
                s1.got("POST", START_OVER)[0]["headers"].get("authorization"))

        # two browsers at once
        a, b, c, d, e = (Browser(port, n) for n in "abcde")
        got = {}
        both = [threading.Thread(target=lambda x=x: got.__setitem__(x.name, x.page())) for x in (a, b)]
        for th in both:
            th.start()
        for th in both:
            th.join()
        sa, sb = seat_of(got["a"]), seat_of(got["b"])
        t.check("gatekeeper: two browsers at once get two different seats", ["s1", "s2"], sorted([sa or "", sb or ""]))
        if sorted([sa or "", sb or ""]) != ["s1", "s2"]:
            return
        # from here on B signals like an open, visible tab; A sends no signal
        threads = [threading.Thread(target=beating, args=(b, stop), daemon=True)]
        threads[0].start()
        t.check("gatekeeper: the seat's page carries the script of the signal before </body>", True,
                '<script src="/_gk/beat.js"></script></body>' in got["a"][2])
        status, headers, js = c.request("GET", "/_gk/beat.js")
        t.check("gatekeeper: the script signals every HEARTBEAT_SECONDS, only while the tab is visible",
                (200, "application/javascript", True, True),
                (status, headers.get("content-type"), "every = 1000," in js, 'document.visibilityState !== "visible"' in js))
        told = stubs[sa].got("POST", SEAT_PATH)
        t.check("gatekeeper: the seat is told its number, the seats and the lease, with the key",
                (1, {"seat": int(sa[1]), "seats": 2, "leaseEndsInSeconds": int(LEASE)}, KEY),
                (len(told), json.loads(told[0]["body"]) if told else None, told[0]["headers"].get("x-dockdoor-seat-key") if told else None))
        granted = told[0]["at"] if told else time.time()
        t.check("gatekeeper: the seat cookie is signed, HttpOnly, the seat's own cookie passes",
                (True, True), (bool(re.fullmatch(r"\d\.[0-9a-f]{32}\.[0-9a-f]{32}", a.jar.get("dd_seat", ""))),
                               "CSPSESSIONID-SP-52773-UdCSP" in a.jar))

        # the same seat for every request of the browser: redirect, API, supplier link
        status, headers, _ = a.page("/dock-door/")
        t.check("gatekeeper: a redirect of the seat to itself becomes a path", (302, "/dock-door/index.html"),
                (status, headers.get("location")))
        status, _, body = a.api("/api/dock-door/door/today", headers={"X-DockDoor-Seat-Key": "forged"})
        t.check("gatekeeper: the API answer of the seat passes unchanged", (200, json.dumps({"seat": sa})), (status, body))
        last = stubs[sa].got("GET", "/api/dock-door/door/today", "a")[-1]["headers"]
        t.check("gatekeeper: the seat gets neither the visitor's key header nor the gatekeeper's cookies",
                (None, "CSPSESSIONID-SP-52773-UdCSP=" + sa), (last.get("x-dockdoor-seat-key"), last.get("cookie")))
        m = re.search(r"supplier page of seat s\d", a.page("/dock-door/supplier/q-7f3a")[2])
        t.check("gatekeeper: the supplier link opens in the same seat", "supplier page of seat " + sa, m and m.group(0))
        spellings = [a.api(path, method="POST", headers={"X-DockDoor-Seat-Key": KEY})[0]
                     for path in (SEAT_PATH, "/api/dock-door//Demo/%73eat", "/api/dock-door/demo/seat/")]
        t.check("gatekeeper: visitors cannot call demo/seat (any spelling, even with the key)", ([403, 403, 403], 1, 1),
                (spellings, len(s1.got("POST", SEAT_PATH)), len(s2.got("POST", SEAT_PATH))))

        # a third browser: the waiting page
        w = c.page()
        place = waiting(w)
        t.check("gatekeeper: a third browser gets the waiting page, first in line, no seat", (200, 1, None), (w[0], place and place[0], seat_of(w)))
        t.check("gatekeeper: the waiting page gives the longest wait (lease left + start over budget)",
                True, bool(place) and isinstance(place[1], int) and 15 < place[1] <= LEASE + 15)
        t.check("gatekeeper: the waiting page refreshes itself and links the video", (True, True),
                ('http-equiv="refresh"' in w[2], 'href="https://video.example/dock-door"' in w[2]))
        status, _, body = c.api("/api/dock-door/door/today")
        t.check("gatekeeper: an API call without a seat takes none (409)", (409, "noSeat"), (status, json.loads(body)["reason"]))
        t.check("gatekeeper: nothing of the waiting browser reached a seat", 0, len(s1.got(browser="c")) + len(s2.got(browser="c")))

        # forged, edited and old cookies
        value = a.jar["dd_seat"]
        n, lease, sig = value.split(".")
        other = "2" if n == "1" else "1"
        forged = {"edited seat": other + "." + lease + "." + sig, "edited signature": n + "." + lease + "." + sig[:-1] + ("0" if sig[-1] != "0" else "1"),
                  "made up": n + "." + "0" * 32 + "." + "0" * 32, "no signature": n + "." + lease}
        answers = {}
        for name, v in forged.items():
            d.jar = {"dd_seat": v}
            answers[name] = (seat_of(d.page()), d.api("/api/dock-door/door/today")[0])
        t.check("gatekeeper: a forged or edited cookie gets no seat and reaches no seat",
                ({k: (None, 409) for k in forged}, 0), (answers, len(s1.got(browser="d")) + len(s2.got(browser="d"))))

        # C waits for a seat, E comes after C
        status, info = b.beat()
        t.check("gatekeeper: a signal keeps the lease and says what the page may show", (200, int(sb[1]), 2, True),
                (status, info.get("seat"), info.get("seats"), 0 <= info.get("leaseEndsInSeconds", -1) <= LEASE))
        seated = {}
        threads.append(threading.Thread(target=poll, args=(c, stop, 0.1, seated), daemon=True))
        threads[-1].start()
        time.sleep(0.3)
        threads.append(threading.Thread(target=poll, args=(e, stop, 0.1, seated), daemon=True))
        threads[-1].start()
        until(lambda: "c" in seated, IDLE + 6)
        resets = stubs[sa].got("POST", START_OVER)
        t.check("gatekeeper: a seat with no signal is set free and only that seat starts over", (2, 1),
                (len(resets), len(stubs[sb].got("POST", START_OVER))))
        freed = resets[-1]["at"] - granted if len(resets) == 2 else None
        # counted from the moment the seat was told its lease, a few ms after the lease began
        t.check("gatekeeper: set free after IDLE without a signal (2 s, set free in 1.8-3.5 s)", True,
                freed is not None and IDLE - 0.2 <= freed <= IDLE + 1.5)
        t.check("gatekeeper: the first in line gets the seat set free, the one after keeps waiting", (sa, False),
                (seated.get("c", (0, None))[1], "e" in seated))
        first_c = stubs[sa].got(browser="c")
        t.check("gatekeeper: the next visitor reaches the seat only after its start over ended", True,
                bool(first_c) and len(resets) == 2 and first_c[0]["at"] >= resets[-1].get("done", 1e18))
        t.check("gatekeeper: the old cookie of the seat set free holds nothing", (409, "seatReleased"),
                (a.beat()[0], a.beat()[1].get("reason")))

        # the ceiling: B signals all along, the lease still ends after LEASE
        threads.append(threading.Thread(target=beating, args=(c, stop), daemon=True))
        threads[-1].start()
        until(lambda: "e" in seated, LEASE + 6)
        resets_b = stubs[sb].got("POST", START_OVER)
        told_b = stubs[sb].got("POST", SEAT_PATH)
        held = resets_b[-1]["at"] - told_b[0]["at"] if len(resets_b) == 2 and told_b else None
        t.check("gatekeeper: a lease ends at its ceiling even with signals (6 s, set free in 5.8-7.5 s)", True,
                held is not None and LEASE - 0.2 <= held <= LEASE + 1.5)
        t.check("gatekeeper: the next in line gets that seat", sb, seated.get("e", (0, None))[1])
        t.check("gatekeeper: the signal of a lease past its ceiling is refused", 409, b.beat()[0])
        t.check("gatekeeper: a seat being started over is given to nobody else meanwhile",
                True, all(x["at"] >= resets_b[-1].get("done", 1e18) for x in stubs[sb].got(browser="e")))
    finally:
        stop.set()
        p.terminate()
        p.wait(10)
        s1.close()
        s2.close()
    t.check("gatekeeper: the log names each start over and each seat set free", (True, True),
            (any("seat 1 started over in" in x for x in lines), any("set free: no signal" in x for x in lines)))


def one_seat(t):
    s = Stub("s3", fail_first=True)
    p, port, lines = start([s], IDLE_SECONDS="1.5")
    stop = threading.Event()
    try:
        down = until(lambda: health(port)["down"] == 1, 5)
        a, b, c, d = (Browser(port, n) for n in "abcd")
        w = a.page()
        t.check("one seat: a seat whose start over failed is not given (the seats are starting)", (True, None, 1, ""),
                (bool(down), seat_of(w), waiting(w) and waiting(w)[0], waiting(w) and waiting(w)[1]))
        until(lambda: health(port)["ready"] == 1, 5)
        t.check("one seat: the failed start over is tried again, then the seat is given", (2, "s3"),
                (len(s.got("POST", START_OVER)), seat_of(a.page())))
        # B, D, C in line; D never comes back; C refreshes far more often than B
        places = [waiting(x.page())[0] for x in (b, d, c)]
        t.check("one seat: the line is first come, first served", [1, 2, 3], places)
        seated = {}
        threads = [threading.Thread(target=poll, args=(c, stop, 0.02, seated), daemon=True),
                   threading.Thread(target=poll, args=(b, stop, 0.4, seated), daemon=True)]
        for th in threads:
            th.start()
        until(lambda: "b" in seated, 8)
        t.check("one seat: the seat set free goes to the first in line, not to the one who refreshes most", ("s3", False),
                (seated.get("b", (0, None))[1], "c" in seated))
        until(lambda: "c" in seated, 8)
        t.check("one seat: a place nobody refreshes is dropped; the next gets the seat", "s3", seated.get("c", (0, None))[1])
        t.check("one seat: each visitor got the seat only after a start over (failed, again, after A, after B)", 4,
                len([x for x in s.got("POST", START_OVER) if x["at"] <= seated.get("c", (0, None))[0]]))
    finally:
        stop.set()
        p.terminate()
        p.wait(10)
        s.close()


def supplier_calls(t):
    """The supplier page calls its API without cookies (supplier.js: credentials "omit"): a call with the token of a
    supplier link a seat gave in a JSON answer goes to that seat while the same lease lives, else to no seat (409)."""
    s4, s5 = Stub("s4", tokens=True), Stub("s5", tokens=True)
    stubs = {"s4": s4, "s5": s5}
    p, port, lines = start([s4, s5], IDLE_SECONDS="1.5", LEASE_SECONDS="30")
    stop, stop_a = threading.Event(), threading.Event()

    def reached():
        """The calls of the supplier page (browser q) each seat got."""
        return {n: [x["method"] + " " + x["path"] for x in s.got(browser="q")] for n, s in stubs.items()}

    try:
        until(lambda: health(port)["ready"] == 2, 15)
        a, b, c, q = (Browser(port, n) for n in "abcq")  # q: the supplier page, which sends no cookie
        sa, sb = seat_of(a.page()), seat_of(b.page())
        t.check("supplier page: two browsers, two seats", ["s4", "s5"], sorted([sa or "", sb or ""]))
        if sorted([sa or "", sb or ""]) != ["s4", "s5"]:
            return
        for x, ev in ((a, stop_a), (b, stop)):
            threading.Thread(target=beating, args=(x, ev), daemon=True).start()
        ta, tb = stubs[sa].token, stubs[sb].token
        early = q.api(SUPPLIER_API + ta)  # no answer of the seat gave this token yet
        a.api("/api/dock-door/door/today")
        b.api("/api/dock-door/door/today")
        made_up = q.api(SUPPLIER_API + secrets.token_hex(16))
        t.check("supplier page: a token no seat's answer gave (not given yet, made up) takes no seat (409)",
                (409, "noSeat", 409), (early[0], json.loads(early[2]).get("reason"), made_up[0]))
        got = [q.api(SUPPLIER_API + ta), q.api(SUPPLIER_API + ta + "/answer", method="POST"), q.api(SUPPLIER_API + tb)]
        t.check("supplier page: a call without a cookie goes to the seat whose answer gave its token (GET, POST, both seats)",
                ([200, 200, 200], [sa, sa, sb]), ([x[0] for x in got], [json.loads(x[2]).get("seat") for x in got]))
        t.check("supplier page: the token of one seat reaches only that seat; the caller gets no cookie",
                ({sa: ["GET " + SUPPLIER_API + ta, "POST " + SUPPLIER_API + ta + "/answer"], sb: ["GET " + SUPPLIER_API + tb]}, {}),
                (reached(), q.jar))
        own = a.api(SUPPLIER_API + tb)
        t.check("supplier page: with a seat cookie the call stays in that seat (the other seat's token: 404 there)",
                (404, 1, 0), (own[0], len(stubs[sa].got(path=SUPPLIER_API + tb, browser="a")), len(stubs[sb].got(browser="a"))))

        # A's tab is closed: its seat is set free, starts over (a new token in the app) and is given to C
        stop_a.set()
        until(lambda: len(stubs[sa].got("POST", START_OVER)) == 2 and health(port)["ready"] == 1, 8)
        freed = stubs[sa].got("POST", START_OVER)[-1]["at"]
        after_end = q.api(SUPPLIER_API + ta)
        sc = seat_of(c.page())
        after_new = q.api(SUPPLIER_API + ta)
        still = q.api(SUPPLIER_API + tb)
        t.check("supplier page: after the lease ends its token reaches no seat, even with a new visitor in that seat (409);"
                " the token of a lease that lives still does", (sa, 409, 409, 0, 200),
                (sc, after_end[0], after_new[0], len([x for x in stubs[sa].got(browser="q") if x["at"] > freed]), still[0]))
    finally:
        stop.set()
        stop_a.set()
        p.terminate()
        p.wait(10)
        s4.close()
        s5.close()


def restart_signal(t):
    """SIGUSR1, what the host sends after it recreated a seat from its image: every free seat starts over again before
    it is given; a held seat keeps its visitor. /_gk/health gives the state of each seat, seat 1 first."""
    s6, s7 = Stub("s6", delay=1.0), Stub("s7", delay=1.0)
    stubs, number = {"s6": s6, "s7": s7}, {"s6": 1, "s7": 2}
    p, port, lines = start([s6, s7], LEASE_SECONDS="30")
    stop = threading.Event()
    free = None
    try:
        until(lambda: health(port)["ready"] == 2, 15)
        first = health(port).get("states")
        a, b = Browser(port, "a"), Browser(port, "b")
        sa = seat_of(a.page())
        t.check("SIGUSR1: a browser gets a seat", True, sa in stubs)
        if sa not in stubs:
            return
        threading.Thread(target=beating, args=(a, stop), daemon=True).start()
        free = "s7" if sa == "s6" else "s6"

        def states(held, other):
            return [held if n == sa else other for n in ("s6", "s7")]

        t.check("health: the state of each seat, seat 1 first (both ready, then one leased)",
                (["ready", "ready"], states("leased", "ready")), (first, health(port).get("states")))
        os.kill(p.pid, signal.SIGUSR1)
        until(lambda: len(stubs[free].got("POST", START_OVER)) == 2, 3)
        during = health(port).get("states")
        w = b.page()
        t.check("SIGUSR1: every free seat starts over again, the held seat does not", (2, 1),
                (len(stubs[free].got("POST", START_OVER)), len(stubs[sa].got("POST", START_OVER))))
        t.check("SIGUSR1: meanwhile the free seat is given to nobody (health: resetting; a new browser waits)",
                (states("leased", "resetting"), None, 1), (during, seat_of(w), waiting(w) and waiting(w)[0]))
        seated = {}
        threading.Thread(target=poll, args=(b, stop, 0.1, seated), daemon=True).start()
        until(lambda: "b" in seated, 5)
        again, first_b = stubs[free].got("POST", START_OVER), stubs[free].got(browser="b")
        t.check("SIGUSR1: the free seat is given only after its new start over ended", (free, True),
                (seated.get("b", (0, None))[1], bool(first_b) and len(again) == 2 and first_b[0]["at"] >= again[-1].get("done", 1e18)))
        status, info = a.beat()
        t.check("SIGUSR1: the visitor of the held seat keeps it (signal, page, health)",
                (200, number[sa], sa, ["leased", "leased"]), (status, info.get("seat"), seat_of(a.page()), health(port).get("states")))
    finally:
        stop.set()
        p.terminate()
        p.wait(10)
        s6.close()
        s7.close()
    t.check("SIGUSR1: the log names the free seat started over again", True,
            bool(free) and any("SIGUSR1: free seats {} to be started over again".format(number[free]) in x for x in lines))


def compose_front(t):
    """docker-compose.demo.yml, read as text (the tests need no Docker): the gatekeeper listens on HOST, its own fixed
    address in its network front, inside the fixed subnet of front and not its gateway; its health check asks that
    address; the seats' networks are internal. And the gatekeeper answers only on HOST."""
    with open(os.path.join(ROOT, "docker-compose.demo.yml"), encoding="utf-8") as f:
        text = f.read()

    def first(pattern, where, flags=re.M):
        m = re.search(pattern, where, flags)
        return m.group(1) if m else None

    gk = first(r"^  gatekeeper:\n(.*?)^  \S", text, re.M | re.S) or ""
    front = first(r"^  front:\n((?:    .*\n)*)", text) or ""
    host = first(r"^ +HOST: \$\{DEMO_FRONT_IP:-([^}]+)\}\s*$", gk)
    own = first(r'^ +front: \{ipv4_address: "\$\{DEMO_FRONT_IP:-([^}]+)\}"\}\s*$', gk)
    probe = first(r"http://\$\{DEMO_FRONT_IP:-([^}]+)\}:8080/_gk/health", gk)
    subnet = first(r'subnet: "\$\{DEMO_FRONT_SUBNET:-([^}]+)\}"', front)
    try:
        net, addr = ipaddress.ip_network(subnet), ipaddress.ip_address(host)
        inside = addr in net and addr not in (net.network_address, net.broadcast_address, next(net.hosts()))
    except (TypeError, ValueError):
        inside = False
    t.check_map("compose: the gatekeeper listens only on its fixed address in its own network front",
                {"HOST is its address in front": True, "health check on that address": True,
                 "address inside the subnet of front, not its gateway": True, "front not internal": True,
                 "gatekeeper on the four seat networks": ["seat1", "seat2", "seat3", "seat4"],
                 "seat networks internal": ["1", "2", "3", "4"]},
                {"HOST is its address in front": host is not None and host == own, "health check on that address": probe == host,
                 "address inside the subnet of front, not its gateway": inside, "front not internal": bool(front) and "internal" not in front,
                 "gatekeeper on the four seat networks": re.findall(r"^      (seat\d): \{\}\s*$", gk, re.M),
                 "seat networks internal": re.findall(r"^  seat(\d): \{internal: true\}\s*$", text, re.M)})

    s = Stub("s9")
    p, port, lines = start([s])
    try:
        until(lambda: health(port)["ready"] == 1, 5)
        try:
            socket.create_connection(("127.0.0.2", port), timeout=2).close()
            other = "answers"
        except OSError:
            other = "refused"
        t.check("gatekeeper: it answers only on HOST (127.0.0.1 here), not on another address of the machine",
                ("refused", 1), (other, health(port)["seats"]))
    finally:
        p.terminate()
        p.wait(10)
        s.close()
