/// A scan of the dock door, as the service DockDoor.Gate.Service takes it and the operation DockDoor.Gate.Receive
/// writes it into SCO: a truck's arrival or a lot's move.
Class DockDoor.Gate.EventRequest Extends Ens.Request
{

/// arrival or move.
Property kind As %String;

/// The scan as JSON: arrival {shipmentId[, at][, lines]}, move {lotNumber[, to][, at]}.
Property body As %String(MAXLEN = "");

/// Who scanned (the login of the request).
Property by As %String(MAXLEN = 128);

}
