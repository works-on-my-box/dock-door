/// Supply shipments in transit by their delivery window on the day of the warehouse clock (DockDoor.Supplier.Window):
/// in the window, missed or due later. The KPI MissedWindows reads it, and SCO opens one SupplierOwesDate issue for
/// each missed truck (the listing gives SCO the shipment's uid). The state depends on the clock and on the suppliers'
/// answers, so DockDoor.Supplier.Window.Refresh builds the cube again whenever either moves.
Class DockDoor.Data.MissedWindowCube Extends %DeepSee.CubeDefinition [ DependsOn = (SC.Data.SupplyShipment, DockDoor.Supplier.Window) ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="MissedWindowCube" displayName="Trucks in transit by delivery window" description="Supply shipments in transit: in their delivery window, missed it or due later, on the day of the warehouse clock" sourceClass="SC.Data.SupplyShipment" buildRestriction="actualTimeOfArrival IS NULL" countMeasureName="%COUNT" defaultListing="Trucks">
  <dimension name="window" displayName="Delivery window" hasAll="false">
    <hierarchy name="H1">
      <level name="state" displayName="Window" sourceExpression="##class(DockDoor.Supplier.Window).State(%source.uid, %source.supplierId, %source.committedTimeOfArrival)"/>
    </hierarchy>
  </dimension>
  <dimension name="supplier" displayName="Supplier" hasAll="false">
    <hierarchy name="H1">
      <level name="name" displayName="Supplier" sourceExpression="##class(DockDoor.Supplier.Window).SupplierName(%source.supplierId)"/>
    </hierarchy>
  </dimension>
  <measure name="Trucks" displayName="Trucks" sourceExpression="1" aggregate="SUM"/>
  <listing name="Trucks" fieldList="uid,supplierId,committedTimeOfArrival,estimatedTimeOfArrival,updatedEta"/>
</cube>
}

}
