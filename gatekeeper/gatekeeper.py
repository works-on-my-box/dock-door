#!/usr/bin/env python3
"""The gatekeeper of the online demo of Dock Door: a small proxy in front of the seats. A seat is an instance of the app
with its own SCO; every visitor gets one to themselves - their own 09:00 and their own numbers - and when every seat is
taken, a place in line.

How a seat is given and held:
- Only the paths of the app and of the gatekeeper go on: /dock-door, /dock-door/..., /api/dock-door/... and /_gk/...;
  any other path, and a path with a dot segment or an escape that hides one, gets 404.
- A page request (a browser loading a page) without a valid cookie gets no seat: it gets a small page whose script
  (/_gk/claim.js, a file) asks for one with POST /_gk/claim once the tab is visible, then loads the page again. So a
  client that runs no script - a scanner, a link preview, a crawler - and a tab opened in the background take no seat.
  The claim answers with a cookie signed with a key born at random when the gatekeeper starts and kept nowhere else;
  every request with that cookie goes to the same seat. Requests that are not page loads (the API calls of a page,
  scripts, images) never take a seat: without one they get 409.
- The seat is held while a tab of the app is open and visible: the gatekeeper adds its own small script (/_gk/beat.js)
  to every HTML page a seat sends to the holder of its cookie, and the script signals every HEARTBEAT_SECONDS while the
  tab is visible. A seat whose page has not signalled yet is set free after FIRST_SIGNAL_SECONDS; once it has, after
  IDLE_SECONDS without a signal (a tab hidden behind another one); and after LEASE_SECONDS since it was given anyway.
- A seat set free is started over first (POST START_OVER_PATH on the seat); only then the next visitor gets it, at 09:00
  with fresh numbers. When it gives a seat, the gatekeeper tells the seat its number, the number of seats and the end of
  the lease (POST /api/dock-door/demo/seat with the header X-DockDoor-Seat-Key: SEAT_KEY), which GET
  /api/dock-door/door/today returns as its field demo. Visitors can neither call that path nor send that header.
- No free seat: the claim answers with the place in line and the longest wait, honest for a seat whose page has never
  signalled (it is free after FIRST_SIGNAL_SECONDS); the script asks again every WAIT_REFRESH seconds. The line is
  first come, first served, and a place nobody asks for again for three refreshes is dropped.
- SEATS_PER_ADDRESS: one address (CF-Connecting-IP, the visitor's address the Cloudflare proxy gives) holds at most
  that many seats at once; a request without that header is not limited (the host's own checks). 0: no limit.
- The log line of each seat given names where the claim came from: the page it was made on, a hash of the address
  (keyed with the key of the cookies, so no address is kept) and the User-Agent (80 characters at most); the line of a
  seat set free gives the number of signals it got.
- The supplier link /dock-door/supplier/<token> and the supplier page's API calls (supplier.js: credentials "omit", no
  cookie): without a seat cookie, they go to the seat that gave that token to its visitor (the gatekeeper keeps the
  tokens of /dock-door/supplier/<token> it saw in the seat's JSON answers) while that lease lives; so do the page's
  files, by the token in their Referer. They take no seat and get no script of the signal.
- One seat, one "Start over" at a time: a second POST START_OVER_PATH while one runs gets 429. At most SEAT_REQUESTS
  requests go to one seat at once; one more waits up to 5 s, then gets 429.
- When the gatekeeper starts, every seat is started over before it is given; a seat that does not answer, whose start
  over fails or whose start over could not begin (no thread for it) is tried again every RETRY_SECONDS. An error in a
  round of the leases is logged and the next round runs. The gatekeeper does not manage Docker.
- SIGUSR1 (docker kill -s USR1): every free seat is started over again before it is given - what the host sends after
  it recreated a seat from its image, so a seat still starting is not given; held seats keep their visitors.
- GET /_gk/health: the number of seats in each state, and the state of each seat (states, seat 1 first).

Standard library only. Settings, from the environment:
  SEATS                 the seats: base addresses separated by commas, or a number N for the seats of
                        docker-compose.demo.yml, http://seat1-webgateway ... http://seatN-webgateway; one to four (default 2)
  HOST, PORT            where it listens (default 0.0.0.0 and 8080; PORT=0: any free port, printed on the first line)
  HEARTBEAT_SECONDS     how often an open, visible tab signals (default 30)
  FIRST_SIGNAL_SECONDS  a seat whose page has not signalled yet is set free after this long (default 120)
  IDLE_SECONDS          a seat whose page has signalled is set free after this long with no signal (default 300)
  LEASE_SECONDS         the longest a visitor holds a seat (default 1200)
  SEATS_PER_ADDRESS     the most seats one address (CF-Connecting-IP) holds at once; 0: no limit (default 0)
  SEAT_REQUESTS         requests to one seat at once (default 16)
  HANDLER_TIMEOUT       seconds a connection may take to send a request, or stay idle between two (default 30)
  VIDEO_URL             the video the page of the claim links to (default: none, no link)
  START_OVER_PATH       what is posted to a seat to start its day again (default /api/dock-door/demo/start-over)
  SEAT_AUTH             user:password of the calls to a seat (default: none)
  SEAT_KEY              the key of POST /api/dock-door/demo/seat (default: none, the seats are not told)
  START_OVER_BUDGET     seconds a start over may take (default 15): a slower one is logged as slow
  RETRY_SECONDS         a seat that failed is tried again after this long (default 10)
  WAIT_REFRESH          seconds between two claims of a visitor in line (default 10)
  COOKIE_SECURE         1: the cookies are Secure (the demo behind HTTPS); default 0
  TICK_SECONDS          how often the leases are checked (default 1)
"""
import base64
import hashlib
import hmac
import html
import http.client
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit


def setting(name, default):
    value = os.environ.get(name, "")
    return type(default)(value) if value != "" else default


SEATS = setting("SEATS", "2").strip()
# a number N: the web gateways of the seats of docker-compose.demo.yml, http://seat1-webgateway ... http://seatN-webgateway
SEATS = (["http://seat{}-webgateway".format(n) for n in range(1, int(SEATS) + 1)] if SEATS.isdigit()
         else [u.strip().rstrip("/") for u in SEATS.split(",") if u.strip()])
HOST = setting("HOST", "0.0.0.0")
PORT = setting("PORT", 8080)
HEARTBEAT = setting("HEARTBEAT_SECONDS", 30.0)
FIRST_SIGNAL = setting("FIRST_SIGNAL_SECONDS", 120.0)
IDLE = setting("IDLE_SECONDS", 300.0)
LEASE = setting("LEASE_SECONDS", 1200.0)
PER_ADDRESS = setting("SEATS_PER_ADDRESS", 0)
SEAT_REQUESTS = setting("SEAT_REQUESTS", 16)
HANDLER_TIMEOUT = setting("HANDLER_TIMEOUT", 30.0)
VIDEO_URL = setting("VIDEO_URL", "")
START_OVER_PATH = setting("START_OVER_PATH", "/api/dock-door/demo/start-over")
SEAT_AUTH = setting("SEAT_AUTH", "")
SEAT_KEY = setting("SEAT_KEY", "")
BUDGET = setting("START_OVER_BUDGET", 15.0)
RETRY = setting("RETRY_SECONDS", 10.0)
WAIT_REFRESH = setting("WAIT_REFRESH", 10.0)
SECURE = setting("COOKIE_SECURE", "0") not in ("", "0")
TICK = setting("TICK_SECONDS", 1.0)

# the key of the cookies: born here, kept only in memory (a restart sets every seat free and starts it over)
KEY = secrets.token_bytes(32)
SEAT_COOKIE, WAIT_COOKIE = "dd_seat", "dd_wait"
KEY_HEADER = "X-DockDoor-Seat-Key"
SEAT_PATH = "/api/dock-door/demo/seat"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection", "te", "trailer",
       "transfer-encoding", "upgrade"}
MAX_BODY = 1 << 20
PROXY_TIMEOUT = 120
# a request over the limit of its seat waits this long for a free place, then gets 429
SEAT_WAIT = 5.0
SCRIPT_TAG = b'<script src="/_gk/beat.js"></script>'
# the token of a supplier link in a seat's answer, the supplier page itself and its own API calls (made without cookies)
SUPPLIER_LINK = re.compile(rb"/dock-door/supplier/([0-9a-f]{16,64})")
SUPPLIER_PAGE = re.compile(r"^/dock-door/supplier/([0-9a-f]{16,64})/?$")
SUPPLIER_API = re.compile(r"^/api/dock-door/supplier/([0-9a-f]{16,64})(?:/|$)")
# the paths that go on: the app's and the gatekeeper's own
PATHS = ("/dock-door/", "/api/dock-door/", "/_gk/")


def log(text):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + text, flush=True)


def span(seconds):
    """A duration for people: whole minutes from a minute up, else seconds."""
    seconds = int(round(seconds))
    if seconds >= 60:
        minutes = (seconds + 59) // 60
        return "{} minute{}".format(minutes, "" if minutes == 1 else "s")
    return "{} second{}".format(seconds, "" if seconds == 1 else "s")


def sign(kind, value):
    return hmac.new(KEY, (kind + "." + value).encode(), hashlib.sha256).hexdigest()[:32]


def signed(kind, value):
    return value + "." + sign(kind, value)


def verified(kind, raw):
    """The value of a cookie signed by this gatekeeper, else None."""
    value, _, sig = (raw or "").rpartition(".")
    if value and len(sig) == 32 and hmac.compare_digest(sig, sign(kind, value)):
        return value
    return None


def cookie(name, value, clear=False):
    text = "{}={}; Path=/; HttpOnly; SameSite=Lax".format(name, "" if clear else value)
    if clear:
        text += "; Max-Age=0"
    return text + ("; Secure" if SECURE else "")


def basic(auth):
    return "Basic " + base64.b64encode(auth.encode()).decode() if auth else None


def allowed(raw):
    """Only the paths of the app and of the gatekeeper go on; none with a dot segment or an escape that hides one."""
    if raw != "/dock-door" and not raw.startswith(PATHS):
        return False
    text = unquote(raw)
    return not any(x in text for x in ("..", "%", "\\", "\x00"))


def printable(text, most=80):
    """Text for the log: printable ASCII only, cut to <most> characters."""
    return "".join(c if " " <= c <= "~" else "?" for c in str(text))[:most]


class Seat:
    def __init__(self, n, url):
        self.n, self.url = n, url
        self.state = "down"  # down -> resetting -> ready -> leased -> resetting ...
        self.lease = None
        self.since = self.last_signal = self.reset_since = 0.0
        self.retry_at = 0.0
        self.signals = 0
        self.address = None  # the address of the visitor that holds it, when the claim carried CF-Connecting-IP
        # at most SEAT_REQUESTS requests to the seat at once; one "Start over" at a time
        self.slots = threading.BoundedSemaphore(SEAT_REQUESTS)
        self.restart = threading.Lock()


class Gate:
    """The seats, their leases and the line; every change under one lock."""

    def __init__(self, urls):
        self.lock = threading.Lock()
        self.seats = [Seat(i + 1, url) for i, url in enumerate(urls)]
        self.line = {}  # ticket -> [order, last seen]
        self.order = 0
        self.recheck = False  # set by SIGUSR1: the free seats are started over again
        self.tokens = {}  # supplier token -> (seat number, lease) of the seat that gave it

    def _held(self, raw):
        """(Under the lock.) The seat the cookie holds now, else None: a forged, old or released cookie holds nothing."""
        value = verified("seat", raw)
        if not value:
            return None
        n, _, lease = value.partition(".")
        for s in self.seats:
            if str(s.n) == n and s.state == "leased" and s.lease == lease:
                return s
        return None

    def holder(self, raw):
        with self.lock:
            return self._held(raw)

    def remember(self, s, data):
        """The supplier links in a seat's answer: the supplier page and its calls with their token go to this seat."""
        found = set(SUPPLIER_LINK.findall(data))
        if not found:
            return
        with self.lock:
            if s.state != "leased":
                return
            for t in found:
                self.tokens[t.decode()] = (s.n, s.lease)
            if len(self.tokens) > 4096:
                live = {(x.n, x.lease) for x in self.seats if x.state == "leased"}
                self.tokens = {t: v for t, v in self.tokens.items() if v in live}

    def by_token(self, token):
        """The seat that gave this supplier token, while the same lease lives; else None."""
        with self.lock:
            n, lease = self.tokens.get(token, (None, None))
            for s in self.seats:
                if s.n == n and s.state == "leased" and s.lease == lease:
                    return s
            return None

    def signal(self, raw):
        """A signal of an open, visible tab: the lease lives on. Returns what the page may show, else None."""
        with self.lock:
            s = self._held(raw)
            if s is None:
                return None
            now = time.time()
            s.last_signal = now
            s.signals += 1
            return {"seat": s.n, "seats": len(self.seats), "leaseEndsInSeconds": max(0, int(s.since + LEASE - now))}

    def take(self, raw_ticket, who):
        """A claim without a seat: a free seat if it is this visitor's turn, else the place in line.
        Returns (seat, cookie value of the lease, None), (None, ticket, place and longest wait) or, when the visitor's
        address holds SEATS_PER_ADDRESS seats already, (None, None, the limit)."""
        now = time.time()
        with self.lock:
            for t, (_, seen) in list(self.line.items()):
                if now - seen > 3 * WAIT_REFRESH:
                    del self.line[t]
            ticket = verified("wait", raw_ticket)
            limited = who.get("limited")
            if PER_ADDRESS and limited and sum(1 for s in self.seats if s.state == "leased" and s.address == limited) >= PER_ADDRESS:
                self.line.pop(ticket, None)
                return None, None, {"limit": PER_ADDRESS}
            if ticket not in self.line:
                self.order += 1
                ticket = secrets.token_hex(12)
                self.line[ticket] = [self.order, now]
            mine = self.line[ticket][0]
            self.line[ticket][1] = now
            place = sum(1 for o, _ in self.line.values() if o < mine)
            ready = [s for s in self.seats if s.state == "ready"]
            if place < len(ready):
                s = ready[0]
                del self.line[ticket]
                s.state, s.lease = "leased", secrets.token_hex(16)
                s.since = s.last_signal = now
                s.signals, s.address = 0, limited
                taken = sum(1 for x in self.seats if x.state == "leased")
                log('seat {} given ({} of {} taken, {} in line): page {}, address {}, agent "{}"'.format(
                    s.n, taken, len(self.seats), len(self.line), who.get("path") or "-", who.get("address") or "-",
                    who.get("agent", "")))
                return s, "{}.{}".format(s.n, s.lease), None
            return None, ticket, {"place": place + 1, "wait": self.longest_wait(place, now)}

    def longest_wait(self, place, now):
        """Seconds the visitor with <place> visitors ahead waits at most, None when no seat is up. A lease whose page
        has not signalled ends after FIRST_SIGNAL_SECONDS at most, else after LEASE_SECONDS."""
        ends = []
        for s in self.seats:
            if s.state == "leased":
                end = s.since + LEASE if s.signals else min(s.since + LEASE, s.last_signal + FIRST_SIGNAL)
                ends.append(max(0.0, end - now) + BUDGET)
            elif s.state == "resetting" and now - s.reset_since <= BUDGET:
                ends.append(s.reset_since + BUDGET - now)
            elif s.state == "ready":
                ends.append(0.0)
        if not ends:
            return None
        ends.sort()
        return ends[place % len(ends)] + (place // len(ends)) * (LEASE + BUDGET)

    def health(self):
        with self.lock:
            out = {"seats": len(self.seats), "waiting": len(self.line)}
            for state in ("ready", "leased", "resetting", "down"):
                out[state] = sum(1 for s in self.seats if s.state == state)
            out["states"] = [s.state for s in self.seats]
            return out

    def tick(self):
        """Sets free the leases past their rules; tries the seats that are down again."""
        now = time.time()
        start = []
        with self.lock:
            if self.recheck:
                self.recheck = False
                free = [s for s in self.seats if s.state == "ready"]
                for s in free:
                    s.state, s.retry_at = "down", 0.0
                log("SIGUSR1: free seats {} to be started over again".format(", ".join(str(s.n) for s in free) or "none"))
            for s in self.seats:
                why = None
                quiet = now - s.last_signal
                if s.state == "leased" and not s.signals and quiet > FIRST_SIGNAL:
                    why = "no signal from its page for {}".format(span(quiet))
                elif s.state == "leased" and s.signals and quiet > IDLE:
                    why = "no signal for {}".format(span(quiet))
                elif s.state == "leased" and now - s.since >= LEASE:
                    why = "held for {}".format(span(now - s.since))
                elif s.state == "down" and now >= s.retry_at:
                    why = "to be started over"
                if why:
                    if s.state == "leased":
                        log("seat {} set free: {} ({} signal{})".format(s.n, why, s.signals, "" if s.signals == 1 else "s"))
                    s.state, s.lease, s.reset_since, s.address = "resetting", None, now, None
                    start.append(s)
        for s in start:
            try:
                threading.Thread(target=self.start_over, args=(s,), daemon=True).start()
            except Exception as e:  # no thread for it now (RuntimeError: can't start new thread): the seat waits, tried again
                with self.lock:
                    if s.state == "resetting":
                        s.state, s.retry_at = "down", time.time() + RETRY
                log("seat {} start over not begun ({}: {}); again in {}".format(s.n, type(e).__name__, e, span(RETRY)))

    def start_over(self, s):
        began = time.time()
        error = None
        try:
            status, _ = call(s.url, "POST", START_OVER_PATH, b"{}", timeout=PROXY_TIMEOUT)
            if not 200 <= status < 300:
                error = "HTTP {}".format(status)
        except (OSError, http.client.HTTPException) as e:
            error = "{}: {}".format(type(e).__name__, e)
        took = time.time() - began
        with self.lock:
            if s.state != "resetting":
                return
            if error:
                s.state, s.retry_at = "down", time.time() + RETRY
            else:
                s.state = "ready"
        if error:
            log("seat {} start over failed after {:.1f} s ({}); again in {}".format(s.n, took, error, span(RETRY)))
        else:
            log("seat {} started over in {:.1f} s{}".format(s.n, took, " - slow, budget {:g} s".format(BUDGET) if took > BUDGET else ""))

    def tell(self, s):
        """Tells the seat its number and the end of the lease (the field demo of door/today)."""
        if not SEAT_KEY:
            return
        body = json.dumps({"seat": s.n, "seats": len(self.seats), "leaseEndsInSeconds": int(LEASE)}).encode()
        try:
            status, _ = call(s.url, "POST", SEAT_PATH, body, {KEY_HEADER: SEAT_KEY}, timeout=10)
            if status != 200:
                log("seat {}: {} answered HTTP {}".format(s.n, SEAT_PATH, status))
        except (OSError, http.client.HTTPException) as e:
            log("seat {}: {} failed ({}: {})".format(s.n, SEAT_PATH, type(e).__name__, e))

    def run(self):
        while True:
            # an error in one round is logged; the next round runs (a dead loop would hold every seat until a restart)
            try:
                self.tick()
            except Exception as e:
                log("the round of the leases failed ({}: {})".format(type(e).__name__, e))
            time.sleep(TICK)


def call(base, method, path, body, headers=None, timeout=30):
    """A call of the gatekeeper itself to a seat, as SEAT_AUTH: (status, body)."""
    u = urlsplit(base)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
    try:
        h = {"Content-Type": "application/json", "Content-Length": str(len(body))}
        if SEAT_AUTH:
            h["Authorization"] = basic(SEAT_AUTH)
        h.update(headers or {})
        conn.request(method, path, body, h)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


BEAT_JS = """// Dock Door online demo: holds this visitor's seat while the tab is open and visible (added by the gatekeeper)
(function () {
  var every = %d, gone = false;
  // the mark the claim left in the address
  if (location.hash === "#gk-seat" && window.history && history.replaceState) {
    history.replaceState(null, "", location.pathname + location.search);
  }
  function released() {
    if (gone) return;
    gone = true;
    var bar = document.createElement("div"), a = document.createElement("a");
    bar.setAttribute("role", "status");
    bar.style.cssText = "position:fixed;left:0;right:0;bottom:0;z-index:2147483647;padding:12px 16px;" +
      "background:#1f2937;color:#fff;font:15px/1.4 system-ui,sans-serif;text-align:center";
    bar.textContent = "This demo seat is free again: a seat is held for %s, or %s with the tab hidden. ";
    a.href = location.pathname + location.search;
    a.textContent = "Start a new morning";
    a.style.color = "#93c5fd";
    bar.appendChild(a);
    document.body.appendChild(bar);
  }
  function beat() {
    if (gone || document.visibilityState !== "visible") return;
    fetch("/_gk/beat", {method: "POST", credentials: "same-origin", cache: "no-store"})
      .then(function (r) { if (r.status === 409) released(); })
      .catch(function () {});
  }
  document.addEventListener("visibilitychange", beat);
  setInterval(beat, every);
  beat();
})();
""" % (int(HEARTBEAT * 1000), span(LEASE), span(IDLE))

CLAIM_JS = """// Dock Door online demo: asks the gatekeeper for this visitor's seat, then loads the page again with it. It asks only
// from a visible tab, so a tab opened in the background takes no seat until it is looked at.
(function () {
  var every = %d, started = false;
  function show(id, text) {
    var e = document.getElementById(id);
    e.textContent = text || "";
    e.hidden = !text;
  }
  function again() { setTimeout(claim, every); }
  function claim() {
    fetch("/_gk/claim", {method: "POST", credentials: "same-origin", cache: "no-store",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({path: location.pathname})})
      .then(function (r) { return r.json(); })
      .then(function (a) {
        if (a.seat) {
          // the mark tells the page loaded again whether the browser kept the seat's cookie
          location.hash = "gk-seat";
          location.reload();
          return;
        }
        show("gk-state", a.state);
        show("gk-wait", a.wait);
        show("gk-line", a.place ? "You are number " + a.place + " in line. This page asks again by itself and opens the app when your seat is free." : "");
        again();
      })
      .catch(function () { show("gk-state", "The demo did not answer; asking again."); again(); });
  }
  function start() {
    if (started || document.visibilityState !== "visible") return;
    started = true;
    if (location.hash === "#gk-seat") {
      // a seat was given a moment ago and the page came back without it: the browser did not keep the cookie
      show("gk-state", "This browser did not keep the cookie of your seat. The demo needs cookies" +
        (location.protocol === "http:" ? " and https://" : "") + ".");
      if (location.protocol === "http:") {
        var a = document.createElement("a");
        a.href = "https://" + location.host + location.pathname + location.search;
        a.textContent = "Open the demo over https://";
        document.getElementById("gk-wait").replaceChildren(a);
        document.getElementById("gk-wait").hidden = false;
      }
      return;
    }
    claim();
  }
  document.addEventListener("visibilitychange", start);
  start();
})();
""" % int(WAIT_REFRESH * 1000)

CLAIM_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dock Door</title>
<style>
body {{ font: 17px/1.5 system-ui, sans-serif; max-width: 34rem; margin: 12vh auto; padding: 0 1.2rem; color: #1f2937; }}
h1 {{ font-size: 1.5rem; margin: 0 0 1rem; }}
.wait {{ font-size: 1.25rem; font-weight: 600; }}
.muted {{ color: #6b7280; font-size: .95rem; }}
</style>
<script src="/_gk/claim.js" defer></script>
</head>
<body data-gk="claim">
<h1>Dock Door</h1>
<p>Every visitor gets the dock door to themselves: their own 09:00 and their own numbers.</p>
<p id="gk-state" role="status">Opening your seat...</p>
<p class="wait" id="gk-wait" hidden></p>
<p id="gk-line" hidden></p>
<noscript><p>The demo gives you a seat with a small script: it needs JavaScript.</p></noscript>
{video}<p class="muted">A seat is held for {lease} at most, or {idle} with the tab hidden.</p>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "dock-door-gatekeeper"
    sys_version = ""
    # a connection that sends its request this slowly, or stays idle this long between two, is closed: no thread waits on it
    timeout = HANDLER_TIMEOUT

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self.handle_request()

    do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_GET

    def cookies(self):
        out = {}
        for part in self.headers.get("Cookie", "").split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name not in out:
                out[name] = value
        return out

    def is_page_request(self):
        mode = self.headers.get("Sec-Fetch-Mode")
        if mode is not None:
            return mode == "navigate"
        return self.command in ("GET", "HEAD") and "text/html" in self.headers.get("Accept", "")

    def read_body(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self.reply(411, {"error": "send the body with a Content-Length"})
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.reply(413, {"error": "the body is limited to 1 MB"})
            return None
        return self.rfile.read(length) if length else b""

    def reply(self, code, body, extra=(), ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def handle_request(self):
        body = self.read_body()
        if body is None:
            return
        path = self.path.split("?", 1)[0]
        if not allowed(path):
            return self.reply(404, {"error": "Not found"})
        cookies = self.cookies()
        if path == "/_gk/beat.js":
            return self.reply(200, BEAT_JS.encode(), ctype="application/javascript")
        if path == "/_gk/claim.js":
            return self.reply(200, CLAIM_JS.encode(), ctype="application/javascript")
        if path == "/_gk/beat":
            info = GATE.signal(cookies.get(SEAT_COOKIE))
            return self.reply(200, info) if info else self.reply(409, {"reason": "seatReleased"})
        if path == "/_gk/claim":
            return self.claim(cookies, body)
        if path == "/_gk/health":
            return self.reply(200, GATE.health())
        if path.startswith("/_gk/"):
            return self.reply(404, {"error": "Not found"})
        # the seat's own path of the gatekeeper is not the visitors' (any spelling of it)
        spelled = re.sub(r"/+", "/", unquote(path).lower())
        if "/demo/seat" in spelled:
            return self.reply(403, {"error": "Only the gatekeeper tells a seat its number"})
        seat = GATE.holder(cookies.get(SEAT_COOKIE))
        held = seat is not None
        if not held:
            token = SUPPLIER_API.match(path) or SUPPLIER_PAGE.match(path) or self.supplier_file(path)
            if token:
                seat = GATE.by_token(token.group(1))
        if seat is None:
            if not self.is_page_request():
                return self.reply(409, {"reason": "noSeat", "error": "No demo seat: open the page /dock-door/ to get one"})
            return self.claim_page()
        if self.command == "POST" and spelled.rstrip("/") == START_OVER_PATH:
            if not seat.restart.acquire(blocking=False):
                return self.reply(429, {"reason": "startOverRunning", "error": "This morning is being started over already; wait for it"})
            try:
                return self.proxy(seat, body, held)
            finally:
                seat.restart.release()
        self.proxy(seat, body, held)

    def supplier_file(self, path):
        """A file of the supplier page (its CSS and script), asked without a cookie: the token of the page in its Referer."""
        if self.command not in ("GET", "HEAD") or self.is_page_request() or not path.startswith("/dock-door/"):
            return None
        return SUPPLIER_PAGE.match(urlsplit(self.headers.get("Referer", "")).path or "")

    def visitor(self, body):
        """Where a claim comes from: the address the limit counts (CF-Connecting-IP), a hash of the address for the log,
        the User-Agent and the page it was made on."""
        ip = self.headers.get("CF-Connecting-IP", "").strip()[:64]
        seen = ip or self.client_address[0]
        try:
            page = json.loads(body.decode("utf-8") or "{}").get("path", "")
        except (ValueError, AttributeError, UnicodeDecodeError):
            page = ""
        return {"limited": hmac.new(KEY, ("ip." + ip).encode(), hashlib.sha256).hexdigest()[:16] if ip else None,
                "address": hmac.new(KEY, ("ip." + seen).encode(), hashlib.sha256).hexdigest()[:10],
                "agent": printable(self.headers.get("User-Agent", "")), "path": printable(page)}

    def claim(self, cookies, body):
        if self.command != "POST":
            return self.reply(405, {"error": "POST /_gk/claim"}, [("Allow", "POST")])
        seat = GATE.holder(cookies.get(SEAT_COOKIE))
        if seat is not None:
            return self.reply(200, {"seat": seat.n, "seats": len(GATE.seats)})
        seat, value, w = GATE.take(cookies.get(WAIT_COOKIE), self.visitor(body))
        if seat is not None:
            GATE.tell(seat)
            return self.reply(200, {"seat": seat.n, "seats": len(GATE.seats)},
                              [("Set-Cookie", cookie(SEAT_COOKIE, signed("seat", value))), ("Set-Cookie", cookie(WAIT_COOKIE, "", clear=True))])
        if value is None:
            return self.reply(429, {"seat": None, "reason": "addressLimit", "limit": w["limit"], "place": None, "waitSeconds": None,
                                    "state": "Your network holds {} seats of the demo already, the most one address may.".format(w["limit"]),
                                    "wait": "Close one of those tabs: this page opens the app when a seat is free."},
                              [("Set-Cookie", cookie(WAIT_COOKIE, "", clear=True))])
        if w["wait"] is None:
            state, text, seconds = "The seats are being prepared.", "This usually takes a few minutes.", None
        else:
            state = "The only seat is taken right now." if len(GATE.seats) == 1 else "All seats are taken right now."
            text, seconds = "Your seat is free in {} at most.".format(span(w["wait"])), int(w["wait"])
        self.reply(200, {"seat": None, "place": w["place"], "waitSeconds": seconds, "state": state, "wait": text},
                   [("Set-Cookie", cookie(WAIT_COOKIE, signed("wait", value)))])

    def claim_page(self):
        video = '<p>Meanwhile, <a href="{}">watch the video</a>.</p>\n'.format(html.escape(VIDEO_URL)) if VIDEO_URL else ""
        page = CLAIM_PAGE.format(video=video, lease=span(LEASE), idle=span(IDLE))
        self.reply(200, page.encode(), ctype="text/html; charset=utf-8")

    def proxy(self, seat, body, beat):
        if not seat.slots.acquire(timeout=SEAT_WAIT):
            return self.reply(429, {"reason": "seatBusy", "error": "Too many requests to this demo seat at once; try again"})
        try:
            self.forward(seat, body, beat)
        finally:
            seat.slots.release()

    def forward(self, seat, body, beat):
        u = urlsplit(seat.url)
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=PROXY_TIMEOUT)
        try:
            conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", u.netloc)
            for name, value in self.headers.items():
                low = name.lower()
                if low in HOP or low in ("host", "accept-encoding", "content-length", "expect", KEY_HEADER.lower()):
                    continue
                if low == "cookie":
                    value = "; ".join(p.strip() for p in value.split(";")
                                      if p.strip().partition("=")[0] not in (SEAT_COOKIE, WAIT_COOKIE))
                    if not value:
                        continue
                conn.putheader(name, value)
            if body or self.command in ("POST", "PUT", "PATCH"):
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body or None)
            resp = conn.getresponse()
            data = resp.read()
            status, reason, headers = resp.status, resp.reason, resp.getheaders()
        except (OSError, http.client.HTTPException) as e:
            log("seat {} did not answer {} {} ({})".format(seat.n, self.command, self.path.split("?", 1)[0], type(e).__name__))
            return self.reply(502, {"reason": "seatNotAnswering", "error": "The demo seat did not answer; try again"})
        finally:
            conn.close()
        ctype = encoding = ""
        for name, value in headers:
            if name.lower() == "content-type":
                ctype = value.lower()
            elif name.lower() == "content-encoding":
                encoding = value.lower()
        # the script of the signal only for the holder of the seat's cookie (not for a supplier page opened by its token)
        if beat and ctype.startswith("text/html") and encoding in ("", "identity") and self.command != "HEAD":
            data = add_script(data)
        elif ctype.startswith("application/json") and encoding in ("", "identity"):
            GATE.remember(seat, data)
        self.send_response(status, reason)
        head = self.command == "HEAD"
        for name, value in headers:
            low = name.lower()
            if low in HOP or (low == "content-length" and not head):
                continue
            if low == "location":
                value = own_location(value, u)
            self.send_header(name, value)
        if status not in (204, 304) and not head:
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def add_script(page):
    """The page with the script of the signal before its last </body> (at its end without one)."""
    at = page.lower().rfind(b"</body>")
    return page[:at] + SCRIPT_TAG + page[at:] if at >= 0 else page + SCRIPT_TAG


def own_location(value, seat_url):
    """A redirect to the seat's own address becomes a path on the gatekeeper's."""
    u = urlsplit(value)
    if u.scheme in ("http", "https") and u.hostname == seat_url.hostname and (u.port or 80) == (seat_url.port or 80):
        return (u.path or "/") + ("?" + u.query if u.query else "")
    return value


GATE = Gate(SEATS)


def main():
    if not 1 <= len(SEATS) <= 4:
        sys.exit("SEATS: one to four seat addresses, separated by commas")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGUSR1, lambda *_: setattr(GATE, "recheck", True))
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    log("listening on {}:{}, {} seats: {}".format(HOST, server.server_address[1], len(SEATS), ", ".join(SEATS)))
    threading.Thread(target=GATE.run, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
