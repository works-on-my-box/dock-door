/// Power BI report, the suppliers: one row per supplier, the filter of the report. Delivered, OnTime and Late are the
/// SCO rule of SupplyShipmentCube (actual time of arrival against the committed one, late above 8 hours), the numbers of
/// the task 1 KPIs SupplierOnTimeDelivery (OnTime of Delivered) and SupplierLateDeliveries (Late) by supplier.
/// InTransit: shipments not arrived; PastPromised: those of them more than 8 hours past the committed time of arrival on
/// the warehouse clock (late if they came now).
Class DockDoor.BI.Suppliers [ ClassType = view, CompileAfter = DockDoor.BI.Report, DdlAllowed, Not ProcedureBlock, Owner = {_SYSTEM}, SqlTableName = Suppliers, ViewQuery = {
SELECT s.uid AS SupplierId, %EXACT(s.name) AS Supplier,
    (SELECT COUNT(*) FROM SC_Data.SupplyShipment d WHERE d.supplierId = s.uid AND d.actualTimeOfArrival IS NOT NULL) AS Delivered,
    (SELECT COUNT(*) FROM SC_Data.SupplyShipment d WHERE d.supplierId = s.uid AND d.actualTimeOfArrival IS NOT NULL
        AND DATEDIFF(ss, d.committedTimeOfArrival, d.actualTimeOfArrival) <= 28800) AS OnTime,
    (SELECT COUNT(*) FROM SC_Data.SupplyShipment d WHERE d.supplierId = s.uid AND d.actualTimeOfArrival IS NOT NULL
        AND DATEDIFF(ss, d.committedTimeOfArrival, d.actualTimeOfArrival) > 28800) AS Late,
    (SELECT COUNT(*) FROM SC_Data.SupplyShipment d WHERE d.supplierId = s.uid AND d.actualTimeOfArrival IS NULL) AS InTransit,
    (SELECT COUNT(*) FROM SC_Data.SupplyShipment d WHERE d.supplierId = s.uid AND d.actualTimeOfArrival IS NULL
        AND DATEDIFF(ss, d.committedTimeOfArrival, DockDoor_BI.Now()) > 28800) AS PastPromised
FROM SC_Data.Supplier s
} ]
{

}
