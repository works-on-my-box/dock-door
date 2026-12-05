/// The result of an answer: an HTTP status code and its JSON body.
Class DockDoor.Supplier.AnswerResponse Extends Ens.Response
{

Property code As %Integer;

Property body As %String(MAXLEN = "");

}
