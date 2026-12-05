/// Analytics cube over the hourly humidity readings (SCO data model object HumidityReading).
Class DockDoor.Data.HumidityCube Extends %DeepSee.CubeDefinition [ DependsOn = SC.Data.HumidityReading ]
{

XData Cube [ XMLNamespace = "http://www.intersystems.com/deepsee" ]
{
<cube name="HumidityCube" displayName="Warehouse humidity" sourceClass="SC.Data.HumidityReading" countMeasureName="Hours" countMeasureCaption="Hours">
  <dimension name="location" displayName="Location" hasAll="false">
    <hierarchy name="H1"><level name="id" displayName="Location" sourceProperty="locationId"/></hierarchy>
  </dimension>
  <dimension name="kind" displayName="Observed or forecast" hasAll="false">
    <hierarchy name="H1"><level name="kind" displayName="Kind" sourceProperty="kind"/></hierarchy>
  </dimension>
  <dimension name="humidityBand" displayName="Humidity band" hasAll="false">
    <hierarchy name="H1"><level name="band" displayName="Humidity band" sourceProperty="relativeHumidity" rangeExpression="(,85):Normal;[85,90):Damp;[90,):VeryDamp;"/></hierarchy>
  </dimension>
  <dimension name="readingTime" displayName="Reading time" type="time" sourceProperty="readingTime" hasAll="false">
    <hierarchy name="H1"><level name="day" displayName="Day" timeFunction="DayMonthYear"/></hierarchy>
  </dimension>
  <measure name="MaxHumidity" displayName="Max humidity" sourceProperty="relativeHumidity" aggregate="MAX"/>
  <measure name="AvgHumidity" displayName="Average humidity" sourceProperty="relativeHumidity" aggregate="AVG"/>
  <listing name="Readings" fieldList="uid,locationId,readingTime,relativeHumidity,kind,source"/>
</cube>
}

}
