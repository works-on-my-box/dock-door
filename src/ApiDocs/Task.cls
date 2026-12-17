/// The task of the task manager that keeps the API docs pages of its namespace: ApiDocs.Auto.Sync, every minute
/// (ApiDocs.Auto.Install makes it).
Class ApiDocs.Task Extends %SYS.Task.Definition
{

Parameter TaskName = "ApiDocs";

Method OnTask() As %Status
{
    quit ##class(ApiDocs.Auto).Sync()
}

}
