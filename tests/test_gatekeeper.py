"""The gatekeeper of the online demo (gatekeeper/gatekeeper.py) on stub seats: no SCO and no Docker needed. A stub seat
is a small web server that answers like a seat - a page, the supplier link, door/today, POST demo/start-over, POST
demo/seat - and keeps every request it got. The times are the same rules with short settings (a signal every second,
set free after 2 s when the page never signalled and 3.5 s after its last signal, a lease of at most 6 s), so the file
takes about a minute.

A browser here plays the scripts of the gatekeeper's pages: a page without a seat is the page of the claim, whose
script posts /_gk/claim and, given a seat, loads the page again. Without scripts: 20 page requests of every kind take
no seat and no place in line. Two seats: two browsers at once get two different seats; a third gets its place in line
and the longest wait (honest for a seat whose page never signalled) and then the seat set free, only after that seat
started over; a seat with no signal is set free and only that seat starts over; a lease ends at its ceiling even with
signals; a forged, edited or old cookie gets no seat; the supplier link opens in the same seat; visitors can neither
call demo/seat nor pass its key. One seat: a seat whose start over failed is not given; the line is first come, first
served; a place nobody asks for again is dropped. The rules of a lease: a seat whose page signalled is held for
IDLE_SECONDS without a signal, not FIRST_SIGNAL_SECONDS. The supplier page, without cookies: the page, its files (by the
token in their Referer) and its API calls go to the seat whose answer gave the token while the same lease lives, else to
no seat; the page gets no script of the signal. One address (CF-Connecting-IP) holds at most SEATS_PER_ADDRESS seats;
the log line of a seat given names the page, a hash of the address and the User-Agent. Only the paths of the app and of
the gatekeeper go on. One "Start over" at a time (429); at most SEAT_REQUESTS requests to a seat at once (429 after
5 s); a connection that sends nothing is closed after HANDLER_TIMEOUT. No thread for a start over: the seat waits
"down" and is tried again; an error in a round of the leases does not stop the next. SIGUSR1: every free seat starts
over again before it is given, a held seat keeps its visitor; /_gk/health gives the state of each seat.
docker-compose.demo.yml: the gatekeeper listens only on its fixed address in its own network front.
Run alone: python3 -B tests/run.py test_gatekeeper.py (or ./test.sh test_gatekeeper.py).
"""
import base64
import http.client
import importlib.util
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
SLOW = "/api/dock-door/slow"
KEY = "test-seat-key"
AUTH = "sam:door"
FIRST, IDLE, LEASE = 2.0, 3.5, 6.0


class Stub:
    """A stub seat: answers like a seat, keeps every request (time, method, path, headers, body)."""

    def __init__(self, name, delay=0.0, fail_first=False, tokens=False, slow=0.0):
        self.name, self.delay, self.fail_first, self.slow = name, delay, fail_first, slow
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
        elif path == SLOW:
            time.sleep(self.slow)
            ctype, body = "application/json", b"{}"
        elif path == "/dock-door/":
            code, ctype, body = 302, "text/html", b""
            headers.append(("Location", self.url + "/dock-door/index.html"))
        elif path.startswith("/dock-door/supplier/"):
            ctype, body = "text/html", "<html><body><p>supplier page of seat {}</p></body></html>".format(self.name).encode()
        elif path.endswith(".html"):
            ctype = "text/html; charset=utf-8"
            body = "<html><body><p>Sam's page of seat {}</p></body></html>".format(self.name).encode()
            headers.append(("Set-Cookie", "CSPSESSIONID-SP-52773-UdCSP={}; path=/".format(self.name)))
        elif path.endswith(".css"):
            ctype, body = "text/css", "/* seat {} */".format(self.name).encode()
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
    """A browser of its own: its own cookies, no cookie shared with another; it plays the scripts of the gatekeeper's
    pages (the claim of a seat). <extra>: headers it sends with every request (an address, a User-Agent)."""

    def __init__(self, port, name, extra=None):
        self.port, self.name, self.jar, self.extra = port, name, {}, dict(extra or {})

    def request(self, method, path, page=False, headers=None, body=None):
        h = {"Accept": "text/html,application/xhtml+xml" if page else "application/json",
             "Sec-Fetch-Mode": "navigate" if page else "cors", "X-Test-Browser": self.name}
        if self.jar:
            h["Cookie"] = "; ".join(k + "=" + v for k, v in self.jar.items())
        h.update(self.extra)
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}  # None: the header not sent (a client without Sec-Fetch headers)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=body if body is not None else (b"" if method == "POST" else None), headers=h)
            r = conn.getresponse()
            data = r.read().decode()
            got = {}
            for k, v in r.getheaders():
                got[k.lower()] = v
                if k.lower() == "set-cookie":
                    name, _, rest = v.partition("=")
                    if "Max-Age=0" in v:
                        self.jar.pop(name, None)
                    else:
                        self.jar[name] = rest.split(";", 1)[0]
            return r.status, got, data
        finally:
            conn.close()

    def claim(self, path="/dock-door/index.html"):
        return self.request("POST", "/_gk/claim", headers={"Content-Type": "application/json"},
                            body=json.dumps({"path": path}).encode())

    def page(self, path="/dock-door/index.html", raw=False):
        """The page as a browser with scripts gets it: the page of the claim asks for a seat and, given one, loads the
        page again. Without a seat: the claim's answer. raw: the page as a client without scripts gets it."""
        answer = self.request("GET", path, page=True)
        if raw or 'data-gk="claim"' not in answer[2]:
            return answer
        claimed = self.claim(path)
        try:
            seat = json.loads(claimed[2]).get("seat")
        except ValueError:
            seat = None
        return self.request("GET", path, page=True) if seat else claimed

    def api(self, path, method="GET", headers=None):
        return self.request(method, path, headers=headers)

    def beat(self):
        status, _, body = self.request("POST", "/_gk/beat")
        return status, json.loads(body)


def seat_of(answer):
    m = re.search(r"seat (s\d+)", answer[2])
    return m.group(1) if m else None


def waiting(answer):
    """(place, longest wait in seconds or "") of a claim's answer without a seat, else None."""
    try:
        a = json.loads(answer[2])
    except ValueError:
        return None
    if not isinstance(a, dict) or a.get("seat") or not a.get("place"):
        return None
    return a["place"], a["waitSeconds"] if a.get("waitSeconds") is not None else ""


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
               FIRST_SIGNAL_SECONDS=str(FIRST), IDLE_SECONDS=str(IDLE), LEASE_SECONDS=str(LEASE), TICK_SECONDS="0.1",
               RETRY_SECONDS="1", WAIT_REFRESH="1", SEAT_AUTH=AUTH, SEAT_KEY=KEY, VIDEO_URL="https://video.example/dock-door",
               PYTHONDONTWRITEBYTECODE="1")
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


def stop_all(p, *stubs):
    p.terminate()
    p.wait(10)
    for s in stubs:
        s.close()


def health(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/_gk/health")
        return json.loads(conn.getresponse().read())
    finally:
        conn.close()


def poll(browser, stop, every, out):
    """A visitor in line whose script asks again: page loads until a seat comes (kept in out[browser.name])."""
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
    no_script(t)
    two_seats(t)
    one_seat(t)
    lease_rules(t)
    supplier_calls(t)
    address_limit(t)
    paths_and_limits(t)
    no_thread(t)
    restart_signal(t)
    compose_front(t)


def no_script(t):
    """Clients that run no script (scanners, link previews, crawlers, preloads): 20 page requests of every kind take no
    seat and no place in line and reach no seat; a browser with scripts then gets the seat at once."""
    s = Stub("s0")
    p, port, lines = start([s])
    try:
        until(lambda: health(port)["ready"] == 1, 5)
        kinds = [("GET", {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"}), ("GET", {"Accept": "text/html,*/*", "Sec-Fetch-Mode": None}),
                 ("HEAD", {"Sec-Fetch-Mode": "navigate"}), ("GET", {"Sec-Fetch-Mode": "navigate", "Sec-Purpose": "prefetch"})]
        paths = ["/dock-door/", "/dock-door/index.html", "/dock-door/tasks", "/dock-door/supplier/" + "ab" * 16, "/dock-door"]
        answers = []
        for i in range(20):
            method, headers = kinds[i % len(kinds)]
            b = Browser(port, "bot{}".format(i))
            answers.append((b.request(method, paths[i % len(paths)], headers=dict(headers, **{"User-Agent": "scanner/1.0"})), b.jar))
        h = health(port)
        t.check("no script: 20 page requests of a client that runs no script (GET, HEAD, prefetch; five paths) get the page of"
                " the claim, no cookie; no seat taken, nobody in line, nothing reached the seat",
                ([200] * 20, [True] * 15, [{}] * 20, (1, 0, 0), 0),
                ([a[0] for a, _ in answers], ['data-gk="claim"' in a[2] for a, _ in answers if a[1].get("content-type", "").startswith("text/html") and a[2]],
                 [jar for _, jar in answers], (h["ready"], h["leased"], h["waiting"]), len([c for c in s.calls if c["headers"].get("x-test-browser", "").startswith("bot")])))
        b = Browser(port, "b", {"User-Agent": "Mozilla/5.0 (test) " + "x" * 120})
        t.check("no script: a browser with scripts gets the seat at once (claim, then the page)", "s0", seat_of(b.page()))
        given = [x for x in lines if "seat 1 given" in x]
        t.check("no script: the log line of the seat given names the page, a hash of the address and the User-Agent (80 characters)",
                (1, True), (len(given), bool(given) and bool(re.search(r'page /dock-door/index\.html, address [0-9a-f]{10}, agent "Mozilla/5\.0 \(test\) x{61}"$', given[0].strip()))))
    finally:
        stop_all(p, s)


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

        # a third browser: the page of the claim, then its place in line
        raw = c.page(raw=True)
        t.check("gatekeeper: a page request without a seat gets the page of the claim - its script from a file, the video,"
                " the rules of a lease - and no cookie", (200, True, True, True, True, {}),
                (raw[0], 'data-gk="claim"' in raw[2], '<script src="/_gk/claim.js" defer></script>' in raw[2],
                 'href="https://video.example/dock-door"' in raw[2], "held for 6 seconds at most, or 4 seconds with the tab hidden" in raw[2], c.jar))
        status, headers, js = c.request("GET", "/_gk/claim.js")
        t.check("gatekeeper: the script of the claim asks from a visible tab only, and again every WAIT_REFRESH while in line",
                (200, "application/javascript", True, True, True),
                (status, headers.get("content-type"), 'document.visibilityState !== "visible"' in js, "every = 1000," in js, "setTimeout(claim, every)" in js))
        w = c.page()
        place = waiting(w)
        t.check("gatekeeper: a third browser's claim gets its place in line, first, and no seat", (200, 1, None), (w[0], place and place[0], seat_of(w)))
        t.check("gatekeeper: the longest wait is honest: the seat whose page never signalled is free after FIRST_SIGNAL_SECONDS"
                " (2 s + start over budget 15 s), not after its lease (6 s)", True, bool(place) and isinstance(place[1], int) and 15 <= place[1] <= FIRST + 15)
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
            answers[name] = (seat_of(d.page(raw=True)), d.api("/api/dock-door/door/today")[0])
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
        until(lambda: "c" in seated, FIRST + 6)
        resets = stubs[sa].got("POST", START_OVER)
        t.check("gatekeeper: a seat with no signal is set free and only that seat starts over", (2, 1),
                (len(resets), len(stubs[sb].got("POST", START_OVER))))
        freed = resets[-1]["at"] - granted if len(resets) == 2 else None
        # counted from the moment the seat was told its lease, a few ms after the lease began
        t.check("gatekeeper: a seat whose page never signalled is set free after FIRST_SIGNAL_SECONDS (2 s, set free in 1.8-3.5 s)", True,
                freed is not None and FIRST - 0.2 <= freed <= FIRST + 1.5)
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
        stop_all(p, s1, s2)
    t.check("gatekeeper: the log names each start over and each seat set free, with its signals", (True, True, True),
            (any("seat 1 started over in" in x for x in lines), any("set free: no signal from its page for" in x and "(0 signals)" in x for x in lines),
             any("set free: held for" in x and not x.rstrip().endswith("(0 signals)") for x in lines)))


def one_seat(t):
    s = Stub("s3", fail_first=True)
    p, port, lines = start([s], FIRST_SIGNAL_SECONDS="1.5")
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
        # B, D, C in line; D never comes back; C asks far more often than B
        places = [waiting(x.page())[0] for x in (b, d, c)]
        t.check("one seat: the line is first come, first served", [1, 2, 3], places)
        seated = {}
        threads = [threading.Thread(target=poll, args=(c, stop, 0.02, seated), daemon=True),
                   threading.Thread(target=poll, args=(b, stop, 0.4, seated), daemon=True)]
        for th in threads:
            th.start()
        until(lambda: "b" in seated, 8)
        t.check("one seat: the seat set free goes to the first in line, not to the one who asks most", ("s3", False),
                (seated.get("b", (0, None))[1], "c" in seated))
        until(lambda: "c" in seated, 8)
        t.check("one seat: a place nobody asks for again is dropped; the next gets the seat", "s3", seated.get("c", (0, None))[1])
        t.check("one seat: each visitor got the seat only after a start over (failed, again, after A, after B)", 4,
                len([x for x in s.got("POST", START_OVER) if x["at"] <= seated.get("c", (0, None))[0]]))
    finally:
        stop.set()
        stop_all(p, s)


def lease_rules(t):
    """A seat whose page has signalled is held IDLE_SECONDS after its last signal (a tab hidden behind another), not
    FIRST_SIGNAL_SECONDS; the waiting visitor is then told the end of the lease, not the rule of a silent page."""
    s = Stub("s11")
    p, port, lines = start([s], FIRST_SIGNAL_SECONDS="1", IDLE_SECONDS="3")
    try:
        until(lambda: health(port)["ready"] == 1, 5)
        a, b = Browser(port, "a"), Browser(port, "b")
        t.check("lease rules: a browser gets the seat", "s11", seat_of(a.page()))
        last = time.time()
        a.beat()
        w = waiting(b.page())
        held = until(lambda: health(port)["leased"] == 0, 6, 0.05) and time.time() - last
        t.check("lease rules: after one signal the waiting visitor is told the end of the lease (6 s + 15 s), not 1 s", True,
                bool(w) and isinstance(w[1], int) and LEASE + 15 - 1 <= w[1] <= LEASE + 15)
        t.check("lease rules: after its last signal the seat is held IDLE_SECONDS (3 s, set free in 2.8-4 s), not FIRST_SIGNAL_SECONDS (1 s)",
                True, bool(held) and 2.8 <= held <= 4.0)
    finally:
        stop_all(p, s)
    t.check("lease rules: the log says it: no signal for 3 seconds (1 signal)", True,
            any("seat 1 set free: no signal for 3 seconds (1 signal)" in x for x in lines))


def supplier_calls(t):
    """The supplier page calls its API without cookies (supplier.js: credentials "omit"): a call with the token of a
    supplier link a seat gave in a JSON answer goes to that seat while the same lease lives, else to no seat (409).
    The supplier page itself, opened by its link in another browser, and its files (the token in their Referer) go
    there too: no seat taken, no cookie, no script of the signal."""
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

        # the supplier link in another browser: the page and its files by the token, no seat, no script of the signal
        link = "/dock-door/supplier/" + ta
        page = q.page(link)
        referer = {"Referer": "https://dock-door.example" + link}
        css, bare = q.request("GET", "/dock-door/page.css", headers=referer), q.request("GET", "/dock-door/page.css")
        api_by_referer = q.request("GET", "/api/dock-door/door/today", headers=referer)
        t.check("supplier page: its link in a browser without a seat opens the page in the seat that gave the token - no seat"
                " taken, no cookie, no script of the signal; its files by the token in their Referer, not without it; no other"
                " call of the seat by a Referer", (200, "supplier page of seat " + sa, False, {}, 2, (200, "/* seat " + sa + " */"), 409, 409),
                (page[0], (re.search(r"supplier page of seat s\d", page[2]) or [""])[0], "/_gk/beat.js" in page[2], q.jar,
                 health(port)["leased"], (css[0], css[2]), bare[0], api_by_referer[0]))
        unknown = q.page("/dock-door/supplier/" + "cd" * 16, raw=True)
        t.check("supplier page: a link no seat gave gets the page of the claim (no seat)", (200, True, 2),
                (unknown[0], 'data-gk="claim"' in unknown[2], health(port)["leased"]))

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
        stop_all(p, s4, s5)


def address_limit(t):
    """SEATS_PER_ADDRESS: one address (CF-Connecting-IP) holds at most that many seats; another address and a request
    without the header are not limited by it."""
    stubs = [Stub("s{}".format(n)) for n in (12, 13, 14)]
    p, port, lines = start(stubs, SEATS_PER_ADDRESS="2", LEASE_SECONDS="30", FIRST_SIGNAL_SECONDS="30")
    try:
        until(lambda: health(port)["ready"] == 3, 10)
        same = [Browser(port, n, {"CF-Connecting-IP": "203.0.113.7"}) for n in "abc"]
        seats = [seat_of(x.page()) for x in same]
        third = same[2].claim()
        body = json.loads(third[2])
        other = Browser(port, "d", {"CF-Connecting-IP": "198.51.100.9"})
        t.check("address limit: one address gets 2 seats (SEATS_PER_ADDRESS=2); its third claim 429 addressLimit, no place in"
                " line, no cookie; another address gets the free seat", (2, 429, "addressLimit", None, {}, True),
                (len([x for x in seats if x]), third[0], body.get("reason"), body.get("place"), same[2].jar, bool(seat_of(other.page()))))
        given = [x for x in lines if " given (" in x]
        hashes = [re.search(r"address ([0-9a-f]{10})", x).group(1) for x in given]
        t.check("address limit: the log gives the same hash for the same address and another for another, never the address",
                (3, True, True, False), (len(given), hashes[0] == hashes[1], hashes[2] != hashes[0], any("203.0.113.7" in x for x in lines)))
    finally:
        stop_all(p, *stubs)


def paths_and_limits(t):
    """Only the paths of the app and of the gatekeeper go on; one "Start over" at a time; at most SEAT_REQUESTS requests
    to a seat at once; a connection that sends nothing is closed after HANDLER_TIMEOUT."""
    s = Stub("s15", delay=1.0, slow=6.5)
    p, port, lines = start([s], SEAT_REQUESTS="2", HANDLER_TIMEOUT="1", LEASE_SECONDS="60", FIRST_SIGNAL_SECONDS="60")
    try:
        until(lambda: health(port)["ready"] == 1, 5)
        a = Browser(port, "a")
        t.check("paths: a browser gets the seat", "s15", seat_of(a.page()))
        closed = ["/", "/csp/sys/UtilHome.csp", "/api/atelier/", "/dock-doorx", "/api/dock-door", "/dock-door/../csp/sys/x",
                  "/dock-door/%2e%2e/csp/sys/x", "/dock-door/%252e%252e/x", "/api/dock-door/..%5c..%5ccsp", "/_gk/other"]
        answers = [a.request("GET", x)[0] for x in closed]
        t.check("paths: only /dock-door, /dock-door/..., /api/dock-door/... and /_gk/... go on; any other path, dot segments"
                " and escapes 404, and none reaches the seat", ([404] * len(closed), 0),
                (answers, len([c for c in s.calls if c["path"] in closed])))
        t.check("paths: /dock-door itself goes on to the seat", 1, (a.request("GET", "/dock-door")[0] and len(s.got(path="/dock-door"))))

        both = {}
        two = [threading.Thread(target=lambda k=k: both.__setitem__(k, a.request("POST", START_OVER))) for k in (1, 2)]
        for th in two:
            th.start()
        for th in two:
            th.join()
        codes = sorted(x[0] for x in both.values())
        t.check("start over: one at a time - of two at once one goes on, the other 429 startOverRunning", ([200, 429], 1),
                (codes, len(s.got("POST", START_OVER, "a"))))

        out = {}
        slow = [threading.Thread(target=lambda k=k: out.__setitem__(k, (a.request("GET", SLOW), time.time()))) for k in range(3)]
        began = time.time()
        for th in slow:
            th.start()
        for th in slow:
            th.join()
        codes = sorted(v[0][0] for v in out.values())
        busy = [v[1] - began for v in out.values() if v[0][0] == 429]
        t.check("seat requests: SEAT_REQUESTS=2 at once; a third waits 5 s for a place, then 429 seatBusy", ([200, 200, 429], True, 2),
                (codes, bool(busy) and 4.8 <= busy[0] <= 6.3, len(s.got(path=SLOW))))

        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sent = time.time()
        try:
            end = sock.recv(100)
        except OSError:
            end = b""
        took = time.time() - sent
        sock.close()
        t.check("handler: a connection that sends nothing is closed after HANDLER_TIMEOUT (1 s); the gatekeeper answers on",
                (b"", True, 1), (end, 0.8 <= took <= 3, health(port)["seats"]))
    finally:
        stop_all(p, s)


def no_thread(t):
    """No thread for a start over (RuntimeError: can't start new thread, as when the container's limit of processes is
    reached): the seat waits "down" and is tried again; an error in a round of the leases does not stop the next round.
    The gatekeeper runs here inside this process, its log kept in a list."""
    s = Stub("s16")
    env = {"SEATS": s.url, "SEAT_AUTH": AUTH, "RETRY_SECONDS": "0.5", "TICK_SECONDS": "0.1"}
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        spec = importlib.util.spec_from_file_location("gatekeeper_no_thread", GATEKEEPER)
        gk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gk)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    lines = []
    gk.log = lines.append
    real_start = threading.Thread.start

    def no_more(self):
        raise RuntimeError("can't start new thread")
    threading.Thread.start = no_more
    try:
        gk.GATE.tick()
    finally:
        threading.Thread.start = real_start
    seat = gk.GATE.seats[0]
    t.check("no thread: the start over that could not begin leaves the seat down, tried again after RETRY_SECONDS; nothing reached the seat",
            ("down", True, True, 0), (seat.state, seat.retry_at > time.time(), any("start over not begun (RuntimeError: can't start new thread)" in x for x in lines),
                                       len(s.got("POST", START_OVER))))
    rounds = {"n": 0}
    real_tick = gk.GATE.tick

    def broken_once():
        rounds["n"] += 1
        if rounds["n"] == 1:
            raise ValueError("a broken round")
        real_tick()
    gk.GATE.tick = broken_once
    threading.Thread(target=gk.GATE.run, daemon=True).start()
    ready = until(lambda: gk.GATE.health()["ready"] == 1, 5)
    t.check("no thread: an error in a round of the leases is logged and the next rounds run: the seat is started over and given",
            (True, True, True, 1), (bool(ready), rounds["n"] > 2, any("the round of the leases failed (ValueError: a broken round)" in x for x in lines),
                                    len(s.got("POST", START_OVER))))
    s.close()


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
        stop_all(p, s6, s7)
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
    t.check("compose: the rules of a lease on the demo - 3 seats at most per address, 5 minutes after the last signal, 2 before the first",
            ("3", "300", "120"), (first(r"SEATS_PER_ADDRESS: \$\{SEATS_PER_ADDRESS:-(\d+)\}", gk), first(r"IDLE_SECONDS: \$\{IDLE_SECONDS:-(\d+)\}", gk),
                                  first(r"FIRST_SIGNAL_SECONDS: \$\{FIRST_SIGNAL_SECONDS:-(\d+)\}", gk)))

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
        stop_all(p, s)
