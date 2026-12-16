// Dock Door: Sam's page (index.html). It reads one answer of the API with Sam's login - GET /door/today - and builds
// the blocks: the three problems of the day, Under the floor, Needs Sam, the scanner lane, Air, Overnight, Due today,
// Missing, the links. Every value goes into the page as text (textContent, new elements). Sam has no input field here:
// his orders are buttons, the door's events come from the scanner lane. A button sends its call and shows a status
// line while SCO works; then the page reads /door/today again.
"use strict";
(function () {
  const cfg = window.DOCKDOOR || {};
  const API = "/api/dock-door";
  let auth = null;
  try { auth = sessionStorage.getItem("dockdoor.auth"); } catch (e) { /* no storage: sign in again */ }
  if (!auth && cfg.demoLogin) auth = "Basic " + btoa(cfg.demoLogin.user + ":" + cfg.demoLogin.password);
  // the API to read (another address only for looking at the page without IRIS)
  const TODAY = cfg.todayUrl || API + "/door/today" + location.search;

  const $ = id => document.getElementById(id);
  function el(tag, cls, ...kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    for (const k of kids.flat(Infinity)) {
      if (k === null || k === undefined || k === false) continue;
      e.append(k instanceof Node ? k : String(k));
    }
    return e;
  }

  // ---- formatting
  const num = x => typeof x === "number" ? x.toLocaleString("en-US") : "-";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dm = iso => { const d = new Date(String(iso).slice(0, 10) + "T00:00:00Z"); return d.getUTCDate() + " " + MONTHS[d.getUTCMonth()]; };
  // a part as Sam says it: without the pack size of the product master ("Candy Canes (12 ct)" -> "Candy Canes")
  const part = name => String(name || "").replace(/\s*\([^)]*\)\s*$/, "");
  const truck = id => String(id || "").slice(0, 8);
  const plural = (n, one, many) => num(n) + " " + (n === 1 ? one : many);
  let today = null;
  // the answer of the last arrival scanned from this page: the zone of each lot and why
  let lastArrival = null;
  // a time of the door: "17:00" on the day of the page, "10 Dec 17:00" on another day
  const when = iso => !iso ? "-" : (String(iso).slice(0, 10) === today.asOf ? "" : dm(iso) + " ") + String(iso).slice(11, 16);
  // a label date: with its year when it is not the year of the page ("5 Dec 2028")
  const labelDay = iso => dm(iso) + (String(iso).slice(0, 4) === String(today.asOf).slice(0, 4) ? "" : " " + String(iso).slice(0, 4));
  const ZONES = {dock: "by the door", dry: "to the dry zone", main: "to the main floor"};
  // the middle dot and the dash of the page's lines; the source stays ASCII
  const SEP = " " + String.fromCharCode(183) + " ", DASH = " " + String.fromCharCode(8212) + " ", ARROW = " " + String.fromCharCode(8594) + " ";
  const tag = (text, cls, title) => { const t = el("span", "tag" + (cls ? " " + cls : ""), text); if (title) t.title = title; return t; };
  const taskTag = n => tag("task " + n, "task", "Contest task " + n + " where it works");

  // ---- the API
  function call(path, method, body) {
    const headers = auth ? {Authorization: auth} : {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    return fetch(path, {method: method || "GET", headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body)})
      .then(r => r.text().then(text => {
        let json = null;
        try { json = text ? JSON.parse(text) : null; } catch (e) { json = null; }
        if (r.status === 401) { const e = new Error("sign in"); e.login = true; throw e; }
        if (!r.ok) {
          const e = new Error((json && (json.error || json.reason)) || (path + " answered " + r.status));
          e.status = r.status;
          e.missing = r.status === 404 && json === null;  // no such route: the endpoint is not built yet
          throw e;
        }
        return json;
      }));
  }

  function status(text, warn) {
    const s = $("status");
    s.textContent = text || "";
    s.className = "status" + (warn ? " warn" : "") + (text ? " on" : "");
  }

  function showLogin(message) {
    $("today").hidden = true;
    $("login").hidden = false;
    $("loginError").textContent = message || "";
  }

  $("login").addEventListener("submit", e => {
    e.preventDefault();
    auth = "Basic " + btoa($("user").value + ":" + $("password").value);
    try { sessionStorage.setItem("dockdoor.auth", auth); } catch (err) { /* no storage */ }
    load();
  });

  // a row SCO is still working on ("SCO is opening the question...", "SCO is closing the issue..."): the page reads
  // the door again every 2 s while one is left and the tab is visible
  const working = (p, a) => !!p && (p.state === "opened" || (!!a && p.state !== "answered"));
  const pending = d => d.dueToday.concat(d.missing).some(m => working(m.process, m.answer)
    || (m.lines || []).some(l => !!l.replacement && working(l.replacement.process, l.replacement.answer)));
  let again = null;
  function later(d) {
    clearTimeout(again);
    again = pending(d) ? setTimeout(() => (busy || document.visibilityState !== "visible" ? later(today) : load()), 2000) : null;
  }

  // a line that stays a few seconds after an action, while the page reads the door again
  let flashUntil = 0;
  function flash(text) {
    flashUntil = Date.now() + 6000;
    status(text);
    setTimeout(() => { if (Date.now() >= flashUntil && $("status").textContent === text) status(""); }, 6000);
  }

  function load() {
    if (!today) status("Asking SCO for the door...");
    return call(TODAY)
      .then(d => { render(d); if (Date.now() >= flashUntil) status(""); later(d); })
      .catch(e => {
        status("");
        if (e.login) {
          try { sessionStorage.removeItem("dockdoor.auth"); } catch (err) { /* no storage */ }
          showLogin(auth ? "Wrong user name or password." : "");
        } else {
          $("error").textContent = "Could not read the door: " + e.message;
          $("error").hidden = false;
        }
      });
  }

  // ---- the actions: each one call of the API; the status line says what SCO is doing until it answers
  const ACTIONS = {
    // Sam's order on a line of a notice; a refusal opens the issue of the replacement date
    refuse_at_door: (x) => ["POST", API + "/door/line/" + encodeURIComponent(x.shipmentId) + "/order", {part: x.part, order: "refuse_at_door"}, "SCO is recording Sam's order and asking the supplier..."],
    take: (x) => ["POST", API + "/door/line/" + encodeURIComponent(x.shipmentId) + "/order", {part: x.part, order: "take"}, "SCO is recording Sam's order..."],
    // the process asks the supplier now, the answer due in two hours
    call_first: (x) => ["POST", API + "/door/missing/" + encodeURIComponent(x.shipmentId) + "/call-first", undefined, "SCO is asking the supplier now..."],
    // an issue the process handed to Sam goes back to the process: asked again now
    ask_again: (x) => ["POST", API + "/door/missing/" + encodeURIComponent(x.shipmentId) + "/ask-again", undefined, "SCO is asking the supplier again..."],
    // line A, D3: the scanner of the door
    scan_arrival: (x) => ["POST", API + "/gate/arrival", {shipmentId: x.shipmentId}, "SCO is recording the arrival..."],
    scan_move: (x) => ["POST", API + "/gate/move", {lotNumber: x.lotNumber}, "SCO is closing the issue..."],
    // D6: the day from 09:00 again
    start_over: (x) => ["POST", x.url, undefined, "Starting the day over..."],
    // the company's rule of whom to call first, a setting of the supplier process in the SCO production
    set_rule: (x) => ["POST", API + "/door/rule", {callFirst: x.callFirst}, "SCO is changing the company's rule..."]
  };
  // what Sam's order did, said for a few seconds after it: where on the page to see it
  const DONE = {
    refuse_at_door: x => "SCO recorded your order and asked " + x.supplier + " for the replacement date: see truck " + truck(x.shipmentId) + " in \"Due today\"",
    take: x => "SCO recorded your order: see truck " + truck(x.shipmentId) + " in \"Due today\"",
    call_first: x => "SCO asked " + x.supplier + " again, on his page: see truck " + truck(x.shipmentId) + " in \"Missing\""
  };
  let busy = false;
  function act(name, x) {
    if (busy) return;
    const [method, path, body, doing] = ACTIONS[name](x);
    busy = true;
    document.body.classList.add("busy");
    status(doing);
    call(path, method, body)
      .then(r => { if (name === "scan_arrival") lastArrival = r; return load().then(() => { if (DONE[name]) flash(DONE[name](x)); }); })
      .catch(e => {
        if (e.login) return load();
        // STUB until the step that builds the endpoint (line A: D3, D5; D6): the call is sent as agreed and
        // the page says the endpoint is not there yet
        status(e.missing ? "Not built yet: " + method + " " + path : "SCO answered: " + e.message, true);
      })
      .finally(() => { busy = false; document.body.classList.remove("busy"); });
  }
  const LABELS = {refuse_at_door: "Refuse at the door", take: "Take it", call_first: "Call first", ask_again: "Ask again",
    scan_arrival: "scan arrival", scan_move: "scan move", start_over: "Start over"};
  function button(name, x, cls) {
    const b = el("button", "act " + name + (cls ? " " + cls : ""), LABELS[name]);
    b.type = "button";
    b.addEventListener("click", () => act(name, x));
    return b;
  }
  function link(text, href, off) {
    if (!href) { const s = el("span", "act off", text); s.title = off; return s; }
    const a = el("a", "act", text);
    a.href = href;
    return a;
  }

  // ---- the page
  function render(d) {
    today = d;
    $("login").hidden = true;
    $("error").hidden = true;
    $("title").textContent = d.title;
    $("subtitle").textContent = d.subtitle;
    document.title = d.title;
    const seat = $("seat");
    seat.hidden = !d.demo;
    if (d.demo) seat.textContent = "Demo seat " + d.demo.seat + " of " + d.demo.seats
      + (typeof d.demo.leaseEndsInSeconds === "number" ? ", " + Math.ceil(d.demo.leaseEndsInSeconds / 60) + " min left" : "");
    const due = {}, miss = {};
    for (const t of d.dueToday) due[t.shipmentId] = t;
    for (const m of d.missing) miss[m.shipmentId] = m;
    const fill = (id, kids) => $(id).replaceChildren(...kids.filter(k => k));
    fill("problems", problems(d));
    fill("under", under(d));
    fill("needs", needs(d, due, miss));
    $("needs").hidden = d.needsSam.length === 0;
    fill("scanner", scanner(d, due));
    fill("air", air(d));
    fill("overnight", overnight(d));
    fill("due", dueToday(d));
    fill("missing", missing(d));
    fill("foot", foot(d));
    $("today").hidden = false;
  }

  // the three problems of the day with their numbers, each a link to its block: late suppliers (Missing), expiring
  // stock (the page of the four tasks, task 4), damp air (Air, task 3)
  function problems(d) {
    const o = d.overnight, x = d.expiring || {}, a = d.air;
    const plate = (href, title, ...text) => { const p = el("a", "problem", el("b", null, title), " ", ...text); p.href = href; return p; };
    return [
      plate("#missing", "Late suppliers", plural(d.missing.length, "truck", "trucks") + " missed their window" + SEP
        + plural(o.answered, "new date", "new dates") + " from the suppliers' own pages overnight" + SEP + num(o.handedToSam) + " with you"),
      plate((d.links || {}).tasks || "tasks.html", "Expiring stock", plural(x.shortLabels, "short label", "short labels") + " at the door today"
        + SEP + (typeof x.pct === "number" ? x.pct.toFixed(1) + "% of the stock cannot ship" : "the stock that cannot ship"), taskTag(4)),
      plate("#air", "Damp air", a.rule || "no damp hours in the next 24 hours", taskTag(3))];
  }

  // what a missing truck brings against the floor: "70 now + 210 on today's trucks + 440 on this truck"
  const covered = c => num(c.stock) + " now" + (c.today ? " + " + num(c.today) + " usable on today's trucks" : "") + " + " + num(c.qty) + " on this truck";
  // minutes of the process as Sam says them: "24 h", "2 h", "1 min"
  const span = m => typeof m !== "number" ? "-" : m % 60 === 0 ? (m / 60) + " h" : m + " min";
  const late = d => !!d.rules && d.rules.callFirst === "late";
  // the company's rules: whom to call first, a switch of two values, and the two times of the supplier process
  const RULES = [["floor", "the emptiest shelf first"], ["late", "the longest overdue first"]];
  function rules(d) {
    const r = d.rules;
    if (!r) return null;
    return el("div", "rules", el("b", null, "CrunchCo rules"), " whom to call first:",
      ...RULES.map(([value, text]) => {
        const b = el("button", "act small rule" + (r.callFirst === value ? " on" : ""), text);
        b.type = "button";
        b.setAttribute("aria-pressed", String(r.callFirst === value));
        if (r.callFirst === value) b.disabled = true;
        else b.addEventListener("click", () => act("set_rule", {callFirst: value}));
        return b;
      }),
      el("span", "muted", "supplier has " + span(r.silentMinutes) + " to answer" + SEP + span(r.callFirstMinutes) + " after \"Call first\""));
  }

  function under(d) {
    const cards = d.underFloor.map(u => el("div", "floor",
      el("div", "fname", part(u.part)),
      el("div", "fnum", el("b", null, num(u.stock)), " of " + num(u.floor)),
      el("div", "bar", (() => { const i = el("i"); i.style.width = Math.min(100, 100 * u.stock / u.floor) + "%"; return i; })()),
      el("small", null, num(u.onTrucks.qty) + " on " + plural(u.onTrucks.trucks, "truck", "trucks"))));
    return [el("h2", null, "Under the floor"), el("div", "floors", ...cards)];
  }

  function head(title, count) {
    return el("h2", null, title, count === undefined ? null : el("span", "count", num(count)));
  }

  function needs(d, due, miss) {
    const items = d.needsSam.map(x => {
      if (x.kind === "short_life_notice") {
        const c = x.cost, t = due[x.shipmentId];
        const promised = t && t.window.from === d.asOf ? ", promised today" : "";
        const others = c.otherOnTheWay.map(o => num(o.qty) + " from " + o.supplier + (o.due === "today" ? ", due today" : ", " + plural(o.lateDays, "day", "days") + " late"));
        const k = x.checked;
        return el("div", "need notice",
          el("div", "what", "Turn it back at the door?"),
          el("div", "who", x.supplier + ", truck " + truck(x.shipmentId) + promised),
          el("div", "line", el("b", null, part(x.part) + " " + num(x.qty)), ": label date " + labelDay(x.labelDate) + ", " + plural(x.daysLeft, "day", "days") + " left"),
          el("ul", "cost",
            el("li", null, "On paper after today's trucks: ", el("b", null, num(c.paper) + " of " + num(c.floor))),
            el("li", null, "Usable whatever you decide: ", el("b", null, num(c.usable) + " of " + num(c.floor)), " - " + c.lotsNext, taskTag(2)),
            el("li", null, "If you take it: ", el("b", null, "+" + num(c.expiringIfTaken)), " units that cannot ship", taskTag(4)),
            c.replacementNotBefore ? el("li", null, "Replacement: not before " + dm(c.replacementNotBefore)) : null,
            others.length ? el("li", null, "Also on the way: " + others.join("; ")) : null),
          // the one way by the 21-day rule of task 2: a line on this card fails it
          el("div", "rec", el("b", null, "Recommended: refuse"), DASH + "the stores will not take it; taking adds " + num(c.expiringIfTaken) + " units that cannot ship"),
          el("div", "acts", ...x.actions.map(a => button(a, x))),
          el("div", "proc", "Refuse: the door turns the line back, SCO asks " + x.supplier + " for the replacement date"),
          k ? el("div", "proc", plural(k.lines, "notice line", "notice lines") + " on " + plural(k.trucks, "truck", "trucks")
            + " checked against the 21-day rule; this one fails" + (x.scenario ? " (a scenario line)" : "")) : null);
      }
      if (x.kind === "call_first") {
        const m = miss[x.shipmentId], c = x.covers, p = m && m.process;
        // by the rule "late" the card says first how late the truck is; the line of the floor, if any, comes second
        const floorLine = c ? el("div", "line", c.closesGap
            ? ["brings " + part(c.part) + " back above the floor: ", el("b", null, num(c.after) + " of " + num(c.floor))]
            : ["brings " + part(c.part) + " to ", el("b", null, num(c.after) + " of " + num(c.floor))],
            " (" + covered(c) + ")") : null;
        return el("div", "need call",
          el("div", "what", "Call first", m ? el("span", "rank", "#" + m.rank + " in Missing") : null),
          el("div", "who", x.supplier + ", truck " + truck(x.shipmentId) + (m ? ", " + plural(m.daysLate, "day", "days") + " late" : "")),
          // the trucks handed to Sam are "Yours: no answer"; these are the longest overdue of those SCO is still asking
          late(d) && m ? el("div", "line", el("b", null, plural(m.daysLate, "day", "days") + " late"), DASH + "the longest overdue of the trucks SCO is still asking") : null,
          floorLine,
          p ? el("div", "proc", "SCO asked the supplier " + when(p.askedAt) + SEP + "answer due by " + when(p.answerDueBy) + SEP + "then yours") : null,
          el("div", "acts", ...x.actions.map(a => button(a, x)),
            m ? link("supplier's page", m.supplierPage, "The link comes when SCO asks the supplier") : null),
          el("div", "proc", "SCO asks him again now, on his page; answer due in " + span((d.rules || {}).callFirstMinutes)));
      }
      if (x.kind === "supplier_silent") {
        const m = miss[x.shipmentId];
        return el("div", "need silent",
          el("div", "what", "Yours: no answer", m ? el("span", "rank", "#" + m.rank + " in Missing") : null),
          el("div", "who", x.supplier + ", truck " + truck(x.shipmentId)),
          el("div", "line", "silent for " + plural(Math.floor(x.silentHours), "hour", "hours") + (m && m.covers ? "; carries " + part(m.covers.part) + ", " + num(m.covers.stock) + " of " + num(m.covers.floor) : "")),
          el("div", "acts", ...x.actions.map(a => button(a, x))));
      }
      if (x.kind === "new_date_missed") {
        return el("div", "need silent",
          el("div", "what", "Yours: new date missed"),
          el("div", "who", x.supplier + ", truck " + truck(x.shipmentId)),
          el("div", "line", "promised " + dm(x.promised) + ", not here"),
          el("div", "acts", ...x.actions.map(a => button(a, x))));
      }
      if (x.kind === "soft_goods_damp") {
        return el("div", "need silent",
          el("div", "what", "Yours: soft goods by the door"),
          el("div", "line", el("b", null, part(x.part)), ", lot " + x.lotNumber + ": damp from " + x.dampFrom + ", not moved"),
          el("div", "proc", "with Sam since " + when(x.handedToSamAt) + SEP + "the scan of its move to the dry zone closes the issue"));
      }
      return el("div", "need", x.kind);
    });
    return [el("div", "needhead", head("Needs Sam", d.needsSam.length), rules(d)), el("div", "needlist", ...items)];
  }

  // the state of a question as SCO keeps it: "called first by Sam 09:00 . answer due by 11:00 . then yours"
  function processText(p) {
    if (!p) return "";
    if (p.state === "opened") return "SCO is opening the question...";
    if (p.state === "answered") return "answered";
    const asked = p.calledFirstAt ? "called first by Sam " + when(p.calledFirstAt) : "asked " + when(p.askedAt);
    if (p.state === "with_sam") return asked + ", no answer" + SEP + "with Sam since " + when(p.handedToSamAt);
    if (p.state === "silent") return asked + ", no answer by " + when(p.answerDueBy);
    return asked + SEP + "answer due by " + when(p.answerDueBy) + SEP + "then yours";
  }

  // the supplier's answer to a missing truck: "Due 12 Dec - new date from ...", the issue closed with his name
  function answerText(m) {
    const a = m.answer;
    return el("div", "proc answered", el("b", null, "Due " + dm(a.newDate)), DASH + "new date from " + a.by + SEP,
      m.process.state === "answered" ? "issue closed by " + a.by + ", " + when(a.at) : "SCO is closing the issue...");
  }

  // Sam's order on a line and, for a refusal, the question of the replacement date to the supplier
  function orderRows(t) {
    return t.lines.filter(l => l.samOrder).map(l => {
      const r = l.replacement;
      return el("div", "order",
        el("b", null, part(l.part) + ": " + (l.samOrder === "refuse_at_door" ? "refuse at the door" : "take it") + DASH + "Sam, " + when(l.samOrderAt)),
        r ? el("div", "owes", "Supplier owes a date: " + t.supplier + SEP,
          r.answer ? ["replacement on ", el("b", null, dm(r.answer.newDate)), r.process.state === "answered" ? SEP + "issue closed by " + r.answer.by : ""]
            : processText(r.process),
          " ", link("supplier's page", r.supplierPage, "The link comes when SCO asks the supplier")) : null);
    });
  }

  function overnight(d) {
    const o = d.overnight;
    const list = el("ol", "events", ...o.events.map(e => el("li", "ev " + e.source, el("span", "at", when(e.at)), el("span", "src", e.source), el("span", null, e.text))));
    return [head("Overnight"),
      el("p", "sum", el("b", null, num(o.answered)), " answered, ", el("b", null, num(o.waiting)), " waiting, ",
        el("b", null, num(o.handedToSam)), " handed to Sam"),
      o.events.length ? list : el("p", "muted", "Nothing since the door closed.")];
  }

  function lineRow(l) {
    return el("span", "ln", part(l.part) + " " + num(l.qty),
      l.softGoods ? tag("soft", "soft", "Cookies or candy: the dry zone in damp air") : null,
      l.underFloor ? tag(num(l.underFloor.stock) + " of " + num(l.underFloor.floor), "under", "Under the floor: usable stock of " + num(l.underFloor.floor)) : null,
      l.notice ? tag("label " + labelDay(l.notice.labelDate) + ", " + l.notice.daysLeft + " d", l.notice.daysLeft < 21 ? "short" : "muted", "The label date of the supplier's notice") : null);
  }

  function onTime(t) {
    if (!t.onTime || typeof t.onTime.m !== "number") return null;
    return el("span", "ontime", "on time " + num(t.onTime.n) + " of " + num(t.onTime.m), taskTag(1));
  }

  function dueToday(d) {
    const rows = d.dueToday.map(t => el("div", "row",
      el("div", "rh", el("b", null, t.supplier), " truck " + truck(t.shipmentId),
        el("span", "win", t.window.from === d.asOf ? "promised today" : "window " + dm(t.window.from) + " - " + dm(t.window.to))),
      el("div", "rs", onTime(t), el("span", "muted", t.usualDelayDays ? "usually " + plural(t.usualDelayDays, "day", "days") + " late" : "usually on time")),
      el("div", "lines", ...t.lines.map(lineRow)),
      ...orderRows(t)));
    return [head("Due today", d.dueToday.length), el("div", "rows", ...rows)];
  }

  function missing(d) {
    const rows = d.missing.map(m => {
      const c = m.covers, a = m.answer, p = m.process;
      return el("div", "row" + (c ? " covers" : "") + (a ? " answered" : ""),
        el("div", "rh", el("span", "rank", "#" + m.rank), el("b", null, m.supplier), " truck " + truck(m.shipmentId),
          el("span", "late", plural(m.daysLate, "day", "days") + " late")),
        c ? el("div", "cov", part(c.part) + " " + num(c.stock) + " of " + num(c.floor) + ": ",
          c.closesGap ? el("b", null, a ? part(c.part) + " back above the floor on " + dm(a.newDate) + ": " + num(c.after) + " of " + num(c.floor)
            : "brings " + part(c.part) + " back above the floor: " + num(c.after) + " of " + num(c.floor))
            : "brings " + num(c.qty) + ", " + num(c.after) + " of " + num(c.floor),
          " (" + covered(c) + ")") : null,
        el("div", "lines", ...m.lines.map(lineRow)),
        ...orderRows(m),
        a ? answerText(m) : el("div", "proc " + p.state, processText(p)),
        el("div", "acts",
          !a && p.state === "asked" && !p.calledFirstAt ? button("call_first", m, "small") : null,
          !a && p.state === "with_sam" ? button("ask_again", m, "small") : null,
          link("supplier's page", m.supplierPage, "The link comes when SCO asks the supplier")));
    });
    const order = late(d) ? "Whom to call first, by the company's rule \"the longest overdue first\": the truck most days late first. Trucks whose supplier has answered come last."
      : "Whom to call first: the truck whose part is furthest under its floor first; on a tie, the one that brings it back above the floor, then the later one. Trucks whose supplier has answered come last.";
    return [head("Missing", d.missing.length), el("p", "muted", order), el("div", "rows", ...rows)];
  }

  function air(d) {
    const a = d.air;
    const strip = el("div", "hours", ...a.hours.map(h => {
      const c = el("div", "hr" + (h.damp ? " damp" : ""), el("span", null, String(h.at).slice(11, 13)), el("b", null, num(h.rh)));
      c.title = when(h.at) + ": " + h.rh + "% relative humidity";
      return c;
    }));
    return [el("h2", null, "Air", taskTag(3), a.source ? tag(a.source, null, "Where the humidity readings in SCO come from") : null),
      el("p", a.dampFrom ? "rule" : "muted", a.rule || "No damp hours in the next 24 hours."),
      strip,
      ...(a.issues.length ? a.issues.map(i => el("p", "issue", i.description)) : [el("p", "muted", "No open humidity issue in SCO.")])];
  }

  // the issue of soft goods in damp air on a lot by the door: "damp from 10:00 . move by 11:40 . then Sam's"
  function dampText(i) {
    if (!i) return null;
    return el("p", "issue " + i.state, "Soft goods in damp air: damp from " + i.dampFrom + SEP
      + (i.state === "with_sam" ? "not moved, with Sam since " + when(i.handedToSamAt) : "move by " + when(i.moveDueBy) + SEP + "then Sam's"));
  }

  // the lines of an arrival: each one its lot and zone and why ("the dry zone (damp from 10:00)"), or turned back
  const linesOut = lines => el("ul", null, ...lines.map(l => el("li", null, part(l.part) + " " + num(l.quantity) + ": ",
    l.outcome === "received" ? ["lot " + l.lotNumber + " " + (ZONES[l.zone] || l.zone), l.zoneWhy ? " (" + l.zoneWhy + ")" : ""] : l.outcome)));
  // what SCO itself answers for the truck: "Shipped . no arrival . no lots", "Delivered . in at 09:40 . 3 lots at main, dry, dry"
  function recordText(s) {
    const ship = (s && s.supplyShipment) || {}, lots = ((s && s.lots) || []).filter(l => l.uid);
    return (ship.status || "-") + SEP + (ship.actualTimeOfArrival ? "in at " + when(ship.actualTimeOfArrival) : "no arrival")
      + SEP + (lots.length ? plural(lots.length, "lot", "lots") + " at " + lots.map(l => l.locationNumber || "-").join(", ") : "no lots");
  }
  // the answer of the last arrival, in the order of the judge's step 4: the trucks the recorded day played first, the
  // record in SCO before and after, the stock against the floor, the zones, the supplier's on-time count
  function arrivedText(r) {
    const events = ((r.clock && r.clock.events) || []).filter(e => e.kind === "arrival" && e.lines);
    const o = r.onTime || {}, ob = o.before || {}, oa = o.after || {};
    return el("div", "arrived",
      ...events.map(e => el("div", "played", el("div", null, "Played first: ", el("b", null, e.supplier), " truck " + truck(e.shipmentId) + " in at " + String(e.time).slice(11, 16)),
        linesOut(e.lines))),
      el("div", null, el("b", null, r.supplier), " truck " + truck(r.shipmentId) + " in at " + String(r.arrivedAt).slice(11, 16)),
      r.sco ? el("div", "record", el("b", null, "Record in SCO"),
        el("div", null, "before: " + recordText(r.sco.before)),
        el("div", null, "after: ", el("b", null, recordText(r.sco.after)))) : null,
      (r.stock || []).length ? el("div", "stock", el("b", null, "Stock against the floor"),
        ...r.stock.slice().sort((a, b) => a.before / a.floor - b.before / b.floor).map(s => el("div", null,
          part(s.part) + " " + num(s.before) + ARROW, el("b", null, num(s.after)), typeof s.floor === "number" ? " of " + num(s.floor) : ""))) : null,
      r.air && r.air.rule ? el("p", "rule", r.air.rule) : null,
      linesOut(r.lines),
      typeof ob.delivered === "number" ? el("div", "ontime", o.supplier + ": " + num(ob.onTime) + " of " + num(ob.delivered) + ARROW,
        el("b", null, num(oa.onTime) + " of " + num(oa.delivered)), " on time", taskTag(1)) : null);
  }

  function scanner(d, due) {
    const items = d.scanner.map(s => s.action === "scan_arrival"
      ? el("div", "scan", el("span", null, (due[s.shipmentId] ? due[s.shipmentId].supplier + ", " : "") + "truck " + truck(s.shipmentId)), button("scan_arrival", s, "small"))
      : el("div", "scan", el("div", null, part(s.part) + ", lot " + s.lotNumber + " by the door", dampText(s.issue)), button("scan_move", s, "small")));
    return [el("h2", null, "Scanner at the door", el("span", "count muted", "demo")),
      items.length ? el("div", "scans", ...items) : el("p", "muted", "No truck left to scan today."),
      lastArrival ? arrivedText(lastArrival) : null];
  }

  function foot(d) {
    const l = d.links || {};
    const tasks = el("a", null, "The four contest tasks");
    tasks.href = l.tasks || "tasks.html";
    return [tasks,
      l.startOver ? button("start_over", {url: l.startOver}, "small") : null];
  }

  load();
})();
