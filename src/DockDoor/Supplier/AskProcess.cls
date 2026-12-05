/// Issue analysis process of the KPI MissedWindows in the SCO production: the company's way with a truck that missed
/// its window, run for each SupplierOwesDate issue. Ask: the issue gets its text, the time the supplier was asked on
/// his page and the time his answer is due (DockDoor.Supplier.Ask.Open). Wait: the operation Wait holds the process
/// until the answer, the truck or the due time on the warehouse clock. Silent for 24 hours: the issue is handed over
/// to Sam and the process waits on, now without a due time. Answered: the process closes the issue through SCO with
/// the supplier's name; the truck arrived: closed by arrival.
Class DockDoor.Supplier.AskProcess Extends Ens.BusinessProcessBPL
{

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
 set context.analysis.recommendation = "Ask the supplier for a new date; silent 24 hours: hand over to Sam"
 set context.analysis.severity = 2, context.analysis.urgency = 2
 set context.due = ##class(DockDoor.Supplier.Ask).Open(request.issueId, request.targetProcess)
 // the analysis waits for an action outside SCO (the supplier's answer): SCO runs the next analysis meanwhile
 $$$ThrowOnError(context.saveWorkflowAnalysisToIssue())
]]></code>
<while name='until answered' condition='(context.outcome = "") || (context.outcome = "silent")' xpos='200' ypos='450' xend='200' yend='650' >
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
<if name='silent?' condition='context.outcome = "silent"' xpos='200' ypos='450' xend='200' yend='600' >
<true>
<code name='hand over to Sam' xpos='335' ypos='600' ><![CDATA[
 do ##class(DockDoor.Supplier.Ask).HandToSam(request.issueId)
 // waits on for the answer or the truck, without a due time
 set context.due = ""
]]></code>
</true>
</if>
</while>
<code name='close' xpos='200' ypos='750' ><![CDATA[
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
