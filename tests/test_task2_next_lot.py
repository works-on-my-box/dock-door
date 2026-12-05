"""Task 2, Next-Expiring Lot API: GET /api/dock-door/lots/next against the rule computed from
productInventory.csv and products.csv of the dataset the app loaded, without IRIS.

The rule: a lot is in stock when its quantity is above 0. With asOf (default: the app's asOf, 2026-12-11, the day of
the snapshot) and minDays (default 21), an in-stock lot is skipped as expired when it expires before
asOf 00:00, and as too soon to ship when it expires before asOf + minDays days, 00:00. Of the other
lots the earliest expiration wins, equal ones by the smaller lot id. An item that is not in
products.csv: 404 unknownItem; an item with no such lot: 404 noLotToShip.
"""
from datetime import date, timedelta
from urllib.parse import urlencode

MIN_DAYS = 21
PATH = "/api/dock-door/lots/next"


def day_of(ts):
    return date.fromisoformat(ts[:10])


def in_stock(lots, item):
    return [r for r in lots if r["ProductId"] == item and float(r["Quantity"]) > 0]


def expected(lots, products, item, as_of, min_days=MIN_DAYS):
    """(HTTP status, answer without the error text) the rule gives for the item."""
    if item not in products:
        return 404, {"reason": "unknownItem", "item": item}
    start = date.fromisoformat(as_of)
    cutoff = start + timedelta(days=min_days)
    start_ts, cutoff_ts = start.isoformat() + " 00:00:00", cutoff.isoformat() + " 00:00:00"
    stock = in_stock(lots, item)
    answer = {"item": item, "asOf": start.isoformat(), "minDays": min_days, "shipByCutoff": cutoff.isoformat(),
              "skippedLots": {"expired": sum(r["ExpirationDate"] < start_ts for r in stock),
                              "tooSoonToShip": sum(start_ts <= r["ExpirationDate"] < cutoff_ts for r in stock)}}
    good = sorted((r for r in stock if r["ExpirationDate"] >= cutoff_ts), key=lambda r: (r["ExpirationDate"], r["id"]))
    if not good:
        answer["reason"] = "noLotToShip"
        return 404, answer
    lot = good[0]
    answer["lot"] = {"lotId": lot["id"], "location": lot["LocationId"], "quantity": float(lot["Quantity"]),
                     "uom": lot["UoM"], "expirationDate": lot["ExpirationDate"]}
    return 200, answer


def got(t, item, **params):
    status, body = t.call(PATH + "?" + urlencode(dict(item=item, **params)))
    if isinstance(body, dict):
        body = {k: v for k, v in body.items() if k != "error"}  # the error text is for people
    return status, body


def run(t):
    lots = t.csv("productInventory.csv")
    products = [r["ID"] for r in t.csv("products.csv")]
    items = sorted({r["ProductId"] for r in lots})

    # every item with lots, at the app's asOf
    answers = {}
    for item in items:
        answers[item] = expected(lots, products, item, t.as_of)
        t.check("task 2: {} at {}".format(item, t.as_of), answers[item], got(t, item))

    # items of products.csv with no lot in stock are known items: 404 noLotToShip, not unknownItem
    empty = [p for p in products if not in_stock(lots, p)]
    t.check_map("task 2: items of products.csv with no lot in stock: 404 noLotToShip",
                {p: expected(lots, products, p, t.as_of) for p in empty}, {p: got(t, p) for p in empty})

    # a known item whose lots are all expired or too soon to ship
    last = max(day_of(r["ExpirationDate"]) for r in in_stock(lots, "PART003"))
    as_of = (last - timedelta(days=MIN_DAYS - 1)).isoformat()
    t.check("task 2: PART003 at {}: no lot left to ship, 404 noLotToShip".format(as_of),
            expected(lots, products, "PART003", as_of), got(t, "PART003", asOf=as_of))

    # a lot with quantity 0 is not in stock: asOf moved so that it would be the next lot to ship
    for r in (r for r in lots if float(r["Quantity"]) <= 0):
        as_of = (day_of(r["ExpirationDate"]) - timedelta(days=MIN_DAYS)).isoformat()
        t.check("task 2: {} at {}: lot {} with quantity 0 is skipped".format(r["ProductId"], as_of, r["id"][:8]),
                expected(lots, products, r["ProductId"], as_of), got(t, r["ProductId"], asOf=as_of))

    # ship-by boundary: the winning lot closest to the cutoff; asOf moved so that the lot expires on
    # the cutoff day (taken), one day earlier, and one day later (too soon to ship)
    item = min((a[1]["lot"]["expirationDate"], i) for i, a in answers.items() if a[0] == 200)[1]
    lot = answers[item][1]["lot"]
    edge = day_of(lot["expirationDate"]) - timedelta(days=MIN_DAYS)
    for shift in (0, -1, 1):
        as_of = (edge + timedelta(days=shift)).isoformat()
        t.check("task 2: ship-by boundary: {} at {} (lot {} expires {})".format(item, as_of, lot["lotId"][:8], lot["expirationDate"]),
                expected(lots, products, item, as_of), got(t, item, asOf=as_of))
    status, body = got(t, item, asOf=edge.isoformat())
    t.check("task 2: ship-by boundary: a lot expiring on the cutoff day is taken",
            (edge + timedelta(days=MIN_DAYS)).isoformat() + " " + lot["lotId"],
            "{} {}".format(body.get("shipByCutoff"), (body.get("lot") or {}).get("lotId")))
    status, body = got(t, item, asOf=(edge + timedelta(days=1)).isoformat())
    t.check("task 2: ship-by boundary: one day later the same lot is too soon to ship, not taken",
            False, (body.get("lot") or {}).get("lotId") == lot["lotId"])

    # expiry boundary: the earliest in-stock lot is too soon to ship on the day it expires, expired the next day
    first = min((r["ExpirationDate"], r["ProductId"], r["id"]) for r in lots if float(r["Quantity"]) > 0)
    item, gone = first[1], day_of(first[0])
    same_day = sum(day_of(r["ExpirationDate"]) == gone for r in in_stock(lots, item))
    for as_of in (gone, gone + timedelta(days=1)):
        t.check("task 2: expiry boundary: {} at {} (lot {} expires {})".format(item, as_of.isoformat(), first[2][:8], first[0]),
                expected(lots, products, item, as_of.isoformat()), got(t, item, asOf=as_of.isoformat()))
    before, after = got(t, item, asOf=gone.isoformat())[1], got(t, item, asOf=(gone + timedelta(days=1)).isoformat())[1]
    t.check("task 2: expiry boundary: a lot is expired from the day after its expiration date",
            same_day, after["skippedLots"]["expired"] - before["skippedLots"]["expired"])

    # lots skipped for both reasons at the app's asOf
    both = [i for i, a in answers.items() if a[1]["skippedLots"]["expired"] and a[1]["skippedLots"]["tooSoonToShip"]]
    t.check("task 2: lots skipped for both reasons ({})".format(both[0] if both else "no such item"),
            answers[both[0]][1]["skippedLots"] if both else "an item with expired and too-soon lots",
            got(t, both[0])[1].get("skippedLots") if both else None)

    # optional parameters and spelling
    t.check("task 2: PART003 with minDays=7", expected(lots, products, "PART003", t.as_of, min_days=7), got(t, "PART003", minDays=7))
    t.check("task 2: PART003 with location=LOC-WARE-001", answers["PART003"], got(t, "PART003", location="LOC-WARE-001"))
    t.check("task 2: part003 is read as PART003", answers["PART003"], got(t, "part003"))

    # errors
    t.check("task 2: unknown item PART999: 404 unknownItem", expected(lots, products, "PART999", t.as_of), got(t, "PART999"))
    bad = ["", "?item=", "?item=PART003&asOf=11.12.2026", "?item=PART003&asOf=2026-12-1", "?item=PART003&asOf=2026-02-30",
           "?item=PART003&minDays=abc", "?item=PART003&minDays=-1"]
    answers_bad = {}
    for q in bad:
        status, body = t.call(PATH + q)
        answers_bad[q or "(no parameters)"] = (status, body.get("reason") if isinstance(body, dict) else body)
    t.check_map("task 2: missing or bad parameters: 400 badRequest", {q: (400, "badRequest") for q in answers_bad}, answers_bad)
    t.check("task 2: no login: 401", 401, t.call(PATH + "?item=PART003", auth=False)[0])
