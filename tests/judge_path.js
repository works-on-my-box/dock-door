// The judge's path in a browser without a window, the five steps of Sam's morning at the dock door: 1. Sam's first
// screen at 09:00; 2. "Refuse at the door" on the short label (the line says so, the supplier owes a date); 3. "Call
// first" on the first truck to call (asked again now, the answer due in two hours); 4. "scan arrival" of the truck
// promised for 09:40, which plays the recorded day up to it first (the truck of 09:20 arrives, the line Sam turned
// back stays on it), then the record in SCO before and after, the stock against the floor, the lots in their zones and
// the supplier's on-time count; 5. the supplier's page of the question and his new date, then Sam's first screen
// again. After each step it checks the lines of the page, at the end SCO itself (its REST API). It prints the time of each step (aim 5 s; past the stop of 30 s a failure) and starts
// the morning over before and after as Sam's "Start over" does (POST /api/dock-door/demo/start-over).
// Needs Node 18 or later and Playwright with its Chromium (npm install -g playwright && npx playwright install chromium):
//   NODE_PATH=$(npm root -g) node tests/judge_path.js
// APP_URL: the app (default http://localhost:52775); SHOTS: a folder for the screen of each of the steps 2-5 at
// 1366x900 and 390x844 (judge-<step>-<width>x<height>.png).
"use strict";
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const APP = process.env.APP_URL || "http://localhost:52775";
const SU = "Basic " + Buffer.from("superuser:SYS").toString("base64");
const SAM = "Basic " + Buffer.from("sam:" + (process.env.SAM_PASSWORD || "dockdoor")).toString("base64");
const DOT = " " + String.fromCharCode(183) + " ", DASH = " " + String.fromCharCode(8212) + " ", ARROW = " " + String.fromCharCode(8594) + " ";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const dm = iso => { const d = new Date(String(iso).slice(0, 10) + "T00:00:00Z"); return d.getUTCDate() + " " + MONTHS[d.getUTCMonth()]; };
// a date as the supplier's page says it: "Sat 12 Dec"
const wdm = iso => ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date(String(iso).slice(0, 10) + "T00:00:00Z").getUTCDay()] + " " + dm(iso);
const part = name => String(name).replace(/\s*\([^)]*\)\s*$/, "");
// the stop is above the longest a step may take by its design (a start over next to SCO's minute and its task: about
// 21 s); the aim of 5 s is the time a step should take
const AIM = 5, STOP = 30;
const day = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "data", "gate", "day.json"), "ascii"));
const recorded = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "data", "gate", "recorded-answers.json"), "ascii")).answers;
let ok = 0, failed = 0;

function check(name, expected, got) {
  if (JSON.stringify(expected) === JSON.stringify(got)) { ok++; console.log("ok: " + name); }
  else { failed++; console.log("FAIL: " + name + ": expected " + JSON.stringify(expected) + ", got " + JSON.stringify(got)); }
}

async function api(p, method, auth) {
  const r = await fetch(APP + p, {method: method || "GET", headers: {Authorization: auth || SU}});
  return {status: r.status, body: await r.json().catch(() => null)};
}

// one step of the path: its time against the aim, a failure only past the stop
async function step(name, fn) {
  const start = Date.now();
  await fn();
  const s = (Date.now() - start) / 1000;
  console.log((s <= AIM ? "time: " : "slow: ") + name + ": " + s.toFixed(2) + " s (aim " + AIM + " s)");
  check(name + ": within the stop of " + STOP + " s", true, s <= STOP);
}

async function main() {
  const start = await api("/api/dock-door/demo/start-over", "POST", SAM);
  check("Start over (Sam): 200, the morning settled", [200, true], [start.status, start.body && start.body.settled]);
  console.log("time: Start over: " + (start.body && start.body.seconds) + " s");
  const d = (await api("/api/dock-door/door/today")).body;
  const notice = d.needsSam.find(x => x.kind === "short_life_notice");
  const call = d.needsSam.find(x => x.kind === "call_first");
  const scan = day.arrivals.find(a => a.shipmentId.startsWith("cbe56f78"));
  const before = day.arrivals.filter(a => a.at < scan.at);
  const answer = recorded.find(a => a.shipmentId === call.shipmentId);
  const nt = notice.shipmentId.slice(0, 8), ct = call.shipmentId.slice(0, 8), st = scan.shipmentId.slice(0, 8);
  const due = String(Number(d.clock.slice(0, 2)) + 2).padStart(2, "0") + d.clock.slice(2);
  console.log("path: refuse " + notice.qty + " " + part(notice.part) + " on " + nt + "; call first " + ct + " (" + call.supplier
    + "); scan " + st + " at " + scan.at.slice(11, 16) + "; the supplier answers " + answer.newDate);

  const browser = await chromium.launch({headless: true});
  const page = await browser.newPage({viewport: {width: 1366, height: 900}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  const row = (block, short) => page.locator("#" + block + " .row").filter({hasText: "truck " + short});
  // the screen of a step at both sizes: the part of the page it changed in view
  async function shot(n, locator) {
    if (!process.env.SHOTS) return;
    for (const [w, h] of [[1366, 900], [390, 844]]) {
      await page.setViewportSize({width: w, height: h});
      await locator.scrollIntoViewIfNeeded();
      await page.screenshot({path: path.join(process.env.SHOTS, "judge-" + n + "-" + w + "x" + h + ".png")});
    }
    await page.setViewportSize({width: 1366, height: 900});
  }
  try {
    await step("1. Sam's first screen", async () => {
      await page.goto(APP + "/dock-door/");
      await page.locator("#today").waitFor({state: "visible"});
    });
    const card = page.locator("#needs .need.notice").filter({hasText: "truck " + nt});
    const c0 = call.covers, n0 = x => Number(x).toLocaleString("en-US");
    const sum0 = "(" + n0(c0.stock) + " now" + (c0.today ? " + " + n0(c0.today) + " usable on today's trucks" : "") + " + " + n0(c0.qty) + " on this truck)";
    check("1. the first screen: " + d.title + "; the short label of " + nt + " (on paper " + notice.cost.paper + " of " + notice.cost.floor
      + ", usable " + notice.cost.usable + "); the first truck to call " + ct + ", " + c0.after + " of " + c0.floor + " " + sum0,
      [d.title, true, true, true, true], [await page.locator("#title").textContent(),
        await card.textContent().then(t => t.includes(notice.cost.paper + " of " + notice.cost.floor)),
        await card.textContent().then(t => t.includes(notice.cost.usable + " of " + notice.cost.floor)),
        await page.locator("#needs .need.call").first().textContent().then(t => t.includes("truck " + ct)),
        await page.locator("#needs .need.call").first().textContent().then(t => t.includes(n0(c0.after) + " of " + n0(c0.floor) + " " + sum0))]);

    const ordered = part(notice.part) + ": refuse at the door" + DASH + "Sam, " + d.clock;
    await step("2. Refuse at the door", async () => {
      await card.getByRole("button", {name: "Refuse at the door"}).click();
      await row("due", nt).getByText(ordered).waitFor();
    });
    check("2. the line of " + nt + " says \"" + ordered + "\", " + notice.supplier + " owes a date; the card is gone from Needs Sam",
      [true, true, 0], [await row("due", nt).textContent().then(t => t.includes(ordered)),
        await row("due", nt).textContent().then(t => t.includes("Supplier owes a date: " + notice.supplier)),
        await page.locator("#needs .need.notice").filter({hasText: "truck " + nt}).count()]);
    await shot(2, row("due", nt));

    const called = "called first by Sam " + d.clock + DOT + "answer due by " + due + DOT + "then yours";
    await step("3. Call first", async () => {
      await page.locator("#needs .need.call").filter({hasText: "truck " + ct}).getByRole("button", {name: "Call first"}).click();
      await row("missing", ct).getByText(called).waitFor();
    });
    check("3. the line of " + ct + " says \"" + called + "\"; Needs Sam has no Call first for it any more",
      [true, 0], [await row("missing", ct).textContent().then(t => t.includes(called)),
        await page.locator("#needs .need.call").filter({hasText: "truck " + ct}).count()]);
    await shot(3, row("missing", ct));

    const arrived = "truck " + st + " in at " + scan.at.slice(11, 16);
    // the frames of step 4, counted from the first screen at 09:00 and the door's records: the record in SCO before and
    // after, the usable stock against the floor (a line counts from 21 days of label on: the rule of task 2; the truck
    // of 09:20 brings no usable unit of these parts - Sam turned its Candy Canes back), the supplier's on-time count
    // (the truck comes 40 minutes after its committed 09:00: on time by the 8-hour rule of task 1)
    const shipBefore = (await api("/api/SC/scdata/v1/supplyshipments/" + scan.shipmentId)).body || {};
    const usableFrom = new Date(Date.parse(d.asOf + "T00:00:00Z") + 21 * 86400000).toISOString().slice(0, 10);
    const n = x => Number(x).toLocaleString("en-US");
    const record = ["before: " + shipBefore.status + DOT + "no arrival" + DOT + "no lots",
      "after: Delivered" + DOT + "in at " + scan.at.slice(11, 16) + DOT + scan.lines.length + " lots at " + scan.lines.map(l => l.zone).join(", ")];
    const stock = d.underFloor.filter(u => scan.lines.some(l => part(l.name) === part(u.part))).map(u => part(u.part) + " " + n(u.stock) + ARROW
      + n(u.stock + scan.lines.filter(l => part(l.name) === part(u.part) && l.labelDate >= usableFrom).reduce((s, l) => s + l.quantity, 0)) + " of " + n(u.floor));
    const ot = d.dueToday.find(t => t.shipmentId === scan.shipmentId).onTime;
    const onTime = n(ot.n) + " of " + n(ot.m) + ARROW + n(ot.n + 1) + " of " + n(ot.m + 1) + " on time";
    const dry = scan.lines.filter(l => l.zone === "dry").map(l => part(l.name) + " " + l.quantity + ": lot " + l.lotNumber + " to the dry zone (damp from " + d.air.dampFrom + ")");
    const playedLines = before.map(a => ["Played first: " + a.supplier + " truck " + a.shipmentId.slice(0, 8) + " in at " + a.at.slice(11, 16)]
      .concat(a.lines.map(l => part(l.name) + " " + l.quantity + ": " + (a.shipmentId === notice.shipmentId && part(l.name) === part(notice.part)
        ? "turned back by Sam's order" : "lot " + l.lotNumber))));
    await step("4. scan arrival " + st + " (the recorded day played up to " + scan.at.slice(11, 16) + " first)", async () => {
      await page.locator("#scanner .scan").filter({hasText: "truck " + st}).getByRole("button", {name: "scan arrival"}).click();
      await page.locator("#scanner .arrived").getByText(arrived).waitFor();
    });
    const panel = await page.locator("#scanner .arrived").textContent();
    const floors = await page.locator("#under .floor").allTextContents();
    const scanned = await page.locator("#scanner .scan").allTextContents();
    check("4. the clock at " + scan.at.slice(11, 16) + "; the panel of " + st + ": each line a lot in its zone; Candy Canes 280 of 700 under the floor;"
      + " the trucks before it (" + before.map(a => a.shipmentId.slice(0, 8) + " " + a.at.slice(11, 16)).join(", ") + ") and it gone from the scanner",
      [true, true, true, []],
      [await page.locator("#title").textContent().then(t => t.endsWith(scan.at.slice(11, 16))),
        scan.lines.every(l => panel.includes(part(l.name) + " " + l.quantity + ": lot " + l.lotNumber)),
        floors.some(t => t.startsWith("Candy Canes") && t.includes("280 of 700")),
        scanned.filter(t => [scan].concat(before).some(a => t.includes("truck " + a.shipmentId.slice(0, 8))))]);
    const at = s => panel.indexOf(s);
    check("4. the panel, in this order: " + playedLines.map(x => x.join("; ")).join(" | ") + " | Record in SCO " + record.join("; ") + " | "
      + stock.join("; ") + " | " + dry.join("; ") + " | " + onTime,
      [true, true, true, true, true, true],
      [playedLines.every(x => x.every(s => panel.includes(s))), record.every(s => panel.includes(s)), stock.every(s => panel.includes(s)),
        dry.every(s => panel.includes(s)), panel.includes(onTime),
        [playedLines.length ? at(playedLines[0][0]) : -1, at("Record in SCO"), at("Stock against the floor"), at(dry[0]), at(onTime)].every((x, i, a) => x >= 0 && (i === 0 || x > a[i - 1]))]);
    // the first truck to call after the scan: its part's usable stock now counts the lots of the scan, and no truck
    // of today is left to bring more of it
    const cc = d.underFloor.find(u => part(u.part) === part(c0.part));
    const now4 = cc.stock + scan.lines.filter(l => part(l.name) === part(cc.part) && l.labelDate >= usableFrom).reduce((s, l) => s + l.quantity, 0);
    const sum4 = "(" + n(now4) + " now + " + n(c0.qty) + " on this truck)";
    check("4. after the scan the line of " + ct + " adds up: " + sum4, true, await row("missing", ct).textContent().then(t => t.includes(sum4)));
    await shot(4, page.locator("#scanner .arrived"));
    await page.setViewportSize({width: 390, height: 844});
    check("4. the panel at 390 px: no horizontal scroll", false, await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth));
    await page.setViewportSize({width: 1366, height: 900});

    const dueLine = "Due " + dm(answer.newDate) + DASH + "new date from " + call.supplier;
    const closed = "issue closed by " + call.supplier;
    const above = part(call.covers.part) + " back above the floor on " + dm(answer.newDate) + ": " + call.covers.after + " of " + call.covers.floor;
    const promised = day.notices.find(n => n.shipmentId === call.shipmentId).promisedDate;
    const newDate = "New date from the supplier: " + wdm(answer.newDate) + " (was promised " + wdm(promised) + ")";
    let supplierNote = "";
    await step("5. the supplier answers " + answer.newDate + " on his page; Sam's first screen again", async () => {
      await row("missing", ct).getByRole("link", {name: "supplier's page"}).click();
      await page.locator("#page").waitFor({state: "visible"});
      await page.locator("form.answer input[type=date]").first().fill(answer.newDate);
      await page.getByRole("button", {name: "Send new date"}).click();
      await page.getByText("Thank you. The warehouse now expects truck " + ct).waitFor();
      supplierNote = await page.locator("#trucks .note").first().textContent();
      const end = Date.now() + STOP * 1000;
      for (;;) {
        await page.goto(APP + "/dock-door/");
        await page.locator("#today").waitFor({state: "visible"});
        if ((await row("missing", ct).textContent()).includes(closed) || Date.now() > end) break;
        await page.waitForTimeout(300);
      }
    });
    check("5. the supplier's page after his answer: \"" + newDate + "\", no second \"Promised\"", [true, false],
      [supplierNote.startsWith(newDate), supplierNote.includes("Promised")]);
    const text = await row("missing", ct).textContent();
    check("5. the line of " + ct + ": \"" + dueLine + "\", \"" + closed + "\", \"" + above + "\"",
      [true, true, true], [text.includes(dueLine), text.includes(closed), text.includes(above)]);
    await shot(5, row("missing", ct));

    const m = (await api("/api/dock-door/door/today")).body.missing.find(x => x.shipmentId === call.shipmentId);
    const ship = await api("/api/SC/scdata/v1/supplyshipments/" + call.shipmentId);
    const issue = await api("/api/SC/scdata/v1/issues/" + m.issueId);
    const trucks = [];
    for (const a of before.concat([scan])) {
      const s = (await api("/api/SC/scdata/v1/supplyshipments/" + a.shipmentId)).body;
      trucks.push([s.status, s.actualTimeOfArrival]);
    }
    const receipts = (await api("/api/SC/scdata/v1/doorreceipts?supplyShipmentId=" + notice.shipmentId)).body;
    const back = receipts.find(r => part(notice.part) === part((day.notices.find(n => n.shipmentId === notice.shipmentId).lines
      .find(l => l.lineNumber === Number(String(r.supplyShipmentLineId).split("-").pop())) || {}).name || ""));
    check("SCO itself: " + ct + " expected on " + answer.newDate + ", its issue closed with the supplier's name; the trucks arrived at their times;"
      + " the line Sam turned back no lot",
      [answer.newDate, "closed", call.supplier, before.concat([scan]).map(a => ["Delivered", a.at.replace(" ", "T") + "Z"]), "turned back by Sam's order"],
      [String(ship.body.estimatedTimeOfArrival).slice(0, 10), issue.body.status, issue.body.resolutionUser, trucks, back && back.outcome]);
    check("no error in the pages", [], errors);
    await page.setViewportSize({width: 390, height: 844});
    await page.reload();
    await page.locator("#today").waitFor({state: "visible"});
    check("the last screen at 390 px: no horizontal scroll", false,
      await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth));

    // not a step of the path: the company's rule of whom to call first, switched on a fresh morning and back
    await page.setViewportSize({width: 1366, height: 900});
    const fresh = await api("/api/dock-door/demo/start-over", "POST", SAM);
    await page.goto(APP + "/dock-door/");
    await page.locator("#today").waitFor({state: "visible"});
    const firstCall = () => page.locator("#needs .need.call").first().textContent();
    const t0 = Date.now();
    await page.locator("#needs .rules").getByRole("button", {name: "the longest overdue first"}).click();
    await page.locator("#needs .rules button.on", {hasText: "the longest overdue first"}).waitFor();
    const switched = (Date.now() - t0) / 1000;
    const byLate = (await api("/api/dock-door/door/today")).body;
    const lt = byLate.needsSam.find(x => x.kind === "call_first").shipmentId.slice(0, 8);
    const lateText = await firstCall();
    const t1 = Date.now();
    await page.locator("#needs .rules").getByRole("button", {name: "the emptiest shelf first"}).click();
    await page.locator("#needs .rules button.on", {hasText: "the emptiest shelf first"}).waitFor();
    const switchedBack = (Date.now() - t1) / 1000;
    console.log("time: the rule switched: " + switched.toFixed(2) + " s, back: " + switchedBack.toFixed(2) + " s (aim " + AIM + " s)");
    check("the company's rule: \"the longest overdue first\" puts truck " + lt + " first in Call first (not " + ct + "), the card says how late; "
      + "\"the emptiest shelf first\" puts " + ct + " back",
      [200, "late", true, true, true, true],
      [fresh.status, byLate.rules.callFirst, lt !== ct, lateText.includes("truck " + lt), lateText.includes("the longest overdue of the trucks SCO is still asking"),
        (await firstCall()).includes("truck " + ct)]);
  } finally {
    await browser.close();
    const again = await api("/api/dock-door/demo/start-over", "POST", SAM);
    check("Start over (Sam) again: 200, the morning settled", [200, true], [again.status, again.body && again.body.settled]);
  }
  console.log(ok + " ok, " + failed + " failed");
  process.exit(failed ? 1 : 0);
}

main().catch(e => { console.log("FAIL: stopped with " + e.message); process.exit(1); });
