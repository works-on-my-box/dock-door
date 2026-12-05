// Dock Door: the supplier page. The token of the link (?t=...) is the supplier: GET /api/dock-door/supplier/<token>
// gives his on-time count, his place among the suppliers and his trucks in transit; the form of a truck sends his
// new date and the expiration date of each line with POST .../answer. No login. Every value goes into the page as
// text (textContent, new elements).
"use strict";
(function () {
  const token = new URLSearchParams(location.search).get("t") || "";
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
    const score = [];
    if (d.onTime) {
      score.push(el("div", "tile", "Your deliveries on time", el("b", null, d.onTime.onTime + " of " + d.onTime.delivered),
        el("small", null, d.onTime.pct + "%, place " + d.onTime.place + " of " + d.onTime.of + " suppliers")));
    }
    score.push(el("div", "tile", "Your usual delay", el("b", null, d.usualDelayDays + (d.usualDelayDays === 1 ? " day" : " days")),
      el("small", null, "4 of 5 of your trucks came no later than this")));
    const missed = d.trucks.filter(t => t.state === "Missed");
    score.push(el("div", "tile", "Trucks past their window", el("b", null, missed.length),
      el("small", null, missed.length ? "the warehouse needs a new date" : "nothing is overdue")));
    $("score").replaceChildren(...score);
    $("rules").textContent = "Warehouse time " + dm(d.now) + " " + hm(d.now) + ". A new date is a day from " + dm(d.rules.newDateFrom) +
      " to " + dm(d.rules.newDateTo) + "; the expiration date of each line tells the warehouse how fresh the lot is before the truck comes.";
    const list = d.trucks.slice().sort((a, b) => (b.state === "Missed") - (a.state === "Missed"));
    $("trucks").replaceChildren(el("h2", null, "Your trucks on the way (" + d.trucks.length + ")"), ...list.map(t => truck(t, d.rules, note)));
    $("page").hidden = false;
  }

  function stateText(t) {
    if (t.state === "Missed") return "window closed " + dm(t.windowEnd) + " - the warehouse is waiting for your new date";
    if (t.state === "In window") return "due now, window until " + dm(t.windowEnd);
    return "due " + dm(t.promised) + " to " + dm(t.windowEnd);
  }

  function truck(t, rules, note) {
    const box = el("div", "truck" + (t.state === "Missed" ? " missed" : ""));
    box.append(el("h3", null, "Truck " + t.shipmentId.slice(0, 8), el("span", "state", stateText(t))));
    const what = t.lines.map(l => l.quantity + " " + l.name + (l.expirationDate ? " (expires " + dm(l.expirationDate) + ")" : "")).join(", ");
    box.append(el("div", "note", "Promised " + dm(t.promised) + ", expected " + dm(t.eta) + ". " + what));
    if (t.issue && t.issue.status === "closed" && t.issue.closedBy) box.append(el("div", "note", "Answered by " + t.issue.closedBy + "."));
    else if (t.issue && t.issue.withSam) box.append(el("div", "warn", "No answer for 24 hours: the warehouse manager has it now."));
    const form = el("form", "answer");
    const date = el("input");
    date.type = "date";
    date.required = true;
    date.min = rules.newDateFrom;
    date.max = rules.newDateTo;
    form.append(el("label", null, "New date", date));
    const lines = t.lines.map(l => {
      const exp = el("input");
      exp.type = "date";
      exp.min = rules.expirationFrom;
      if (l.expirationDate) exp.value = l.expirationDate;
      form.append(el("label", null, l.name + " expires", exp));
      return [l.lineId, exp];
    });
    const send = el("button", null, "Send new date");
    send.type = "submit";
    form.append(send);
    form.addEventListener("submit", e => {
      e.preventDefault();
      send.disabled = true;
      const body = {shipmentId: t.shipmentId, newDate: date.value,
        lines: lines.filter(([, x]) => x.value).map(([lineId, x]) => ({lineId: lineId, expirationDate: x.value}))};
      call("/answer", "POST", body)
        .then(a => load({shipmentId: t.shipmentId, text: "Thank you. The warehouse now expects truck " + t.shipmentId.slice(0, 8) + " on " + dm(a.newEta) + "."}))
        .catch(err => { send.disabled = false; showError(err.message); });
    });
    box.append(form);
    if (note && note.shipmentId === t.shipmentId) box.append(el("div", "done", note.text));
    return box;
  }

  if (!token) showError("This page opens from the link the warehouse sent you.");
  else load();
})();
