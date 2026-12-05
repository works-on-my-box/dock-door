/// Supplier delivery cube for the Supplier Performance KPI. It inherits the SCO cube SupplyShipmentCube
/// as is, so "on time" is the SCO definition (dimension actualVsCommittedDelivery: actual time of arrival
/// against the committed time of arrival, Early / OnTime within 8 hours / Late), and adds the purchase order
/// each supply shipment delivers (SC_Data.SupplyShipment.purchaseOrder, filled by the loader from the
/// shipment lines). Only delivered shipments are in the cube: the KPIs count only them, and the SCO KPI API
/// fails (DIVIDE) on a percentage KPI split by purchase order when an order has no delivered shipment yet.
Class DockDoor.Data.SupplierDeliveryCube Extends %DeepSee.CubeDefinition [ DependsOn = (SC.Data.SupplyShipment, SC.Core.Analytics.Cube.SupplyShipmentCube) ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="SupplierDeliveryCube" displayName="Supplier delivery" description="Delivered supply shipments: SCO SupplyShipmentCube with the purchase order of each shipment" inheritsFrom="SupplyShipmentCube" sourceClass="SC.Data.SupplyShipment" buildRestriction="actualTimeOfArrival IS NOT NULL" countMeasureName="%COUNT" defaultListing="SupplierDeliveryListing">
  <dimension name="purchaseOrder" displayName="Purchase order" description="Purchase order the shipment delivers" hasAll="false">
    <hierarchy name="H1">
      <level name="order" displayName="Purchase order" sourceProperty="purchaseOrder" nullReplacement="None"/>
    </hierarchy>
  </dimension>
  <listing name="SupplierDeliveryListing" fieldList="uid,purchaseOrder,supplierId,status,committedTimeOfArrival,actualTimeOfArrival,requestedTimeOfArrival,carrierId"/>
</cube>
}

}
