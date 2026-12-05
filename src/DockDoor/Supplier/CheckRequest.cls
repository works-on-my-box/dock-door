/// To the operation Wait: look at every waiting issue again (after an answer, a move of the warehouse clock, Sam's
/// "Call first" or a tick of the timer); with refresh, read the delivery windows again first
/// (DockDoor.Supplier.Window.Refresh); with start, start the process of every door issue that has none (a line Sam
/// turned back: DockDoor.Supplier.Window.StartAnalyses).
Class DockDoor.Supplier.CheckRequest Extends Ens.Request
{

Property refresh As %Boolean [ InitialExpression = 0 ];

Property start As %Boolean [ InitialExpression = 0 ];

Property reason As %String(MAXLEN = 200);

}
