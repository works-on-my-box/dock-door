/// Store (sales) orders on asOf, for the late store orders KPI. It inherits the SCO cube SalesOrderCube as is
/// and adds the delivery status of each order against its committed delivery date on asOf
/// (DockDoor.AsOf.StoreOrderHoursLate): the SCO rule of the dimension latestDeliveryVsCommitted (latest
/// delivery of the order's shipments, more than 24 hours after the committed date is late), except that what
/// has not arrived by asOf arrives no earlier than asOf. The SCO dimension trusts the ETA of a shipment in
/// transit even when the ETA is already past, and leaves an order with no shipment Unknown.
Class DockDoor.Data.StoreOrderCube Extends %DeepSee.CubeDefinition [ DependsOn = (SC.Data.SalesOrder, SC.Core.Analytics.Cube.SalesOrderCube, DockDoor.AsOf) ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="StoreOrderCube" displayName="Store orders on asOf" description="Sales orders: SCO SalesOrderCube with the delivery status of each order on asOf" inheritsFrom="SalesOrderCube" sourceClass="SC.Data.SalesOrder" countMeasureName="%COUNT" defaultListing="StoreOrders">
  <dimension name="lateOnAsOf" displayName="Delivery vs committed on asOf" description="Latest delivery of the order (ETA in transit, no earlier than asOf when not arrived) against the committed delivery date: more than 24 hours after it is late">
    <hierarchy name="H1">
      <level name="status" displayName="Delivery status on asOf" sourceExpression="##class(DockDoor.AsOf).StoreOrderHoursLate(%source.uid, %source.committedDeliveryDate)" nullReplacement="Unknown" rangeExpression="(,24]:OnTime;(24,):Late;"/>
    </hierarchy>
  </dimension>
  <listing name="StoreOrders" fieldList="uid,customerId,orderStatus,orderValue,orderPlacedDate,committedDeliveryDate"/>
</cube>
}

}
