/// A supplier's answer, as the service DockDoor.Supplier.Service takes it (DockDoor.Supplier.Ask.Record).
Class DockDoor.Supplier.AnswerRequest Extends Ens.Request
{

/// The supplier of the page the answer came from; "" on the recorded day (the supplier of the truck).
Property supplierId As %String;

/// The answer as JSON: shipmentId, newDate, lines.
Property body As %String(MAXLEN = "");

/// supplier page or recorded.
Property source As %String;

/// When the answer came, warehouse time.
Property at As %String;

}
