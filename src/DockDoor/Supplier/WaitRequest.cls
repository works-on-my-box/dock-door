/// From the process AskProcess to the operation Wait: wait until what the issue waits for happens (an answer, the
/// truck, the due time on the warehouse clock).
Class DockDoor.Supplier.WaitRequest Extends Ens.Request
{

Property issueId As %String(MAXLEN = 256);

/// The time the answer is due (YYYY-MM-DD HH:MM:SS); "" waits without a due time.
Property due As %String;

}
