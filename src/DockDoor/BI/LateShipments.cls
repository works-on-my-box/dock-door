/// Power BI report, the late shipments of a supplier: one row per supply shipment delivered late by the SCO rule of
/// SupplyShipmentCube (more than 8 hours after the committed time of arrival) or not arrived and more than 8 hours past
/// its committed time on the warehouse clock. Promised: the committed time of arrival; Arrived: the actual time;
/// Expected: the estimated time of arrival as SCO has it (a supplier's answer writes his new date there); DaysLate:
/// arrived minus promised, for a shipment on the way the clock minus promised (late so far).
Class DockDoor.BI.LateShipments [ ClassType = view, CompileAfter = DockDoor.BI.Report, DdlAllowed, Not ProcedureBlock, Owner = {_SYSTEM}, SqlTableName = LateShipments, ViewQuery = {
SELECT sh.supplierId AS SupplierId, %EXACT(s.name) AS Supplier, sh.uid AS TruckId, SUBSTRING(sh.uid, 1, 8) AS Truck,
    sh.purchaseOrder AS PurchaseOrder,
    CASE WHEN sh.actualTimeOfArrival IS NULL THEN 'On the way, past the promised time' ELSE 'Arrived late' END AS State,
    sh.committedTimeOfArrival AS Promised, sh.actualTimeOfArrival AS Arrived, sh.estimatedTimeOfArrival AS Expected,
    CAST(ROUND(DATEDIFF(ss, sh.committedTimeOfArrival, COALESCE(sh.actualTimeOfArrival, DockDoor_BI.Now())) / 86400.0, 1) AS NUMERIC(6, 1)) AS DaysLate
FROM SC_Data.SupplyShipment sh JOIN SC_Data.Supplier s ON s.uid = sh.supplierId
WHERE (sh.actualTimeOfArrival IS NOT NULL AND DATEDIFF(ss, sh.committedTimeOfArrival, sh.actualTimeOfArrival) > 28800)
    OR (sh.actualTimeOfArrival IS NULL AND DATEDIFF(ss, sh.committedTimeOfArrival, DockDoor_BI.Now()) > 28800)
} ]
{

}
