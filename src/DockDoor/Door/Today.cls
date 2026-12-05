/// Sam's orders for today at the dock door: the answer of GET /api/dock-door/door/today, the page /dock-door/.
/// Embedded Python: src/python/door_today.py builds it from the SCO data model (SQL: products, suppliers, lower
/// thresholds, lots in stock, supply shipments and their lines; the task 1 KPI SupplierOnTimeDelivery; the humidity
/// readings and issues of task 3), the door's questions and orders in SCO (the warehouse clock DockDoor.Day, the
/// window rule DockDoor.Supplier.Window, the issues and processes of DockDoor.Supplier.Ask, SupplierAnswer,
/// DoorOrder) and the door's records of the day in data/gate/day.json (supplier notices with label dates, arrivals).
/// The rules are written at the top of door_today.py; ./test.sh checks the answer against tests/gate_numbers.py and
/// tests/gate_day.py, which count the same numbers from the CSV files.
/// Usage: write ##class(DockDoor.Door.Today).Json("2026-12-11")
Class DockDoor.Door.Today
{

/// The answer as a JSON string (ASCII) on the warehouse clock (DockDoor.Day). <var>asOf</var> YYYY-MM-DD. The demo
/// seat, when the gatekeeper of the online demo set one (POST /api/dock-door/demo/seat), is ^DockDoor("demo") (JSON:
/// seat, seats, leaseEndsAt in seconds since 1970); the answer gives seat, seats and leaseEndsInSeconds, the seconds
/// left now.
ClassMethod Json(asOf As %String) As %String [ Language = python ]
{
import importlib.util, json, os, time, iris
g = iris.gref("^DockDoor")
root = g.get(["root"], "/opt/dock-door") or "/opt/dock-door"
spec = importlib.util.spec_from_file_location("door_today", os.path.join(root, "src", "python", "door_today.py"))
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
demo = g.get(["demo"], "")
demo = json.loads(demo) if demo else None
if demo and "leaseEndsAt" in demo:
    demo = {"seat": demo["seat"], "seats": demo["seats"], "leaseEndsInSeconds": max(0, int(demo["leaseEndsAt"] - time.time()))}
out = door.build(door.ScoSource(iris), door.read_gate(os.path.join(root, "data", "gate")), asOf, demo)
return json.dumps(out, ensure_ascii=True)
}

}
