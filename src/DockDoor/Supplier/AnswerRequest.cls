/// A supplier's answer, as the service DockDoor.Supplier.Service takes it (DockDoor.Supplier.Ask.Record).
Class DockDoor.Supplier.AnswerRequest Extends Ens.Request
{

/// The question (issue uid) of the link the answer came from; "" on the recorded day (the open issue of the truck).
Property question As %String;

/// The answer as JSON: shipmentId, newDate, lines.
Property body As %String(MAXLEN = "");

/// supplier page or recorded.
Property source As %String;

/// When the answer came, warehouse time.
Property at As %String;

}
