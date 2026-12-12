/// Issue analysis process of the SupplierOwesDate issues in the SCO production: the company's way with a supplier who
/// owes the warehouse a date (a truck that missed its window, a line Sam turned back at the door). Ask: the issue gets
/// its text, the time the supplier was asked on the page of its question and the time his answer is due, SilentMinutes
/// later (DockDoor.Supplier.Ask.Open). Wait: the operation Wait holds the process until the answer, the truck, Sam's
/// "Call first" or "Ask again", or the due time on the warehouse clock. Call first: the supplier is asked again now,
/// the answer due CallFirstMinutes after Sam's call. Silent until due: the issue is handed over to Sam and the process
/// waits on, now without a due time. Ask again (an issue with Sam): the supplier is asked again now, the answer due
/// SilentMinutes later, and the issue is no longer Sam's. Answered: the process closes the issue through SCO with the supplier's name; the truck arrived:
/// closed by arrival. SilentMinutes and CallFirstMinutes are settings of the process in the production (24 hours and
/// 2 hours; POST /api/dock-door/day/process changes them). The third setting, CallFirstRule, is the company's rule of
/// whom to call first (POST /api/dock-door/door/rule, Sam's switch; the start of the day sets it back to floor).
Class DockDoor.Supplier.AskProcess Extends Ens.BusinessProcessBPL
{

/// Minutes of silence after which the issue goes to Sam.
Property SilentMinutes As %Integer(MINVAL = 1) [ InitialExpression = 1440 ];

/// Minutes the supplier has to answer after Sam's "Call first".
Property CallFirstMinutes As %Integer(MINVAL = 1) [ InitialExpression = 120 ];

/// Whom to call first among the trucks that missed their window: floor, the truck that carries the part furthest under
/// its floor first; late, the truck longest overdue first. Sam's page orders "Missing" and "Call first" by it.
Property CallFirstRule As %String(VALUELIST = ",floor,late") [ InitialExpression = "floor" ];

Parameter SETTINGS = "SilentMinutes:Basic,CallFirstMinutes:Basic,CallFirstRule:Basic";

XData BPL [ XMLNamespace = "http://www.intersystems.com/bpl" ]
{
<process language='objectscript' request='SC.Core.BP.Message.IssueAnalysisRequest' response='Ens.Response' contextsuperclass='SC.Core.BP.IssueContext' height='2000' width='2000' >
<context>
<property name='due' type='%String' instantiate='0' />
<property name='outcome' type='%String' instantiate='0' />
<property name='by' type='%String' instantiate='0' >
<parameters>
<parameter name='MAXLEN' value='128' />
</parameters>
</property>
<property name='note' type='%String' instantiate='0' >
<parameters>
<parameter name='MAXLEN' value='512' />
</parameters>
</property>
</context>
<sequence xend='200' yend='1400' >
<assign name='issueId' property='context.issueId' value='request.issueId' action='set' xpos='200' ypos='250' />
<code name='ask' xpos='200' ypos='350' ><![CDATA[
 // the analysis SCO opened for this run (assigning context.issueId starts another one)
 set context.analysis = ##class(SC.Core.Data.Internal.IssueAnalysis).%OpenId(request.issueAnalysisId)
 set context.analysis.processName = request.targetProcess
 set context.analysis.recommendation = "Ask the supplier for a date; silent "_process.SilentMinutes_" minutes: hand over to Sam"
 set context.analysis.severity = 2, context.analysis.urgency = 2
 set context.due = ##class(DockDoor.Supplier.Ask).Open(request.issueId, request.targetProcess, process.SilentMinutes)
 // the analysis waits for an action outside SCO (the supplier's answer): SCO runs the next analysis meanwhile
 $$$ThrowOnError(context.saveWorkflowAnalysisToIssue())
]]></code>
<while name='until answered' condition='(context.outcome = "") || (context.outcome = "silent") || (context.outcome = "call_first") || (context.outcome = "ask_again")' xpos='200' ypos='450' xend='200' yend='750' >
<call name='wait' target='DockDoor.Supplier.Wait' async='1' xpos='200' ypos='250' >
<request type='DockDoor.Supplier.WaitRequest' >
<assign property='callrequest.issueId' value='request.issueId' action='set' />
<assign property='callrequest.due' value='context.due' action='set' />
</request>
<response type='DockDoor.Supplier.WaitResponse' >
<assign property='context.outcome' value='callresponse.outcome' action='set' />
<assign property='context.by' value='callresponse.by' action='set' />
<assign property='context.note' value='callresponse.note' action='set' />
</response>
</call>
<sync name='until it happens' calls='wait' type='all' xpos='200' ypos='350' />
<if name='call first?' condition='context.outcome = "call_first"' xpos='200' ypos='450' xend='200' yend='550' >
<true>
<code name='ask again now' xpos='335' ypos='550' ><![CDATA[
 // Sam calls this supplier first: asked again now, the answer due CallFirstMinutes later
 set context.due = ##class(DockDoor.Supplier.Ask).CallFirst(request.issueId, process.CallFirstMinutes)
]]></code>
</true>
</if>
<if name='ask again?' condition='context.outcome = "ask_again"' xpos='200' ypos='525' xend='200' yend='575' >
<true>
<code name='ask again, back from Sam' xpos='335' ypos='575' ><![CDATA[
 // Sam asks the supplier again: asked now, the answer due SilentMinutes later, the issue no longer his
 set context.due = ##class(DockDoor.Supplier.Ask).AskAgain(request.issueId, process.SilentMinutes)
]]></code>
</true>
</if>
<if name='silent?' condition='context.outcome = "silent"' xpos='200' ypos='600' xend='200' yend='700' >
<true>
<code name='hand over to Sam' xpos='335' ypos='700' ><![CDATA[
 do ##class(DockDoor.Supplier.Ask).HandToSam(request.issueId)
 // waits on for the answer, the truck or another call, without a due time
 set context.due = ""
]]></code>
</true>
</if>
</while>
<code name='close' xpos='200' ypos='850' ><![CDATA[
 // reset and duplicate: the issue is gone or another process waits on it, nothing to close
 if (context.outcome = "answered") || (context.outcome = "arrived") || (context.outcome = "closed") {
   if context.outcome '= "closed" $$$ThrowOnError(##class(DockDoor.Supplier.Ask).Close(request.issueId, context.by, context.note))
   set context.analysis.status = "completed"
   set context.analysis.resolution = $select(context.outcome = "closed": "noAction", 1: "automaticAction")
   set context.analysis.actionTaken = context.outcome
   do context.analysis.%Save()
   // the truck leaves the missed ones now that its issue is closed
   do ##class(DockDoor.Supplier.Window).Refresh()
 }
]]></code>
</sequence>
</process>
}

}
