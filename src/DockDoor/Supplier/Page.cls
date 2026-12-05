/// The address of the supplier page of one question: web application /dock-door/supplier, no login. GET /{token}
/// answers with the page itself (src/web/supplier.html: HTML only, no data); the page reads the token from its own
/// address and asks the supplier page API (DockDoor.Supplier.Rest), which checks it.
Class DockDoor.Supplier.Page Extends %CSP.REST
{

Parameter CONTENTTYPE = "text/html";

Parameter CHARSET = "utf-8";

XData UrlMap [ XMLNamespace = "http://www.intersystems.com/urlmap" ]
{
<Routes>
<Route Url="/:token" Method="GET" Call="Show"/>
</Routes>
}

ClassMethod Show(token As %String) As %Status
{
    set file = ##class(%Stream.FileCharacter).%New()
    set sc = file.LinkToFile($get(^DockDoor("root"), "/opt/dock-door")_"/src/web/supplier.html")
    if $$$ISOK(sc) set sc = file.OutputToDevice()
    quit sc
}

}
