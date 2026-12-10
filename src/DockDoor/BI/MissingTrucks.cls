/// Power BI report, "Whose truck to call first": one row per truck that missed its delivery window today, in the order of
/// "Missing" on Sam's page (src/python/door_today.py), counted from SCO alone. Today is the day of the warehouse clock.
/// - In transit: shipped by today and not delivered by today. Its window: from the committed date to that date plus the
///   supplier's usual delay, the 80th percentile (nearest rank) of the days between the committed date and the delivery
///   of his shipments delivered by today, at least 0 (DockDoor.Supplier.Window). Missed: the window ended before today;
///   DaysLate: days since the last day of the window.
/// - Usable: units at the warehouse in lots that expire 21 days after today or later (task 2). A part is under its floor
///   when its usable stock is below its lower threshold. The truck's part under the floor (Part, Usable, Floor, ShortBy,
///   OnTruck): of its lines, the part furthest below its floor (usable as a share of the floor), the first line on a tie.
/// - CallOrder: the trucks whose supplier has not answered first, then those with an answer; in each, the trucks with a
///   part under the floor, furthest below first; on a tie, the truck that brings the part back above the floor (usable
///   plus the units of the trucks promised for today plus its own), then the later truck; then the other trucks, the
///   later first; then by shipment id. The page also leaves out of "back above the floor" a line of today's trucks whose
///   supplier notice gives a short label date (the door's records, not SCO); that only decides a tie.
/// - The question to the supplier, as SCO keeps it: the latest issue of the KPI MissedWindows on the truck, its status
///   and its text (the description while it is open, the resolution note once closed: "New date ... from ..."); the
///   supplier's answer (SupplierAnswer): his new date and when he gave it.
Class DockDoor.BI.MissingTrucks [ ClassType = view, CompileAfter = DockDoor.BI.Report, DdlAllowed, Not ProcedureBlock, Owner = {_SYSTEM}, SqlTableName = MissingTrucks, ViewQuery = {
SELECT ROW_NUMBER() OVER (ORDER BY m.Answered, CASE WHEN m.Share IS NULL THEN 1 ELSE 0 END, COALESCE(m.Share, 0),
        CASE WHEN m.Usable + COALESCE(td.qty, 0) + m.OnTruck >= m.Floor THEN 0 ELSE 1 END, m.DaysLate DESC, %EXACT(m.TruckId)) AS CallOrder,
    m.SupplierId, %EXACT(s.name) AS Supplier, m.TruckId, SUBSTRING(m.TruckId, 1, 8) AS Truck, m.DaysLate,
    m.Part, m.Usable, m.Floor, m.Floor - m.Usable AS ShortBy, m.OnTruck,
    (SELECT TOP 1 i.status FROM SC_Data.Issue i WHERE i.triggerType = 'KPI' AND i.triggerObjectId = 'MissedWindows'
        AND i.impactedObjectId = m.TruckId ORDER BY i.ID DESC) AS IssueStatus,
    (SELECT TOP 1 CASE WHEN i.status = 'closed' THEN i.resolutionNote ELSE i.description END FROM SC_Data.Issue i
        WHERE i.triggerType = 'KPI' AND i.triggerObjectId = 'MissedWindows' AND i.impactedObjectId = m.TruckId ORDER BY i.ID DESC) AS Question,
    (SELECT TOP 1 a.newEta FROM SC_Data.SupplierAnswer a WHERE a.supplyShipmentId = m.TruckId
        AND (a.reason IS NULL OR a.reason <> 'refused line') ORDER BY a.answeredAt DESC, a.ID DESC) AS NewDate,
    (SELECT TOP 1 a.answeredAt FROM SC_Data.SupplierAnswer a WHERE a.supplyShipmentId = m.TruckId
        AND (a.reason IS NULL OR a.reason <> 'refused line') ORDER BY a.answeredAt DESC, a.ID DESC) AS AnsweredAt
FROM (SELECT t.TruckId, t.SupplierId, t.DaysLate, c.Item, c.Part, c.Usable, c.Floor, c.Share, c.Qty AS OnTruck,
        CASE WHEN EXISTS (SELECT 1 FROM SC_Data.SupplierAnswer a WHERE a.supplyShipmentId = t.TruckId
            AND (a.reason IS NULL OR a.reason <> 'refused line')) THEN 1 ELSE 0 END AS Answered
    FROM (SELECT sh.uid AS TruckId, sh.supplierId AS SupplierId,
            DATEDIFF(dd, sh.committedTimeOfArrival, DockDoor_BI.Today()) - COALESCE(u.Usual, 0) AS DaysLate
        FROM SC_Data.SupplyShipment sh LEFT JOIN (
            SELECT x.supplierId, CASE WHEN x.delay < 0 THEN 0 ELSE x.delay END AS Usual
            FROM (SELECT supplierId, DATEDIFF(dd, committedTimeOfArrival, actualTimeOfArrival) AS delay,
                    ROW_NUMBER() OVER (PARTITION BY supplierId ORDER BY DATEDIFF(dd, committedTimeOfArrival, actualTimeOfArrival)) AS rn,
                    COUNT(*) OVER (PARTITION BY supplierId) AS n
                FROM SC_Data.SupplyShipment WHERE actualTimeOfArrival IS NOT NULL AND committedTimeOfArrival IS NOT NULL
                    AND DATEDIFF(dd, actualTimeOfArrival, DockDoor_BI.Today()) >= 0) x
            WHERE x.rn = FLOOR((4 * x.n + 4) / 5)) u ON u.supplierId = sh.supplierId
        WHERE sh.actualShipDate IS NOT NULL AND DATEDIFF(dd, sh.actualShipDate, DockDoor_BI.Today()) >= 0
            AND (sh.actualTimeOfArrival IS NULL OR DATEDIFF(dd, sh.actualTimeOfArrival, DockDoor_BI.Today()) < 0)
            AND DATEDIFF(dd, sh.committedTimeOfArrival, DockDoor_BI.Today()) > COALESCE(u.Usual, 0)) t
    LEFT JOIN (SELECT l.supplyShipmentId AS TruckId, l.productId AS Item, l.quantityShipped AS Qty, f.Part, f.Usable, f.Floor,
            f.Usable / f.Floor AS Share,
            ROW_NUMBER() OVER (PARTITION BY l.supplyShipmentId ORDER BY f.Usable / f.Floor, l.lineNumber) AS pick
        FROM SC_Data.SupplyShipmentLine l JOIN (
            SELECT th.productId AS Item, %EXACT(p.name) AS Part, th.quantityLowerThreshold AS Floor, COALESCE(us.qty, 0) AS Usable
            FROM SC_Data.InventoryThreshold th JOIN SC_Data.Product p ON p.uid = th.productId
                LEFT JOIN (SELECT productId, SUM(quantity) AS qty FROM SC_Data.ProductInventory
                    WHERE siteLocationId = 'LOC-WARE-001' AND quantity > 0 AND DATEDIFF(dd, DockDoor_BI.Today(), expirationDate) >= 21
                    GROUP BY productId) us ON us.productId = th.productId
            WHERE th.siteLocationId = 'LOC-WARE-001' AND %EXACT(p.type) = 'Part' AND COALESCE(us.qty, 0) < th.quantityLowerThreshold) f
            ON f.Item = l.productId) c ON c.TruckId = t.TruckId AND c.pick = 1) m
LEFT JOIN SC_Data.Supplier s ON s.uid = m.SupplierId
LEFT JOIN (SELECT l.productId, SUM(l.quantityShipped) AS qty FROM SC_Data.SupplyShipmentLine l
        JOIN SC_Data.SupplyShipment sh ON sh.uid = l.supplyShipmentId
    WHERE sh.actualShipDate IS NOT NULL AND DATEDIFF(dd, sh.actualShipDate, DockDoor_BI.Today()) >= 0
        AND (sh.actualTimeOfArrival IS NULL OR DATEDIFF(dd, sh.actualTimeOfArrival, DockDoor_BI.Today()) < 0)
        AND DATEDIFF(dd, sh.committedTimeOfArrival, DockDoor_BI.Today()) = 0
    GROUP BY l.productId) td ON td.productId = m.Item
} ]
{

}
