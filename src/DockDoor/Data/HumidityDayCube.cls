/// Analytics cube over the forecast humidity days (SCO data model object HumidityDay). The WarehouseDampHours
/// KPI reads it, and SCO raises one issue for each day the KPI picks (the listing gives SCO the day's uid).
Class DockDoor.Data.HumidityDayCube Extends %DeepSee.CubeDefinition [ DependsOn = SC.Data.HumidityDay ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="HumidityDayCube" displayName="Warehouse humidity by day" sourceClass="SC.Data.HumidityDay" countMeasureName="Days" countMeasureCaption="Days">
  <dimension name="location" displayName="Location" hasAll="false">
    <hierarchy name="H1"><level name="id" displayName="Location" sourceProperty="locationId"/></hierarchy>
  </dimension>
  <dimension name="alert" displayName="Very damp hours forecast" hasAll="false">
    <hierarchy name="H1"><level name="status" displayName="Status" sourceProperty="veryDampHours" rangeExpression="(,1):None;[1,):Damp;"/></hierarchy>
  </dimension>
  <dimension name="forecastDay" displayName="Day" type="time" sourceProperty="forecastDay" hasAll="false">
    <hierarchy name="H1"><level name="day" displayName="Day" timeFunction="DayMonthYear"/></hierarchy>
  </dimension>
  <measure name="VeryDampHours" displayName="Very damp hours" sourceProperty="veryDampHours" aggregate="SUM"/>
  <measure name="PeakHumidity" displayName="Peak humidity" sourceProperty="peakHumidity" aggregate="MAX"/>
  <listing name="Days" fieldList="uid,locationId,forecastDay,veryDampHours,firstDampHour,peakHumidity"/>
</cube>
}

}
