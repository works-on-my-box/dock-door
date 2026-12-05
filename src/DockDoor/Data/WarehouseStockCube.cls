/// Warehouse stock on asOf, for the expiring inventory KPIs. It inherits the SCO cube ProductInventoryCube as
/// is and adds the status of each lot on asOf by the Next-Expiring Lot rule (DockDoor.AsOf.LotStatus):
/// Expired, Too soon to ship (expires within 3 weeks of asOf) or Can ship. The SCO aging status of
/// ProductInventoryCube counts 7 days from the day the cube is built and stays in the cube unchanged.
Class DockDoor.Data.WarehouseStockCube Extends %DeepSee.CubeDefinition [ DependsOn = (SC.Data.ProductInventory, SC.Core.Analytics.Cube.ProductInventoryCube, DockDoor.AsOf) ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="WarehouseStockCube" displayName="Warehouse stock on asOf" description="Inventory lots: SCO ProductInventoryCube with the status of each lot on asOf by the next-expiring lot rule" inheritsFrom="ProductInventoryCube" sourceClass="SC.Data.ProductInventory" countMeasureName="%COUNT" defaultListing="Lots">
  <dimension name="shipRule" displayName="Lot status on asOf" description="Next-expiring lot rule on asOf: Expired, Too soon to ship (expires within 3 weeks) or Can ship">
    <hierarchy name="H1">
      <level name="status" displayName="Lot status on asOf" sourceExpression="##class(DockDoor.AsOf).LotStatus(%source.expirationDate)"/>
    </hierarchy>
  </dimension>
  <listing name="Lots" fieldList="uid,productId,siteLocationId,quantity,quantityUom,expirationDate"/>
</cube>
}

}
