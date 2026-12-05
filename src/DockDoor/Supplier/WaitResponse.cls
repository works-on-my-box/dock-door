/// What happened to a waiting issue (DockDoor.Supplier.Ask.Outcome): answered, arrived, silent, closed, reset or
/// duplicate (another process already waits on the issue).
Class DockDoor.Supplier.WaitResponse Extends Ens.Response
{

Property outcome As %String;

/// Who answered: the supplier's name.
Property by As %String(MAXLEN = 128);

Property note As %String(MAXLEN = 512);

}
