// Dock Door: the supplier page of one question. The token of the link (/dock-door/supplier/<token>, or ?t=<token>)
// is one question of the warehouse about one truck: GET /api/dock-door/supplier/<token> gives the question, the supplier's on-time count and place
// and that truck; the form sends one date with POST .../answer - the new date of a truck that missed its window, or
// the replacement date of a line the warehouse turned back. The expiration dates of the lines are an optional
// folded block, filled in from the supplier's notice. Once the question is answered the page is read-only. No
// login. Every value goes into the page as text (textContent, new elements).
"use strict";
(function () {
  const inPath = location.pathname.match(/\/dock-door\/supplier\/([0-9A-Za-z]+)$/);
  const token = inPath ? inPath[1] : (new URLSearchParams(location.search).get("t") || "");
  const API = "/api/dock-door/supplier/" + encodeURIComponent(token);
  const $ = id => document.getElementById(id);
  function el(tag, cls, ...kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    for (const k of kids) {
      if (k === null || k === undefined || k === false) continue;
      e.append(k instanceof Node ? k : String(k));
    }
    return e;
  }
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const asDate = iso => new Date(String(iso).slice(0, 10) + "T00:00:00Z");
  const dm = iso => iso ? DAYS[asDate(iso).getUTCDay()] + " " + asDate(iso).getUTCDate() + " " + MONTHS[asDate(iso).getUTCMonth()] : "-";
  const hm = ts => ts ? String(ts).slice(11, 16) : "";
  const dmhm = ts => ts ? dm(ts) + " " + hm(ts) : "-";
  // the new date the supplier has just sent on this page (YYYY-MM-DD)
  let sent = "";

  function call(path, method, body) {
    const headers = body === undefined ? {} : {"Content-Type": "application/json"};
    return fetch(API + path, {method: method || "GET", headers, credentials: "omit", body: body === undefined ? undefined : JSON.stringify(body)})
      .then(r => r.text().then(text => {
        let json = null;
        try { json = text ? JSON.parse(text) : null; } catch (e) { json = null; }
        if (!r.ok) throw new Error((json && json.error) || ("the page answered " + r.status));
        return json;
      }));
  }

  function showError(message) {
    $("error").textContent = message;
    $("error").hidden = false;
  }

  function load(note) {
    call("").then(d => render(d, note)).catch(e => showError(e.message));
  }

  function render(d, note) {
    $("error").hidden = true;
    $("who").textContent = d.supplier.name;
    const q = d.question;
    const score = [];
    if (d.onTime) {
      score.push(el("div", "tile", "Your deliveries on time", el("b", null, d.onTime.onTime + " of " + d.onTime.delivered),
        el("small", null, d.onTime.pct + "%, place " + d.onTime.place + " of " + d.onTime.of + " suppliers")));
    }
    score.push(el("div", "tile", "Your usual delay", el("b", null, d.usualDelayDays + (d.usualDelayDays === 1 ? " day" : " days")),
      el("small", null, "4 of 5 of your trucks came no later than this")));
    score.push(q.readOnly
      ? el("div", "tile", "This question", el("b", null, "Answered"), el("small", null, "by " + (q.closedBy || "-") + ", " + dmhm(q.closedAt)))
      : el("div", "tile", "Answer by", el("b", null, dmhm(q.answerDue)), el("small", null, q.withSam ? "late: the warehouse manager has it now" : "warehouse time " + dmhm(d.now))));
    $("score").replaceChildren(...score);
    $("question").replaceChildren(...questionText(d));
    $("trucks").replaceChildren(d.truck ? truck(d, note) : el("p", "warn", "The truck of this question is no longer on the way."));
    $("page").hidden = false;
  }

  function questionText(d) {
    const q = d.question, t = d.truck || {}, out = [];
    if (q.reason === "refused line") {
      out.push(el("p", null, "The warehouse turned back " + q.line.quantity + " " + q.line.name + " of truck " + String(t.shipmentId || "").slice(0, 8) +
        " at the door (" + dmhm(q.line.orderedAt) + "): the lot would not keep long enough to ship to the stores. When can you replace it?"));
    } else {
      // the promise and the window the question was asked about (an answer moves the truck's own)
      out.push(el("p", null, "Truck " + String(t.shipmentId || "").slice(0, 8) + " was promised " + dm(q.promised || t.promised) + "; its window closed " +
        dm(q.windowEnd || t.windowEnd) + ". The warehouse asked you on " + dmhm(q.askedAt) + " for a new date."));
    }
    if (q.calledFirstAt) out.push(el("p", "warn", "The warehouse manager called you first at " + hm(q.calledFirstAt) + ": please answer by " + dmhm(q.answerDue) + "."));
    else if (q.withSam && !q.readOnly) out.push(el("p", "warn", "No answer in time: the warehouse manager has it now. You can still answer here."));
    if (q.readOnly) out.push(el("p", "done", q.note || ("Answered by " + q.closedBy + ".")));
    return out;
  }

  function truck(d, note) {
    const t = d.truck, q = d.question, rules = d.rules, refused = q.reason === "refused line";
    const box = el("div", "truck" + (t.state === "Missed" || refused ? " missed" : ""));
    box.append(el("h3", null, "Truck " + t.shipmentId.slice(0, 8), el("span", "state", stateText(t))));
    const what = t.lines.map(l => l.quantity + " " + l.name + (l.expirationDate ? " (expires " + dm(l.expirationDate) + ")" : "")).join(", ");
    // the estimate of the arrival in SCO (ETA) only while it is still ahead: a truck that has come shows its arrival,
    // a truck past its estimate says it has not come (in the snapshot 77 of the 110 trucks on the way are estimated
    // before their promised day)
    const today = String(d.now || "").slice(0, 10), eta = String(t.eta || "").slice(0, 10);
    const when = t.arrived ? ", arrived " + dm(t.arrived)
      : !eta ? ""
      : eta < today ? "; the warehouse expected it " + dm(eta) + ", and it has not come"
      : ", expected " + dm(eta);
    // once the supplier has answered, the truck's promise is his new date: said as that, with the date it replaced (the
    // date he has just sent on this page counts at once, before SCO has closed the question and moved the promise)
    const was = String(q.promised || "").slice(0, 10), promise = String(t.promised || "").slice(0, 10);
    const given = !refused && was ? (promise !== was ? promise : sent) : "";
    box.append(el("div", "note", (given && given !== was
      ? "New date from the supplier: " + dm(given) + " (was promised " + dm(was) + ")" + (t.arrived ? ", arrived " + dm(t.arrived) : "")
      : "Promised " + dm(t.promised) + when) + ". " + what));
    if (!q.readOnly) box.append(form(t, rules, refused));
    if (note) box.append(el("div", "done", note));
    return box;
  }

  function stateText(t) {
    if (t.state === "Arrived") return "arrived " + dm(t.arrived);
    if (t.state === "Missed") return "window closed " + dm(t.windowEnd);
    if (t.state === "In window") return "due now, window until " + dm(t.windowEnd);
    return "due " + dm(t.promised) + " to " + dm(t.windowEnd);
  }

  // one date; for a truck the expiration dates of its lines are an optional folded block, filled in from the notice
  function form(t, rules, refused) {
    const f = el("form", "answer");
    const date = el("input");
    date.type = "date";
    date.required = true;
    date.min = rules.newDateFrom;
    date.max = rules.newDateTo;
    const send = el("button", null, refused ? "Send replacement date" : "Send new date");
    send.type = "submit";
    f.append(el("div", "one", el("label", null, refused ? "Replacement date" : "New date", date), send));
    let lines = [];
    if (!refused && t.lines.length) {
      const more = el("details", "lines", el("summary", null, "Expiration dates of the lines (optional)"));
      lines = t.lines.map(l => {
        const exp = el("input");
        exp.type = "date";
        exp.min = rules.expirationFrom;
        if (l.expirationDate) exp.value = l.expirationDate;
        more.append(el("label", null, l.quantity + " " + l.name, exp));
        return [l, exp];
      });
      f.append(more);
    }
    f.addEventListener("submit", e => {
      e.preventDefault();
      send.disabled = true;
      // only the dates the supplier changed from the notice go with the answer
      const body = {newDate: date.value,
        lines: lines.filter(([l, x]) => x.value && x.value !== l.expirationDate).map(([l, x]) => ({lineId: l.lineId, expirationDate: x.value}))};
      call("/answer", "POST", body)
        .then(a => (sent = refused ? "" : String(a.newEta || "").slice(0, 10), a))
        .then(a => load(refused ? "Thank you. The warehouse expects the replacement on " + dm(a.replacementDate) + "."
          : "Thank you. The warehouse now expects truck " + t.shipmentId.slice(0, 8) + " on " + dm(a.newEta) + "."))
        .catch(err => { send.disabled = false; showError(err.message); });
    });
    return f;
  }

  if (!token) showError("This page opens from the link the warehouse sent you.");
  else load();
})();
