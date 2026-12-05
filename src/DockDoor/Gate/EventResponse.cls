/// The result of a scan of the dock door: an HTTP status code and its JSON body.
Class DockDoor.Gate.EventResponse Extends Ens.Response
{

Property code As %Integer;

Property body As %String(MAXLEN = "");

}
