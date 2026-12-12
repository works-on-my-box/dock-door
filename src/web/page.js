// Dock Door: the page of the four contest tasks (tasks.html; Sam's page is index.html, door.js). It reads one answer
// of the API with Sam's login - GET /dashboard (tasks 1-4 and the data loaded) - and builds the page from its fields.
// Every value goes into the page as text (textContent, new elements).
"use strict";
(function () {
  const cfg = window.DOCKDOOR || {};
  const API = "/api/dock-door";
  let auth = null;
  try { auth = sessionStorage.getItem("dockdoor.auth"); } catch (e) { /* no storage: sign in again */ }
  if (!auth && cfg.demoLogin) auth = "Basic " + btoa(cfg.demoLogin.user + ":" + cfg.demoLogin.password);

  const $ = id => document.getElementById(id);
  // an element with a class and children: strings become text nodes, never markup
  function el(tag, cls, ...kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    for (const k of kids) {
      if (k === null || k === undefined || k === false) continue;
      e.append(k instanceof Node ? k : String(k));
    }
    return e;
  }

  // ---- formatting
  const num = x => typeof x === "number" ? x.toLocaleString("en-US") : "-";
  const usd = x => typeof x === "number" ? "$" + x.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2}) : "-";
  const LONGDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const asDate = iso => new Date(String(iso).slice(0, 10) + "T00:00:00Z");
  const dm = iso => iso ? asDate(iso).getUTCDate() + " " + MONTHS[asDate(iso).getUTCMonth()] : "-";
  const longDay = iso => LONGDAYS[asDate(iso).getUTCDay()] + " " + dm(iso);

  // ---- the API
  function call(path, method, body) {
    const headers = auth ? {Authorization: auth} : {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    return fetch(API + path, {method: method || "GET", headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body)})
      .then(r => r.text().then(text => {
        let json = null;
        try { json = text ? JSON.parse(text) : null; } catch (e) { json = null; }
        if (r.status === 401) { const e = new Error("sign in"); e.login = true; throw e; }
        if (!r.ok) {
          const e = new Error((json && (json.error || json.reason)) || (path + " answered " + r.status));
          e.status = r.status;
          e.reason = json && json.reason;
          throw e;
        }
        return json;
      }));
  }

  function showLogin(message) {
    $("today").hidden = true;
    $("login").hidden = false;
    $("loginError").textContent = message || "";
  }
  function showError(message) {
    const e = $("error");
    e.textContent = "Could not load the numbers: " + message;
    e.hidden = false;
  }

  $("login").addEventListener("submit", e => {
    e.preventDefault();
    auth = "Basic " + btoa($("user").value + ":" + $("password").value);
    try { sessionStorage.setItem("dockdoor.auth", auth); } catch (err) { /* no storage */ }
    load();
  });

  function load() {
    call("/dashboard")
      .then(render)
      .catch(e => {
        if (e.login) {
          try { sessionStorage.removeItem("dockdoor.auth"); } catch (err) { /* no storage */ }
          showLogin(auth ? "Wrong user name or password." : "");
        } else showError(e.message);
      });
  }

  function render(dash) {
    $("login").hidden = true;
    $("error").hidden = true;
    const day = $("day");
    day.textContent = longDay(dash.asOf);
    if (dash.dataset === "snapshot") day.append(el("span", "tag", "the contest snapshot"));
    $("bottom").replaceChildren(...bottom(dash));
    $("today").hidden = false;
  }

  // ---- tasks 1-4, IRIS BI, the data loaded
  function table(head, rows) {
    const t = el("table");
    const tr = el("tr");
    for (const [h, right] of head) tr.append(el("th", right ? "n" : null, h));
    t.append(tr);
    for (const r of rows) {
      const line = el("tr");
      r.forEach((c, i) => line.append(el("td", head[i][1] ? "n" : null, c)));
      t.append(line);
    }
    return t;
  }

  function bottom(d) {
    const k = d.kpis, ex = k.expiringInventory, so = k.supplierOnTime;
    const pct = v => typeof v === "number" ? v.toFixed(1) + "%" : "-";
    const tiles = el("div", "tiles");
    for (const [name, value, note] of [
      ["Late store orders", num(k.lateStoreOrders), "all store orders in the data, delivered or expected more than a day after the promised date (task 4)"],
      ["Expiring inventory", pct(ex.pct), num(ex.expiredUnits) + " expired + " + num(ex.tooSoonToShipUnits) + " too soon to ship, of " + num(ex.inStockUnits) + " units"],
      ["Supplier on-time", pct(so.pct), num(so.onTime) + " of " + num(so.delivered) + " deliveries, " + num(so.late) + " late"],
      ["Very damp hours ahead", num(k.veryDampHoursAhead), "forecast hours at 90%+ humidity"],
      ["Revenue", usd(k.revenueUsd), "value of all active store order lines"]]) {
      tiles.append(el("div", "tile", name, el("b", null, value), el("small", null, note)));
    }
    const late = {};
    for (const s of d.supplierLate || []) late[s.label] = s.value;
    const cards = el("div", "grid",
      el("div", "card", el("h3", null, "Humidity alerts"), ...(d.humidityIssues.length
        ? d.humidityIssues.map(i => el("p", "warn", i.description, i.severityText ? " (" + i.severityText + ")" : ""))
        : [el("p", null, "No damp air in the forecast.")])),
      el("div", "card", el("h3", null, "Supplier on-time delivery"), table([["Supplier"], ["On time", 1], ["Late deliveries", 1], ["Delivered", 1]],
        d.supplierOnTime.slice().sort((a, b) => a.pct - b.pct).map(s => [s.label, pct(s.pct), num(late[s.label]), num(s.whole)]))),
      el("div", "card", el("h3", null, "Next good lot per item (ships 3+ weeks before expiry)"), table([["Item"], ["Next good lot expires"], ["Units expired", 1], ["Units too soon to ship", 1]],
        d.nextLots.map(l => [l.item + " " + (l.name || ""), l.nextGoodLotExpires || "none", num(l.unitsExpired), num(l.unitsTooSoonToShip)]))),
      el("div", "card", el("h3", null, "Expiring stock by category"), table([["Category"], ["Expiring", 1], ["Units", 1], ["In stock", 1]],
        d.expiringByCategory.slice().sort((a, b) => b.pct - a.pct).map(c => [c.label, pct(c.pct), num(c.part), num(c.whole)]))),
      el("div", "card", el("h3", null, "Late orders by store \u{2014} all orders in the data (task 4)"), table([["Store"], ["Late orders", 1]],
        d.lateOrdersByStore.slice().sort((a, b) => b.value - a.value).map(s => [s.label, num(s.value)]))),
      el("div", "card", el("h3", null, "Revenue by product"), table([["Product"], ["Revenue", 1]],
        d.revenueByProduct.slice().sort((a, b) => b.value - a.value).map(p => [p.label, usd(p.value)]))));
    // the online demo gives no link (null): its gatekeeper does not open the IRIS sign-in
    let links = el("p", "links", "IRIS BI dashboard: on a local install (the online demo does not open the IRIS sign-in)");
    if (d.irisBiDashboard) {
      const bi = el("a", null, "Open in IRIS BI");
      bi.href = d.irisBiDashboard;
      bi.target = "_blank";
      bi.rel = "noopener";
      links = el("p", "links", bi,
        cfg.demoLogin ? el("span", "note", "(IRIS sign-in: " + cfg.demoLogin.user + " / " + cfg.demoLogin.password + ")") : null);
    }
    const data = d.data ? el("p", "data", "data: " + num(d.data.files) + " files, " + num(d.data.records) + " records, "
      + num(d.data.rejected) + " rejected") : null;
    return [el("h2", null, "Tasks 1\u{2013}4: the warehouse indicators"), tiles, cards, links, data];
  }

  load();
})();
