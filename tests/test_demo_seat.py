"""The seat of the online demo on a local install (./setup.sh, no DOCKDOOR_SEAT_KEY in the container): POST
/api/dock-door/demo/seat answers 404 notADemoSeat, and GET /door/today has no demo seat. The
gatekeeper itself: tests/test_gatekeeper.py (stub seats); the seats behind it: docker-compose.demo.yml."""


def run(t):
    seat = {"seat": 1, "seats": 2, "leaseEndsInSeconds": 1200}
    status, body = t.call("/api/dock-door/demo/seat", method="POST", body=seat)
    t.check("demo seat: a local install is no seat of the online demo (404 notADemoSeat)", (404, "notADemoSeat"),
            (status, body.get("reason") if isinstance(body, dict) else body))
    t.check("demo seat: door/today of a local install has no demo seat", None, t.get("/api/dock-door/door/today")["demo"])
